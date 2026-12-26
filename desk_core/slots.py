"""The plugin's section on the dashboard overview (home-pane), pushed with ui.state.set next to the
page states: a row per desk that needs the maintainer, which opens the page on it. aoe draws the pane title as plain text."""
import re

from .config import PLUGIN_ID
from .places import STATES
from .state import ordered

HOME_ID = "desk"
PAGE_ID = "desks"  # the plugin's one page
TITLE, ICON = "Desks", "layout-grid"
LOUD, QUIET = "warn", "neutral"  # amber for "needs you": danger red reads as an error
STUCK = ("stopped", "waits", "setup", "held")  # what a desk itself needs the maintainer for
LINK_OK = re.compile(r"^[A-Za-z0-9._~-]{1,128}$")


PAGE = f"/plugins/{PLUGIN_ID}/{PAGE_ID}"


def needs_you(items, order, sessions=None):
    from .state import group_of
    return [it for it in ordered(items, order) if isinstance(it, dict) and it.get("key") is not None and group_of(it, None, sessions) == "need"]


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


def row(r):
    """A desk that needs the maintainer: its cards, else in a word why."""
    says = [need_text(r["need"])] if r.get("need") else []
    says += [STATES[r["state"]]] if r.get("state") in STUCK else []
    says += [STATES["paused"]] if r.get("paused") else []
    return {"kind": "row", "icon": r["icon"], "label": r["title"], "value": says[0], "value_tone": QUIET if r.get("state") == "paused" else LOUD,
            **({"sublabel": ", ".join(says[1:])} if says[1:] else {}), "href": f"{PAGE}?link={r['id']}"}


def build_slots(desks, designs=()):
    """`desks`: every one, as on the page's list (Host.desk_row); with none, the pane's one row is the way to choose them.
    `designs`: the desks being designed that need the maintainer, one row for them all."""
    blocks = [row(r) for r in desks if r.get("need") or r.get("state") in STUCK]
    if designs:
        one = len(designs) == 1
        blocks.insert(0, {"kind": "row", "icon": "sparkles", "tone": LOUD, "href": f"{PAGE}?link=manage",
                          "label": designs[0]["title"] if one else f"{len(designs)} desks being designed",
                          "value": ("Read the draft" if designs[0]["state"] == "ready" else "Needs you") if one else "Need you",
                          "tooltip": "Open the desks being designed"})
    said = None
    if desks and all(r.get("state") == "off" for r in desks):
        said = {"label": "No desk is on", "tone": QUIET, "tooltip": "Open the Desks page to turn one on"}
    elif not blocks:
        said = ({"label": need_text(0), "tone": QUIET, "tooltip": "Open the Desks page"} if desks else
                {"label": "Choose your desks", "tone": LOUD, "tooltip": "Open the Desks page to choose them"})
    if said:
        blocks.append({"kind": "row", "icon": ICON, "value": "Open desks", "href": PAGE, **said})
    return [("home-pane", HOME_ID, {"title": TITLE, "icon": ICON, "blocks": blocks})]
