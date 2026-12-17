"""The plugin's section on the dashboard overview (home-pane), pushed with ui.state.set next to the
page states. It counts and lists what needs the maintainer across the desks that are on, the way
each desk's Needs you group does. Every link opens the page on a desk; aoe draws the pane title as
plain text."""
import re

from .config import PLUGIN_ID
from .state import ordered

HOME_ID = "desk"
PAGE_ID = "desks"  # the plugin's one page
TITLE, ICON = "Desks", "layout-grid"
LOUD, QUIET = "warn", "neutral"  # amber for "needs you": danger red reads as an error
TOP = 3
DESKS_SHOWN = 12  # desk rows; the page's tabs have them all
TITLE_MAX = 60
CC_PREFIX = re.compile(r"^[a-z]+(\([^)]*\))?!?:\s+", re.I)  # "fix(web): "
LINK_OK = re.compile(r"^[A-Za-z0-9._~-]{1,128}$")


PAGE = f"/plugins/{PLUGIN_ID}/{PAGE_ID}"


def page_href(desk):
    """The page opened on a desk."""
    return f"{PAGE}?link={desk.id}"


def needs_you(items, order):
    return [it for it in ordered(items, order) if it.get("state") == "open"]


def link_value(key):
    """An item key as a deep link value: "/" and "#" (as in a key "owner/repo#17") become "~",
    which the host's link rule allows; the page finds the item whose key reads the same."""
    return str(key or "").replace("/", "~").replace("#", "~")


def link_to(desk, key):
    """The deep link value of one item of a desk (an id has no dot, so the first one ends it), or the desk's for a
    key the host would refuse."""
    v = f"{desk.id}.{link_value(key)}"
    return v if LINK_OK.match(v) else desk.id


def link(desk, key):
    """The page opened on one item of a desk."""
    return f"{PAGE}?link={link_to(desk, key)}"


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
    """An item: "#N" (or "repo#N" when the rows span repos) or its key; its stage as one quiet
    word (after its desk's name when several desks are on); the orchestrator's note in the tooltip."""
    kind = " ".join(str(it.get("stage") or "").split())[:40]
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
    ref = f"{where}#{num}" if num else it["key"]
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
            "tooltip": f"Stop orchestrator messages and new sessions{what}; your answers wait for Resume"}


def status_note(s, who, name=""):
    """What a desk's orchestrator needs of the maintainer, or None."""
    status = (s["orch"] or {}).get("status")
    if status == "blocked":
        return {"kind": "note", "text": f"{who} stopped: Retry on the desk", "tone": LOUD}
    if status == "waiting":
        return {"kind": "note", "text": f"{who} shows a prompt: open its session", "tone": LOUD}
    if s["no_projects"]:
        return {"kind": "note", "text": f"{name}{s['no_projects']}", "tone": QUIET}
    return None


def home(sections, waits=None):
    """One desk on: its count row (the way in), a line on its orchestrator, the top items, a
    "+N more" row and Pause or Resume. Several: the count across desks, a row per desk with its
    own count opening its page, the top items across desks and Pause all. sections: one per desk
    that is on, in order: {desk, need, orch, paused, no_projects, setup}. waits: what waits in all, with
    the desks that stopped or are not set up."""
    if not sections:
        return {"title": TITLE, "icon": ICON, "blocks": [
            {"kind": "row", "icon": ICON, "label": "No desk is on", "value": "Open desks", "tone": QUIET, "href": PAGE,
             "tooltip": "Open the Desks page to turn one on"}]}
    if len(sections) == 1:
        return home_one(sections[0])
    need = [(s["desk"], it) for s in sections if not s["setup"] for it in s["need"]]
    n = len(need)
    all_n = n if waits is None else waits
    paused = all(s["paused"] for s in sections)
    blocks = [{"kind": "note", "text": (f"{need_text(all_n)}, paused" if all_n else "Paused") if paused else need_text(all_n),
               "tone": LOUD if all_n and not paused else QUIET}]
    rows = sections
    if len(rows) > DESKS_SHOWN:  # the ones that need the maintainer first, in their order
        rows = sorted(rows, key=lambda s: not (s["need"] or s["setup"] or (status_note(s, "") or {}).get("tone") == LOUD))
        rows = rows[:DESKS_SHOWN]
    for s in rows:
        desk = s["desk"]
        k = 0 if s["setup"] else len(s["need"])
        value = "Not set up" if s["setup"] else (f"{need_text(k)}, paused" if k else "Paused") if s["paused"] else need_text(k)
        blocks.append({"kind": "row", "icon": desk.icon, "label": desk.title, "value": value,
                       "tone": LOUD if (k and not s["paused"]) or s["setup"] else QUIET, "href": page_href(desk),
                       "tooltip": f"Open the {desk.title.lower()}"})
    if len(sections) > len(rows):
        blocks.append({"kind": "row", "label": f"+{len(sections) - len(rows)} more desks", "href": PAGE, "tone": QUIET,
                       "tooltip": "Open the Desks page"})
    for s in rows:
        if not s["setup"]:
            note = status_note(s, s["desk"].orch_title, f"{s['desk'].title}: ")
            if note:
                blocks.append(note)
    shown = need[:TOP]
    spans = len({(it.get("repo") or "").lower() for _, it in shown}) > 1
    blocks += [{"kind": "row", **row(desk, it, spans, named=True)} for desk, it in shown]
    if n > TOP:
        blocks.append({"kind": "note", "text": f"+{n - TOP} more on the desks", "tone": QUIET})
    blocks.append(pause_action(paused, "*", every=True))
    return {"title": TITLE, "icon": ICON, "blocks": blocks}


def home_one(s):
    desk = s["desk"]
    href = page_href(desk)
    if s["setup"]:
        return {"title": TITLE, "icon": desk.icon, "blocks": [
            {"kind": "row", "icon": desk.icon, "label": "Set up your desk", "tone": LOUD, "value": "Open desk",
             "href": href, "tooltip": f"Open the {desk.title.lower()} to set it up with the orchestrator"},
            {"kind": "note", "text": "Not set up yet: tell the orchestrator how you work", "tone": QUIET}]}
    need = s["need"]
    n = len(need)
    head = (f"{need_text(n)}, paused" if n else "Paused") if s["paused"] else need_text(n)
    tip = f"Open the {desk.title.lower()}"
    blocks = [{"kind": "row", "icon": desk.icon, "label": head, "tone": LOUD if n and not s["paused"] else QUIET,
               "value": "Open desk", "href": href, "tooltip": tip}]
    note = status_note(s, "Orchestrator")
    if note:
        blocks.append(note)
    shown = need[:TOP]
    spans = len({(it.get("repo") or "").lower() for it in shown}) > 1
    blocks += [{"kind": "row", **row(desk, it, spans)} for it in shown]
    if n > TOP:
        blocks.append({"kind": "row", "label": f"+{n - TOP} more", "href": href, "tone": QUIET, "tooltip": tip})
    blocks.append(pause_action(s["paused"], desk.id))
    return {"title": TITLE, "icon": desk.icon, "blocks": blocks}


def build_slots(sections, desks=True, waits=None, designs=()):
    """`desks`: whether there are any, on or off; with none, the pane's one row is the way to choose them.
    `designs`: the desks being designed that need the maintainer, one row for them all."""
    if desks:
        pane = home(sections, waits)
    else:
        pane = {"title": TITLE, "icon": ICON, "blocks": [] if designs else [
            {"kind": "row", "icon": ICON, "label": "Choose your desks", "value": "Open desks", "tone": LOUD, "href": PAGE,
             "tooltip": "Open the Desks page to choose them"}]}
    if designs:
        one = len(designs) == 1
        pane["blocks"].insert(1, {"kind": "row", "icon": "sparkles", "tone": LOUD, "href": f"{PAGE}?link=manage",
                                  "label": designs[0]["title"] if one else f"{len(designs)} desks being designed",
                                  "value": ("Read the draft" if designs[0]["state"] == "ready" else "Needs you") if one else "Need you",
                                  "tooltip": "Open the desks being designed"})
    return [("home-pane", HOME_ID, pane)]
