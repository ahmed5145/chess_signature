"""Short, dry lines about a player's habits. Every number comes from their games."""

import scoring

# Accounts of players who have died. People still look them up, so keep it plain.
NO_JOKES = {"danielnaroditsky"}

# What the two strongest traits say about someone, in plain words.
HABITS = {
    "A": ("Attacks early", "attacks early"),
    "D": ("Builds slowly", "builds slowly"),
    "T": ("Wins by checkmate", "wins by checkmate"),
    "S": ("Wins without needing checkmate", "wins without needing checkmate"),
    "P": ("Plays fast", "plays fast"),
    "M": ("Takes their time", "takes their time"),
    "X": ("Tries every opening", "tries every opening"),
    "Z": ("Sticks to a few openings", "sticks to a few openings"),
}


def about(code, gm):
    return (f"{HABITS[code[0]][0]} and {HABITS[code[1]][1]}. "
            f"Plays most like {gm.split()[-1]}.")


def _times(n):
    return {1: "once", 2: "twice"}.get(n, f"{n:,} times")


def pick_facts(player, m):
    """
    The two oddest facts, oddest first. m holds counts, see make_signature.count_facts.
    Each entry is (how odd it is, topic, text). A topic is used at most once.
    """
    n = m["games"]
    if player.lower() in NO_JOKES:
        return [f"Won {m['wins']:,} of {n:,} games.", f"Best run: {m['best_streak']} wins in a row."]
    white, black = m["white"], m["black"]
    found = []

    def add(odd, topic, text):
        found.append((odd, topic, text))

    draws = m["draws"]
    enough = n >= 20  # shares of a handful of games mean nothing
    if enough:
        if "draw" in player.lower() and draws / n < 0.06:
            add(99, "draws", "Hardly ever draws, despite the name.")
        elif draws == 0:
            add(70, "draws", f"Has not drawn once in {n:,} games.")
        elif draws / n < 0.015:
            add(56, "draws", f"{draws} {'draw' if draws == 1 else 'draws'} in {n:,} games. Somebody has to lose.")
        elif draws / n > 0.09:
            add(60 + 100 * draws / n, "draws", f"Drew {draws} of {n:,} games. Very polite.")

    move, count = m["first_move"]
    if white >= 15 and count == white:
        add(72, "first", f"Opened with {move} in all {white} games as White.")
    elif white >= 15 and count / white > 0.95:
        add(66, "first", f"Opened with {move} in {count} of {white} games as White. "
            + ("The other was a mood." if white - count == 1 else "The others were moods."))

    declined = m["en_passant_chances"] - m["en_passant"]
    if m["en_passant_chances"] >= 5 and declined == 0:
        add(74, "passant", f"Took en passant all {m['en_passant']} times it was possible. Correct.")
    elif declined >= 3 and declined / m["en_passant_chances"] > 0.4:
        add(58 + min(declined, 14), "passant",
            f"Turned down en passant {declined} times. The internet will hear about this.")

    if enough and m["castled"] == 0:
        add(88, "castling", f"Has not castled once in {n:,} games. The king likes fresh air.")
    elif enough and m["castled"] / n < 0.4:
        add(64 + 40 * (0.4 - m["castled"] / n), "castling",
            f"Castled in only {m['castled']} of {n:,} games. The king likes fresh air.")
    elif m["castled"] >= 20 and m["castled_long"] / m["castled"] > 0.45:
        add(60 + 30 * m["castled_long"] / m["castled"], "castling",
            f"Castles queenside {100 * m['castled_long'] / m['castled']:.0f}% of the time. Short is for other people.")

    if enough and m["early_queen"] / n > 0.5:
        add(55 + 35 * m["early_queen"] / n, "queen",
            f"The queen is out by move 8 in {100 * m['early_queen'] / n:.0f}% of games. She has plans.")

    if enough and m["lost_on_time"] / n > 0.18:
        add(50 + 80 * m["lost_on_time"] / n, "clock",
            f"Lost {m['lost_on_time']} games to the clock. The clock is undefeated.")

    if m["underpromotions"] >= 2:
        add(63 + m["underpromotions"], "promotion",
            f"Promoted to something other than a queen {_times(m['underpromotions'])}.")

    if m["pawn_mates"] >= 2:
        add(57 + 2 * m["pawn_mates"], "mates",
            f"Gave checkmate with a pawn {_times(m['pawn_mates'])}. Showing off.")
    if m["mates"] and 2 <= m["fastest_mate"] <= 10:
        add(84 - 3 * m["fastest_mate"], "mates",
            f"Fastest checkmate: {m['fastest_mate']} moves. The opponent got their evening back.")
    if m["mates"] == 0 and m["wins"] >= 15:
        add(75, "mates", f"{m['wins']} wins and not one checkmate. People just leave.")

    if m["longest_game"] >= 100:
        add(48 + m["longest_game"] / 10, "long", f"Once played a game for {m['longest_game']} moves. Nobody blinked.")

    if m["best_streak"] >= 9:
        add(50 + m["best_streak"], "streak", f"Won {m['best_streak']} in a row once, and probably mentions it.")
    if m["worst_streak"] >= 9:
        add(49 + m["worst_streak"], "streak", f"Lost {m['worst_streak']} in a row once, and came back anyway.")

    if white >= 30 and black >= 30:
        gap = 100 * m["white_wins"] / white - 100 * m["black_wins"] / black
        if abs(gap) >= 10:
            better, worse = ("White", "Black") if gap > 0 else ("Black", "White")
            add(44 + abs(gap), "color",
                f"Wins {abs(gap):.0f} points more often as {better}. Give them {worse}.")

    # Always true of anyone, so there are always two.
    if m["wins"]:
        add(12, "record", f"Won {m['wins']:,} of {n:,} {'game' if n == 1 else 'games'}.")
    else:
        add(12, "record", f"Still looking for the first win after {n} {'game' if n == 1 else 'games'}.")
    if m["checks"]:
        add(10, "checks", f"Has given check {_times(m['checks'])}.")
    add(8, "moves", f"Has made {m['moves']:,} moves so far.")

    best, used = [], set()
    for _, topic, text in sorted(found, key=lambda f: -f[0]):
        if topic not in used:
            used.add(topic)
            best.append(text)
    return best[:2]


def check_names():
    """Every type and GM can be described. Used by CI."""
    return all(about(a + b, gm) for gm in scoring.GM_STYLES for a in HABITS for b in HABITS)
