"""
Turn games_cache.json into one self-contained HTML page: your chess "signature".
Run fetch_games.py first, then:  python make_signature.py
Opens/writes chess_signature.html -- just double-click it.
"""

import base64
import io
import json
import os
import re
from collections import Counter
from datetime import date
from functools import lru_cache
from pathlib import Path

import chess
import chess.pgn
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio
from plotly.offline import get_plotlyjs

import card
import facts
import scoring
import signature

CACHE_FILE = "games_cache.json"
OUT_FILE = "chess_signature.html"

# Same colors as the card.
BG = card.PAPER
PANEL = "#ffffff"
ACCENT = card.INK
INK = card.TEXT
MUTED = "#4a4637"
GRID = "#e6e2d6"
GREEN = "#1f7a3d"
RED = "#b3261e"
GREY = "#8f8a7a"
FONT = "Bricolage Grotesque, system-ui, sans-serif"

pio.templates.default = "plotly_white"

HEADER_RE = re.compile(r'^\[(\w+)\s+"(.*)"\]\s*$', re.M)
MOVE_RE = re.compile(r"\{([^}]*)\}|(\d+\.+)|(1-0|0-1|1/2-1/2|\*)|(\$\d+)|([^\s{}]+)")
CLK_RE = re.compile(r"\[%clk\s+(\d+):(\d+):(\d+(?:\.\d+)?)\]")
FILES = list("abcdefgh")
PIECE_NAMES = {
    chess.PAWN: "pawn",
    chess.KNIGHT: "knight",
    chess.BISHOP: "bishop",
    chess.ROOK: "rook",
    chess.QUEEN: "queen",
    chess.KING: "king",
}
PROMO_NAMES = {
    chess.QUEEN: "queen",
    chess.ROOK: "rook",
    chess.BISHOP: "bishop",
    chess.KNIGHT: "knight",
}

FAST_CLASSES = {"bullet", "blitz", "ultrabullet"}
CHECKMATE_TERMS = {
    "checkmated", "mate", "matein1", "matein2", "matein3",
}

# Below this many games the card says the read is a rough one.
FEW_GAMES = 20

# The page loads Plotly from a CDN. offline_html swaps this tag for the library.
CARD_SPOT = "<!--card-->"
PLOTLY_TAG = '<script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>'

# --------------------------- load + parse ----------------------------------
def load_games():
    if not os.path.exists(CACHE_FILE):
        raise SystemExit("No games_cache.json found. Run fetch_games.py first.")
    with open(CACHE_FILE, encoding="utf-8") as f:
        return json.load(f)["games"]


def clean_opening(name):
    if not name:
        return "Unknown"
    return name.split(":")[0].split(",")[0].strip() or "Unknown"


def family_from_eco_url(eco_url):
    """Turn Chess.com ECOUrl slug into an opening family name."""
    if not eco_url:
        return ""
    slug = eco_url.rstrip("/").rsplit("/", 1)[-1]
    parts = slug.split("-")
    stop = {"Defense", "Opening", "Game", "Attack", "Gambit", "System"}
    out = []
    for p in parts:
        if not p or p.startswith("...") or p[0].isdigit():
            break
        out.append(p)
        if p in stop:
            break
    return " ".join(out) if out else slug.replace("-", " ")


def parse_clk_seconds(comment):
    if not comment:
        return None
    m = CLK_RE.search(comment)
    if not m:
        return None
    h, mm, ss = int(m.group(1)), int(m.group(2)), float(m.group(3))
    return h * 3600 + mm * 60 + ss


def empty_walk_stats():
    return {
        "user_moves": 0,
        "user_captures": 0,
        "user_checks": 0,
        "pieces_lost": 0,
        "castle_king": 0,
        "castle_queen": 0,
        "promotions": Counter(),
        "en_passant": 0,
        "en_passant_chances": 0,
        "castled_games": 0,
        "piece_moved": Counter(),
        "square_landed": Counter(),
        "mates_by_piece": Counter(),
        "mates_delivered": 0,
        "early_queen_games": 0,
        "early_captures": 0,
        "games_walked": 0,
        "opp_castle_games": 0,
        "opp_castle_opposite": 0,
        "scramble_games": 0,
        "scramble_wins": 0,
        "has_any_clock": False,
        "captures_per_game": [],
        "first_moves_white": Counter(),
        "first_moves": Counter(),
        "longest_game_moves": 0,
        "fastest_mate_win_moves": None,
    }


def fast_pgn(pgn):
    """
    Read a plain one-line-of-play PGN without replaying it, which is most of the
    work in chess.pgn. Returns (headers, sans, clocks), or None if the PGN has
    variations or line comments and needs the full parser.
    """
    headers = dict(HEADER_RE.findall(pgn))
    movetext = HEADER_RE.sub("", pgn)
    plain = re.sub(r"\{[^}]*\}", "", movetext)
    if "(" in plain or ";" in plain or "{" in plain:
        return None
    sans, clocks = [], []
    for comment, _num, _result, _nag, san in MOVE_RE.findall(movetext):
        if san:
            sans.append(san.rstrip("!?"))
            clocks.append(None)
        elif comment and sans:
            clocks[-1] = parse_clk_seconds(comment)
    return headers, sans, clocks


def extract_game_data(rec):
    """Return (sans, eco, opening, clocks_in_seconds_or_None, pgn_termination)."""
    fast = fast_pgn(rec["pgn"]) if rec.get("pgn") else None
    if fast:
        headers, sans, clocks = fast
        opening = headers.get("Opening", "") or rec.get("opening", "")
        if not opening:
            opening = family_from_eco_url(headers.get("ECOUrl", ""))
        if not any(c is not None for c in clocks):
            clocks = None
        return (sans, headers.get("ECO", rec.get("eco", "")), opening, clocks,
                headers.get("Termination", ""))

    if rec.get("pgn"):
        game = chess.pgn.read_game(io.StringIO(rec["pgn"]))
        if game is None:
            return [], rec.get("eco", ""), rec.get("opening", ""), None, ""
        eco = game.headers.get("ECO", rec.get("eco", ""))
        opening = game.headers.get("Opening", "") or rec.get("opening", "")
        if not opening:
            opening = family_from_eco_url(game.headers.get("ECOUrl", ""))
        pgn_term = game.headers.get("Termination", "")
        sans = []
        clocks = []
        node = game
        while node.variations:
            node = node.variation(0)
            sans.append(node.san())
            clocks.append(parse_clk_seconds(node.comment))
        if not any(c is not None for c in clocks):
            clocks = None
        return sans, eco, opening, clocks, pgn_term

    moves_str = rec.get("moves", "")
    sans = moves_str.split() if moves_str else []
    raw = rec.get("clocks")
    clocks = None
    if isinstance(raw, list) and raw and sans:
        clocks = [c / 100.0 if c is not None else None for c in raw[:len(sans)]]
    return sans, rec.get("eco", ""), rec.get("opening", ""), clocks, ""


def walk_game(sans, user_is_white, clocks_sec, activity, captures_taken, stats,
              termination, result):
    """Single board walk: heatmaps + every fun / personality counter."""
    board = chess.Board()
    user_caps = 0
    user_castled = None
    opp_castled = None
    early_queen = False
    user_scrambled = False
    last_user_piece = None
    ply = 0

    for i, san in enumerate(sans):
        try:
            move = board.parse_san(san)
        except Exception:
            break
        mover_is_white = board.turn == chess.WHITE
        is_user = mover_is_white == user_is_white
        piece = board.piece_at(move.from_square)
        is_capture = board.is_capture(move)
        is_ep = board.is_en_passant(move)
        gives_check = san.endswith(("+", "#"))  # both sites mark checks
        is_castle = board.is_castling(move)
        target = move.to_square
        fullmove = board.fullmove_number
        if is_user and board.ep_square is not None and board.has_legal_en_passant():
            stats["en_passant_chances"] += 1

        if is_user:
            stats["user_moves"] += 1
            if piece:
                pname = PIECE_NAMES[piece.piece_type]
                stats["piece_moved"][pname] += 1
                last_user_piece = pname
                if piece.piece_type == chess.QUEEN and fullmove <= 8 and not early_queen:
                    early_queen = True
            user_sq = target if user_is_white else chess.square_mirror(target)
            activity[chess.square_rank(user_sq)][chess.square_file(user_sq)] += 1
            stats["square_landed"][chess.square_name(user_sq)] += 1
            if is_capture:
                user_caps += 1
                stats["user_captures"] += 1
                if fullmove <= 12:
                    stats["early_captures"] += 1
            if is_ep:
                stats["en_passant"] += 1
            if gives_check:
                stats["user_checks"] += 1
            if is_castle:
                side = "Q" if chess.square_file(target) == 2 else "K"
                user_castled = side
                if side == "Q":
                    stats["castle_queen"] += 1
                else:
                    stats["castle_king"] += 1
            if move.promotion:
                stats["promotions"][PROMO_NAMES.get(move.promotion, "other")] += 1
        else:
            if is_capture:
                user_sq = target if user_is_white else chess.square_mirror(target)
                captures_taken[chess.square_rank(user_sq)][chess.square_file(user_sq)] += 1
                stats["pieces_lost"] += 1
            if is_castle:
                opp_castled = "Q" if chess.square_file(target) == 2 else "K"

        board.push(move)
        ply += 1

        if clocks_sec is not None and i < len(clocks_sec) and clocks_sec[i] is not None:
            stats["has_any_clock"] = True
            if is_user and clocks_sec[i] < 20:
                user_scrambled = True

    stats["games_walked"] += 1
    stats["captures_per_game"].append(user_caps)
    if early_queen:
        stats["early_queen_games"] += 1
    if user_castled:
        stats["castled_games"] += 1
    if user_castled and opp_castled:
        stats["opp_castle_games"] += 1
        if user_castled != opp_castled:
            stats["opp_castle_opposite"] += 1
    if user_scrambled:
        stats["scramble_games"] += 1
        if result == "win":
            stats["scramble_wins"] += 1

    if ply > stats["longest_game_moves"]:
        stats["longest_game_moves"] = ply

    term = str(termination or "").lower()
    is_mate_term = term in CHECKMATE_TERMS
    if result == "win" and (board.is_checkmate() or is_mate_term):
        stats["mates_delivered"] += 1
        if last_user_piece:
            stats["mates_by_piece"][last_user_piece] += 1
        mate_moves = (ply + 1) // 2
        prev = stats["fastest_mate_win_moves"]
        if prev is None or mate_moves < prev:
            stats["fastest_mate_win_moves"] = mate_moves

    return ply


def build_frame(games):
    rows = []
    activity = np.zeros((8, 8))
    captures_taken = np.zeros((8, 8))
    stats = empty_walk_stats()

    drawable = []  # (how good a game is to draw, moves, played white)

    for idx, rec in enumerate(games):
        if idx and idx % 2000 == 0:
            print(f"  ...{idx:,}/{len(games):,}")
        sans, eco, opening, clocks, pgn_term = extract_game_data(rec)
        opening = clean_opening(opening)
        user_is_white = rec.get("color") == "white"
        term = str(rec.get("termination") or "").lower()
        # Chess.com stores winner termination as "win"; mate lives in PGN header
        mate_signal = (
            term in CHECKMATE_TERMS
            or "checkmate" in str(pgn_term).lower()
            or term == "mate"
        )
        ended_mate = rec.get("result") == "win" and (
            mate_signal or bool(sans and sans[-1].endswith("#"))
        )
        n_moves = walk_game(
            sans, user_is_white, clocks, activity, captures_taken, stats,
            "mate" if ended_mate else rec.get("termination"), rec.get("result"),
        )
        if user_is_white and sans:
            first = sans[0].replace("+", "").replace("#", "")
            stats["first_moves"][first] += 1
            if first in {"e4", "d4", "Nf3", "c4"}:
                stats["first_moves_white"][first] += 1
            else:
                stats["first_moves_white"]["other"] += 1

        if n_moves >= 6:
            rank = 2 if ended_mate else 1 if rec.get("result") == "win" else 0
            drawable.append((rank, sans[:n_moves], user_is_white))

        rec2 = dict(rec)
        rec2["eco"] = eco
        rec2["opening"] = opening
        rec2["n_moves"] = n_moves if n_moves else len(sans)
        rec2["ended_mate"] = ended_mate
        rows.append(rec2)

    df = pd.DataFrame(rows)
    df["played_at"] = pd.to_datetime(df["played_at"], utc=True, errors="coerce")
    df["user_rating"] = pd.to_numeric(df["user_rating"], errors="coerce")
    stats["drawable"] = drawable
    return df, activity, captures_taken, stats


# ------------------------ personality + GM match ---------------------------
def pct(n, d):
    return (n / d * 100.0) if d else 0.0


def measure_habits(df, stats):
    """The values scoring.py compares with other players."""
    def share(part, whole, table):
        # Nothing to measure yet counts as typical.
        return part / whole if whole else scoring.TABLES[table][10]

    n = max(len(df), 1)
    wins = int((df["result"] == "win").sum())
    speeds = df["time_class"].astype(str).str.lower().map(scoring.SPEED).dropna()
    openings = df.loc[df["opening"] != "Unknown", "opening"].value_counts()
    known = int(openings.sum())
    ratings = df["user_rating"].dropna()
    return {
        "opposite": share(stats["opp_castle_opposite"], stats["opp_castle_games"], "opposite"),
        "early_queen": stats["early_queen_games"] / n,
        "early_captures": stats["early_captures"] / n,
        "mates": share(stats["mates_delivered"], wins, "mates"),
        "repeat_opening": share(int((openings * (openings - 1)).sum()), known * (known - 1),
                                "repeat_opening"),
        "long_games": float((df["n_moves"] >= 80).mean()),
        "slowness": float(speeds.mean()) if len(speeds) else 2.0,
        "rating": float(ratings.mean()) if len(ratings) else 1300.0,
    }


def compute_axes(df, stats):
    habits = measure_habits(df, stats)
    axes = scoring.score(habits)
    axes["peers"] = scoring.peers(habits["rating"])
    axes["decisiveness"] = 100 * (1.0 - float((df["result"] == "draw").mean()))
    return axes


def count_facts(df, stats):
    """The numbers facts.py picks its lines from."""
    results, white = df["result"], df["color"] == "white"
    best, worst, _, _ = streak_stats(df)
    lost_on_time = (results == "loss") & df["termination"].astype(str).str.lower().isin(
        {"timeout", "outoftime"})
    return {
        "games": len(df),
        "wins": int((results == "win").sum()),
        "draws": int((results == "draw").sum()),
        "white": int(white.sum()),
        "black": int((~white).sum()),
        "white_wins": int((white & (results == "win")).sum()),
        "black_wins": int((~white & (results == "win")).sum()),
        "first_move": (stats["first_moves"].most_common(1) or [("", 0)])[0],
        "en_passant": stats["en_passant"],
        "en_passant_chances": stats["en_passant_chances"],
        "castled": stats["castled_games"],
        "castled_long": stats["castle_queen"],
        "early_queen": stats["early_queen_games"],
        "lost_on_time": int(lost_on_time.sum()),
        "underpromotions": sum(n for piece, n in stats["promotions"].items() if piece != "queen"),
        "pawn_mates": stats["mates_by_piece"]["pawn"],
        "mates": stats["mates_delivered"],
        "fastest_mate": stats["fastest_mate_win_moves"] or 0,
        "longest_game": (stats["longest_game_moves"] + 1) // 2,
        "best_streak": best,
        "worst_streak": worst,
        "checks": stats["user_checks"],
        "moves": stats["user_moves"],
    }


def choose_line(stats):
    """
    (squares, caption) for the signature. A checkmate if there is one, then a
    win, then any game.
    """
    games = stats["drawable"]
    if not games:
        return [], "Not enough moves to draw yet"
    top = max(rank for rank, _, _ in games)
    lines = [signature.own_squares(sans, white) for rank, sans, white in games if rank == top]
    line = lines[signature.liveliest(lines)]
    if top == 2 and len(line) == min(len(x) for x in lines):
        what = "Their fastest checkmate"
    else:
        what = ("One of their games", "A win of theirs", "A checkmate they played")[top]
    return line, f"{what}, drawn in one stroke"


def make_card(df, stats, axes, code, title):
    player = player_label(df)
    about = facts.about(code, scoring.gm_doubles(axes)[0])
    if len(df) < FEW_GAMES:
        noun = "game" if len(df) == 1 else "games"
        about = f"{about.split('. ')[0]}. A first impression, from only {len(df)} {noun}."
    line, caption = choose_line(stats)
    return {
        "player": player,
        "title": title,
        "about": about,
        "facts": facts.pick_facts(player, count_facts(df, stats)),
        "squares": line,
        "caption": caption,
    }


# ------------------------------- figures -----------------------------------
def fig_board(matrix, title, subtitle, colorscale):
    fig = go.Figure(go.Heatmap(
        z=matrix.copy(), x=FILES, y=[1, 2, 3, 4, 5, 6, 7, 8],
        colorscale=colorscale, showscale=False,
        hovertemplate="%{x}%{y}: %{z:.0f}<extra></extra>",
    ))
    fig.update_layout(
        title=dict(
            text=f"{title}<br><span style='font-size:12px;color:{MUTED}'>{subtitle}</span>",
            font=dict(size=18, color=INK),
            x=0.02, xanchor="left",
        ),
        xaxis=dict(showgrid=False, zeroline=False, side="bottom", tickfont=dict(color=MUTED)),
        yaxis=dict(showgrid=False, zeroline=False, scaleanchor="x", tickfont=dict(color=MUTED),
                   constrain="domain"),
        paper_bgcolor=PANEL, font=dict(family=FONT), plot_bgcolor=PANEL,
        height=480, margin=dict(l=40, r=20, t=80, b=40),
        autosize=True,
    )
    return fig


def fig_openings(df):
    sub = df[df["opening"] != "Unknown"].copy()
    if sub.empty:
        return None
    g = (sub.groupby(["color", "opening"])
            .agg(games=("result", "size"),
                 wins=("result", lambda s: (s == "win").sum()))
            .reset_index())
    g = g[g["games"] >= max(3, g["games"].quantile(0.5) * 0.15)]
    g = g.sort_values("games", ascending=False).groupby("color").head(9)
    g["winrate"] = (g["wins"] / g["games"] * 100).round(0)
    labels, parents, values, colors, custom = [], [], [], [], []
    for color in ["white", "black"]:
        root = f"as {color.title()}"
        cg = g[g["color"] == color]
        if cg.empty:
            continue
        labels.append(root)
        parents.append("")
        values.append(int(cg["games"].sum()))
        colors.append(50)
        custom.append("")
        for _, r in cg.iterrows():
            labels.append(r["opening"])
            parents.append(root)
            values.append(int(r["games"]))
            colors.append(r["winrate"])
            custom.append(f"{int(r['games'])} games, {r['winrate']:.0f}% win")
    fig = go.Figure(go.Sunburst(
        labels=labels, parents=parents, values=values, branchvalues="total",
        marker=dict(
            colors=colors,
            colorscale=[[0, RED], [0.5, GREY], [1, GREEN]],
            cmin=0, cmax=100,
            colorbar=dict(title="win %", tickfont=dict(color=MUTED)),
        ),
        customdata=custom,
        hovertemplate="<b>%{label}</b><br>%{customdata}<extra></extra>",
        insidetextorientation="radial",
    ))
    fig.update_layout(
        title=dict(text="Openings by win rate", font=dict(size=20, color=INK)),
        paper_bgcolor=PANEL, font=dict(family=FONT), height=620, margin=dict(l=20, r=20, t=70, b=40),
        autosize=True,
    )
    return fig


def fig_rating(df):
    sub = df.dropna(subset=["played_at", "user_rating"]).sort_values("played_at")
    if sub.empty:
        return None
    fig = go.Figure()
    palette = [ACCENT, "#b3261e", "#1f7a3d", "#a34a00", "#5b5b5b", "#00727a"]
    keys = sub.assign(k=sub["platform"] + " " + sub["time_class"])
    for i, (k, grp) in enumerate(keys.groupby("k")):
        if len(grp) < 20:
            continue
        grp = grp.sort_values("played_at")
        roll = grp["user_rating"].rolling(20, min_periods=5).mean()
        fig.add_trace(go.Scatter(
            x=grp["played_at"], y=roll, mode="lines", name=k,
            line=dict(width=2, color=palette[i % len(palette)]),
        ))
    fig.update_layout(
        title=dict(text="Rating over time", font=dict(size=20, color=INK)),
        paper_bgcolor=PANEL, font=dict(family=FONT), plot_bgcolor=PANEL, height=420,
        xaxis=dict(gridcolor=GRID, tickfont=dict(color=MUTED)),
        yaxis=dict(gridcolor=GRID, tickfont=dict(color=MUTED)),
        legend=dict(font=dict(color=MUTED), orientation="h", yanchor="bottom", y=1.02),
        margin=dict(l=50, r=40, t=90, b=40),
        autosize=True,
    )
    return fig


def fig_results_by_color(df):
    fig = go.Figure()
    cmap = {"win": GREEN, "draw": GREY, "loss": RED}
    for res in ["win", "draw", "loss"]:
        vals = [((df["color"] == c) & (df["result"] == res)).sum() for c in ["white", "black"]]
        fig.add_trace(go.Bar(
            name=res.title(), x=["as White", "as Black"], y=vals, marker_color=cmap[res],
        ))
    fig.update_layout(
        barmode="stack",
        title=dict(text="Results by color", font=dict(size=18, color=INK)),
        paper_bgcolor=PANEL, font=dict(family=FONT), plot_bgcolor=PANEL, height=400,
        xaxis=dict(tickfont=dict(color=MUTED)),
        yaxis=dict(gridcolor=GRID, tickfont=dict(color=MUTED),
                   title=dict(text="games", font=dict(color=MUTED))),
        legend=dict(font=dict(color=MUTED)),
        margin=dict(l=50, r=20, t=70, b=40),
        autosize=True,
    )
    return fig


def fig_time_heatmap(df):
    sub = df.dropna(subset=["played_at"]).copy()
    if sub.empty:
        return None
    sub["dow"] = sub["played_at"].dt.dayofweek
    sub["hour"] = sub["played_at"].dt.hour
    piv = sub.pivot_table(index="dow", columns="hour", values="result",
                          aggfunc="size", fill_value=0)
    piv = piv.reindex(index=range(7), columns=range(24), fill_value=0)
    days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    fig = go.Figure(go.Heatmap(
        z=piv.values, x=[f"{h:02d}" for h in range(24)], y=days,
        colorscale=[[0, PANEL], [0.5, ACCENT], [1, INK]], showscale=False,
        hovertemplate="%{y} %{x}:00 UTC<br>%{z} games<extra></extra>",
    ))
    fig.update_layout(
        title=dict(text="When they play (UTC)", font=dict(size=18, color=INK)),
        paper_bgcolor=PANEL, font=dict(family=FONT), plot_bgcolor=PANEL, height=400,
        xaxis=dict(tickfont=dict(color=MUTED), title=dict(text="hour", font=dict(color=MUTED))),
        yaxis=dict(tickfont=dict(color=MUTED)),
        margin=dict(l=50, r=20, t=70, b=50),
        autosize=True,
    )
    return fig


def fig_winrate_by_hour(df):
    sub = df.dropna(subset=["played_at"]).copy()
    if sub.empty:
        return None
    sub["hour"] = sub["played_at"].dt.hour
    g = sub.groupby("hour").agg(
        games=("result", "size"),
        wins=("result", lambda s: (s == "win").sum()),
    ).reindex(range(24), fill_value=0)
    wr = np.where(g["games"] > 0, g["wins"] / g["games"] * 100, np.nan)
    fig = go.Figure(go.Bar(
        x=[f"{h:02d}" for h in range(24)],
        y=wr,
        marker_color=ACCENT,
        hovertemplate="hour %{x}:00 UTC<br>win rate %{y:.1f}%<extra></extra>",
    ))
    fig.update_layout(
        title=dict(text="Win rate by hour (UTC)", font=dict(size=18, color=INK)),
        paper_bgcolor=PANEL, font=dict(family=FONT), plot_bgcolor=PANEL, height=400,
        xaxis=dict(tickfont=dict(color=MUTED),
                   title=dict(text="hour (UTC)", font=dict(color=MUTED))),
        yaxis=dict(gridcolor=GRID, tickfont=dict(color=MUTED), range=[0, 100],
                   title=dict(text="win %", font=dict(color=MUTED))),
        margin=dict(l=50, r=20, t=70, b=50),
        autosize=True,
    )
    return fig


def fig_first_moves(stats):
    c = stats["first_moves_white"]
    if not c:
        return None
    order = ["e4", "d4", "Nf3", "c4", "other"]
    color_map = {
        "e4": ACCENT,
        "d4": "#b3261e",
        "Nf3": GREEN,
        "c4": "#a34a00",
        "other": GREY,
    }
    rows = [(k, int(c[k])) for k in order if c.get(k)]
    if not rows:
        return None
    # Ascending so the dominant first move sits at the top of a horizontal bar.
    rows.sort(key=lambda t: t[1])
    labels = [r[0] for r in rows]
    values = [r[1] for r in rows]
    total = sum(values) or 1
    fig = go.Figure(go.Bar(
        y=labels,
        x=values,
        orientation="h",
        marker_color=[color_map.get(lab, GREY) for lab in labels],
        text=[f"{v / total * 100:.1f}%" for v in values],
        textposition="outside",
        cliponaxis=False,
        hovertemplate="%{y}: %{x} games<extra></extra>",
    ))
    fig.update_layout(
        title=dict(text="First move as White", font=dict(size=18, color=INK)),
        paper_bgcolor=PANEL, font=dict(family=FONT), plot_bgcolor=PANEL, height=400,
        xaxis=dict(tickfont=dict(color=MUTED), gridcolor=GRID,
                   title=dict(text="games", font=dict(color=MUTED))),
        yaxis=dict(tickfont=dict(color=MUTED)),
        margin=dict(l=60, r=70, t=70, b=40),
        autosize=True,
    )
    return fig


def fig_weapons_nemeses(df, min_games=20):
    sub = df[df["opening"] != "Unknown"].copy()
    if sub.empty:
        return None, None
    g = (sub.groupby(["color", "opening"])
            .agg(games=("result", "size"),
                 wins=("result", lambda s: (s == "win").sum()))
            .reset_index())
    g = g[g["games"] >= min_games]
    if g.empty:
        return None, None
    g["winrate"] = g["wins"] / g["games"] * 100
    g["label"] = g["opening"] + " (" + g["color"].str.title() + ")"
    top = g.sort_values(["winrate", "games"], ascending=[False, False]).head(5)
    bot = g.drop(top.index).sort_values(["winrate", "games"], ascending=[True, False]).head(5)

    def _bar(frame, title, color):
        if frame.empty:
            return None
        frame = frame.sort_values("winrate", ascending=True)
        fig = go.Figure(go.Bar(
            x=frame["winrate"], y=frame["label"], orientation="h",
            marker_color=color,
            customdata=np.stack([frame["games"], frame["wins"]], axis=1),
            hovertemplate="%{y}<br>%{x:.1f}% win (%{customdata[1]}/%{customdata[0]})<extra></extra>",
        ))
        fig.update_layout(
            title=dict(text=title, font=dict(size=16, color=INK)),
            paper_bgcolor=PANEL, font=dict(family=FONT), plot_bgcolor=PANEL, height=340,
            xaxis=dict(range=[0, 100], gridcolor=GRID, tickfont=dict(color=MUTED),
                       title=dict(text="win %", font=dict(color=MUTED))),
            yaxis=dict(tickfont=dict(color=MUTED), automargin=True),
            margin=dict(l=20, r=20, t=60, b=40),
            autosize=True,
        )
        return fig

    return _bar(top, "Best openings (20+ games)", GREEN), _bar(bot, "Worst openings (20+ games)", RED)


# ------------------------------- extras ------------------------------------
def color_edge_card(df):
    rates = []
    for color in ("white", "black"):
        sub = df[df["color"] == color]
        rates.append(float((sub["result"] == "win").mean() * 100) if len(sub) else 0.0)
    better = "White" if rates[0] >= rates[1] else "Black"
    return (
        f"Better as {better}" if rates[0] != rates[1] else "No favorite color",
        f"Wins {rates[0]:.0f}% as White and {rates[1]:.0f}% as Black",
    )


def streak_stats(df):
    sub = df.dropna(subset=["played_at"]).sort_values("played_at")
    if sub.empty:
        return 0, 0, "none", 0
    results = sub["result"].tolist()
    best_w = best_l = cur_w = cur_l = 0
    for r in results:
        if r == "win":
            cur_w += 1
            cur_l = 0
            best_w = max(best_w, cur_w)
        elif r == "loss":
            cur_l += 1
            cur_w = 0
            best_l = max(best_l, cur_l)
        else:
            cur_w = cur_l = 0
    last = results[-1]
    if last == "win":
        i = len(results) - 1
        n = 0
        while i >= 0 and results[i] == "win":
            n += 1
            i -= 1
        return best_w, best_l, "win", n
    if last == "loss":
        i = len(results) - 1
        n = 0
        while i >= 0 and results[i] == "loss":
            n += 1
            i -= 1
        return best_w, best_l, "loss", n
    return best_w, best_l, "draw", 1


def rating_jumps(df):
    sub = df.dropna(subset=["played_at", "user_rating"]).copy()
    if sub.empty:
        return []
    sub["month"] = sub["played_at"].dt.to_period("M").astype(str)
    rows = []
    for (tc, month), grp in sub.groupby(["time_class", "month"]):
        if len(grp) < 8:
            continue
        grp = grp.sort_values("played_at")
        delta = float(grp["user_rating"].iloc[-1] - grp["user_rating"].iloc[0])
        rows.append((tc, month, delta, len(grp)))
    if not rows:
        return []
    by_tc = {}
    for tc, month, delta, n in rows:
        prev = by_tc.get(tc)
        if prev is None or delta > prev[1]:
            by_tc[tc] = (month, delta, n)
    out = []
    for tc, (month, delta, n) in sorted(by_tc.items(), key=lambda kv: -kv[1][1]):
        sign = "+" if delta >= 0 else ""
        out.append(f"{tc}: {sign}{delta:.0f} in {month} ({n} games)")
    return out[:6]


# ------------------------------- assemble ----------------------------------
def esc(s):
    return (str(s)
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace('"', "&quot;"))


def meter_html(value, low, high):
    v = max(3.0, min(97.0, float(value)))
    return f"""
    <div class="meter">
      <div class="ends"><span>{esc(low)}</span><span>{esc(high)}</span></div>
      <div class="track"><i style="left:{v:.0f}%"></i></div>
    </div>"""


def traits_html(axes, code, title, gms):
    meters = "".join([
        meter_html(axes["aggression"], "Builds slowly", "Attacks early"),
        meter_html(axes["tactics"], "Wins without checkmate", "Wins by checkmate"),
        meter_html(axes["pace"], "Slow games", "Fast games"),
        meter_html(axes["breadth"], "Few openings", "Many openings"),
        meter_html(axes["endgame"], "Short games", "Long games"),
    ])
    return f"""
    <section class="panel text-panel">
      <h2>Why {esc(title)}</h2>
      <p>Each dot shows where they sit among {axes["peers"]}. The middle is typical.</p>
      <div class="meters">{meters}</div>
      <p>Their style code is {esc(code)}, strongest habit first. After {esc(gms[0])}, the closest
      match is {esc(gms[1])}. It's for fun and says nothing about strength.</p>
    </section>"""


def player_label(df):
    """Usernames for the card: 'a', 'a and b', or 'a and 3 more'."""
    names = {}
    for name in df["account"].astype(str):
        names.setdefault(name.lower(), name)
    names = list(names.values())
    if len(names) > 2:
        return f"{names[0]} and {len(names) - 1} more"
    return " and ".join(names)


def stat_cards(df):
    n = len(df)
    wins = int((df["result"] == "win").sum())
    draws = int((df["result"] == "draw").sum())
    losses = int((df["result"] == "loss").sum())
    peak = int(df["user_rating"].max()) if df["user_rating"].notna().any() else "-"
    accts = int(df["account"].nunique())
    span = ""
    if df["played_at"].notna().any():
        lo = int(df["played_at"].min().year)
        hi = int(df["played_at"].max().year)
        span = f"{lo}\u2013{hi}" if lo != hi else f"{lo}"
    cards = [
        ("games read", f"{n:,}"),
        ("win / draw / loss", f"{wins:,} / {draws:,} / {losses:,}"),
        ("overall win rate", f"{wins / n * 100:.1f}%" if n else "-"),
        ("highest rating in these games", f"{peak}"),
        ("accounts", f"{accts}"),
        ("years", span or "-"),
    ]
    html = '<div class="cards">'
    for label, val in cards:
        html += f'<div class="card"><div class="val">{val}</div><div class="lab">{label}</div></div>'
    return html + "</div>"


def fun_counters_html(stats):
    castle_n = stats["castle_king"] + stats["castle_queen"]
    if castle_n:
        ks = stats["castle_king"] / castle_n * 100
        qs = stats["castle_queen"] / castle_n * 100
        castle_txt = f"{castle_n:,} ({ks:.0f}% short, {qs:.0f}% long)"
    else:
        castle_txt = "0"
    promo = stats["promotions"]
    promo_txt = ", ".join(f"{n} {p}" for p, n in promo.most_common()) if promo else "0"
    top_sq = stats["square_landed"].most_common(1)
    top_sq_txt = f"{top_sq[0][0]} ({top_sq[0][1]:,})" if top_sq else "-"
    top_piece = stats["piece_moved"].most_common(1)
    top_piece_txt = f"{top_piece[0][0]} ({top_piece[0][1]:,})" if top_piece else "-"
    mates = stats["mates_by_piece"]
    if mates:
        mate_bits = ", ".join(f"{n} by {p}" for p, n in mates.most_common())
        mate_txt = f"{stats['mates_delivered']:,} ({mate_bits})"
    else:
        mate_txt = f"{stats['mates_delivered']:,}"
    fast = stats["fastest_mate_win_moves"]
    fast_txt = f"{fast} moves" if fast is not None else "none yet"

    items = [
        ("total moves made", f"{stats['user_moves']:,}"),
        ("total captures", f"{stats['user_captures']:,}"),
        ("pieces lost", f"{stats['pieces_lost']:,}"),
        ("checks given", f"{stats['user_checks']:,}"),
        ("times castled", castle_txt),
        ("promotions", promo_txt),
        ("en passant", f"{stats['en_passant']:,}"),
        ("longest game", f"{(stats['longest_game_moves'] + 1) // 2} moves"),
        ("fastest checkmate", fast_txt),
        ("most-landed square", top_sq_txt),
        ("most-moved piece", top_piece_txt),
        ("checkmates delivered", mate_txt),
    ]
    html = '<div class="section-title">Odd counts</div><div class="cards fun">'
    for lab, val in items:
        html += (
            f'<div class="card"><div class="val small">{esc(val)}</div>'
            f'<div class="lab">{esc(lab)}</div></div>'
        )
    return html + "</div>"


def side_stats_html(df, stats):
    edge_t, edge_d = color_edge_card(df)
    bw, bl, cur_kind, cur_n = streak_stats(df)
    if cur_kind == "win":
        cur_txt = f"{cur_n}-game win streak"
    elif cur_kind == "loss":
        cur_txt = f"{cur_n}-game loss streak"
    else:
        cur_txt = "None, the last game was a draw"
    jumps = rating_jumps(df)
    jumps_html = "".join(f"<li>{esc(j)}</li>" for j in jumps) if jumps else "<li>None in these games</li>"

    if stats["has_any_clock"] and stats["scramble_games"]:
        scr = pct(stats["scramble_wins"], stats["scramble_games"])
        scramble_txt = (
            f"Wins {scr:.0f}% of games after dropping under 20 seconds"
        )
    elif stats["has_any_clock"]:
        scramble_txt = "Never dropped under 20 seconds in these games."
    else:
        scramble_txt = "No clock times in these games."

    return f"""
    <div class="grid2">
      <div class="panel text-panel">
        <div class="panel-h">White or Black</div>
        <div class="big">{esc(edge_t)}</div>
        <div class="muted">{esc(edge_d)}</div>
      </div>
      <div class="panel text-panel">
        <div class="panel-h">Streaks</div>
        <div class="muted">Longest win streak</div>
        <div class="big">{bw}</div>
        <div class="muted" style="margin-top:10px">Longest loss streak</div>
        <div class="big">{bl}</div>
        <div class="muted" style="margin-top:10px">Current streak</div>
        <div class="big">{esc(cur_txt)}</div>
      </div>
    </div>
    <div class="grid2">
      <div class="panel text-panel">
        <div class="panel-h">Biggest rating jumps</div>
        <div class="muted">Best month at each speed</div>
        <ul class="clean">{jumps_html}</ul>
      </div>
      <div class="panel text-panel">
        <div class="panel-h">Low on time</div>
        <div class="big" style="font-size:22px">{esc(scramble_txt)}</div>
        <div class="muted">{f"{stats['scramble_games']:,} games" if stats["scramble_games"] else ""}</div>
      </div>
    </div>
    """


def _div(fig):
    if fig is None:
        return ""
    return (
        f'<div class="panel">'
        f'{pio.to_html(fig, include_plotlyjs=False, full_html=False, config={"displayModeBar": False})}'
        f"</div>"
    )


def assemble_html(df, activity, captures, stats, intro):
    cards = stat_cards(df)
    weapons, nemeses = fig_weapons_nemeses(df)
    figs = [
        fig_board(
            activity, "Where the pieces land",
            "seen from the player's side",
            [[0, PANEL], [1, ACCENT]],
        ),
        fig_board(
            captures, "Where the pieces die",
            "seen from the player's side",
            [[0, PANEL], [1, RED]],
        ),
        fig_openings(df),
        fig_rating(df),
        fig_results_by_color(df),
        fig_time_heatmap(df),
        fig_winrate_by_hour(df),
        fig_first_moves(stats),
    ]

    body = intro
    body += cards
    body += side_stats_html(df, stats)
    body += fun_counters_html(stats)

    body += '<div class="grid2">' + _div(weapons) + _div(nemeses) + "</div>"
    body += '<div class="grid2">' + _div(figs[0]) + _div(figs[1]) + "</div>"
    body += _div(figs[2])
    body += _div(figs[3])
    body += '<div class="grid2">' + _div(figs[4]) + _div(figs[5]) + "</div>"
    body += '<div class="grid2">' + _div(figs[6]) + _div(figs[7]) + "</div>"

    n = len(df)
    noun = "game" if n == 1 else "games"
    today = date.today().strftime("%B %-d, %Y") if os.name != "nt" else date.today().strftime("%B %d, %Y")
    title = f"All the numbers from {n:,} {noun}"

    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Chess Signature</title>
{PLOTLY_TAG}
<style>
  *{{box-sizing:border-box;}}
  body{{background:{BG};color:{INK};font:16px/1.45 {FONT};margin:0;padding:24px 0 32px;}}
  .wrap{{max-width:1040px;margin:0 auto;}}
  h1{{font-size:34px;line-height:1;letter-spacing:-0.03em;margin:0 0 20px;}}
  h2{{font-size:22px;line-height:1.15;letter-spacing:-0.02em;margin:0 0 8px;}}
  p{{margin:0 0 12px;max-width:62ch;}}
  .panel{{background:{PANEL};margin-bottom:16px;padding:12px;overflow:hidden;}}
  .text-panel{{padding:20px;}}
  .meters{{display:grid;grid-template-columns:1fr 1fr;gap:18px 32px;margin:18px 0;}}
  .ends{{display:flex;justify-content:space-between;gap:12px;font-size:15px;}}
  .track{{position:relative;height:18px;}}
  .track:before{{content:"";position:absolute;left:0;right:0;top:8px;height:2px;background:{INK};}}
  .track i{{position:absolute;top:0;width:18px;height:18px;margin-left:-9px;border-radius:50%;background:{ACCENT};}}
  .cards{{display:grid;grid-template-columns:repeat(3,1fr);gap:2px;margin-bottom:16px;}}
  .card{{background:{PANEL};padding:16px 20px;}}
  .card .val{{font-size:26px;font-weight:700;color:{ACCENT};line-height:1.15;overflow-wrap:anywhere;}}
  .card .val.small{{font-size:19px;}}
  .card .lab{{font-size:15px;color:{MUTED};margin-top:4px;}}
  .big{{font-size:24px;font-weight:700;color:{ACCENT};line-height:1.2;}}
  .panel-h{{font-size:19px;font-weight:700;margin-bottom:8px;}}
  .muted{{color:{MUTED};}}
  .section-title{{font-size:24px;font-weight:700;letter-spacing:-0.02em;margin:24px 0 12px;}}
  ul.clean{{margin:10px 0 0;padding-left:18px;}}
  .grid2{{display:grid;grid-template-columns:1fr 1fr;gap:0 16px;align-items:start;}}
  .grid2 > .panel{{min-width:0;}}
  .report-card{{display:block;width:100%;max-width:480px;margin:0 0 28px;}}
  @media(max-width:760px){{.grid2,.meters{{grid-template-columns:minmax(0,1fr);}}.cards{{grid-template-columns:1fr 1fr;}}}}
</style></head><body><div class="wrap">
  {CARD_SPOT}
  <h1>{esc(title)}</h1>
  {body}
  <p>Made on {today}. Times are UTC.</p>
</div></body></html>"""


def _analyze(games):
    """One board walk. Returns the assemble_html args and the card."""
    if not games:
        raise ValueError("No games to render.")
    df, activity, captures, stats = build_frame(games)
    axes = compute_axes(df, stats)
    code, title = scoring.player_type(axes)
    intro = traits_html(axes, code, title, scoring.gm_doubles(axes))
    return (df, activity, captures, stats, intro), make_card(df, stats, axes, code, title)


@lru_cache(maxsize=1)
def _font_css():
    data = base64.b64encode((Path(__file__).resolve().parent / "static/bricolage-grotesque.woff2").read_bytes()).decode()
    return ('<style>@font-face{font-family:"Bricolage Grotesque";font-weight:200 800;'
            f"src:url(data:font/woff2;base64,{data})}}</style>")


def with_font(html):
    """Adds the font on the way out, so saved reports stay small."""
    return html.replace("</head>", _font_css() + "</head>", 1)


def offline_html(html, card_png=None):
    """The same page with Plotly, the font and the card built in, so it opens offline."""
    html = with_font(html)
    if card_png:
        data = base64.b64encode(card_png).decode()
        html = html.replace(CARD_SPOT, f'<img class="report-card" alt="" src="data:image/png;base64,{data}">', 1)
    return html.replace(PLOTLY_TAG, f"<script>{get_plotlyjs()}</script>", 1)


def build_reports(games):
    """One board walk, then the card. "counts" is what full_page needs."""
    (df, activity, captures, stats, intro), details = _analyze(games)
    df = df.drop(columns=["pgn", "moves", "clocks"], errors="ignore")
    stats = {k: v for k, v in stats.items() if k != "drawable"}
    return {
        "card": card.draw_card(details),
        "alt": card.alt_text(details),
        "player": details["player"],
        "title": details["title"],
        "counts": (df, activity, captures, stats, intro),
    }


def full_page(report):
    """The page with all the numbers. Made on demand, since most people only want the card."""
    return assemble_html(*report["counts"])


def build_html(games, embed_plotly=False):
    """The full page as one HTML string, card included."""
    report = build_reports(games)
    html = offline_html(full_page(report), report["card"])
    return html if embed_plotly else html.replace(
        f"<script>{get_plotlyjs()}</script>", PLOTLY_TAG, 1)


def main():
    games = load_games()
    if not games:
        raise SystemExit("Cache is empty. Run fetch_games.py first.")
    print(f"Parsing {len(games):,} games...")
    html = build_html(games, embed_plotly=False)
    with open(OUT_FILE, "w", encoding="utf-8") as f:
        f.write(html)
    if "\ufffd" in html:
        print("WARNING: replacement character U+FFFD found in output")
    else:
        print("UTF-8 check ok (no U+FFFD)")
    print(f"Wrote {OUT_FILE}  ->  open it in your browser.")


if __name__ == "__main__":
    main()
