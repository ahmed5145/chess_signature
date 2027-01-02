"""
Streamlit front-end for Chess Signature.
Run:  streamlit run app.py
"""

import re
from collections import Counter

import streamlit as st

import card
import counts
import look
import report_cache
from fetch_games import fetch_all
from make_signature import build_reports, full_page, offline_html, with_font
from turns import BUILD_LINE

MAX_ACCOUNTS = 6
GAME_LIMITS = [300, 1000, 3000, 10000]
APP_URL = "https://chess-signature.streamlit.app"
REPO_URL = "https://github.com/ahmed5145/chess_signature"
CHESSMATE_URL = "https://chess-mate.online"
copy_button = st.components.v2.component("copy_link", html=look.COPY_HTML, css=look.COPY_CSS, js=look.COPY_JS)
quiet_line = st.components.v2.component(
    "quiet_line", html=look.quiet_html(CHESSMATE_URL, REPO_URL), css=look.QUIET_CSS, js=look.QUIET_JS)
USERNAME_RE = re.compile(r"[A-Za-z0-9_-]{2,30}")
PROFILE_LINK_RE = re.compile(r"(?:chess\.com/member|lichess\.org/@)/([^/?#\s]+)")
SITES = {"chess.com": "Chess.com", "lichess": "Lichess"}
PARAMS = {"chess.com": "chesscom", "lichess": "lichess"}  # names used in links


# ------------------------------- requests ----------------------------------
def parse_usernames(raw: str) -> list[str]:
    """
    Trim, drop blanks, dedupe case-insensitively, preserve first spelling.
    Accepts @names and pasted profile links too.
    """
    seen, out = set(), []
    for part in (raw or "").replace(";", ",").split(","):
        name = part.strip()
        link = PROFILE_LINK_RE.search(name)
        name = link.group(1) if link else name.lstrip("@")
        if name and name.lower() not in seen:
            seen.add(name.lower())
            out.append(name)
    return out


def make_request(chesscom, lichess, games=GAME_LIMITS[0]):
    return {"chess.com": list(chesscom), "lichess": list(lichess), "games": games}


def request_from_link():
    """A link like /?chesscom=name opens that player's card."""
    q = st.query_params
    names = {site: parse_usernames(q.get(param, "")) for site, param in PARAMS.items()}
    if not any(names.values()):
        return None
    try:
        games = int(q.get("games", GAME_LIMITS[0]))
    except ValueError:
        games = GAME_LIMITS[0]
    return make_request(names["chess.com"], names["lichess"], games if games in GAME_LIMITS else GAME_LIMITS[0])


def link_params(req):
    params = {PARAMS[site]: ",".join(req[site]) for site in SITES if req[site]}
    if req["games"] != GAME_LIMITS[0]:
        params["games"] = str(req["games"])
    return params


def problem_with(req):
    """(title, text) if the request can't be run."""
    names = req["chess.com"] + req["lichess"]
    if not names:
        return "Type a username first", "Any Chess.com or Lichess account works, yours or a friend's."
    if len(names) > MAX_ACCOUNTS:
        return f"That's {len(names)} accounts", f"One card can combine up to {MAX_ACCOUNTS}. Take a few out."
    for name in names:
        if not USERNAME_RE.fullmatch(name):
            return (f"{name[:30]} can't be a username",
                    "Usernames only have letters, numbers, - and _. Put commas between names.")
    return None


def account_counts(games):
    return Counter((g["platform"], g["account"].lower()) for g in games)


def explain_accounts(req, games, problems):
    """[(kind, site, user, title, text)] for accounts that failed or came up short."""
    counts = account_counts(games)
    kinds = {(p, u.lower()): kind for p, u, kind in problems}
    out = []
    for site, name in SITES.items():
        for user in req[site]:
            n = counts[(site, user.lower())]
            kind = kinds.get((site, user.lower()))
            other = SITES["lichess" if site == "chess.com" else "chess.com"]
            if n and kind:
                kind, title = "partial", f"This is only part of {user}'s games"
                text = f"{name} stopped answering after {n:,}. Try again later for the rest."
            elif kind == "missing":
                title = f"{user} isn't on {name}"
                text = f"Check the spelling, or try {other}."
            elif kind == "closed":
                title = f"{user}'s {name} account is closed"
                text = f"{name} doesn't share games from closed accounts."
            elif kind == "limited":
                title = f"{name} is busy"
                text = "Too many people are asking at once. Give it a minute, then try again."
            elif kind == "down":
                title = f"{name} didn't answer"
                text = "It may be down for a moment. Try again in a minute."
            elif not n:
                kind, title = "empty", f"{user} hasn't played a standard game on {name}"
                text = "Variants like Chess960 don't count here. Play one and come back."
            else:
                continue
            out.append((kind, site, user, title, text))
    return out


def next_limit(games, limit):
    """The next size up, if any account filled the current limit."""
    bigger = [n for n in GAME_LIMITS if n > limit]
    if bigger and max(account_counts(games).values(), default=0) >= limit:
        return bigger[0]
    return None


# -------------------------------- working ----------------------------------
def find_report(req):
    cid = report_cache.cache_id(req["chess.com"], req["lichess"], "", req["games"])
    return cid, report_cache.load_report(cid)


def run(req, screen):
    """Fetch and build. Returns a report, or the list of what went wrong."""
    cid, saved = find_report(req)
    if saved and not saved["partial"]:
        return saved, []

    names = req["chess.com"] + req["lichess"]
    who = names[0] if len(names) == 1 else f"{names[0]} and {len(names) - 1} more"
    done = 0.0

    def show(message, share=None):
        nonlocal done
        if share is not None:
            done = max(done, min(float(share), 1.0))
        screen.html(look.working(who, message.strip(), done * 0.92))

    show("Starting", 0.0)
    problems = []
    games = fetch_all(
        req["chess.com"], req["lichess"],
        lichess_max=req["games"], chesscom_max=req["games"],
        progress=show, cache={"games": [], "chesscom_months_done": {}}, problems=problems,
    )
    notes = explain_accounts(req, games, problems)
    if not games:
        return None, notes

    def waiting(ahead):
        people = "person" if ahead == 1 else "people"
        show(f"All {len(games):,} games are in. {ahead} {people} ahead of you", 1.0)

    with BUILD_LINE.turn(waiting):
        show(f"Drawing your line from {len(games):,} {'game' if len(games) == 1 else 'games'}", 1.0)
        report = build_reports(games)
    report.update(
        n_games=len(games),
        more=next_limit(games, req["games"]),
        notes=notes,
        partial=any(note[0] == "partial" or note[0] in ("limited", "down") for note in notes),
    )
    report_cache.save_report(cid, report)
    return report, []


# --------------------------------- screens ---------------------------------
def ask(req):
    """Queue a request. The next run of the script picks it up."""
    st.session_state["request"] = req
    st.session_state["mine"] = True


def username_form(label, key, fill=True):
    """One box and one site. Everything rarer lives under More options."""
    last = st.session_state.get("last") or make_request([], [])
    first = "lichess" if last["lichess"] and not last["chess.com"] else "chess.com"
    with st.form(key, border=False):
        site = st.segmented_control(
            "Where do you play?", list(SITES), format_func=SITES.get, default=first,
            required=True, width="stretch", key=f"{key}_site",
        ) or first
        raw = st.text_input(
            "Username", value=", ".join(last[first]) if fill else "", placeholder="Your username",
            autocomplete="off", key=f"{key}_name",
        )
        go = st.form_submit_button(label, type="primary", width="stretch")
        with st.expander("More options"):
            games = st.selectbox(
                "Games to read", GAME_LIMITS, index=GAME_LIMITS.index(last["games"]),
                format_func=lambda n: f"Latest {n:,}" + (" (takes minutes)" if n >= 3000 else ""),
                key=f"{key}_games",
            )
            extra = st.text_input(
                "Add accounts from the other site", value="", autocomplete="off", key=f"{key}_extra",
                placeholder="name, another name",
            )
    if go:
        names, more = parse_usernames(raw), parse_usernames(extra)
        ask(make_request(names, more, games) if site == "chess.com" else make_request(more, names, games))
        st.rerun()


def count_once(name, req):
    """Count something once per person looked up, however often a visitor repeats it."""
    who = ",".join(sorted(f"{site}/{u.lower()}" for site in SITES for u in req[site]))
    counted = st.session_state.setdefault("counted", set())
    if who != f"chess.com/{look.EXAMPLE_USER.lower()}" and (name, who) not in counted:
        counted.add((name, who))
        counts.add(name)


@st.fragment
def footer():
    quiet_line(key="quiet", on_chessmate_change=lambda: counts.add("chessmate"))


@st.fragment
def save_button(req, report):
    st.download_button("Save the card", data=report["card"], file_name=card.file_name(report["player"]),
                       mime="image/png", type="primary", width="stretch",
                       on_click=count_once, args=("cards", req))


def home(failure):
    left, right = st.columns([1, 1], gap="large")
    with left:
        if failure:
            show_failure(failure)
        else:
            st.html('<h1 class="cs-h1">Your chess has a signature</h1>')
            st.html(f'<div class="cs-example">{look.pen_line(look.EXAMPLE_LINE)}</div>')
            st.html(f'<p class="cs-lead">That line is a real checkmate by {look.EXAMPLE_USER}. '
                    "Enter a username to see yours, and what kind of player it belongs to. "
                    "Free, no signup.</p>")
        username_form("Show my signature", "home")
    with right:
        st.html(look.picture(*example_card()))
        st.button(f"See {look.EXAMPLE_USER}'s full report", width="stretch", on_click=ask,
                  args=(make_request([look.EXAMPLE_USER], []),))
    footer()


@st.cache_data(show_spinner=False)
def example_card():
    details = {
        "player": look.EXAMPLE_USER,
        "title": "The Iron Specialist",
        "about": "Builds slowly and sticks to a few openings. Plays most like Capablanca.",
        "facts": ["Hardly ever draws, despite the name.", "Opened with d4 in all 118 games as White."],
        "squares": look.EXAMPLE_LINE,
        "caption": "A checkmate they played, drawn in one stroke",
    }
    return card.draw_card(details), card.alt_text(details)


def show_failure(failure):
    req, notes = failure
    for _, _, _, title, text in notes:
        st.html(look.note(title, text))
    kind, site, user, _, _ = notes[0]
    if len(notes) > 1 or kind == "input":
        return
    if kind == "missing":
        other = "lichess" if site == "chess.com" else "chess.com"
        swapped = make_request([user] if other == "chess.com" else [], [user] if other == "lichess" else [],
                               req["games"])
        st.button(f"Look for {user} on {SITES[other]}", width="stretch", on_click=ask, args=(swapped,))
    elif kind in ("limited", "down"):
        st.button("Try again", width="stretch", on_click=ask, args=(req,))


def result(req, report):
    mine = st.session_state.get("mine", False)
    player = report["player"]
    left, right = st.columns([1, 1], gap="large")
    with left:
        st.html(look.picture(report["card"], report["alt"]))
    with right:
        for _, _, _, title, text in report["notes"]:
            st.html(look.note(title, text))
        if mine:
            st.html(f'<h1 class="cs-h1">{"Now show someone" if player else ""}</h1>')
            save_button(req, report)
            copy_link(req)
            if report["more"]:
                st.button(f"Redo it with {report['more']:,} games", width="stretch", on_click=ask,
                          args=({**req, "games": report["more"]},))
            with st.expander("Try another username"):
                username_form("Show the signature", "again", fill=False)
        else:
            st.html('<h1 class="cs-h1">What does yours look like?</h1>')
            username_form("Show my signature", "visitor", fill=False)
    showing = st.session_state.get("numbers", False)
    st.button("Hide the numbers" if showing else "Show all the numbers", width="stretch", on_click=toggle_numbers)
    if showing:
        if "html" not in report:
            report["html"] = full_page(report)
        st.iframe(with_font(report["html"]), height="content")
        st.download_button(
            "Save the full report", width="stretch", mime="text/html",
            data=lambda: offline_html(report["html"], report["card"]).encode("utf-8"),
            file_name=card.file_name(player).replace(".png", ".html"), on_click="ignore",
        )
    footer()


def toggle_numbers():
    st.session_state["numbers"] = not st.session_state.get("numbers", False)


def copy_link(req):
    query = "&".join(f"{k}={v}" for k, v in link_params(req).items())
    copy_button(data={"link": f"{APP_URL}/?{query}"}, key="copy")


# ----------------------------------- main ----------------------------------
def main():
    st.set_page_config(
        page_title="Chess Signature",
        page_icon="static/icon.png",
        layout="wide",
        initial_sidebar_state="collapsed",
        menu_items={
            "Get help": REPO_URL,
            "Report a bug": f"{REPO_URL}/issues",
            "About": "Draws your chess signature from your public Chess.com or Lichess games.",
        },
    )
    st.html(look.CSS)
    state = st.session_state
    screen = st.empty()

    req = state.pop("request", None)
    if req is None and "shown" not in state and "failure" not in state:
        req = request_from_link()
        state["mine"] = False

    if req is not None:
        state["last"] = req
        state.pop("shown", None)
        state.pop("failure", None)
        state.pop("numbers", None)
        wrong = problem_with(req)
        if wrong:
            state["failure"] = (req, [("input", "", "", *wrong)])
        else:
            report, notes = run(req, screen)
            if report:
                state["shown"] = (req, report)
                if state.get("mine"):  # opening someone's link is not making a report
                    count_once("reports", req)
            else:
                state["failure"] = (req, notes)
        screen.empty()

    with screen.container():
        if "shown" in state:
            shown_req, report = state["shown"]
            st.query_params.from_dict(link_params(shown_req))
            result(shown_req, report)
        else:
            if req is not None:
                st.query_params.clear()
            home(state.get("failure"))


if __name__ == "__main__":
    main()
