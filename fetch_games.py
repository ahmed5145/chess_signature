"""
Pull your games from Chess.com and Lichess (public APIs, no login required) and
cache them locally. Run this once; it can take a while if you have a lot of games.
Re-run it later to refresh -- it only pulls Chess.com months you don't already have.

Configure your accounts below, then:  python fetch_games.py

Importable API: fetch_all(chesscom_users, lichess_users, ...) -> list[dict]
"""

import json
import os
import sys
import time
from datetime import datetime, timezone

import requests

from turns import TurnQueue

# ---------------------------------------------------------------------------
# CONFIG -- put your own usernames here. Add as many as you want to each list.
# ---------------------------------------------------------------------------
CHESSCOM_USERS = []           # e.g. ["MyChessComName", "old_account"]
LICHESS_USERS = []            # e.g. ["MyLichessName"]

# Optional: a Lichess personal API token (https://lichess.org/account/oauth/token)
# raises your rate limit. Not required. Set LICHESS_TOKEN in your env if you have one.
LICHESS_TOKEN = os.environ.get("LICHESS_TOKEN", "").strip()

# Cap per Lichess account so a huge history doesn't take forever. Raise/remove freely.
LICHESS_MAX_GAMES = 8000

# Standard chess only, so variants don't use up the per-account cap.
LICHESS_PERFS = "ultraBullet,bullet,blitz,rapid,classical,correspondence"

# Lichess asks for one request at a time, so everyone on this server shares a
# line. Big downloads go back to the end of the line after each page.
LICHESS_LINE = TurnQueue()
LICHESS_PAGE = 300

CACHE_FILE = "games_cache.json"
# Chess.com requires a descriptive User-Agent with contact info.
UA = "chess-signature/1.0 (https://github.com/ahmed5145/chess_signature; personal analytics)"
# ---------------------------------------------------------------------------


def log(msg):
    print(msg, flush=True)


def _progress(progress, msg, frac=None):
    if progress:
        progress(msg, frac)
    else:
        log(msg)


def load_cache():
    if os.path.exists(CACHE_FILE):
        with open(CACHE_FILE, encoding="utf-8") as f:
            return json.load(f)
    return {"games": [], "chesscom_months_done": {}}


def save_cache(cache):
    tmp = CACHE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False)
    os.replace(tmp, CACHE_FILE)


def _pause(seconds, progress, msg):
    """Sleep, reporting once a second so a closed tab can stop the wait."""
    if not progress:
        log(msg)
        time.sleep(seconds)
        return
    for _ in range(int(seconds)):
        progress(msg, None)
        time.sleep(1)


def get(url, headers=None, stream=False, tries=5, progress=None, min_wait=0):
    """GET with polite backoff on 429."""
    h = {"User-Agent": UA}
    if headers:
        h.update(headers)
    for attempt in range(tries):
        r = requests.get(url, headers=h, stream=stream, timeout=60)
        if r.status_code == 429 and attempt < tries - 1:
            retry_after = str(r.headers.get("Retry-After", ""))
            wait = int(retry_after) if retry_after.isdigit() else 5 * (attempt + 1)
            wait = max(wait, min_wait)
            _pause(wait, progress, f"    The site asked us to slow down. Trying again in under {wait} seconds")
            continue
        r.raise_for_status()
        return r


def _why(error):
    """Turn a requests error into 'missing', 'limited' or 'down'."""
    code = getattr(getattr(error, "response", None), "status_code", None)
    return {404: "missing", 410: "missing", 429: "limited"}.get(code, "down")


def _note(problems, platform, user, kind):
    if problems is not None:
        problems.append((platform, user, kind))


# ------------------------------- Chess.com ---------------------------------
def fetch_chesscom(user, cache, progress=None, frac_base=0.0, frac_span=1.0,
                   max_games=None, problems=None):
    _progress(progress, f"Asking Chess.com for {user}'s games", frac_base)
    months_done = cache["chesscom_months_done"].setdefault(user.lower(), [])
    try:
        arch = get(
            f"https://api.chess.com/pub/player/{user}/games/archives",
            progress=progress,
        ).json()
    except requests.RequestException as e:
        _progress(progress, f"    could not read archives for {user}: {e}", frac_base)
        _note(problems, "chess.com", user, _why(e))
        return 0
    added = 0
    archives = arch.get("archives", [])
    if max_games:
        return _fetch_chesscom_latest(
            user, archives, cache, int(max_games), progress, frac_base, frac_span,
            problems,
        )
    n_arch = max(len(archives), 1)
    for i, month_url in enumerate(archives):
        key = month_url.rsplit("/player/", 1)[-1]  # user/YYYY/MM
        is_current_month = (i == len(archives) - 1)
        # skip months we already stored, except always refresh the current month
        if key in months_done and not is_current_month:
            continue
        try:
            data = get(month_url, progress=progress).json()
        except requests.RequestException as e:
            _progress(progress, f"    skip {month_url}: {e}", None)
            continue
        # if refreshing current month, drop its old rows first
        if is_current_month and key in months_done:
            cache["games"] = [
                g for g in cache["games"]
                if not (g["platform"] == "chess.com" and g.get("_month") == key)
            ]
        for g in data.get("games", []):
            if not _standard(g):
                continue
            rec = normalize_chesscom(g, user, key)
            if rec:
                cache["games"].append(rec)
                added += 1
        if key not in months_done:
            months_done.append(key)
        frac = frac_base + frac_span * ((i + 1) / n_arch)
        _progress(progress, f"    {key.split('/', 1)[-1]}  (+{added} so far)", frac)
        time.sleep(0.4)  # be polite
    _progress(progress, f"    {added} games read", frac_base + frac_span)
    return added


def _fetch_chesscom_latest(user, archives, cache, max_games, progress,
                           frac_base, frac_span, problems):
    """Walk months newest first and stop once max_games are collected."""
    added = 0
    for month_url in reversed(archives):
        key = month_url.rsplit("/player/", 1)[-1]  # user/YYYY/MM
        try:
            data = get(month_url, progress=progress).json()
        except requests.RequestException as e:
            _progress(progress, f"    skip {month_url}: {e}", None)
            if _why(e) == "missing":
                continue
            _note(problems, "chess.com", user, _why(e))
            break
        # Each month lists games oldest first.
        for g in reversed(data.get("games", [])):
            if not _standard(g):
                continue
            cache["games"].append(normalize_chesscom(g, user, key))
            added += 1
            if added >= max_games:
                break
        frac = frac_base + frac_span * (added / max_games)
        _progress(progress, f"    {added} games so far", frac)
        if added >= max_games:
            break
        time.sleep(0.4)  # be polite
    _progress(progress, f"    {added} games read", frac_base + frac_span)
    return added


def _standard(g):
    """False for variants and for games that start from a set position."""
    return g.get("rules") == "chess" and '[SetUp "1"]' not in g.get("pgn", "")


def normalize_chesscom(g, account, month_key):
    white = g.get("white", {})
    black = g.get("black", {})
    user_is_white = white.get("username", "").lower() == account.lower()
    me = white if user_is_white else black
    opp = black if user_is_white else white
    result = classify_chesscom_result(me.get("result"))
    ts = g.get("end_time")
    return {
        "platform": "chess.com",
        "account": account,
        "id": g.get("url", ""),
        "_month": month_key,
        "played_at": iso(ts),
        "time_class": g.get("time_class", "unknown"),
        "color": "white" if user_is_white else "black",
        "user_rating": me.get("rating"),
        "opp_rating": opp.get("rating"),
        "result": result,
        "termination": me.get("result"),
        "pgn": g.get("pgn", ""),      # full PGN -> opening + moves parsed at render time
        "moves": "",
        "clocks": None,               # Chess.com clocks live in PGN [%clk] tags
    }


def classify_chesscom_result(r):
    if r == "win":
        return "win"
    if r in {"stalemate", "agreed", "repetition", "insufficient",
             "50move", "timevsinsufficient"}:
        return "draw"
    return "loss"  # checkmated, resigned, timeout, abandoned, lose, etc.


# -------------------------------- Lichess ----------------------------------
def fetch_lichess(user, cache, lichess_token="", lichess_max=5000,
                  progress=None, frac_base=0.0, frac_span=1.0, problems=None):
    _progress(progress, f"Asking Lichess for {user}'s games", frac_base)
    # remove any prior rows for this account so we get a clean refresh
    cache["games"] = [
        g for g in cache["games"]
        if not (g["platform"] == "lichess" and g["account"].lower() == user.lower())
    ]
    headers = {"Accept": "application/x-ndjson"}
    token = (lichess_token or "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    base_url = (f"https://lichess.org/api/games/user/{user}?perfType={LICHESS_PERFS}"
                f"&opening=true&moves=true&clocks=true&evals=false&pgnInJson=false")
    total = max(int(lichess_max), 1)
    seen = added = 0
    until = None

    def on_wait(ahead):
        people = "person" if ahead == 1 else "people"
        _progress(progress, f"    {ahead} {people} ahead of you. Lichess serves one at a time", None)

    while seen < total:
        want = min(LICHESS_PAGE, total - seen)
        url = f"{base_url}&max={want}" + (f"&until={until}" if until else "")
        got = 0
        with LICHESS_LINE.turn(on_wait):
            try:
                r = get(url, headers=headers, stream=True, progress=progress,
                        tries=2, min_wait=60)
                for line in r.iter_lines():
                    if not line:
                        continue
                    g = json.loads(line)
                    got += 1
                    until = g["createdAt"] - 1
                    if g.get("variant", "standard") != "standard":
                        continue
                    cache["games"].append(normalize_lichess(g, user))
                    added += 1
                    if added % 50 == 0:
                        frac = frac_base + frac_span * min(0.95, added / total)
                        _progress(progress, f"    {added} games so far", frac)
            except (requests.RequestException, ValueError) as e:
                _progress(progress, f"    could not read games for {user}: {e}", None)
                kind = _why(e)
                if kind == "missing" and _lichess_closed(user):
                    kind = "closed"
                _note(problems, "lichess", user, kind)
                break
        seen += got
        if got < want:
            break
    _progress(progress, f"    {added} games read", frac_base + frac_span)
    return added


def _lichess_closed(user):
    """Closed accounts answer 404 for games, but their profile says so."""
    try:
        profile = get(f"https://lichess.org/api/user/{user}", tries=1).json()
        return bool(profile.get("disabled"))
    except (requests.RequestException, ValueError):
        return False


def normalize_lichess(g, account):
    players = g.get("players", {})
    wname = players.get("white", {}).get("user", {}).get("name", "")
    user_is_white = wname.lower() == account.lower()
    me = players.get("white" if user_is_white else "black", {})
    opp = players.get("black" if user_is_white else "white", {})
    winner = g.get("winner")  # "white" | "black" | None(draw)
    if winner is None:
        result = "draw"
    else:
        result = "win" if (winner == "white") == user_is_white else "loss"
    opening = g.get("opening", {})
    ts = g.get("createdAt")  # epoch millis
    # Lichess clocks are centiseconds remaining after each half-move
    raw_clocks = g.get("clocks")
    clocks = list(raw_clocks) if isinstance(raw_clocks, list) else None
    return {
        "platform": "lichess",
        "account": account,
        "id": g.get("id", ""),
        "_month": "",
        "played_at": iso(ts / 1000 if ts else None),
        "time_class": g.get("speed", "unknown"),
        "color": "white" if user_is_white else "black",
        "user_rating": me.get("rating"),
        "opp_rating": opp.get("rating"),
        "result": result,
        "termination": g.get("status"),
        "eco": opening.get("eco", ""),
        "opening": opening.get("name", ""),
        "pgn": "",
        "moves": g.get("moves", ""),   # SAN, space-separated
        "clocks": clocks,
    }


def iso(epoch_seconds):
    if not epoch_seconds:
        return None
    return datetime.fromtimestamp(epoch_seconds, tz=timezone.utc).isoformat()


def fetch_all(chesscom_users, lichess_users, lichess_token="", lichess_max=5000,
              progress=None, cache=None, after_account=None, chesscom_max=None,
              problems=None):
    """
    Fetch games for the given accounts and return the full list of game records.
    Does not write files. Pass an existing cache dict to keep Chess.com month
    incremental behavior; otherwise starts empty.
    chesscom_max, if given, keeps only that many of the latest games per
    Chess.com account and ignores the month cache.
    problems, if given, is a list that collects (platform, user, kind) for each
    account that failed. kind is missing, closed, limited or down.
    after_account(cache), if given, is called after each account finishes
    (used by the CLI to persist games_cache.json).
    """
    if cache is None:
        cache = {"games": [], "chesscom_months_done": {}}
    else:
        cache.setdefault("games", [])
        cache.setdefault("chesscom_months_done", {})

    cc = list(chesscom_users or [])
    li = list(lichess_users or [])
    total_accounts = max(len(cc) + len(li), 1)
    done = 0

    for u in cc:
        span = 1.0 / total_accounts
        fetch_chesscom(
            u, cache, progress=progress,
            frac_base=done / total_accounts, frac_span=span,
            max_games=chesscom_max, problems=problems,
        )
        done += 1
        if after_account:
            after_account(cache)

    for u in li:
        span = 1.0 / total_accounts
        fetch_lichess(
            u, cache,
            lichess_token=lichess_token,
            lichess_max=lichess_max,
            progress=progress,
            frac_base=done / total_accounts, frac_span=span,
            problems=problems,
        )
        done += 1
        if after_account:
            after_account(cache)

    _progress(progress, f"Fetched {len(cache['games']):,} games total", 1.0)
    return cache["games"]


# ---------------------------------- main -----------------------------------
def main():
    if not CHESSCOM_USERS and not LICHESS_USERS:
        log("Add at least one username to CHESSCOM_USERS or LICHESS_USERS at the "
            "top of this file.")
        sys.exit(1)
    cache = load_cache()

    def after_account(c):
        save_cache(c)

    games = fetch_all(
        CHESSCOM_USERS,
        LICHESS_USERS,
        lichess_token=LICHESS_TOKEN,
        lichess_max=LICHESS_MAX_GAMES,
        progress=lambda msg, frac: log(msg),
        cache=cache,
        after_account=after_account,
    )
    log(f"\nCache now holds {len(games)} games -> {CACHE_FILE}")
    log("Next: python make_signature.py")


if __name__ == "__main__":
    main()
