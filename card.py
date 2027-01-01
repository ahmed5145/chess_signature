"""Draws the share card as one PNG, so the page, the saved file and a thumbnail match."""

import io
import re
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

import signature

WIDTH, HEIGHT = 1080, 1350
MARGIN = 64
PAPER = "#FFC814"
INK = "#14239B"
GHOST = "#EDB300"
TEXT = "#15120A"
SITE = "chess-signature.streamlit.app"
FONTS = Path(__file__).resolve().parent / "fonts"


@lru_cache(maxsize=64)
def font(weight, size):
    return ImageFont.truetype(str(FONTS / f"BricolageGrotesque-{weight}.ttf"), size)


def wrap(text, face, width):
    lines = [""]
    for word in text.split():
        trial = f"{lines[-1]} {word}".strip()
        if lines[-1] and face.getlength(trial) > width:
            lines.append(word)
        else:
            lines[-1] = trial
    return lines


def fit(text, weight, size, width, max_lines, smallest=30):
    """Largest size, up to `size`, where the text fits. Returns (font, lines)."""
    while True:
        face = font(weight, size)
        lines = wrap(text, face, width)
        fits = len(lines) <= max_lines and all(face.getlength(x) <= width for x in lines)
        if fits or size <= smallest:
            return face, lines
        size -= 2


def draw_signature(image, squares, box, pen, color=INK):
    """Pen line inside box (left, top, right, bottom), smoothed by drawing at 3x."""
    left, top, right, bottom = box
    k = 3
    size = ((right - left) * k, (bottom - top) * k)
    mask = Image.new("L", size, 0)
    pencil = ImageDraw.Draw(mask)
    for x, y, r in signature.stroke(squares, *size, pen * k):
        pencil.ellipse((x - r, y - r, x + r, y + r), fill=255)
    mask = mask.resize((right - left, bottom - top), Image.LANCZOS)
    image.paste(Image.new("RGB", mask.size, color), (left, top), mask)


def draw_card(card):
    """
    card: player, squares, caption, title, about, facts (two strings).
    Returns PNG bytes.
    """
    image = Image.new("RGB", (WIDTH, HEIGHT), PAPER)
    d = ImageDraw.Draw(image)
    inner = WIDTH - 2 * MARGIN

    def lines_at(y, face, lines, step, x=MARGIN, fill=TEXT):
        for line in lines:
            d.text((x, y), line, font=face, fill=fill, anchor="ls")
            y += step
        return y

    face, name = fit(card["player"], "Bold", 56, inner, 1)
    lines_at(104, face, name, 0)

    # Built up from the bottom. The line gets all the space the words leave.
    lines_at(HEIGHT - 52, font("Medium", 38), [SITE], 0)
    column = (inner - 48) // 2
    blocks = [fit(fact, "Bold", 42, column, 4) for fact in card["facts"]]
    size = min(b[0].size for b in blocks)
    blocks = [(font("Bold", size), wrap(f, font("Bold", size), column)) for f in card["facts"]]
    tallest = max(len(b[1]) for b in blocks)
    y = HEIGHT - 128 - (tallest - 1) * round(size * 1.16)
    for i, (face, lines) in enumerate(blocks):
        lines_at(y, face, lines, round(size * 1.16), x=MARGIN + i * (column + 48))
    y -= size + 30
    d.rectangle((MARGIN, y, WIDTH - MARGIN, y + 4), fill=TEXT)

    face, lines = fit(card["about"], "Medium", 46, inner, 2)
    y -= 34 + (len(lines) - 1) * 54
    lines_at(y, face, lines, 54)

    face, lines = fit(card["title"], "ExtraBold", 158 if tallest < 4 else 130, inner, 2)
    step = round(face.size * 0.88)
    y -= 78 + (len(lines) - 1) * step
    lines_at(y, face, lines, step)

    y -= round(face.size * 0.76) + 40
    face, lines = fit(card["caption"], "Medium", 38, inner, 1)
    lines_at(y, face, lines, 0, fill=INK)

    draw_signature(image, card["squares"], (MARGIN, 136, WIDTH - MARGIN, y - 52), pen=54)

    out = io.BytesIO()
    image.quantize(64, dither=Image.Dither.NONE).save(out, "PNG", optimize=True)
    return out.getvalue()


def file_name(player):
    return f"chess-signature-{re.sub(r'[^A-Za-z0-9_-]+', '-', player).strip('-') or 'card'}.png"


def alt_text(card):
    return (f"{card['player']} is {card['title']}. {card['about']} "
            f"{' '.join(card['facts'])} {card['caption']}")
