# OddsLine skill

An agent skill for value betting research. It reads the
[OddsLine](https://oddsline.io) Meridian model as an odds-independent anchor, compares
it with public market odds and team news, and returns **value candidate / hold / pass**
with the conditions behind each verdict. It does not suggest stakes.

Background: [Beating the market starts with a model that ignores it](https://oddsline.io/blog/beating-the-market-starts-with-a-model-that-ignores-it/)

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
