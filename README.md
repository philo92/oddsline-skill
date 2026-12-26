# OddsLine skill

An agent skill for value betting research. It reads the
[OddsLine](https://oddsline.io) Meridian model as an odds-independent anchor, compares
it with public market odds and team news, and returns **value candidate / hold / pass**
with the conditions behind each verdict. It does not suggest stakes.

Background: [Beating the market starts with a model that ignores it](https://oddsline.io/blog/beating-the-market-starts-with-a-model-that-ignores-it/)

## Requirements

- An OddsLine **Pro** subscription and API key ([oddsline.io/api](https://oddsline.io/api/))
- Python 3.9 or later
- An agent that can run scripts and search the web

```bash
export ODDSLINE_API_KEY="your-key"
```

Set it in your shell profile or your agent's secret settings. Do not paste it into a chat.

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
- "Arsenal's next match: here are my odds, 1.80 / 3.70 / 4.50."
- "What does the model say about over 2.5 in the Milan game?"

## Notes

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
