# OddsLine skill

An agent skill for value betting research. It reads the
[OddsLine](https://oddsline.io) Meridian model as an odds-independent anchor, compares
it with public market odds and team news, and returns **value candidate / hold / pass**
with the conditions behind each verdict. It does not suggest stakes.

<p align="center">
  <img src="assets/example.jpg" width="480" alt="Claude Code using the oddsline skill: model probabilities, market odds and team news lead to a value, hold or pass verdict for three Premier League matches">
</p>

Background: [Beating the market starts with a model that ignores it](https://oddsline.io/blog/beating-the-market-starts-with-a-model-that-ignores-it/)

## Why the model is a useful anchor

Meridian is not built to out-predict the market. We do not believe any model can
[consistently do that on accuracy alone](https://oddsline.io/blog/beating-the-market-starts-with-a-model-that-ignores-it/).
Market prices absorb injuries, lineups and many opinions that no model can learn from
past results. The harder question is where the market may be wrong, and answering it
needs a reference point that does not move with the odds.

That is Meridian's job. It is trained only on historical results and scores and never
sees a bookmaker's price. An anchor like this has to be independent, informative and
free of obvious distortion. Independence comes from how the model is built. We check
whether it is informative and free of obvious distortion on 648 matches in nine European
leagues, 9 October to 21 December 2026. The sample keeps growing as more matches are
added to the performance measurement.

Market figures throughout this section are based on Bet365 closing odds, with the margin
removed proportionally. Closing odds include late information such as confirmed lineups.

**It is informative.** Meridian is clearly better than a fixed base-rate forecast and
close to the market.

Fixed base rates: the same home/draw/away frequencies, taken from this sample, applied
to every match.

| | Meridian | Market (margin removed) | Fixed base rates |
|---|---|---|---|
| RPS (lower is better) | 0.200 | 0.196 | 0.231 |
| Log loss (lower is better) | 0.978 | 0.966 | 1.068 |
| Top pick correct | 53.2% | 53.9% | 44.3% |

**Its probabilities broadly match what happened.** Every home, draw and away
probability, grouped by size:

| Model probability | Outcomes | Average model probability | Actually happened |
|---|---|---|---|
| Under 20% | 246 | 14.7% | 13.4% |
| 20–30% | 820 | 25.1% | 24.0% |
| 30–40% | 332 | 34.6% | 32.2% |
| 40–50% | 257 | 44.8% | 48.6% |
| 50–60% | 164 | 54.4% | 54.9% |
| 60% and over | 125 | 69.3% | 76.8% |

**The gap tells you where to look.** Take the largest of the home, draw and away
differences between model and market in each match:

| Gap | Share of matches | Log loss: Meridian | Log loss: market |
|---|---|---|---|
| Under 5 points | 47% | 0.979 | 0.977 |
| 5–10 points | 37% | 0.960 | 0.948 |
| 10 points or more | 16% | 1.015 | 0.977 |

Small gaps are common and there the two forecast about equally well. In this sample
the market pulled furthest ahead where the gap was large. A large gap usually means
the market knows something the model does not, so the skill treats it as a warning and
goes looking for the reason: team news, rotation, or an overreaction to recent results.

## Requirements

- An OddsLine **Pro** subscription and API key ([app.oddsline.io/api](https://app.oddsline.io/api))
- Python 3.9 or later
- An agent that can run scripts and search the web

## API key

Register the key once and every agent on this computer can use it (macOS and Linux):

```bash
mkdir -p ~/.config/oddsline
printf 'OddsLine API key: '; read -rs KEY; echo
(umask 077; printf '%s\n' "$KEY" > ~/.config/oddsline/key); unset KEY
chmod 600 ~/.config/oddsline/key
```

Run these lines one at a time. To replace a key, run them again.

You can also set the `ODDSLINE_API_KEY` environment variable or use your agent's secret
settings. The variable takes precedence over the file. The file is plain text: do not
share it or commit it, and do not paste your key into a chat. Agents that run in a
container or on another machine cannot see this file, so use their secret settings.

## Install

Copy the `skills/oddsline` folder into your agent's skills directory.

| Agent | Directory |
|---|---|
| Claude Code | `~/.claude/skills/oddsline/` |
| Codex | `~/.agents/skills/oddsline/` |

```bash
git clone https://github.com/philo92/oddsline-skill.git && cd oddsline-skill
mkdir -p ~/.claude/skills && cp -R skills/oddsline ~/.claude/skills/   # Claude Code
mkdir -p ~/.agents/skills && cp -R skills/oddsline ~/.agents/skills/   # Codex
```

## Try it

- "Any value in today's Premier League matches?"
- "Is there value in Arsenal's match tomorrow? My bookmaker has home 1.80, draw 3.70, away 4.50."
- "Is there value on Arsenal -0.75? Home 1.95, away 1.90."
- "Why is the market so much shorter on Liverpool than the model?"

## Notes

- By default it checks 1X2, over/under 2.5, BTTS and Asian handicap. Ask for particular
  markets to narrow it.
- The API does not provide odds. By default the agent searches the web, where prices
  may be out of date. For firmer verdicts, give it your bookmaker's current price, or
  (recommended) connect a browser tool such as Claude in Chrome or a commercial odds API.
- Model reads are added daily, for matches kicking off the next day (UTC). Fixtures
  further ahead are not available yet.
- Model reads are cached in `~/.cache/oddsline/` for 6 hours.
- Research only. Not a tipster service.

## Development

```bash
python3 -m unittest discover -s tests
```

## License

The code and instructions in this repository are released under the [MIT License](LICENSE).
The license does not cover the OddsLine API, the model data it returns, or the OddsLine
name and logo.
