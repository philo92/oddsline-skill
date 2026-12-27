#!/usr/bin/env python3
"""OddsLine model reads: fetch, cache, filter, and compare against market odds.

Standard library only.

  oddsline.py matches [--league NAME] [--team NAME] [--matrix] [--refresh]
  oddsline.py teams
  oddsline.py handicap --team Arsenal --line -0.75 [--type asian|european] [--odds 1.95 1.90] [--refresh]
  oddsline.py edge --probs 0.42 0.26 0.32 --odds 1.95 3.60 3.50
"""
import argparse
import hashlib
import json
import os
import sys
import tempfile
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_URL = "https://api.oddsline.io/v1/get-model-reads"
KEY_PAGE = "https://app.oddsline.io/api"
CACHE_TTL_SECONDS = 6 * 60 * 60
RETRY_WAIT_SECONDS = 3.5

# Judgment defaults. SKILL.md explains how to use them.
LARGE_GAP = 0.10  # model vs no-vig market, in probability


class SkillError(Exception):
    pass


def api_url():
    url = os.environ.get("ODDSLINE_API_URL", DEFAULT_URL)
    parsed = urllib.parse.urlparse(url)
    local = parsed.hostname in ("localhost", "127.0.0.1")
    official = parsed.scheme == "https" and parsed.hostname == "api.oddsline.io"
    # The API key travels with the request, so never send it anywhere else.
    if not (local or official):
        raise SkillError("ODDSLINE_API_URL must point to api.oddsline.io or localhost.")
    return url


def key_file():
    return Path.home() / ".config" / "oddsline" / "key"


def api_key():
    """The environment variable wins; otherwise read the key file."""
    key = os.environ.get("ODDSLINE_API_KEY", "").strip()
    if key:
        return key
    path = key_file()
    try:
        key = path.read_text(encoding="utf-8").strip()
        if os.name == "posix" and path.stat().st_mode & 0o077:
            print(f"warning: other users can read {path}. Run: chmod 600 {path}", file=sys.stderr)
    except FileNotFoundError:
        key = ""
    except (OSError, UnicodeDecodeError) as err:
        raise SkillError(f"Could not read {path}: {err}") from None
    if not key:
        raise SkillError(
            "No OddsLine API key found. The API requires an OddsLine Pro subscription: "
            f"create a key at {KEY_PAGE}, then set ODDSLINE_API_KEY or save the key in {path}. "
            "Do not paste the key into the chat."
        )
    return key


def cache_path(key, url):
    root = Path(os.environ.get("ODDSLINE_CACHE_DIR") or Path.home() / ".cache" / "oddsline")
    digest = hashlib.sha256(f"{url}\n{key}".encode()).hexdigest()[:16]
    return root / f"reads-{digest}.json"


def http_error_message(status, body):
    error = str(body.get("error", "")) if isinstance(body, dict) else ""
    if status == 401:
        return f"401: the API key is invalid or revoked. Regenerate it at {KEY_PAGE}."
    if status == 403:
        return f"403: an active OddsLine Pro subscription is required. See {KEY_PAGE}."
    if status == 429 and error.startswith("Monthly"):
        return "429: the monthly API quota is used up. Do not retry until the billing cycle resets."
    if status == 429:
        return "429: rate limited. Wait a few seconds before trying again."
    return f"{status}: OddsLine API error. {error}".strip()


def request(url, key):
    req = urllib.request.Request(
        url,
        headers={"Authorization": f"Bearer {key}", "User-Agent": "oddsline-skill/0.1"},
    )
    for attempt in (1, 2):
        try:
            with urllib.request.urlopen(req, timeout=30) as res:
                return json.load(res)
        except urllib.error.HTTPError as err:
            try:
                body = json.load(err)
            except ValueError:
                body = {}
            burst = err.code == 429 and isinstance(body, dict) and body.get("error") == "rate_limited"
            if burst and attempt == 1:
                time.sleep(RETRY_WAIT_SECONDS)
                continue
            raise SkillError(http_error_message(err.code, body)) from None
        except (urllib.error.URLError, TimeoutError) as err:
            raise SkillError(f"Could not reach the OddsLine API: {getattr(err, 'reason', err)}") from None
        except ValueError:
            raise SkillError("The OddsLine API returned a response that is not JSON.") from None


def load_reads(refresh=False):
    """Return (payload, fetched_at_epoch, from_cache)."""
    key, url = api_key(), api_url()
    path = cache_path(key, url)
    if not refresh:
        try:
            cached = json.loads(path.read_text())
            if time.time() - cached["fetched_at"] < CACHE_TTL_SECONDS:
                return cached["payload"], cached["fetched_at"], True
        except (OSError, ValueError, KeyError, TypeError):
            pass

    payload = request(url, key)
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise SkillError("Unexpected response shape from the OddsLine API.")
    now = time.time()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent)  # created with mode 0600
        with os.fdopen(fd, "w") as handle:
            json.dump({"fetched_at": now, "payload": payload}, handle)
        os.replace(tmp, path)
    except OSError as err:
        print(f"warning: could not write the cache: {err}", file=sys.stderr)
    return payload, now, False


def normalize(text):
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed.casefold() if c.isalnum())


def split_values(values):
    return [normalize(v) for item in values or [] for v in item.split(",") if normalize(v)]


def filter_teams(rows, wanted):
    selected = []
    for name in wanted:
        def names(row):
            return (normalize(row["home_team"]), normalize(row["away_team"]))

        hits = [r for r in rows if name in names(r)]
        if not hits:  # fall back to partial match only when nothing is exact
            hits = [r for r in rows if any(name in n for n in names(r))]
        selected += [r for r in hits if r not in selected]
    return selected


def parse_time(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def upcoming(rows, now=None):
    now = now or datetime.now(timezone.utc)
    return sorted(
        (r for r in rows if parse_time(r["commence_time"]) > now),
        key=lambda r: r["commence_time"],
    )


def fair(prob):
    return round(1 / prob, 2) if prob > 0 else None


def shape(row, with_matrix):
    model = row["model"]
    poisson = dict(row.get("poisson") or {})
    if not with_matrix:
        poisson.pop("scoreline_matrix", None)
    return {
        "league": row["league"],
        "home_team": row["home_team"],
        "away_team": row["away_team"],
        "commence_time": row["commence_time"],
        "computed_at": row.get("computed_at"),
        "1x2": {
            side: {"prob": round(model[f"{side}_prob"], 4), "fair_odds": fair(model[f"{side}_prob"])}
            for side in ("home", "draw", "away")
        },
        "markets": {
            name: {"prob": round(p, 4), "fair_odds": fair(p)}
            for name, p in (row.get("markets") or {}).items()
        },
        "home_elo_minus_away_elo": model.get("home_elo_minus_away_elo"),
        "poisson": poisson,
    }


def cmd_matches(args):
    payload, fetched_at, from_cache = load_reads(args.refresh)
    everything = upcoming(payload["data"])
    rows = everything
    leagues = split_values(args.league)
    if leagues:
        rows = [r for r in rows if normalize(r["league"]) in leagues]
    teams = split_values(args.team)
    if teams:
        rows = filter_teams(rows, teams)

    result = {
        "count": len(rows),
        "fetched_at": datetime.fromtimestamp(fetched_at, timezone.utc).isoformat(timespec="seconds"),
        "from_cache": from_cache,
        "credit": (payload.get("meta") or {}).get("credit"),
        "matches": [shape(r, args.matrix) for r in rows],
    }
    if not rows:
        result["available_leagues"] = sorted({r["league"] for r in everything})
        result["hint"] = (
            "Model reads are added daily for the next day's matches (UTC), so later "
            "fixtures are not listed yet. Otherwise check names with the 'teams' command."
        )
    return result


def cmd_teams(args):
    payload, _, _ = load_reads(args.refresh)
    teams = {}
    for row in upcoming(payload["data"]):
        teams.setdefault(row["league"], set()).update((row["home_team"], row["away_team"]))
    return {league: sorted(names) for league, names in sorted(teams.items())}


def compare(probs, odds):
    """Compare model probabilities with one complete market (all outcomes)."""
    if len(probs) != len(odds) or len(probs) not in (2, 3):
        raise SkillError("Give the same number of --probs and --odds: 3 for 1X2, 2 for over/under or BTTS.")
    if not all(0 < p < 1 for p in probs) or abs(sum(probs) - 1) > 0.02:
        raise SkillError("--probs must be the complete market, each between 0 and 1, summing to 1.")
    if not all(o > 1 for o in odds):
        raise SkillError("--odds must be decimal odds greater than 1.")

    implied = [1 / o for o in odds]
    booksum = sum(implied)
    outcomes = []
    for prob, price, raw in zip(probs, odds, implied):
        market = raw / booksum  # proportional margin removal
        gap = prob - market
        ev = prob * price - 1
        outcomes.append({
            "model_prob": round(prob, 4),
            "market_prob": round(market, 4),
            "gap_pp": round(gap * 100, 1),
            "fair_odds": fair(prob),
            "price": price,
            "model_ev_pct": round(ev * 100, 1),
            "price_ok": ev > 1e-9,  # price above model fair odds
        })
    # One market, one flag: a big miss on any side makes the other sides suspect too.
    large_gap = any(abs(p - raw / booksum) >= LARGE_GAP for p, raw in zip(probs, implied))
    return {"margin_pct": round((booksum - 1) * 100, 1), "large_gap": large_gap, "outcomes": outcomes}


def margin_probs(published, matrix):
    """Goal margin (home minus away) probabilities consistent with the published 1X2.

    The model's home/draw/away probabilities are kept. The scoreline matrix (rows are
    home goals) only decides how each of them splits by goal margin.
    """
    cells = [(h - a, p) for h, row in enumerate(matrix) for a, p in enumerate(row)]
    whole = sum(published.values())
    margins = {}
    for side, belongs in (("home", lambda m: m > 0), ("draw", lambda m: m == 0), ("away", lambda m: m < 0)):
        region = [(m, p) for m, p in cells if belongs(m)]
        total = sum(p for _, p in region)
        if total <= 0:
            raise SkillError("The scoreline matrix is incomplete for this match.")
        for margin, p in region:
            margins[margin] = margins.get(margin, 0.0) + published[side] / whole * p / total
    return margins


def sign(value):
    return (value > 0) - (value < 0)


def european(margins, line, odds):
    """Three-way handicap: a level score after the line is its own outcome."""
    if line % 0.5:
        raise SkillError("A European --line must be a whole or half goal, such as -1 or -1.5.")
    probs = {"home": 0.0, "draw": 0.0, "away": 0.0}
    for margin, p in margins.items():
        probs[("draw", "home", "away")[sign(margin + line)]] += p
    if line % 1:  # a half-goal line cannot end level
        del probs["draw"]
    result = {
        "outcomes_order": list(probs),
        "probs": {side: {"prob": round(p, 4), "fair_odds": fair(p)} for side, p in probs.items()},
    }
    if odds:
        result["comparison"] = compare(list(probs.values()), odds)
    return result


def asian(margins, line, odds):
    """Two-way handicap with refunds; a quarter line splits the stake over two lines."""
    if line % 0.25:
        raise SkillError("An Asian --line must be a multiple of 0.25, such as -0.75 or 1.")
    halves = (line - 0.25, line + 0.25) if line % 0.5 else (line, line)
    names = {1: "win", 0.5: "half_win", 0: "push", -0.5: "half_loss", -1: "loss"}
    settlement = dict.fromkeys(names.values(), 0.0)  # for the home side
    for margin, p in margins.items():
        settlement[names[sum(sign(margin + half) for half in halves) / 2]] += p

    win = settlement["win"] + settlement["half_win"] / 2
    loss = settlement["loss"] + settlement["half_loss"] / 2
    at_risk = win + loss  # the share of the stake that is not refunded
    if at_risk <= 0:
        raise SkillError("This line is always refunded.")
    # Win probability with refunds left out. This is what a two-way price implies.
    probs = {"home": win / at_risk, "away": loss / at_risk}
    result = {
        "outcomes_order": list(probs),
        "probs": {side: {"prob": round(p, 4), "fair_odds": fair(p)} for side, p in probs.items()},
        "home_settlement": {name: round(p, 4) for name, p in settlement.items()},
    }
    if odds:
        comparison = compare(list(probs.values()), odds)
        for outcome, prob, price in zip(comparison["outcomes"], probs.values(), odds):
            outcome["model_ev_pct"] = round((prob * price - 1) * at_risk * 100, 1)
        result["comparison"] = comparison
    return result


def cmd_handicap(args):
    payload, _, _ = load_reads(args.refresh)
    rows = filter_teams(upcoming(payload["data"]), split_values([args.team]))
    if len(rows) != 1:
        found = ", ".join(f"{r['home_team']} v {r['away_team']}" for r in rows) or "none"
        raise SkillError(f"--team must match exactly one upcoming match. Found: {found}.")
    row = rows[0]
    matrix = (row.get("poisson") or {}).get("scoreline_matrix")
    if not matrix:
        raise SkillError("This match has no scoreline matrix, so handicaps cannot be derived.")
    published = {side: row["model"][f"{side}_prob"] for side in ("home", "draw", "away")}
    settle = asian if args.type == "asian" else european
    return {
        "home_team": row["home_team"],
        "away_team": row["away_team"],
        "computed_at": row.get("computed_at"),
        "type": args.type,
        "home_line": args.line,
        "derived": True,  # not a probability published by OddsLine
        **settle(margin_probs(published, matrix), args.line, args.odds),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    matches = sub.add_parser("matches", help="upcoming model reads")
    matches.add_argument("--league", action="append", help="repeatable or comma-separated")
    matches.add_argument("--team", action="append", help="repeatable or comma-separated")
    matches.add_argument("--matrix", action="store_true", help="include the 15x15 scoreline matrix")
    matches.add_argument("--refresh", action="store_true", help="ignore the cache (uses 1 API call)")

    teams = sub.add_parser("teams", help="team names by league")
    teams.add_argument("--refresh", action="store_true")

    handicap = sub.add_parser("handicap", help="handicap probabilities for one match")
    handicap.add_argument("--team", required=True, help="either team in the match")
    handicap.add_argument("--line", type=float, required=True, help="goals added to the home score")
    handicap.add_argument("--type", choices=("asian", "european"), default="asian")
    handicap.add_argument("--odds", type=float, nargs="+", help="home away, or home draw away (european)")
    handicap.add_argument("--refresh", action="store_true")

    edge = sub.add_parser("edge", help="compare model probabilities with market odds (offline)")
    edge.add_argument("--probs", type=float, nargs="+", required=True)
    edge.add_argument("--odds", type=float, nargs="+", required=True)

    args = parser.parse_args(argv)
    try:
        if args.command == "matches":
            result = cmd_matches(args)
        elif args.command == "teams":
            result = cmd_teams(args)
        elif args.command == "handicap":
            result = cmd_handicap(args)
        else:
            result = compare(args.probs, args.odds)
    except SkillError as err:
        print(f"error: {err}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
