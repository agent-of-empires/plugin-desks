"""The plugin's section on the dashboard overview (home-pane), pushed with ui.state.set next to the
page states: a box per desk that is on, with what needs the maintainer, what is in progress and what it
finished today. A card that is only a short text and buttons is answered here; every link opens the page
on a desk. aoe draws the pane title as plain text."""
import re
from datetime import datetime, timezone

from .config import PLUGIN_ID
from .prline import todo
from .state import ordered
from .times import ts
from .watch import follows, watch_of

HOME_ID = "desk"
PAGE_ID = "desks"  # the plugin's one page
TITLE, ICON = "Desks", "layout-grid"
LOUD, QUIET = "warn", "neutral"  # amber for "needs you": danger red reads as an error
ROWS, WAY_ROWS, DONE_SHOWN = 2, 3, 2  # of a desk: cards that wait beside the one answered here, items in progress, titles done
DESKS_SHOWN = 12  # boxes; the page's tabs have them all
OPEN_DESKS = 3  # with more desks, what is in progress starts folded
TITLE_MAX, NOTE_MAX, TEXT_MAX = 60, 120, 280
RICH = re.compile(r"```|~~~|\]\(|https?://|^\s*(?:\||[-*+]\s|\d+[.)]\s)|<[a-z!/]", re.M | re.I)  # what a callout can't show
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


def ref_of(it, where=False):
    """"#N", or "repo#N" where the box's rows span repos, or the key of an item with neither issue nor PR."""
    repo = str(it.get("repo") or "").split("/")[-1] if where else ""
    return f"{repo}#{it['num']}" if it.get("num") else it["key"]


def name_of(it):
    t = " ".join(str(it.get("title") or it.get("stage") or it["key"]).split())
    return at_word(CC_PREFIX.sub("", t) or t, TITLE_MAX)


def age(iso):
    """How long ago, as the page says it (age in model.ts)."""
    try:
        m = max(0, int((datetime.now(timezone.utc) - ts(iso)).total_seconds() / 60 + .5))
    except (TypeError, ValueError):
        return ""
    return f"{m}m" if m < 60 else f"{int(m / 60 + .5)}h" if m < 48 * 60 else f"{int(m / 1440 + .5)}d"


def whole_text(it):
    """What the card says, when that and its buttons are all there is to it: such a card is answered here. One with
    questions, drafts, pictures, links, a list or a long text, or whose PR needs something first, is read on its desk."""
    from .phone import plain
    c = it.get("card") or {}
    body = str(c.get("body") or "")
    if not c.get("buttons") or any(c.get(k) for k in ("questions", "replies", "media", "outdated")) or RICH.search(body):
        return None
    prs = [(watch_of(it, repo, n), (it.get("approvals") or {}).get(f"{repo}#{n}")) for repo, n in follows(it)]
    if any(st.get("error") or todo(st, approval, "") for st, approval in prs):
        return None
    text = " ".join(plain(body).split())
    return text if text and len(text) <= TEXT_MAX else None


def act(desk, label, method, **params):
    return {"kind": "action", "label": label, "method": method, "params": {"desk": desk.id, "home": True, **params}}


def asks(desk, it, where):
    """A card that is answered here: what it asks, its buttons, two beside each other, and the way to all of it."""
    c = it["card"]
    says = {"kind": "callout", "tone": LOUD, "icon": "circle-help", "title": f"{ref_of(it, where)} {name_of(it)}", "detail": whole_text(it)}
    bs = [{**act(desk, b["label"], "answer", key=it["key"], card=c["n"], button=b["label"]),
           **({"variant": "primary"} if b.get("rec") or len(c["buttons"]) == 1 else {})} for b in c["buttons"]]
    return [says, *({"kind": "columns", "children": bs[i:i + 2]} for i in range(0, len(bs), 2)),
            {"kind": "row", "label": "Open the card", "tone": QUIET, "value": waited(it), "value_tone": QUIET, "href": link(desk, it["key"])}]


def sent(desk, it, where):
    """The answer just given, with Undo until the orchestrator has read it. Undo is on the right: the next card's first
    button comes to the left when this goes."""
    from .card import picked
    return [{"kind": "callout", "tone": "success", "icon": "check", "title": f"{ref_of(it, where)} {name_of(it)}",
             "detail": at_word(f"Sent: {'; '.join(picked(it['answer'])) or it['answer'].get('text')}", TEXT_MAX)},
            {"kind": "columns", "children": [{"kind": "note", "text": "Not read yet", "tone": QUIET},
                                             {**act(desk, "Undo", "undo", key=it["key"], at=it["answer"]["at"]), "icon": "undo-2"}]}]


def waited(it):
    return age((it.get("card") or {}).get("at") or it.get("updatedAt"))


def waits(desk, it, where):
    says = " ".join(str(it.get("note") or "").split())
    return {"kind": "row", "prefix": ref_of(it, where), "label": name_of(it), "value": waited(it),
            "value_tone": QUIET, **({"sublabel": at_word(says, NOTE_MAX)} if says else {}), "href": link(desk, it["key"])}


def under_way(desk, r):
    return {"kind": "row", "icon": "loader-circle" if r["live"] else "circle", "tone": "success" if r["live"] else QUIET,
            "label": at_word(r["title"], TITLE_MAX), "value": "Late" if r["late"] else one_line(r["stage"], 40), "value_tone": LOUD if r["late"] else QUIET,
            **({"sublabel": at_word(r["note"], NOTE_MAX)} if r["note"] else {}), "href": link(desk, r["key"])}


def clock(iso):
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


def status_note(s):
    """What a desk's orchestrator needs of the maintainer, or None."""
    status = (s["orch"] or {}).get("status")
    if status == "blocked":
        return {"kind": "note", "text": "The orchestrator stopped: Retry on the desk", "tone": LOUD}
    if status == "waiting":
        return {"kind": "note", "text": "The orchestrator shows a prompt: open its session", "tone": LOUD}
    if s["no_projects"]:
        return {"kind": "note", "text": s["no_projects"], "tone": QUIET}
    return None


def calls(s):
    """Whether a desk needs the maintainer."""
    return bool(s["need"] or s["setup"] or (status_note(s) or {}).get("tone") == LOUD)


def more(desk, n):
    return {"kind": "row", "label": f"+{n} more on the desk", "tone": QUIET, "href": page_href(desk)}


def box(s, folded):
    """A desk: what it needs, the first card that can be answered here, what else waits, what is in progress and what
    it finished today. Every box has a way to its desk."""
    desk = s["desk"]
    out = {"kind": "section", "boxed": True, "title": desk.title, "icon": desk.icon}
    if s["setup"]:
        return {**out, "badges": [{"text": "Not set up", "tone": LOUD}], "children": [
            {"kind": "row", "label": "Tell the orchestrator how you work", "value": "Set up", "href": page_href(desk)}]}
    need, last = s["need"], next((it for it in reversed(s["answered"]) if it.get("answer")), None)
    shown = [*need, *([last] if last else [])]
    where = len({(it.get("repo") or "").lower() for it in shown}) > 1
    said = status_note(s)
    children = [said] if said else []
    if s["said"]:
        children.append({"kind": "note", "text": s["said"], "tone": LOUD})
    if last:
        children += sent(desk, last, where)
    first = next((it for it in need if whole_text(it)), None)
    if first:
        children += asks(desk, first, where)
    rest = [it for it in need if it is not first]
    children += [waits(desk, it, where) for it in rest[:ROWS]]
    if len(rest) > ROWS:
        children.append(more(desk, len(rest) - ROWS))
    way, done = [r for r in s["way"] if not last or r["key"] != last["key"]], s["done"]
    if way:
        children.append({"kind": "section", "title": "In progress", "value": str(len(way)), "collapsible": True, "collapsed": folded or bool(need),
                         "children": [*(under_way(desk, r) for r in way[:WAY_ROWS]), *([more(desk, len(way) - WAY_ROWS)] if len(way) > WAY_ROWS else [])]})
    if done:
        names = ", ".join(at_word(t, TITLE_MAX) for t in done[:DONE_SHOWN])
        children.append({"kind": "note", "tone": QUIET, "text": f"Done today: {names}{f' and {len(done) - DONE_SHOWN} more' if len(done) > DONE_SHOWN else ''}"})
    if not need and not way:
        children.append({"kind": "row", "label": "Open the desk", "tone": QUIET, "href": page_href(desk)})
    badges = [{"text": need_text(len(need)), "tone": LOUD if need and not s["paused"] else QUIET if s["paused"] else "success"}]
    return {**out, "badges": [*badges, *([{"text": "Paused", "tone": QUIET}] if s["paused"] else [])], "children": children}


def home(sections):
    """A box per desk that is on, and Pause or Resume for all. sections: one per desk, in order: {desk, need, answered,
    way, done, said, orch, paused, no_projects, setup}."""
    if not sections:
        return {"title": TITLE, "icon": ICON, "blocks": [
            {"kind": "row", "icon": ICON, "label": "No desk is on", "value": "Open desks", "tone": QUIET, "href": PAGE,
             "tooltip": "Open the Desks page to turn one on"}]}
    shown = sections
    if len(shown) > DESKS_SHOWN:  # the ones that need the maintainer first, in their order
        shown = sorted(shown, key=lambda s: not calls(s))[:DESKS_SHOWN]
    blocks = [box(s, len(sections) > OPEN_DESKS) for s in shown]
    if len(sections) > len(shown):
        blocks.append({"kind": "row", "label": f"+{len(sections) - len(shown)} more desks", "href": PAGE, "tone": QUIET,
                       "tooltip": "Open the Desks page"})
    paused = all(s["paused"] for s in sections)
    one = len(sections) == 1 and sections[0]["desk"].id
    if not (one and sections[0]["setup"]):
        blocks.append(pause_action(sections[0]["paused"], one) if one else pause_action(paused, "*", every=True))
    return {"title": TITLE, "icon": ICON, "blocks": blocks}


def build_slots(sections, desks=True, designs=()):
    """`desks`: whether there are any, on or off; with none, the pane's one row is the way to choose them.
    `designs`: the desks being designed that need the maintainer, one row for them all."""
    if desks:
        pane = home(sections)
    else:
        pane = {"title": TITLE, "icon": ICON, "blocks": [] if designs else [
            {"kind": "row", "icon": ICON, "label": "Choose your desks", "value": "Open desks", "tone": LOUD, "href": PAGE,
             "tooltip": "Open the Desks page to choose them"}]}
    if designs:
        one = len(designs) == 1
        pane["blocks"].insert(0, {"kind": "row", "icon": "sparkles", "tone": LOUD, "href": f"{PAGE}?link=manage",
                                  "label": designs[0]["title"] if one else f"{len(designs)} desks being designed",
                                  "value": ("Read the draft" if designs[0]["state"] == "ready" else "Needs you") if one else "Need you",
                                  "tooltip": "Open the desks being designed"})
    return [("home-pane", HOME_ID, pane)]
