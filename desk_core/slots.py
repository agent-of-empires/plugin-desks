"""The plugin's section on the dashboard overview (home-pane), pushed with ui.state.set next to the
page states. It counts and lists what needs the maintainer across the desks that are on, the way
each desk's Needs you group does. Links open a desk's own page, or the Desks page; aoe draws the
pane title as plain text."""
import re

from .config import PLUGIN_ID
from .state import ordered

INDEX_ID = "desk"  # the Desks page; each desk's own page has the desk's id
HOME_ID = "desk"
TITLE, ICON = "Desks", "layout-grid"
LOUD, QUIET = "warn", "neutral"  # amber for "needs you": danger red reads as an error
TOP = 3
TITLE_MAX = 60
CC_PREFIX = re.compile(r"^[a-z]+(\([^)]*\))?!?:\s+", re.I)  # "fix(web): "
LINK_OK = re.compile(r"^[A-Za-z0-9._~-]{1,128}$")


DESKS_HREF = f"/plugins/{PLUGIN_ID}/{INDEX_ID}"


def page_href(desk):
    return f"/plugins/{PLUGIN_ID}/{desk.id}"


def needs_you(items, order):
    return [it for it in ordered(items, order) if it.get("state") in ("open", "failed")]


def link_value(key):
    """An item key as a deep link value: "/" and "#" (as in a key "owner/repo#17") become "~",
    which the host's link rule allows; the page finds the item whose key reads the same."""
    return str(key or "").replace("/", "~").replace("#", "~")


def link(desk, key):
    """The page opened on one item, or the plain page for a key the host would refuse."""
    v = link_value(key)
    return f"{page_href(desk)}?link={v}" if LINK_OK.match(v) else page_href(desk)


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


def row(desk, it, multi=False, named=False):
    """An item: "#N" (or "repo#N" when the rows span repos) or its key; its card's kind as one
    quiet word (after its desk's name when several desks are on); the orchestrator's note in the
    tooltip."""
    k = desk.kind((it.get("card") or {}).get("kind"))
    kind = k.label if k else ""
    full = " ".join(str(it.get("title") or kind).split())
    tip = f"{full}: {it['note']}" if it.get("note") else full
    where = (str(it.get("repo") or "").split("/")[-1]) if multi else ""
    if it.get("repo"):
        tip = f"{it['repo']}: {tip}"
    if named:
        tip = f"{desk.title}: {tip}"
        kind = f"{desk.title.removesuffix(' desk')} · {kind}" if kind else desk.title
    num = it.get("num")
    t = " ".join(str(it.get("title") or "").split())
    ref = f"{where} {it['ref']}".strip() if it.get("ref") else f"{where}#{num}" if num else it["key"]
    return {"prefix": ref, "label": at_word(CC_PREFIX.sub("", t) or t or kind, TITLE_MAX),
            "value": kind, "value_tone": QUIET, "href": link(desk, it["key"]), "tooltip": one_line(tip, 300)}


def clock(iso):
    from datetime import datetime
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone().strftime("%H:%M")
    except ValueError:
        return ""


def pause_action(paused, desk="*", every=False):
    """Pause or Resume one desk, or ("*") every desk that is on."""
    what = " on every desk" if every else ""
    if paused:
        at = clock(paused)
        return {"kind": "action", "label": "Resume all" if every else "Resume", "method": "desk.pause",
                "params": {"paused": False, "desk": desk},
                "tooltip": (f"Paused since {at}. " if at else "Paused. ") + f"Resume orchestrator messages and new sessions{what}"}
    return {"kind": "action", "label": "Pause all" if every else "Pause", "method": "desk.pause",
            "params": {"paused": True, "desk": desk},
            "tooltip": f"Stop orchestrator messages and new sessions{what}; decisions still work"}


def home(sections):
    """The count row (the one way in), at most one line per desk under it, the top items across
    desks, a "+N more" row and Pause or Resume. sections: one per desk that is on, in order:
    {desk, need, orch, paused, no_projects, setup}."""
    if not sections:
        return {"title": TITLE, "icon": ICON, "blocks": [
            {"kind": "row", "icon": ICON, "label": "Choose your desks", "tone": LOUD, "value": "Open Desks",
             "href": DESKS_HREF, "tooltip": "Open the Desks page to choose which desks to turn on"},
            {"kind": "note", "text": "No desk is on yet", "tone": QUIET}]}
    one = len(sections) == 1
    if one and sections[0]["setup"]:
        desk = sections[0]["desk"]
        href = page_href(desk)
        return {"title": TITLE, "icon": desk.icon, "blocks": [
            {"kind": "row", "icon": desk.icon, "label": "Set up your desk", "tone": LOUD, "value": "Open desk",
             "href": href, "tooltip": f"Open the {desk.title.lower()} to set it up with the orchestrator"},
            {"kind": "note", "text": "Not set up yet: tell the orchestrator how you work", "tone": QUIET}]}
    need = [(s["desk"], it) for s in sections if not s["setup"] for it in s["need"]]
    n = len(need)
    paused = all(s["paused"] for s in sections)
    head = (f"{need_text(n)}, paused" if n else "Paused") if paused else need_text(n)
    href = page_href(sections[0]["desk"]) if one else DESKS_HREF
    icon = sections[0]["desk"].icon if one else ICON
    blocks = [{"kind": "row", "icon": icon, "label": head, "tone": LOUD if n and not paused else QUIET,
               "value": "Open desk" if one else "Open Desks", "href": href,
               "tooltip": f"Open the {sections[0]['desk'].title.lower()}" if one else "Open the Desks page"}]
    for s in sections:
        name = "" if one else f"{s['desk'].title}: "
        who = "Orchestrator" if one else s["desk"].orch_title
        status = (s["orch"] or {}).get("status")
        if s["setup"]:
            blocks.append({"kind": "note", "text": f"{name}not set up yet", "tone": QUIET})
        elif status == "blocked":
            blocks.append({"kind": "note", "text": f"{who} stopped: Retry on the desk", "tone": LOUD})
        elif status == "waiting":
            blocks.append({"kind": "note", "text": f"{who} shows a prompt: open its session", "tone": LOUD})
        elif s["no_projects"]:
            blocks.append({"kind": "note", "text": f"{name}{s['no_projects']}", "tone": QUIET})
    shown = need[:TOP]
    spans = len({(it.get("repo") or "").lower() for _, it in shown}) > 1
    blocks += [{"kind": "row", **row(desk, it, spans, named=not one)} for desk, it in shown]
    if n > TOP:
        blocks.append({"kind": "row", "label": f"+{n - TOP} more", "href": href, "tone": QUIET,
                       "tooltip": blocks[0]["tooltip"]})
    if one:
        blocks.append(pause_action(sections[0]["paused"], sections[0]["desk"].id))
    else:
        blocks.append(pause_action(paused, "*", every=True))
    return {"title": TITLE, "icon": icon, "blocks": blocks}


def build_slots(sections):
    return [("home-pane", HOME_ID, home(sections))]
