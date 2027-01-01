"""
Daily totals, and nothing about who was here.

Three numbers go up by one: reports made, cards saved and clicks to ChessMate.
The app's server sends only the name of the number and today's date (UTC) to a
free Upstash Redis database. No usernames, IP addresses, cookies or visitor IDs.
Without the two secrets below, nothing is counted and the app works the same.

See the totals:  python counts.py
"""

import queue
import threading
from datetime import datetime, timezone

import requests
import streamlit as st

NAMES = {"reports": "Reports made", "cards": "Cards saved", "chessmate": "ChessMate clicks"}
SECRETS = ("UPSTASH_REDIS_REST_URL", "UPSTASH_REDIS_REST_TOKEN")

_waiting = queue.Queue(maxsize=1000)
_lock = threading.Lock()
_sender = None


def _settings():
    """(url, token), or None when counting is off."""
    try:
        if not st.secrets.load_if_toml_exists():
            return None
        url, token = (str(st.secrets.get(name, "")).strip() for name in SECRETS)
    except Exception:  # a typo in the secrets must not take the app down
        return None
    return (url.rstrip("/"), token) if url.startswith("https://") and token else None


def _ask(settings, commands):
    url, token = settings
    r = requests.post(f"{url}/pipeline", json=commands, timeout=5,
                      headers={"Authorization": f"Bearer {token}"})
    r.raise_for_status()
    return [row["result"] for row in r.json()]


def _send():
    while True:
        settings, command = _waiting.get()
        try:
            _ask(settings, [command])
        except Exception as e:  # a lost count is fine, a broken app is not
            print(f"count not saved: {type(e).__name__}")


def add(name):
    """Add one to today's total. Returns at once, a background thread sends it."""
    global _sender
    if name not in NAMES:
        raise ValueError(name)
    settings = _settings()
    if not settings:
        return
    with _lock:
        if _sender is None:
            _sender = threading.Thread(target=_send, daemon=True)
            _sender.start()
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    try:
        _waiting.put_nowait((settings, ["HINCRBY", name, today, 1]))
    except queue.Full:
        pass


def table():
    """The totals by day, as text."""
    settings = _settings()
    if not settings:
        return f"Counting is off. Put {' and '.join(SECRETS)} in .streamlit/secrets.toml"
    rows = _ask(settings, [["HGETALL", name] for name in NAMES])
    days = [dict(zip(row[::2], map(int, row[1::2]))) for row in rows]
    lines = [["Day (UTC)", *NAMES.values()]]
    for day in sorted(set().union(*days)):
        lines.append([day, *(f"{d.get(day, 0):,}" for d in days)])
    lines.append(["Total", *(f"{sum(d.values()):,}" for d in days)])
    return "\n".join("  ".join(f"{cell:<16}" for cell in line).rstrip() for line in lines)


if __name__ == "__main__":
    print(table())
