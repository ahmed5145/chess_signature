"""Everything about how the app looks: styles, the pen line and small HTML pieces."""

import base64
import html
from functools import lru_cache

import card
import signature

# One of JustAcceptDraw's real checkmates, the one the app picks. The account no
# longer plays, so the example on the first screen stays true.
EXAMPLE_USER = "JustAcceptDraw"
EXAMPLE_LINE = [
    (3, 3), (5, 3), (4, 2), (4, 1), (7, 3), (7, 4), (6, 5), (2, 2), (3, 2), (3, 1), (0, 5), (2, 1),
    (5, 2), (3, 3), (4, 4), (4, 4), (5, 2), (6, 4), (7, 6), (2, 6), (2, 0), (5, 1), (7, 0), (7, 7),
]

CSS = f"""
<style>
  header[data-testid="stHeader"], [data-testid="stToolbar"], [data-testid="stDecoration"],
  [data-testid="stStatusWidget"], #MainMenu, footer {{ display: none !important; }}
  .stApp {{ background: {card.PAPER}; }}
  .block-container {{ max-width: 1080px !important; padding: 24px 20px 48px !important; }}
  [data-testid="stVerticalBlock"] {{ gap: 14px; }}
  .stApp p, .stApp label, .stApp li {{ font-size: 17px; line-height: 1.42; }}
  .stApp h1, .cs-h1 {{ font-size: clamp(40px, 11vw, 60px); font-weight: 800; line-height: .94;
    letter-spacing: -.045em; margin: 0; padding: 0; text-wrap: balance; }}
  .cs-h2 {{ font-size: 28px; font-weight: 800; line-height: 1.05; letter-spacing: -.03em; margin: 0; }}
  .cs-line {{ display: block; width: 100%; height: auto; }}
  .cs-lead {{ max-width: 34em; margin: 0; }}
  .cs-quiet {{ font-size: 15px !important; margin: 0; }}
  .cs-quiet a {{ color: {card.TEXT}; text-underline-offset: 3px; }}
  .cs-card img {{ display: block; width: 100%; height: auto; }}
  .cs-note {{ background: {card.TEXT}; color: #fff; padding: 16px 18px; }}
  .cs-note {{ overflow-wrap: anywhere; }}
  .cs-note strong {{ display: block; font-size: 21px; line-height: 1.15; letter-spacing: -.02em; }}
  .cs-note p {{ margin: 6px 0 0; }}
  .cs-work {{ min-height: 72vh; max-width: 680px; margin: 0 auto; display: grid; grid-template-columns: minmax(0, 1fr);
    align-content: center; gap: 18px; overflow-wrap: anywhere; }}
  .cs-work .cs-h1 {{ font-size: clamp(34px, 9vw, 60px); overflow-wrap: anywhere; }}
  .cs-work p {{ margin: 0; min-height: 1.45em; }}

  [data-testid="stForm"] {{ border: 0; padding: 0; }}
  .stTextInput label p, .stSelectbox label p {{ font-weight: 600; }}
  .stTextInput [data-baseweb="input"], .stTextInput > div > div, .stSelectbox [data-baseweb="select"] > div {{
    min-height: 54px; background: #fff; border: 2px solid {card.TEXT}; }}
  .stTextInput input {{ min-height: 50px; font-size: 18px; color: {card.TEXT}; }}
  .stTextInput input::placeholder {{ color: #5d5846; opacity: 1; -webkit-text-fill-color: #5d5846; }}
  .stButton button, .stDownloadButton button, .stFormSubmitButton button, .stLinkButton a {{
    min-height: 54px; width: 100%; border: 2px solid {card.TEXT}; background: transparent; color: {card.TEXT}; }}
  .stButton button p, .stDownloadButton button p, .stFormSubmitButton button p, .stLinkButton a p {{
    font-size: 18px; font-weight: 700; }}
  button[kind^="primary"] {{ background: {card.INK} !important; border-color: {card.INK} !important; color: #fff !important; }}
  .stButton button:hover, .stDownloadButton button:hover, .stFormSubmitButton button:hover {{
    background: {card.TEXT}; border-color: {card.TEXT}; color: #fff; }}
  button[kind^="primary"]:hover {{ background: {card.TEXT} !important; border-color: {card.TEXT} !important; }}
  .stApp button:focus-visible, .stApp a:focus-visible, .stApp input:focus-visible {{
    outline: 3px solid {card.INK} !important; outline-offset: 3px; }}
  [data-testid="stButtonGroup"], [data-testid="stButtonGroup"] > div {{ width: 100%; }}
  [data-testid="stButtonGroup"] button {{ flex: 1; min-height: 48px; border: 2px solid {card.TEXT};
    background: transparent; color: {card.TEXT}; }}
  [data-testid="stButtonGroup"] button p {{ font-weight: 700; font-size: 17px; }}
  [data-testid="stButtonGroup"] button[aria-checked="true"] {{ background: {card.TEXT} !important;
    border-color: {card.TEXT} !important; color: #fff !important; }}
  [data-testid="stExpander"] details {{ border: 0; border-top: 2px solid {card.TEXT}; background: transparent; }}
  [data-testid="stExpander"] summary {{ min-height: 48px; padding-left: 0; }}
  [data-testid="stExpander"] summary p {{ font-weight: 600; }}
  .stSelectbox [data-baseweb="select"] input, .stSelectbox input {{ min-height: 50px; font-size: 18px; }}
  @media (min-width: 641px) and (max-width: 1000px) {{ .cs-h1 {{ font-size: 43px; }} }}
  .stSelectbox button {{ min-width: 44px; min-height: 50px; }}
  @media (max-width: 760px) {{
    .block-container {{ padding: 18px 16px 96px !important; }}  /* room for Streamlit's badge */
    .cs-card {{ margin: 0 -16px; }}
    [data-testid="stHorizontalBlock"] {{ gap: 8px; }}
  }}
  /* On wide screens the example card sits next to the headline, so its line is enough. */
  @media (min-width: 761px) {{ .cs-example {{ display: none; }} }}
</style>
"""


def pen_line(squares, share=1.0, width=1000, height=440, pen=50):
    """The signature as SVG. share draws only the first part of it."""
    dots = signature.stroke(squares, width, height, pen)
    ghost = _ribbon(dots, card.GHOST) if share < 1 else ""
    shown = dots[:max(int(len(dots) * share), 1)]
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" '
           f'height="{height}">{ghost}{_ribbon(shown, card.INK)}</svg>')
    # Streamlit strips SVG tags from HTML, so it goes in as an image.
    return f'<img class="cs-line" alt="" src="data:image/svg+xml;base64,{base64.b64encode(svg.encode()).decode()}">'


def _ribbon(shown, color):
    """SVG for a line whose width changes along the way."""
    left, right = [], []
    for i, (x, y, r) in enumerate(shown):
        ax, ay, _ = shown[max(i - 1, 0)]
        bx, by, _ = shown[min(i + 1, len(shown) - 1)]
        length = ((bx - ax) ** 2 + (by - ay) ** 2) ** 0.5 or 1.0
        nx, ny = -(by - ay) / length * r, (bx - ax) / length * r
        left.append(f"{x + nx:.0f} {y + ny:.0f}")
        right.append(f"{x - nx:.0f} {y - ny:.0f}")
    every = 2
    outline = "M" + "L".join(left[::every] + right[::-every]) + "Z"
    # The outline pinches in tight bends, so round dots fill it in.
    fill = "".join(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{r:.1f}"/>' for x, y, r in shown[::4])
    return f'<g fill="{color}"><path d="{outline}"/>{fill}</g>'


def picture(png, alt):
    data = base64.b64encode(png).decode()
    return f'<div class="cs-card"><img src="data:image/png;base64,{data}" alt="{html.escape(alt)}"></div>'


@lru_cache(maxsize=64)
def _example_line(step):
    return pen_line(EXAMPLE_LINE, step / 40)


def working(player, detail, share):
    """The loading screen: the pen writes as the games arrive."""
    step = round(40 * (0.04 + 0.96 * share))  # whole steps, so everyone shares the drawings
    return (f'<div class="cs-work" role="status"><div class="cs-h1">Reading {html.escape(player)}&#39;s games</div>'
            f"{_example_line(step)}<p>{html.escape(detail)}</p></div>")


def note(title, text):
    return f'<div class="cs-note" role="alert"><strong>{html.escape(title)}</strong><p>{html.escape(text)}</p></div>'


COPY_HTML = '<button type="button">Copy the link</button><p></p>'
COPY_CSS = f"""
  button {{ box-sizing: border-box; width: 100%; min-height: 54px; border: 2px solid {card.TEXT}; background: transparent;
    color: {card.TEXT}; font-family: inherit; font-size: 18px; font-weight: 700; cursor: pointer; }}
  button:hover {{ background: {card.TEXT}; color: #fff; }}
  button:focus-visible {{ outline: 3px solid {card.INK}; outline-offset: 3px; }}
  p {{ margin: 8px 0 0; font-size: 15px; line-height: 1.4; color: {card.TEXT}; overflow-wrap: anywhere; }}
"""
COPY_JS = """
export default function ({ parentElement, data }) {
  const button = parentElement.querySelector("button"), text = parentElement.querySelector("p");
  text.textContent = data.link;
  button.onclick = async () => {
    try {
      await navigator.clipboard.writeText(data.link);
      button.textContent = "Copied";
    } catch {
      getSelection().selectAllChildren(text);
      button.textContent = "Press copy on the link below";
    }
    setTimeout(() => { button.textContent = "Copy the link"; }, 2500);
  };
}
"""


def quiet_html(chessmate, repo):
    link = '<a href="{}" target="_blank" rel="noopener">{}</a>'
    return (f'<p>Made by the person behind {link.format(chessmate, "ChessMate")}, which coaches you from your own games. '
            f'{link.format(repo, "Code on GitHub")}.</p>')


QUIET_CSS = f"""
  p {{ margin: 0; font-family: inherit; font-size: 15px; line-height: 1.42; color: {card.TEXT}; }}
  a {{ color: {card.TEXT}; text-underline-offset: 3px; }}
  a:focus-visible {{ outline: 3px solid {card.INK}; outline-offset: 3px; }}
"""
# The link opens by itself. The app only hears that it was used.
QUIET_JS = """
export default function ({ parentElement, setTriggerValue }) {
  const link = parentElement.querySelector("a");
  link.onclick = () => setTriggerValue("chessmate", true);
  link.onauxclick = (e) => { if (e.button === 1) setTriggerValue("chessmate", true); };
}
"""
