"""
Draws a game as one pen stroke.

Each of the player's moves is a point: the pen travels left to right as the game
goes on, up as the player pushes toward the other side of the board, and sways
with the file. A smooth curve through the points is the signature.
"""

import math

# Own moves. Shorter games draw a plain line and longer ones a scribble.
GOOD_LENGTH = range(10, 23)
SWAY = 1.15  # how far a file pulls the pen sideways, in moves


def move_square(san, white):
    """(file, rank) of the square a move lands on, seen from the player's side."""
    move = san.rstrip("+#!?")
    if move.startswith("O-O-O"):
        return 2, 0
    if move.startswith("O-O"):
        return 6, 0
    square = move.split("=")[0][-2:]
    file, rank = "abcdefgh".index(square[0]), int(square[1]) - 1
    return file, rank if white else 7 - rank


def own_squares(sans, white):
    return [move_square(san, white) for san in sans[0 if white else 1::2]]


def layout(squares):
    """Raw pen positions, before they are scaled to a drawing."""
    points = []
    for i, (file, rank) in enumerate(squares):
        x, y = i + SWAY * (file - 3.5), -float(rank)
        if points and math.dist(points[-1], (x, y)) < 0.45:
            y += 0.55  # the same square twice still moves the pen
        points.append((x, y))
    return points


def interest(squares):
    """How good a signature the finished line makes: open loops and tall waves
    count for it, ink running over itself counts against it."""
    if len(squares) < 3:
        return -9.0
    pen, width, height = 62, 1000, 560
    line = path(squares, width, height, pen, gap=pen / 2, steps=8)
    pairs = list(zip(line, line[1:]))
    loops = sum(
        _cross(*pairs[i], *pairs[j])
        for i in range(len(pairs)) for j in range(i + 9, min(i + 60, len(pairs)))
    )
    waves, turn, up = 0, line[0][1], None
    for _, y in line:
        if up is None:
            up = y < turn
        elif (y < turn) == up:
            turn = y  # still going the same way
        elif abs(y - turn) > 1.6 * pen:
            waves, up, turn = waves + 1, not up, y
    near = sum(
        any(math.dist(p, q) < pen for q in line[:max(i - 6, 0)] + line[i + 7:])
        for i, p in enumerate(line)
    )
    ys = [y for _, y in line]
    n = len(squares)
    off = max(GOOD_LENGTH.start - n, n - GOOD_LENGTH.stop + 1, 0)
    return (1.6 * min(loops, 3) + 0.8 * min(waves, 6) + 2 * (max(ys) - min(ys)) / height
            - 11 * near / len(line) - 0.4 * off)


def liveliest(lines):
    """Index of the line that makes the best signature."""
    middle = (GOOD_LENGTH.start + GOOD_LENGTH.stop) / 2
    likely = sorted(range(len(lines)), key=lambda i: abs(len(lines[i]) - middle))[:24]
    return max(likely, key=lambda i: interest(lines[i]))


def _cross(p, q, r, s):
    def side(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    return side(p, q, r) * side(p, q, s) < 0 and side(r, s, p) * side(r, s, q) < 0


def stroke(squares, width, height, pen):
    """Circles (x, y, radius) that, drawn close together, make the pen line."""
    curve = path(squares, width, height, pen, gap=max(pen / 14, 0.6))
    out, r = [], pen * 0.42
    for i, (x, y) in enumerate(curve):
        ax, ay = curve[max(i - 2, 0)]
        bx, by = curve[min(i + 2, len(curve) - 1)]
        length = math.hypot(bx - ax, by - ay) or 1.0
        # A pen presses harder going down and lifts going up.
        want = pen * (0.42 + 0.17 * (by - ay) / length)
        r += (want - r) * 0.06
        ends = min(1.0, 0.45 + i * pen / 14 / (pen * 1.6), 0.45 + (len(curve) - 1 - i) * pen / 14 / (pen * 1.6))
        out.append((x, y, r * ends))
    return out


def path(squares, width, height, pen, gap, steps=20):
    """
    The middle of the pen line as points one gap apart. Leaves room for the pen,
    so the whole line stays inside width by height.
    """
    pts = layout(squares) or [(0.0, 0.0)]
    if len(pts) < 3:  # too short for a curve: a small wave
        x, y = pts[0]
        pts = [(x, y), (x + 1, y - 1), (x + 2, y + 0.4), (x + 3.2, y - 0.6)]
    curve = _smooth(pts, steps)
    xs, ys = [p[0] for p in curve], [p[1] for p in curve]
    pad = pen * 0.62
    sx = (width - 2 * pad) / max(max(xs) - min(xs), 1e-6)
    sy = min((height - 2 * pad) / max(max(ys) - min(ys), 1e-6), sx * 1.9)
    top = (height - sy * (max(ys) - min(ys))) / 2
    curve = [(pad + (x - min(xs)) * sx, top + (y - min(ys)) * sy) for x, y in curve]
    return _even(curve, gap)


def _smooth(pts, steps=20):
    """Cubic B-spline: each move pulls the pen, which rounds corners like a hand does."""
    ext = [pts[0], pts[0], *pts, pts[-1], pts[-1]]
    out = []
    for a, b, c, d in zip(ext, ext[1:], ext[2:], ext[3:]):
        for k in range(steps):
            t = k / steps
            w = ((1 - t) ** 3, 3 * t ** 3 - 6 * t * t + 4, -3 * t ** 3 + 3 * t * t + 3 * t + 1, t ** 3)
            out.append(tuple(sum(p[n] * v for p, v in zip((a, b, c, d), w)) / 6 for n in (0, 1)))
    return [*out, pts[-1]]


def _even(curve, gap):
    """Resample so points sit the same distance apart."""
    out, left = [curve[0]], gap
    for a, b in zip(curve, curve[1:]):
        length = math.dist(a, b)
        while length >= left > 0:
            w = left / length
            a = (a[0] + (b[0] - a[0]) * w, a[1] + (b[1] - a[1]) * w)
            out.append(a)
            length -= left
            left = gap
        left -= length
    return out
