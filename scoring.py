"""
Turns a player's habits into four 0-100 scores, a type and a GM double.

Every score is a percentile against 64 real players from Chess.com and Lichess
(rated 208 to 2331, ultrabullet to classical), measured on December 31, 2026.
Fixed cutoffs gave 57 of 84 players the same code. Only the 21-point summaries
below are kept, no usernames or per-player rows.
"""

from bisect import bisect_left, bisect_right

# Value at each 5th percentile, 0 to 100.
TABLES = {
    # share of games with both sides castled where they castled opposite ways
    "opposite": [0.0638, 0.0927, 0.1096, 0.1355, 0.1701, 0.1837, 0.1914, 0.1973, 0.2057, 0.2185, 0.2274,
                 0.2359, 0.255, 0.2785, 0.2949, 0.3281, 0.3676, 0.3966, 0.4114, 0.4495, 0.6976],
    # share of games with a queen move by move 8
    "early_queen": [0.0767, 0.1159, 0.1402, 0.1872, 0.1949, 0.2225, 0.2336, 0.2414, 0.2463, 0.2613, 0.2817,
                    0.2964, 0.325, 0.3484, 0.3602, 0.3816, 0.414, 0.4608, 0.4947, 0.7287, 0.9833],
    # captures by move 12, per game
    "early_captures": [1.41, 1.6445, 1.765, 1.917, 2.014, 2.055, 2.106, 2.1605, 2.182, 2.2235, 2.25,
                       2.2965, 2.382, 2.4575, 2.531, 2.56, 2.658, 2.741, 2.801, 2.837, 2.97],
    # share of wins that end in checkmate
    "mates": [0.1263, 0.2026, 0.2102, 0.2217, 0.2272, 0.2396, 0.2494, 0.2659, 0.2832, 0.2914, 0.3136,
              0.348, 0.3725, 0.3867, 0.4029, 0.4255, 0.4431, 0.4601, 0.5007, 0.5326, 0.75],
    # chance that two games start with the same opening
    "repeat_opening": [0.0441, 0.0455, 0.0499, 0.0623, 0.0657, 0.0685, 0.0741, 0.0749, 0.0762, 0.0817, 0.0917,
                       0.0968, 0.1009, 0.1156, 0.1211, 0.1352, 0.1491, 0.1651, 0.2011, 0.215, 0.3401],
    # share of games that reach move 40
    "long_games": [0.02, 0.1206, 0.1637, 0.1818, 0.1892, 0.196, 0.237, 0.255, 0.273, 0.2784, 0.2875,
                   0.2906, 0.2962, 0.313, 0.3437, 0.3648, 0.387, 0.4205, 0.4376, 0.4964, 0.543],
    # average time control: 0 ultrabullet, 1 bullet, 2 blitz, 3 rapid, 4 classical, 5 daily
    "slowness": [0.25, 1, 1, 1, 1.01, 1.09, 1.15, 1.38, 1.59, 1.94, 2, 2.01, 2.06, 2.32, 2.46, 2.56, 2.83,
                 2.96, 3, 3, 3.01],
    # attack and finish after the rating adjustment
    "attack": [-36.67, -31.43, -22.17, -20.22, -16.57, -15.18, -12.13, -11.02, -7.9, -4.79, -0.29,
               0.65, 5.91, 8.52, 11.74, 14.69, 17.18, 18.09, 23.19, 29.2, 51.15],
    "finish": [-58.67, -41.46, -34.4, -29.07, -22.26, -15, -12.55, -9.06, -5.71, -2.66, 3.48,
               6.63, 8.29, 10.45, 15.12, 20.27, 22.2, 26.81, 30.68, 34.26, 55.24],
}
# The same habits for 15 of the strongest players on Chess.com (rated 2968 to
# 3413, measured the same day). Next to the 64 above, 10 of these 15 got the same
# type, so anyone this strong is compared with them instead.
TOP_RATING = 2800
TOP_TABLES = {
    "opposite": [0.0732, 0.0808, 0.0909, 0.1026, 0.1123, 0.1318, 0.1488, 0.1497, 0.1503, 0.1515, 0.1532,
        0.1543, 0.1574, 0.1614, 0.1631, 0.1641, 0.1664, 0.1732, 0.1897, 0.2167, 0.2555],
    "early_queen": [0.1433, 0.1618, 0.1738, 0.1823, 0.1986, 0.2067, 0.21, 0.21, 0.2122, 0.2166, 0.2233,
        0.228, 0.2313, 0.234, 0.2387, 0.2434, 0.2501, 0.2616, 0.2751, 0.2841, 0.2867],
    "early_captures": [1.4096, 1.4472, 1.4875, 1.528, 1.5576, 1.577, 1.6163, 1.7158, 1.74, 1.7547, 1.7733,
        1.8013, 1.8147, 1.8227, 1.8647, 1.885, 1.8993, 1.9201, 1.9472, 1.9683, 1.98],
    "mates": [0.0552, 0.0607, 0.0664, 0.0743, 0.0949, 0.1067, 0.1137, 0.1176, 0.1251, 0.138, 0.1574,
        0.1764, 0.1875, 0.1921, 0.1939, 0.1961, 0.1991, 0.204, 0.213, 0.253, 0.3333],
    "repeat_opening": [0.0397, 0.0403, 0.0419, 0.0442, 0.0465, 0.0507, 0.0544, 0.0554, 0.0557, 0.0559, 0.056,
        0.0578, 0.0605, 0.0635, 0.0638, 0.0658, 0.0697, 0.0764, 0.0856, 0.1208, 0.19],
    "long_games": [0.434, 0.4353, 0.4495, 0.4727, 0.4914, 0.505, 0.5186, 0.5373, 0.5477, 0.555, 0.56,
        0.5693, 0.584, 0.6, 0.6, 0.6117, 0.624, 0.6264, 0.6289, 0.6568, 0.7186],
    "slowness": [1.2767, 1.314, 1.394, 1.5017, 1.5834, 1.625, 1.6552, 1.697, 1.7472, 1.7945, 1.8362,
        1.8552, 1.8851, 1.9249, 1.9755, 1.995, 2.0, 2.0, 2.0226, 2.0674, 2.1368],
    "attack": [4.8, 14.37, 21.73, 27.85, 36.41, 39.75, 41.93, 46.43, 49.85, 52.64, 54.83,
        54.89, 57.36, 61.33, 63.46, 64.29, 65.64, 69.57, 70.98, 74.19, 80.36],
}
# Weaker players check and mate more, so both scores compare a player with
# others near their own rating. Slope and intercept of percentile on rating.
ATTACK_BY_RATING = (-0.0227, 82.17)
FINISH_BY_RATING = (-0.02568, 86.34)

SPEED = {"ultrabullet": 0, "bullet": 1, "blitz": 2, "rapid": 3, "classical": 4,
         "daily": 5, "correspondence": 5}

# (score, high letter, low letter)
LETTERS = [
    ("aggression", "A", "D"),
    ("tactics", "T", "S"),
    ("pace", "P", "M"),
    ("breadth", "X", "Z"),
]

TYPE_NAMES = {
    "AT": "The Sacrificer",
    "AS": "The Strangler",
    "AP": "The Blitz Bandit",
    "AM": "The Long Knife",
    "AX": "The Tourist Assassin",
    "AZ": "The Sharpshooter",
    "DT": "The Counterpuncher",
    "DS": "The Grinder",
    "DP": "The Speed Bunker",
    "DM": "The Fortress",
    "DX": "The Shape-Shifter",
    "DZ": "The Iron Specialist",
    "TP": "The Tactic Sprinter",
    "TM": "The Slow Trapper",
    "TX": "The Puzzle Hunter",
    "TZ": "The Sniper",
    "SP": "The Rapid Architect",
    "SM": "The Squeeze",
    "SX": "The Opening Nomad",
    "SZ": "The One-Line Boss",
    "PX": "The Speed Explorer",
    "PZ": "The Pocket Repertoire",
    "MX": "The Marathon Scout",
    "MZ": "The Deep Specialist",
}

# By reputation: attack, finishing with mate, opening variety, long games.
GM_STYLES = {
    "Mikhail Tal": (95, 90, 65, 20),
    "Garry Kasparov": (85, 70, 60, 50),
    "Bobby Fischer": (65, 60, 10, 65),
    "Paul Morphy": (85, 95, 30, 10),
    "Magnus Carlsen": (35, 35, 92, 90),
    "Anatoly Karpov": (15, 30, 45, 80),
    "Tigran Petrosian": (10, 15, 70, 40),
    "Jose Capablanca": (25, 55, 15, 85),
    "Aron Nimzowitsch": (30, 50, 80, 20),
    "Viswanathan Anand": (60, 80, 80, 55),
    "Judit Polgar": (85, 50, 20, 40),
    "Emanuel Lasker": (60, 15, 60, 75),
    "Wilhelm Steinitz": (60, 15, 25, 20),
}


def percentile(table, value, tables=TABLES):
    """Where value falls among the players in a table, 0 to 100."""
    points = tables[table]
    lo = bisect_left(points, value - 1e-9)
    hi = bisect_right(points, value + 1e-9) - 1
    if lo == len(points):
        return 100.0
    if hi < 0:
        return 0.0
    if hi >= lo:  # sits on one or more points: take the middle
        return 5.0 * (lo + hi) / 2
    return 5.0 * (hi + (value - points[hi]) / (points[lo] - points[hi]))


def score(habits):
    """habits: the measured values named in TABLES, plus the average rating."""
    if habits["rating"] >= TOP_RATING:
        return _score_top(habits)
    rating = min(2300.0, max(300.0, habits["rating"]))

    def for_rating(raw, line):
        return raw - (line[0] * rating + line[1])

    attack = sum(percentile(k, habits[k]) for k in ("opposite", "early_queen", "early_captures")) / 3
    finish = percentile("mates", habits["mates"])
    return {
        "aggression": percentile("attack", for_rating(attack, ATTACK_BY_RATING)),
        "tactics": percentile("finish", for_rating(finish, FINISH_BY_RATING)),
        "pace": 100 - percentile("slowness", habits["slowness"]),
        "breadth": 100 - percentile("repeat_opening", habits["repeat_opening"]),
        "endgame": percentile("long_games", habits["long_games"]),
    }


def _score_top(habits):
    def among(table, value):
        return percentile(table, value, TOP_TABLES)

    attack = sum(among(k, habits[k]) for k in ("opposite", "early_queen", "early_captures")) / 3
    return {
        "aggression": among("attack", attack),
        "tactics": among("mates", habits["mates"]),
        "pace": 100 - among("slowness", habits["slowness"]),
        "breadth": 100 - among("repeat_opening", habits["repeat_opening"]),
        "endgame": among("long_games", habits["long_games"]),
    }


def peers(rating):
    """Who a player is compared with, in words."""
    return "15 of the strongest players online" if rating >= TOP_RATING else "64 other players"


def player_type(axes):
    """
    (code, name). Letters run from the strongest trait to the weakest, and the
    first two pick the name, so the code and the name always agree.
    """
    ranked = []
    for i, (key, high, low) in enumerate(LETTERS):
        ranked.append((-abs(axes[key] - 50), i, high if axes[key] >= 50 else low))
    letters = [letter for _, _, letter in sorted(ranked)]
    first, second = letters[:2]
    name = TYPE_NAMES.get(first + second) or TYPE_NAMES[second + first]
    return "".join(letters), name


def gm_doubles(axes):
    """GM names, closest style first."""
    mine = (axes["aggression"], axes["tactics"], axes["breadth"], axes["endgame"])
    return sorted(
        GM_STYLES,
        key=lambda gm: sum((a - b) ** 2 for a, b in zip(mine, GM_STYLES[gm])),
    )
