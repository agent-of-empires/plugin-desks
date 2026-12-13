"""The desk's section on the dashboard overview (home-pane), pushed with ui.state.set next to the
page state. It counts and lists items the way the page's Needs you group does. One link opens the
desk (the count row); aoe draws the pane title as plain text."""
import re

from .config import PLUGIN_ID
from .state import ordered

PAGE_ID = "desk"
HOME_ID = "desk"
LOUD, QUIET = "warn", "neutral"  # amber for "needs you": danger red reads as an error
TOP = 3
TITLE_MAX = 60
CC_PREFIX = re.compile(r"^[a-z]+(\([^)]*\))?!?:\s+", re.I)  # "fix(web): "
LINK_OK = re.compile(r"^[A-Za-z0-9._~-]{1,128}$")


def page_href(desk):
    return f"/plugins/{PLUGIN_ID}/{PAGE_ID}"


def needs_you(items, order):
    return [it for it in ordered(items, order) if it.get("state") in ("open", "failed")]


def link(desk, key):
    """The page opened on one item, or the plain page for a key the host would refuse."""
    return f"{page_href(desk)}?link={key}" if LINK_OK.match(str(key or "")) else page_href(desk)


def one_line(s, n):
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[: n - 1] + "…"


def at_word(s, n):
    s = " ".join(str(s or "").split())
    if len(s) <= n:
        return s
    cut = s[: n - 1].rstrip()
    sp = cut.rfind(" ")
    cut = cut[:sp] if sp > n // 2 else cut
    return cut.rstrip(" ,;:-–") + "…"


def need_text(n):
    return f"{n} need{'s' * (n == 1)} you" if n else "Nothing needs you"


def row(desk, it, multi=False):
    """An item: "#N" (or "repo#N" when the rows span repos) or its key; its card's kind as one
    quiet word; the orchestrator's note in the tooltip."""
    k = desk.kind((it.get("card") or {}).get("kind"))
    kind = k.label if k else ""
    full = " ".join(str(it.get("title") or kind).split())
    tip = f"{full}: {it['note']}" if it.get("note") else full
    where = (str(it.get("repo") or "").split("/")[-1]) if multi else ""
    if it.get("repo"):
        tip = f"{it['repo']}: {tip}"
    num = it.get("num")
    t = " ".join(str(it.get("title") or "").split())
    return {"prefix": f"{where}#{num}" if num else it["key"], "label": at_word(CC_PREFIX.sub("", t) or t or kind, TITLE_MAX),
            "value": kind, "value_tone": QUIET, "href": link(desk, it["key"]), "tooltip": one_line(tip, 300)}


def clock(iso):
    from datetime import datetime
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone().strftime("%H:%M")
    except ValueError:
        return ""


def pause_action(paused):
    if paused:
        at = clock(paused)
        return {"kind": "action", "label": "Resume", "method": "desk.pause", "params": {"paused": False},
                "tooltip": (f"Paused since {at}. " if at else "Paused. ") + "Resume orchestrator messages and new sessions"}
    return {"kind": "action", "label": "Pause", "method": "desk.pause", "params": {"paused": True},
            "tooltip": "Stop orchestrator messages and new sessions; decisions still work"}


def home(desk, need, orch, paused=None, no_projects=None, setup=False):
    """The count row (the one way into the desk), at most one line under it, the top items, a
    "+N more" row and Pause or Resume."""
    href, title = page_href(desk), desk.title
    if setup:
        return {"title": title, "icon": desk.icon, "blocks": [
            {"kind": "row", "icon": desk.icon, "label": "Set up your desk", "tone": LOUD, "value": "Open desk",
             "href": href, "tooltip": f"Open the {title.lower()} to set it up with the orchestrator"},
            {"kind": "note", "text": "Not set up yet: tell the orchestrator how you work", "tone": QUIET}]}
    n = len(need)
    shown = need[:TOP]
    spans = len({(it.get("repo") or "").lower() for it in shown}) > 1
    head = (f"{need_text(n)}, paused" if n else "Paused") if paused else need_text(n)
    blocks = [{"kind": "row", "icon": desk.icon, "label": head, "tone": LOUD if n and not paused else QUIET,
               "value": "Open desk", "href": href, "tooltip": f"Open the {title.lower()}"}]
    if (orch or {}).get("status") == "blocked":
        blocks.append({"kind": "note", "text": "Orchestrator stopped: Retry on the desk", "tone": LOUD})
    elif (orch or {}).get("status") == "waiting":
        blocks.append({"kind": "note", "text": "Orchestrator shows a prompt: open its session", "tone": LOUD})
    elif no_projects:
        blocks.append({"kind": "note", "text": no_projects, "tone": QUIET})
    blocks += [{"kind": "row", **row(desk, it, spans)} for it in shown]
    if n > TOP:
        blocks.append({"kind": "row", "label": f"+{n - TOP} more", "href": href, "tone": QUIET,
                       "tooltip": f"Open the {title.lower()}"})
    blocks.append(pause_action(paused))
    return {"title": title, "icon": desk.icon, "blocks": blocks}


def build_slots(desk, items, order, orch, paused=None, no_projects=None, setup=False):
    return [("home-pane", HOME_ID, home(desk, needs_you(items, order), orch, paused, no_projects, setup))]
