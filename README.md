# Chess Signature

Turn your Chess.com and Lichess games into a shareable chess personality report.

**Live demo:** [chess-signature.streamlit.app](https://chess-signature.streamlit.app/)

Paste one or more usernames, wait for the fetch, get a full HTML report you can screenshot or download.

[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org/)
[![Streamlit](https://img.shields.io/badge/streamlit-live-FF4B4B)](https://chess-signature.streamlit.app/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![CI](https://github.com/ahmed5145/chess_signature/actions/workflows/ci.yml/badge.svg)](https://github.com/ahmed5145/chess_signature/actions/workflows/ci.yml)

![Chess Signature personality card](docs/preview.png)

## What you get

- Personality card with a 4-letter style code and a playful GM double
- Board heatmaps (where your pieces land and die)
- Opening repertoire, weapons, and nemeses
- Rating curves, streaks, color edge, win rate by hour (UTC)
- Fun counters: captures, castles, promotions, fastest mate, and more
- Offline HTML download (Plotly bundled)

Style scores compare your habits with 64 real players. No engine eval, no API keys required for Chess.com.

<p align="center">
  <img src="docs/preview-stats.png" alt="Stats and streaks" width="48%" />
  <img src="docs/preview-rating.png" alt="Rating and activity charts" width="48%" />
</p>

## Try it online

1. Open [chess-signature.streamlit.app](https://chess-signature.streamlit.app/)
2. Enter Chess.com and/or Lichess usernames (comma-separated, up to 6 total)
3. Click **Generate report**
4. Download the HTML if you want a file that works offline

The first report uses the latest 300 games per account. You can load up to 10,000, which can take a few minutes. Times in the report are UTC.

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
| `make_signature.py` | Report builder (`build_html`) |
| `scoring.py` | Types and GM doubles, scored against 64 real players |
| `report_cache.py` | Saved reports and share links |
| `turns.py` | Waiting line when many people use the app at once |
| `requirements.txt` | Dependencies |
| `.github/workflows/ci.yml` | Import + tiny report smoke test |

## Notes

- Public APIs only. Chess.com asks for a descriptive User-Agent (included).
- Lichess allows one request at a time, so Lichess downloads share a line.
- Lichess token is optional (More options in the app, or `LICHESS_TOKEN` for CLI).
- Cap of 6 accounts per run in the web app to keep free hosting happy.

## License

MIT. See [LICENSE](LICENSE).
