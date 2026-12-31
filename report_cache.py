"""
Server-side report cache (disk + optional Streamlit memory layer).

Caches rendered HTML by username set so repeat visitors
(and other sessions on the same host) skip Chess.com/Lichess fetches and the
board walk. Entries expire after TTL and the directory is capped by count.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import pickle
import time
import uuid
from pathlib import Path

CACHE_DIR = Path(__file__).resolve().parent / ".cache" / "reports"
TTL_SECONDS = 6 * 60 * 60  # 6 hours
MAX_ENTRIES = 2000  # about 30 KB each


def cache_id(chesscom, lichess, token: str, max_games: int) -> str:
    payload = {
        "chesscom": sorted(u.lower() for u in chesscom),
        "lichess": sorted(u.lower() for u in lichess),
        # Hash token so the raw secret never appears in filenames.
        "token_fp": hashlib.sha256((token or "").encode("utf-8")).hexdigest()[:16],
        "max_games": int(max_games),
        "v": 3,
    }
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def _path_for(cid: str) -> Path:
    return CACHE_DIR / f"{cid}.pkl.gz"


def load_report(cid: str):
    """Return cached dict or None if missing/expired/corrupt."""
    path = _path_for(cid)
    if not path.exists():
        return None
    age = time.time() - path.stat().st_mtime
    if age > TTL_SECONDS:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
        return None
    try:
        with gzip.open(path, "rb") as f:
            data = pickle.load(f)
        if not isinstance(data, dict) or "html" not in data:
            return None
        return data
    except Exception:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
        return None


def save_report(cid: str, data: dict) -> None:
    """Persist a report. A failed write only costs the cache, never the report."""
    path = _path_for(cid)
    # Two visitors can save the same accounts at once, so each needs its own file.
    tmp = path.with_suffix(f".{uuid.uuid4().hex}.tmp")
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        with gzip.open(tmp, "wb", compresslevel=6) as f:
            pickle.dump(data, f, protocol=pickle.HIGHEST_PROTOCOL)
        tmp.replace(path)
        _prune()
    except OSError:
        tmp.unlink(missing_ok=True)


def _mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0  # already removed by another visitor


def _prune() -> None:
    files = list(CACHE_DIR.glob("*.pkl.gz"))
    if len(files) <= MAX_ENTRIES:
        return
    files.sort(key=_mtime, reverse=True)
    for stale in files[MAX_ENTRIES:]:
        try:
            stale.unlink(missing_ok=True)
        except OSError:
            pass


def clear_report(cid: str) -> None:
    try:
        _path_for(cid).unlink(missing_ok=True)
    except OSError:
        pass


def is_valid_share_id(cid: str) -> bool:
    if not cid or len(cid) > 64:
        return False
    return all(c in "0123456789abcdef" for c in cid.lower())


def share_url(cid: str, base_url: str) -> str:
    base = (base_url or "").rstrip("/")
    return f"{base}/?s={cid}"
