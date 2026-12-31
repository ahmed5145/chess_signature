"""
Streamlit front-end for Chess Signature.
Run:  streamlit run app.py
"""

import re
from collections import Counter

import streamlit as st
import streamlit.components.v1 as components

import report_cache
from fetch_games import fetch_all
from make_signature import CARD_CSS, build_reports, offline_html
from turns import BUILD_LINE

MAX_ACCOUNTS = 6
GAME_LIMITS = [300, 1000, 3000, 10000]
PUBLIC_APP_URL = "https://chess-signature.streamlit.app"
SHARE_PARAM = "s"
USERNAME_RE = re.compile(r"[A-Za-z0-9_-]{2,30}")
PROFILE_LINK_RE = re.compile(r"(?:chess\.com/member|lichess\.org/@)/([^/?#\s]+)")
SITE_NAMES = {"chess.com": "Chess.com", "lichess": "Lichess"}

# A real report from an account that no longer plays, so these stay true.
EXAMPLE_USER = "JustAcceptDraw"
EXAMPLE_CARD = """
<section class="hero example">
  <div class="hero-kicker">Example card</div>
  <div class="hero-player">JustAcceptDraw</div>
  <div class="hero-name">The Iron Specialist</div>
  <div class="hero-code">DZSP</div>
  <div class="gm-box">
    <div class="gm-label">GM double</div>
    <div class="gm-main">Jose Capablanca</div>
  </div>
  <div class="example-facts">49 checkmates in 161 wins. Captures or checks on 34% of moves.</div>
</section>
"""
EXAMPLE_CSS = """
  .hero.example{padding:18px 20px 16px;margin-bottom:6px;}
  .example .hero-name{font-size:28px;}
  .example .hero-code{margin-top:8px;padding:4px 10px;font-size:15px;}
  .example .gm-box{margin-top:12px;padding-top:12px;}
  .example .gm-main{font-size:20px;}
  .example-facts{color:#a0a7b8;font-size:14px;margin-top:10px;}
"""

PAGE_CSS = """
<style>
  /* Clear Streamlit top chrome so the hero border is not clipped */
  .block-container {
    padding-top: 3.25rem !important;
    padding-bottom: 4rem !important;
    max-width: 920px;
  }
  [data-testid="stHeader"] {
    background: transparent;
  }
  [data-testid="stToolbar"] { right: 1rem; }
  #MainMenu { visibility: hidden; }
  footer { visibility: hidden; }
  /* Drop default empty top gap that fights our padding */
  div[data-testid="stVerticalBlock"] > div:first-child { gap: 0.5rem; }

  .cs-hero {
    background: linear-gradient(160deg, #161a24 0%, #13161d 55%, #10131a 100%);
    border: 1px solid #2a3142;
    border-radius: 16px;
    padding: 1.1rem 1.3rem 1rem;
    margin: 0 0 0.75rem 0;
    box-sizing: border-box;
  }
  .cs-title {
    font-size: 2rem;
    font-weight: 700;
    color: #b07d2e;
    letter-spacing: -0.4px;
    margin: 0 0 0.45rem 0;
    line-height: 1.15;
  }
  .cs-sub {
    color: #a0a7b8;
    font-size: 0.98rem;
    margin: 0;
    line-height: 1.45;
    max-width: 40rem;
  }
  .cs-note {
    color: #8b93a7;
    font-size: 0.85rem;
    margin: 0.75rem 0 0 0;
    line-height: 1.4;
  }
  .cs-footer {
    color: #5b6172;
    font-size: 0.8rem;
    text-align: center;
    margin-top: 2.5rem;
    padding-top: 1rem;
    border-top: 1px solid #1e2330;
  }
  .cs-footer a { color: #8b93a7; text-decoration: none; }
  .cs-footer a:hover { color: #b07d2e; }
  .cs-share {
    background: #13161d;
    border: 1px solid #2a3142;
    border-radius: 12px;
    padding: 0.9rem 1rem;
    margin: 0.75rem 0 1rem 0;
  }
  .cs-share-label {
    color: #8b93a7;
    font-size: 0.78rem;
    text-transform: uppercase;
    letter-spacing: 0.8px;
    margin-bottom: 0.35rem;
  }

  /* Tighter, quieter form controls */
  div[data-testid="stTextInput"] label {
    color: #c5cad6 !important;
    font-weight: 500 !important;
  }
  div[data-testid="stExpander"] {
    border: 1px solid #1e2330 !important;
    border-radius: 10px !important;
    background: transparent !important;
  }
  div[data-testid="stExpander"] details {
    border: none !important;
  }
</style>
"""


def parse_usernames(raw: str) -> list[str]:
    """
    Trim, drop blanks, dedupe case-insensitively, preserve first spelling.
    Accepts @names and pasted profile links too.
    """
    seen = set()
    out = []
    for part in (raw or "").replace(";", ",").split(","):
        name = part.strip()
        link = PROFILE_LINK_RE.search(name)
        name = link.group(1) if link else name.lstrip("@")
        if not name:
            continue
        key = name.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(name)
    return out


def account_counts(games):
    return Counter((g["platform"], g["account"].lower()) for g in games)


def explain_accounts(chesscom, lichess, games, problems):
    """One plain sentence for each account that failed or came up short."""
    counts = account_counts(games)
    kinds = {(p, u.lower()): kind for p, u, kind in problems}
    lines = []
    accounts = [("chess.com", u) for u in chesscom] + [("lichess", u) for u in lichess]
    for platform, user in accounts:
        site = SITE_NAMES[platform]
        n = counts[(platform, user.lower())]
        kind = kinds.get((platform, user.lower()))
        if n and kind:
            lines.append(
                f"{site} stopped answering partway through {user}, so this report "
                f"uses {n:,} of their games. Try again later for the rest."
            )
        elif kind == "missing":
            lines.append(
                f"Couldn't find {user} on {site}. Check the spelling, and that the "
                "name is in the right box."
            )
        elif kind == "closed":
            lines.append(f"{user}'s {site} account is closed, so {site} doesn't share its games.")
        elif kind == "limited":
            lines.append(f"{site} is busy with other requests. Wait a minute, then try {user} again.")
        elif kind == "down":
            lines.append(f"{site} didn't answer. Try {user} again in a minute.")
        elif not n:
            lines.append(f"{user} has no standard games on {site} yet. Variants don't count here.")
    return lines


def session_key(chesscom, lichess, token, max_games):
    return (
        tuple(sorted(u.lower() for u in chesscom)),
        tuple(sorted(u.lower() for u in lichess)),
        token or "",
        int(max_games),
    )


def render_hero():
    st.markdown(
        """
        <div class="cs-hero">
          <div class="cs-title">Chess Signature</div>
          <p class="cs-sub">
            Your public games in, your chess personality out. Free, no signup.
          </p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_share_panel(url: str, preview_mode: bool = False):
    title = "Shared preview link" if preview_mode else "Share this report"
    st.markdown(
        f'<div class="cs-share"><div class="cs-share-label">{title}</div></div>',
        unsafe_allow_html=True,
    )
    st.caption(
        "Anyone with this link can open the cached report in preview mode "
        "(about 6 hours while the server cache holds it)."
    )
    st.code(url, language=None)
    c1, c2 = st.columns(2)
    with c1:
        st.link_button("Open share link", url, use_container_width=True)
    with c2:
        # Small clipboard helper; falls back to selecting the code block above.
        safe = url.replace("\\", "\\\\").replace("`", "\\`").replace("</", "<\\/")
        components.html(
            f"""
            <button id="cs-copy"
              style="width:100%;height:38px;border-radius:8px;border:1px solid #2a3142;
                     background:#13161d;color:#e6e6e6;cursor:pointer;font-size:14px;">
              Copy link
            </button>
            <script>
              const btn = document.getElementById("cs-copy");
              const url = `{safe}`;
              btn.addEventListener("click", async () => {{
                try {{
                  await navigator.clipboard.writeText(url);
                  btn.textContent = "Copied";
                  setTimeout(() => btn.textContent = "Copy link", 1500);
                }} catch (e) {{
                  btn.textContent = "Select link above";
                }}
              }});
            </script>
            """,
            height=50,
        )


def render_card(card: str):
    st.html(f"<div><style>{CARD_CSS}</style>{card}</div>")


def limit_label(n: int) -> str:
    if n == GAME_LIMITS[0]:
        return f"Latest {n:,} (fastest)"
    if n == GAME_LIMITS[-1]:
        return f"Latest {n:,} (several minutes)"
    return f"Latest {n:,}"


def next_limit(games, max_games):
    """The next size up, if any account filled the current limit."""
    bigger = [n for n in GAME_LIMITS if n > max_games]
    if bigger and max(account_counts(games).values(), default=0) >= max_games:
        return bigger[0]
    return None


def load_more(n: int):
    st.session_state["max_games"] = n
    st.session_state["auto_generate"] = True


def load_example():
    st.session_state["chesscom_raw"] = EXAMPLE_USER
    st.session_state["lichess_raw"] = ""
    st.session_state["max_games"] = GAME_LIMITS[0]
    st.session_state["auto_generate"] = True


def render_example():
    st.html(f"<div><style>{CARD_CSS}{EXAMPLE_CSS}</style>{EXAMPLE_CARD}</div>")
    st.button("See this full report", on_click=load_example)


def main():
    st.set_page_config(
        page_title="Chess Signature",
        page_icon="♟",
        layout="centered",
        initial_sidebar_state="collapsed",
        menu_items={
            "Get help": "https://github.com/ahmed5145/chess_signature",
            "Report a bug": "https://github.com/ahmed5145/chess_signature/issues",
            "About": (
                "Chess Signature builds a personality report from your public "
                "Chess.com and Lichess games."
            ),
        },
    )
    st.markdown(PAGE_CSS, unsafe_allow_html=True)
    # Shared links show the card here, above the form.
    card_slot = st.empty()

    if "report_cache" not in st.session_state:
        st.session_state.report_cache = {}
    if "generated_cids" not in st.session_state:
        st.session_state.generated_cids = set()

    # Shared preview: /?s=<cache_id>
    share_id = st.query_params.get(SHARE_PARAM, "")
    if isinstance(share_id, list):
        share_id = share_id[0] if share_id else ""
    share_id = (share_id or "").strip().lower()
    preview_mode = False
    active = None
    cache_note = None
    active_share_id = None

    if share_id and report_cache.is_valid_share_id(share_id):
        shared = report_cache.load_report(share_id)
        if shared is not None:
            active = shared
            active_share_id = share_id
            st.session_state["active_key"] = ("share", share_id)
            st.session_state["active_share_id"] = share_id
            st.session_state.report_cache[("share", share_id)] = shared
            # Visitors (never generated this id here) get preview chrome.
            preview_mode = share_id not in st.session_state.generated_cids
            if preview_mode and shared.get("card"):
                with card_slot:
                    render_card(shared["card"])
        else:
            st.warning(
                "This share link expired or is not on this server anymore "
                "(cache lasts about 6 hours, and redeploys clear it). "
                "Ask them to generate again and resend the link."
            )

    render_hero()
    if preview_mode:
        st.info(
            "The card above is a shared report. Enter a username to make your own, "
            "or scroll down for the full report."
        )
    example_slot = st.empty()

    chesscom_raw = st.text_input(
        "Chess.com usernames",
        placeholder="comma-separated, e.g. Hikaru",
        help="Up to 6 accounts total across both sites.",
        key="chesscom_raw",
    )
    lichess_raw = st.text_input(
        "Lichess usernames",
        placeholder="comma-separated, e.g. drnykterstein",
        help="Optional. Same 6-account cap shared with Chess.com.",
        key="lichess_raw",
    )

    generate = st.button("Generate report", type="primary")
    generate = st.session_state.pop("auto_generate", False) or generate

    with st.expander("More options"):
        max_games = st.selectbox(
            "Games per account",
            GAME_LIMITS,
            format_func=limit_label,
            key="max_games",
        )
        lichess_token = st.text_input(
            "Lichess API token (optional)",
            type="password",
            help="Raises your Lichess rate limit. Create one at lichess.org/account/oauth/token",
        )
        force_refresh = st.checkbox(
            "Force refresh (ignore server cache)",
            value=False,
            help="Bypass the shared server cache and fetch games again.",
        )

    st.markdown(
        '<p class="cs-note">Uses your latest 300 games unless you pick more. Reports are kept for about '
        "6 hours, share links too. Times are UTC. Style matches are for fun, "
        "not engine strength.</p>",
        unsafe_allow_html=True,
    )

    chesscom = parse_usernames(chesscom_raw)
    lichess = parse_usernames(lichess_raw)

    if generate:
        if not chesscom and not lichess:
            st.error("Enter at least one Chess.com or Lichess username.")
            st.stop()
        if len(chesscom) + len(lichess) > MAX_ACCOUNTS:
            st.error(f"Cap is {MAX_ACCOUNTS} accounts total. Trim the list and try again.")
            st.stop()
        odd = [u for u in chesscom + lichess if not USERNAME_RE.fullmatch(u)]
        if odd:
            st.error(
                f"{odd[0][:40]} can't be a username. Use letters, numbers, - and _, "
                "with commas between names."
            )
            st.stop()

        card_slot.empty()
        key = session_key(chesscom, lichess, lichess_token, max_games)
        cid = report_cache.cache_id(chesscom, lichess, lichess_token or "", max_games)
        cached = None if force_refresh else st.session_state.report_cache.get(key)
        if cached is not None and cached.get("partial"):
            cached = None

        if cached is None and not force_refresh:
            disk_hit = report_cache.load_report(cid)
            if disk_hit is not None and not disk_hit.get("partial"):
                cached = disk_hit
                st.session_state.report_cache[key] = cached
                cache_note = "Loaded from server cache (shared across sessions, ~6h TTL)."

        if cached is None:
            if force_refresh:
                report_cache.clear_report(cid)

            progress_bar = st.progress(0, text="Starting...")
            last_frac = 0.0

            def on_progress(msg, frac):
                nonlocal last_frac
                if frac is not None:
                    last_frac = min(max(float(frac), 0.0), 1.0)
                progress_bar.progress(last_frac, text=msg.strip())

            problems = []
            games = fetch_all(
                chesscom,
                lichess,
                lichess_token=lichess_token or "",
                lichess_max=max_games,
                chesscom_max=max_games,
                progress=on_progress,
                cache={"games": [], "chesscom_months_done": {}},
                problems=problems,
            )
            notes = explain_accounts(chesscom, lichess, games, problems)

            if not games:
                progress_bar.empty()
                st.error("\n\n".join(notes))
                st.stop()

            def on_wait(ahead):
                people = "person" if ahead == 1 else "people"
                on_progress(f"Games are in. {ahead} {people} ahead of you", 1.0)

            with BUILD_LINE.turn(on_wait):
                on_progress("Building your report...", 1.0)
                reports = build_reports(games)
            progress_bar.empty()

            cached = {
                "n_games": len(games),
                "more": next_limit(games, max_games),
                "notes": notes,
                "partial": any(kind in ("limited", "down") for _, _, kind in problems),
                **reports,
            }
            st.session_state.report_cache[key] = cached
            report_cache.save_report(cid, cached)
            cache_note = "Fetched fresh and saved to server cache."
        elif cache_note is None:
            cache_note = "Using cached report for this username set (this session)."
            # Ensure disk has it so share links work even after session-only hit.
            if report_cache.load_report(cid) is None:
                report_cache.save_report(cid, cached)

        st.session_state["active_key"] = key
        st.session_state["active_share_id"] = cid
        st.session_state.generated_cids.add(cid)
        # Put share id in the URL so refresh/copy-from-address-bar works.
        st.query_params[SHARE_PARAM] = cid
        active = cached
        active_share_id = cid
        preview_mode = False

    elif active is None and st.session_state.get("active_key") in st.session_state.report_cache:
        active = st.session_state.report_cache[st.session_state["active_key"]]
        active_share_id = st.session_state.get("active_share_id")

    if active is None and not generate:
        with example_slot.container():
            render_example()

    if active:
        if preview_mode:
            st.caption("Shared preview (read-only cache). Generate your own with the form above.")
        elif cache_note:
            st.caption(cache_note)

        for note in active["notes"]:
            st.warning(note)

        if active_share_id:
            url = report_cache.share_url(active_share_id, PUBLIC_APP_URL)
            render_share_panel(url, preview_mode=preview_mode)

        top_l, top_r = st.columns([3, 1])
        with top_l:
            label = "Shared report" if preview_mode else "Report ready"
            st.success(f"{label} from {active['n_games']:,} games.")
        with top_r:
            st.download_button(
                "Download HTML",
                data=lambda html=active["html"]: offline_html(html).encode("utf-8"),
                file_name="chess_signature.html",
                mime="text/html",
                use_container_width=True,
            )
        more = None if preview_mode else active["more"]
        if more:
            st.button(
                f"Load up to {more:,} games per account",
                on_click=load_more,
                args=(more,),
                help="Takes longer than the first report.",
            )
        html = active["html"]
        if preview_mode and active.get("card"):
            html = html.replace(active["card"], "", 1)  # already shown up top
        components.html(html, height=14000, scrolling=True)

    st.markdown(
        '<p class="cs-footer">Open source on GitHub · '
        '<a href="https://github.com/ahmed5145/chess_signature">'
        "ahmed5145/chess_signature</a></p>",
        unsafe_allow_html=True,
    )


if __name__ == "__main__":
    main()
