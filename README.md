# Chess Signature

Turn your Chess.com and Lichess games into a signature you can share.

**Live demo:** [chess-signature.streamlit.app](https://chess-signature.streamlit.app/)

Type a username. It draws one of your checkmates as a single pen stroke and names the kind of player it belongs to. Save the card or send its link.

[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org/)
[![Streamlit](https://img.shields.io/badge/streamlit-live-FF4B4B)](https://chess-signature.streamlit.app/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![CI](https://github.com/ahmed5145/chess_signature/actions/workflows/ci.yml/badge.svg)](https://github.com/ahmed5145/chess_signature/actions/workflows/ci.yml)

<img src="docs/preview.png" alt="JustAcceptDraw's card: The Iron Specialist" width="420" />

## What you get

- A card with your line, your player type and two odd facts from your games
- A link for any username, like `/?chesscom=JustAcceptDraw` or `/?lichess=name`
- All the numbers: heatmaps, openings, rating, streaks and the hours you play (UTC)
- A copy of the full report that opens offline

Types compare your habits with 64 real players, or with 15 of the strongest online if you are rated 2,800 or more. No engine, no API keys, no signup.

### How the line is drawn

It follows the squares your moves landed on, in order, left to right. A checkmate comes first, then a win, then any game. Of your checkmates it picks the one that makes the liveliest line.

## Try it online

1. Open [chess-signature.streamlit.app](https://chess-signature.streamlit.app/)
2. Pick Chess.com or Lichess and type a username
3. Press **Show my signature**

The first report uses the latest 300 games per account. More options reads up to 10,000 and combines up to 6 accounts, which can take a few minutes. Times in the report are UTC.

## Run locally

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS / Linux:
source .venv/bin/activate

pip install -r requirements.txt
streamlit run app.py
```

### CLI (cache on disk, no Streamlit)

1. Edit usernames at the top of `fetch_games.py`
2. Fetch and cache games, then render HTML:

```bash
python fetch_games.py
python make_signature.py
```

Open `chess_signature.html` in a browser. Re-run `make_signature.py` anytime without hitting the APIs again.

Optional Lichess rate-limit boost:

```bash
set LICHESS_TOKEN=xxxxx
python fetch_games.py
```

## Project layout

| File | Role |
|------|------|
| `app.py` | Streamlit UI |
| `fetch_games.py` | Chess.com + Lichess fetch (`fetch_all`) |
| `make_signature.py` | Counts everything and builds the full report |
| `signature.py` | Turns moves into the pen line and picks the liveliest one |
| `card.py` | Draws the share card (PNG) |
| `facts.py` | The two odd facts on the card |
| `look.py` | Styles and small HTML pieces for the app |
| `scoring.py` | Types and GM doubles, scored against real players |
| `report_cache.py` | Saved reports |
| `counts.py` | Three daily totals, with nothing about visitors |
| `turns.py` | Waiting line when many people use the app at once |
| `requirements.txt` | Dependencies |
| `.github/workflows/ci.yml` | Import + tiny report smoke test |

## What gets counted

Three daily totals: reports made, cards saved and clicks to ChessMate. The server sends the name of the total and the date, and nothing else. No usernames, IP addresses, cookies or visitor IDs. The code is `counts.py`.

Counting is off unless the app has these two secrets from a free [Upstash](https://upstash.com/) Redis database:

```toml
UPSTASH_REDIS_REST_URL = "https://..."
UPSTASH_REDIS_REST_TOKEN = "..."
```

`python counts.py` prints the totals by day.

## Notes

- Public APIs only. Chess.com asks for a descriptive User-Agent (included).
- Lichess allows one request at a time, so Lichess downloads share a line.
- `LICHESS_TOKEN` is optional and only used by the command line.
- The font is Bricolage Grotesque, under the SIL Open Font License (`fonts/OFL.txt`).
- Cap of 6 accounts per run in the web app to keep free hosting happy.

## License

MIT. See [LICENSE](LICENSE).
