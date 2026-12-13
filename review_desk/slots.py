"""The desk's section on the dashboard overview (home-pane, api_version >= 13), pushed with
ui.state.set next to the page state. It counts and lists cards the way the page's Needs you
column does. One link opens the desk (the count row); aoe draws the pane title as plain text."""
import re

from .keys import link_of
from .state import placed

PLUGIN_ID = "dev.njbrake.review-desk"
PAGE_ID = "desk"
HOME_ID = "desk"
PAGE_HREF = f"/plugins/{PLUGIN_ID}/{PAGE_ID}"
# one vocabulary, sentence case, for the row values on the home pane
KIND = {"pr": "Review", "merge": "Merge", "issue": "Issue", "stale": "Stale", "ci": "Fork CI"}
# amber for "needs you": danger red reads as an error
LOUD, QUIET = "warn", "neutral"
TOP = 3
TITLE_MAX = 60  # a card title in a row
CC_PREFIX = re.compile(r"^[a-z]+(\([^)]*\))?!?:\s+", re.I)  # "fix(web): ", "feat!: "


def needs_you(cards, view):
    """Open cards in Needs you, in the orchestrator's order: page-src model.ts groups()."""
    return [c for c in placed(cards, view) if (c.get("state") or "open") in ("open", "failed")
            and c["section"] == "needs_you"]


def link(key):
    """The page opened on one card, or the plain page for a key the host would refuse."""
    v = link_of(key)
    return f"{PAGE_HREF}?link={v}" if v else PAGE_HREF


def one_line(s, n):
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[: n - 1] + "…"


def at_word(s, n):
    """At most n characters, cut at a word boundary (never mid-word)."""
    s = " ".join(str(s or "").split())
    if len(s) <= n:
        return s
    cut = s[: n - 1].rstrip()
    sp = cut.rfind(" ")
    cut = cut[:sp] if sp > n // 2 else cut
    return cut.rstrip(" ,;:-\u2013\u2014") + "…"


def need_text(n):
    return f"{n} need{'s' * (n == 1)} you" if n else "Nothing needs you"


def title(c, kind):
    """The card's title without its conventional-commit prefix, cut at a word."""
    t = " ".join(str(c.get("title") or "").split())
    return at_word(CC_PREFIX.sub("", t) or t or kind, TITLE_MAX)


def row(c, multi=False):
    """A card: "#N", or "repo#N" when the rows shown span repos (the repo's name, not the
    owner, to keep the monospace prefix short); its kind as one quiet word. No sublabel (the
    host sets it in monospace and cuts it mid-word); the orchestrator's note goes in the
    tooltip."""
    kind = KIND.get(c.get("kind"), "Review")
    num = str(c.get("num") or "")
    full = " ".join(str(c.get("title") or kind).split())
    tip = f"{full}: {c['note']}" if c.get("note") else full
    where = (str(c.get("repo") or "").split("/")[-1]) if multi else ""
    if c.get("repo"):
        tip = f"{c['repo']}: {tip}"
    return {"prefix": (f"{where} CI".strip() if c.get("kind") == "ci" or num in ("", "0") else f"{where}#{num}"),
            "label": title(c, kind), "value": kind, "value_tone": QUIET, "href": link(c.get("key")),
            "tooltip": one_line(tip, 300)}


def clock(iso):
    """'14:05', local time, for an ISO time; '' when it does not parse."""
    from datetime import datetime
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone().strftime("%H:%M")
    except ValueError:
        return ""


def pause_action(paused):
    """One small quiet button: Pause, or Resume while paused."""
    if paused:
        at = clock(paused)
        return {"kind": "action", "label": "Resume", "method": "desk.pause", "params": {"paused": False},
                "tooltip": (f"Paused since {at}. " if at else "Paused. ") + "Resume orchestrator messages and review sessions"}
    return {"kind": "action", "label": "Pause", "method": "desk.pause", "params": {"paused": True},
            "tooltip": "Stop orchestrator messages and new review sessions; decisions still work"}


def home(need, orch, paused=None, no_projects=None, setup=False):
    """aoe draws the pane title as plain text (it takes no link), so the first row is the one
    way into the desk: the count and Open desk, the whole row a link. Then the top cards, a
    "+N more" row (also a link, saying nothing the first row says), and Pause or Resume as
    one small button. The rows name their repo only when they span repos.
    At most one line under the count, and warning-toned only when the orchestrator stopped
    (it waits for Retry) or shows a prompt; everything else the desk warns about is in the page's warning banner."""
    n = len(need)
    shown = need[:TOP]
    spans = len({(c.get("repo") or "").lower() for c in shown}) > 1
    if setup:
        return {"title": "Review desk", "icon": "inbox", "blocks": [
            {"kind": "row", "icon": "inbox", "label": "Set up your desk", "tone": LOUD, "value": "Open desk",
             "href": PAGE_HREF, "tooltip": "Open the review desk to set it up with the orchestrator"},
            {"kind": "note", "text": "Not set up yet: tell the orchestrator what to bring here", "tone": QUIET}]}
    head = (f"{need_text(n)}, paused" if n else "Paused") if paused else need_text(n)
    blocks = [{"kind": "row", "icon": "inbox", "label": head, "tone": LOUD if n and not paused else QUIET,
               "value": "Open desk", "href": PAGE_HREF, "tooltip": "Open the review desk"}]
    if (orch or {}).get("status") == "blocked":
        blocks.append({"kind": "note", "text": "Orchestrator stopped: Retry on the desk", "tone": LOUD})
    elif (orch or {}).get("status") == "waiting":
        blocks.append({"kind": "note", "text": "Orchestrator shows a prompt: open its session", "tone": LOUD})
    elif no_projects:
        blocks.append({"kind": "note", "text": no_projects, "tone": QUIET})
    blocks += [{"kind": "row", **row(c, spans)} for c in shown]
    if n > TOP:
        blocks.append({"kind": "row", "label": f"+{n - TOP} more", "href": PAGE_HREF, "tone": QUIET,
                       "tooltip": "Open the review desk"})
    blocks.append(pause_action(paused))
    return {"title": "Review desk", "icon": "inbox", "blocks": blocks}


def build_slots(cards, view, orch, paused=None, no_projects=None, setup=False):
    """(slot, id, payload) for each way in. paused: when the maintainer paused the desk;
    no_projects: the line saying there is nothing to watch."""
    need = needs_you(cards, view)
    return [("home-pane", HOME_ID, home(need, orch, paused, no_projects, setup))]
