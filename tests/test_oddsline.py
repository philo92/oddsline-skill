"""Runs the script against a fake API on localhost."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "oddsline" / "scripts" / "oddsline.py"


# Rows are home goals. Its own 1X2 (0.4/0.3/0.3) differs from the published one.
MATRIX = [
    [0.1, 0.2, 0.1, 0.0],
    [0.2, 0.2, 0.0, 0.0],
    [0.1, 0.0, 0.0, 0.0],
    [0.1, 0.0, 0.0, 0.0],
]


def match(home, away, league, kickoff="2099-01-01T15:00:00Z"):
    return {
        "home_team": home, "away_team": away, "league": league, "commence_time": kickoff,
        "model": {"home_prob": 0.5, "draw_prob": 0.3, "away_prob": 0.2, "home_elo_minus_away_elo": 50},
        "poisson": {"home_attack": 1.1, "scoreline_matrix": MATRIX},
        "markets": {"over_2_5": 0.4, "under_2_5": 0.6},
        "computed_at": "2026-12-26T09:00:00Z",
    }


DATA = [
    match("Arsenal", "Chelsea", "Premier League"),
    match("Inter", "Atletico", "Champions League"),
    match("Inter Miami", "Austin", "MLS"),
    match("Old", "Match", "Premier League", "2000-01-01T00:00:00Z"),
]


class FakeApi(BaseHTTPRequestHandler):
    queue = []  # (status, body) to serve before the normal response
    calls = 0
    keys = []

    def do_GET(self):
        FakeApi.calls += 1
        FakeApi.keys.append(self.headers.get("Authorization"))
        status, body = FakeApi.queue.pop(0) if FakeApi.queue else (
            200, {"data": DATA, "meta": {"count": len(DATA), "credit": {"used": 1, "limit": 300}}})
        payload = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


class SkillTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeApi)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        FakeApi.queue, FakeApi.calls, FakeApi.keys = [], 0, []
        self.cache = tempfile.TemporaryDirectory()
        self.addCleanup(self.cache.cleanup)

    def run_script(self, *args, key="test-key", url=None):
        env = dict(os.environ, ODDSLINE_CACHE_DIR=self.cache.name,
                   ODDSLINE_API_URL=url or f"http://127.0.0.1:{self.server.server_port}/reads",
                   NO_PROXY="127.0.0.1")
        env.pop("ODDSLINE_API_KEY", None)
        env["HOME"] = env["USERPROFILE"] = self.cache.name  # never read a real key file
        if key:
            env["ODDSLINE_API_KEY"] = key
        return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, env=env)

    def teams(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        return [m["home_team"] for m in json.loads(result.stdout)["matches"]]

    def test_filters_and_hides_started_matches(self):
        self.assertEqual(len(self.teams(self.run_script("matches"))), 3)
        self.assertEqual(self.teams(self.run_script("matches", "--league", "premier-league")), ["Arsenal"])
        self.assertEqual(self.teams(self.run_script("matches", "--team", "atlético")), ["Inter"])

    def test_exact_team_name_beats_partial(self):
        self.assertEqual(self.teams(self.run_script("matches", "--team", "inter")), ["Inter"])
        self.assertEqual(self.teams(self.run_script("matches", "--team", "miami")), ["Inter Miami"])

    def test_cache_and_refresh(self):
        self.run_script("matches")
        self.run_script("teams")
        self.assertEqual(FakeApi.calls, 1)
        self.run_script("matches", "--refresh")
        self.assertEqual(FakeApi.calls, 2)

    def test_cache_is_not_shared_between_keys(self):
        self.run_script("matches")
        self.run_script("matches", key="other-key")
        self.assertEqual(FakeApi.calls, 2)

    def test_matrix_is_opt_in(self):
        plain = json.loads(self.run_script("matches").stdout)["matches"][0]
        full = json.loads(self.run_script("matches", "--matrix").stdout)["matches"][0]
        self.assertNotIn("scoreline_matrix", plain["poisson"])
        self.assertIn("scoreline_matrix", full["poisson"])
        self.assertEqual(plain["1x2"]["home"]["fair_odds"], 2.0)

    def test_no_result_lists_leagues(self):
        out = json.loads(self.run_script("matches", "--team", "nobody").stdout)
        self.assertEqual(out["count"], 0)
        self.assertIn("MLS", out["available_leagues"])

    def test_missing_key(self):
        result = self.run_script("matches", key=None)
        self.assertEqual(result.returncode, 1)
        self.assertIn("Pro subscription", result.stderr)
        self.assertEqual(FakeApi.calls, 0)

    def write_key_file(self, key, mode=0o600):
        path = Path(self.cache.name) / ".config" / "oddsline" / "key"
        path.parent.mkdir(parents=True)
        path.write_text(key + "\n")
        path.chmod(mode)

    def test_key_file_is_used_without_the_variable(self):
        self.write_key_file("file-key")
        result = self.run_script("matches", key=None)
        self.assertEqual(len(self.teams(result)), 3)
        self.assertNotIn("file-key", result.stdout + result.stderr)
        self.assertEqual(FakeApi.keys, ["Bearer file-key"])

    def test_variable_wins_over_key_file(self):
        self.write_key_file("file-key")
        self.run_script("matches", key="env-key")
        self.assertEqual(FakeApi.keys, ["Bearer env-key"])

    @unittest.skipUnless(os.name == "posix", "POSIX permissions")
    def test_warns_about_readable_key_file(self):
        self.write_key_file("file-key", 0o644)
        self.assertIn("chmod 600", self.run_script("matches", key=None).stderr)

    def test_http_errors(self):
        for status, body, expected in [
            (401, {"error": "Invalid or revoked token"}, "invalid or revoked"),
            (403, {"error": "Pro subscription required"}, "Pro subscription"),
            (429, {"error": "Monthly rate limit exceeded", "limit": 300}, "monthly API quota"),
        ]:
            with self.subTest(status=status, body=body):
                FakeApi.queue, FakeApi.calls = [(status, body)], 0
                result = self.run_script("matches")
                self.assertEqual(result.returncode, 1)
                self.assertIn(expected, result.stderr)
                self.assertEqual(FakeApi.calls, 1)

    def test_burst_limit_retries_once(self):
        FakeApi.queue = [(429, {"error": "rate_limited"})]
        self.assertEqual(len(self.teams(self.run_script("matches"))), 3)
        self.assertEqual(FakeApi.calls, 2)

    def test_key_is_never_sent_to_another_host(self):
        result = self.run_script("matches", url="https://example.com/reads")
        self.assertEqual(result.returncode, 1)
        self.assertIn("must point to", result.stderr)

    def test_edge(self):
        result = self.run_script("edge", "--probs", "0.2567", "0.2812", "0.4621",
                                 "--odds", "5.5", "4.33", "1.5", key=None)
        out = json.loads(result.stdout)
        home, _, away = out["outcomes"]
        self.assertEqual(home["market_prob"], 0.1684)
        self.assertEqual(home["model_ev_pct"], 41.2)
        self.assertLess(home["gap_pp"], 10)
        self.assertTrue(out["large_gap"])  # flagged because of the away side
        self.assertFalse(away["price_ok"])

    def test_any_price_above_fair_odds_is_ok(self):
        result = self.run_script("edge", "--probs", "0.5", "0.5", "--odds", "2.01", "2.0", key=None)
        above, at_fair = json.loads(result.stdout)["outcomes"]
        self.assertTrue(above["price_ok"])
        self.assertFalse(at_fair["price_ok"])

    def test_edge_rejects_incomplete_market(self):
        result = self.run_script("edge", "--probs", "0.3", "0.2", "--odds", "3", "4", key=None)
        self.assertEqual(result.returncode, 1)

    def handicap(self, *args):
        result = self.run_script("handicap", "--team", "arsenal", *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def probs(self, out):
        return {side: value["prob"] for side, value in out["probs"].items()}

    def test_european_handicap_keeps_published_1x2_and_splits_by_margin(self):
        for line, expected in [("-1", (0.25, 0.25, 0.5)), ("+1", (0.8, 0.1333, 0.0667)), ("0", (0.5, 0.3, 0.2))]:
            with self.subTest(line=line):
                out = self.handicap("--type", "european", "--line", line)
                self.assertEqual(self.probs(out), dict(zip(("home", "draw", "away"), expected)))

    def test_asian_is_the_default_and_refunds_a_level_line(self):
        out = self.handicap("--line", "-1", "--odds", "3.2", "1.4")
        self.assertEqual(out["type"], "asian")
        self.assertEqual(out["home_settlement"]["push"], 0.25)
        self.assertEqual(out["probs"]["home"]["fair_odds"], 3.0)
        self.assertEqual(out["comparison"]["outcomes"][0]["model_ev_pct"], 5.0)

    def test_asian_quarter_lines_split_the_stake(self):
        low = self.handicap("--line", "-0.75")
        self.assertEqual(low["home_settlement"]["half_win"], 0.25)
        self.assertEqual(low["probs"]["home"]["fair_odds"], 2.33)
        high = self.handicap("--line", "-0.25")
        self.assertEqual(high["home_settlement"]["half_loss"], 0.3)
        self.assertEqual(high["probs"]["home"]["fair_odds"], 1.7)

    def test_half_line_is_two_way_in_both_types(self):
        for kind in ("asian", "european"):
            with self.subTest(kind=kind):
                out = self.handicap("--type", kind, "--line", "-0.5", "--odds", "2.1", "1.8")
                self.assertEqual(self.probs(out), {"home": 0.5, "away": 0.5})
                self.assertEqual(out["comparison"]["outcomes"][0]["model_ev_pct"], 5.0)

    def test_handicap_rejects_bad_requests(self):
        for args in (["--team", "arsenal", "--line", "-0.1"],
                     ["--team", "arsenal", "--type", "european", "--line", "-0.25"],
                     ["--team", "nobody", "--line", "-1"],
                     ["--team", "arsenal", "--line", "-1", "--odds", "3", "3", "2"]):
            with self.subTest(args=args):
                self.assertEqual(self.run_script("handicap", *args).returncode, 1)


if __name__ == "__main__":
    unittest.main()
