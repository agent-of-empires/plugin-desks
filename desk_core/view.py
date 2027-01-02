"""What the terminal program shows (desk_terminal/), from `desks.view {desk?, key?, order?}`: the list across the desks, one
card whole, or a place (places.py): a desk, its instructions, Manage desks, a draft. Looking changes no state, and not which card is open on the page. Every word, group and order is
decided here; the program draws what it gets and knows no desk.

{ok, head, page, sections: [{title?, note?, fold?, group?, open?, rows: [{text, note?, style?, indent?, sub?, aside?, more?, whole?, live?, part?, open?}]}], form?}. `head` is the
count of what waits, the same words in both views: the manifest's rule for the row's Waiting reads it. `page` is the same thing
on the dashboard. `sub` is what a card that waits asks, only on those; `aside` what the item's session said it stopped for, where the answer to the maintainer's message is, or how it ended. `style` is title, head, dim, code, warn, add or del.
`more`: the row goes with the one above; `whole`: the list doesn't cut it. `fold`: the rows start hidden; with `group` {name, desks, open}, the desks keep whether it is open, as the page
does. `open` is what Enter does: {desk, key} a card or a place; {url} an address, {page} a place on the dashboard, {session,
profile?} an aoe session; or {act, desk, key?, ...}, a part of what the maintainer sends with `desks.act` (Host.act): the program
marks it, or asks for the words (`title`, `hint`, `max`), and sends it after a confirm.

  pick {q, label, multi?}    an option; its mark is the program's
  other {q, multi?}          the question's own answer, in words
  reply {}                   words beside the answer, or instead of one
  edit, skip {i}             a drafted text; `part` on its rows is the same i, so that the program shows the changed one
  send {button?}             the answer with all of that, or a button of the card
  undo {}                    takes the answer back
  tick {id}                  a card of a label; all are ticked as it opens, and one that comes later is not
  press {button?, cards}     the answer to the ticked ones of `cards` [[desk, key, card number, title]]: a row that says how many
  ask {card?}                a question about the item, or with no key to the desk
  field {name}               words for a `do` beside it
  set {name, value}          the same, one to choose
  do {method, params?, fields?, say}   anything else: `fields` {what goes: the name of its field}, `say` what the confirm shows

`cards` has the ids of a label's cards. `form` is what the open card takes: {card: its number, questions: [{id, header, labels}], drafts: [{i, name, body}]}."""
import re
import time
from collections import Counter

from . import panes, places, slots, state
from .card import OTHER, WORDS_MAX, part, picked
from .labels import cards as count
from .state import asks_note, is_question, message, waits_note
from .plain import raw, web
from .plain import rows as text_rows
from .places import DESK, INSTRUCTIONS, MANAGE, age, day, session, when
from .worker import DESIGN_ACTIONS

ALL, LABEL = "all", "label."  # in place of a desk's id and an item's key: a label's cards, on every desk
TAB_NEEDS = "_needs"  # the leading tab: every desk, what waits for you first (not a valid desk id)
LEFT_ROWS = 3  # jobs of a desk that are left for now; the group Parked has them all
FOLDED = ("waiting", "queued", "park", "done")
# the page's actions that the terminal has too; the first ones only on a desk that is on
AT_WORK = {"answer", "undo", "ask", "focus", "folds.set", "desk.pause", "desk.schedule", "orch.retry", "project.add", "notify.set", "orch.set", "instructions.restore"}
ACTS = AT_WORK | {"notify.every", "desks.look", "desks.start", "desk.set", "desk.rename", "desk.add", "desk.remove", "desk.restore", *DESIGN_ACTIONS}
# why a question to a desk waits (ASK_WAITS in model.ts)
WAITS = {"paused": "The desk is paused: your question waits until you resume it.",
         "stopped": "Its orchestrator stopped: your question waits until you retry it.",
         "waits": "Its orchestrator shows a prompt in its session: your question waits until you answer that."}
CLOSED = {"replaced": "replaced by the next card", "withdrawn": "withdrawn", "ended": "the item ended", "set aside": "set aside"}

CARD_GONE = "This card is not there any more: a finished one goes after 14 days."


def tabs(host, need):
    """The terminal's tab strip: Needs you (every desk) first, then one tab per desk in registry order.
    Empty while there is only one desk: Needs you and that desk show the same list.
    `needs` is what the first line counts: cards, stuck desks and drafts. `cards` are its waiting cards' keys,
    and the current label keys, whose reply drafts are protected on every tab."""
    if len(host.registry) < 2:
        return []
    rows = host.waiting(whole=True)
    labels = [[ALL, LABEL + name] for name in host.labels.groups()]
    out = [{"desk": TAB_NEEDS, "title": "Needs you", "needs": need, "cards": [[r["desk"], r["key"]] for r in rows] + labels}]
    for did in host.registry:
        w = host.workers.get(did)
        row = host.desk_row(did)
        title = (w.desk.name if w else host.registry[did].name).removesuffix(" desk")
        out.append({"desk": did, "title": title, "needs": row.get("need", 0) + slots.stuck(row),
                    "cards": [[r["desk"], r["key"]] for r in rows if r["desk"] == did]})
    return out


def alone(said):
    """The terminal view while another Desks program has the data folder."""
    return {"ok": True, "head": slots.TITLE, "page": slots.PAGE, "tabs": [], "active": TAB_NEEDS,
            "sections": [{"rows": [{"text": s, "style": "warn"} for s in said.replace(". ", ".\n").split("\n")]}]}  # a row is one line


def nothing(said, rev):
    """And the page's entry then."""
    return {"v": 1, "desks": {"rows": [], "from": 0, "total": 0, "cards": 0, "need": 0, "elsewhere": said}, "waiting": [], "progress": {}, "bodies": {},
            "viewed": [], "acks": {}, "aoe": {"count": 0, "label": slots.need_text(0), "sessions": []}, "rev": rev}


def view(host, params):
    p = params if isinstance(params, dict) else {}
    need = host.front()["desks"]["need"]
    w = host.workers.get(p.get("desk")) if isinstance(p.get("desk"), str) else None
    page, more = slots.PAGE, {}
    key = p.get("key") if isinstance(p.get("key"), str) else ""
    tab = p.get("tab") if isinstance(p.get("tab"), str) else None
    if p.get("key") is None:
        sections = listed(host, p.get("order") == "time", tab)
        if go := host.handed(p.get("view") is True):
            more = {"go": go}
    elif p.get("desk") == ALL and key.startswith(LABEL):
        rows = host.labels.groups().get(key[len(LABEL):], [])
        press = host.labels.public(key[len(LABEL):])
        sections = label(key, rows, press)
        more = {"cards": [mark(r) for r in rows], **({"hold": {"at": press["by"], "ms": press["ms"]}} if press and "ms" in press else {})}
    elif p.get("desk") == MANAGE:
        page, more = f"{slots.PAGE}?link={MANAGE}", {"cards": list(host.templates)} if places.first(host) else {}  # what can be ticked
        sections = places.design(host, key.removeprefix("design.")) if key.startswith("design.") else places.manage(host, p.get("agent"), bool(p.get("models")), bool(p.get("form")))
    elif key == DESK and p.get("desk") in host.registry:
        did = p["desk"]
        page = f"{slots.PAGE}?link={did}"
        sections = places.desk(host, did, one_desk(host, w) if w else [], p.get("agent"), bool(p.get("models")))
    elif w and key.startswith(INSTRUCTIONS):
        page = f"{slots.PAGE}?link={w.desk.id}.{INSTRUCTIONS}"
        sections = places.version(w, key[len(INSTRUCTIONS) + 1:]) if "." in key else places.instructions(w)
    elif w and isinstance(p["key"], str) and p["key"] in w.store.items:
        page = slots.link(w.desk, p["key"])
        it = w.store.items[p["key"]]
        n = p.get("round") if isinstance(p.get("round"), int) else None
        sections, it = card_with_panes(w, it, page, n, p["key"])
        if it is None:
            sections = [{"rows": [{"text": "This item is not there any more."}]}]
            more = {}
        else:
            # hold: which answer the orchestrator does not hear of for how many ms, while u takes it back with no confirm
            more = {**form(it), **({"hold": {"at": it["answer"]["at"], "ms": hold}} if (hold := state.hold_ms(it)) else {}),
                    **({"round": {"n": n, "kept": any(h.get("n") == n for h in it.get("history") or [])}} if n else {})}
    else:
        sections = [{"rows": [{"text": "This item is not there any more."}]}]
    return {"ok": True, "head": slots.need_text(need), "page": page, "sections": [s for s in sections if s.get("title") or s["rows"]],
            "tabs": tabs(host, need), "active": tab or TAB_NEEDS, **more}


def form(it):
    """What the open card takes; nothing while an answer to it waits to be read."""
    c = it.get("card")
    if not c or it.get("answer"):
        return {}
    return {"form": {"card": c["n"],
                     "questions": [{"id": q["id"], "header": q["header"], "labels": [o["label"] for o in q["options"]]} for q in c.get("questions") or []],
                     "drafts": [{"i": r["i"], "name": part(r), "body": r["body"]} for r in c.get("replies") or []]}}


def named(it):
    """The item's issue or PR as the page names it (refOf in model.ts) and its title. Its key is an internal id, shown
    only for an item with neither."""
    ref = f"{str(it.get('repo') or '').split('/')[-1]}#{it['num']}" if it.get("num") else ""
    return " ".join(x for x in (ref, it.get("title")) if x) or it["key"]


def typed(p):
    """What a form in the terminal sends, as the page's form does: words become a desk to design."""
    if p["method"] == "desk.add" and "name" in p:
        return {"method": "desk.add", "desk": p["desk"], "starters": [], "forms": [{k: p.get(k) for k in ("name", "purpose", "icon")}],
                **{k: p.get(k) for k in ("agent", "model")}}
    return p


# the list ------------------------------------------------------------------------------------
def listed(host, by_time=False, tab=None):
    """by_time: the cards that wait in one group, the longest first, as on the page's All. tab: one desk's tab, else every desk."""
    one = tab not in (None, TAB_NEEDS)
    if len(host.registry) > 1 and all((w := host.workers.get(did)) and w.is_new() for did in host.registry) and not host.designing("waiting"):
        if one:
            return [*on_every_tab(host, tab), *(s for s in places.added(host) if (s.get("open") or {}).get("desk") == tab)]
        return [*on_every_tab(host, next(iter(host.workers), None)), *places.added(host)]
    dids = [tab] if one and tab in host.registry else [] if one else list(host.registry)
    workers = [w for did in dids if (w := host.workers.get(did))]
    out, groups, waits = [], {g: [] for g in state.GROUPS}, {}
    for r in host.waiting(whole=True):
        waits[r["desk"], r["key"]] = r
    for did in dids:
        row, w = host.desk_row(did), host.workers.get(did)
        rows = [{"text": row["why"], "style": "warn"}] if row.get("why") and not w else []
        if w:
            rows += places.warned(w)
            which = f"{w.desk.name.removesuffix(' desk')} · " if len(host.workers) > 1 and not one else ""
            mine = grouped(w, waits)
            if by_time:
                groups["need"] += [{**r, "text": which + r["text"]} for r in mine["need"]]
            else:
                rows += mine["need"]
            for g in mine:
                if g not in ("need", "late", "wait"):  # those are the desk's jobs
                    groups[g] += [{**r, "text": which + r["text"]} for r in mine[g]]
            rows += jobs(w, row)
        out.append({"title": row["title"], "rows": rows, "open": {"desk": did, "key": DESK},
                    "note": places.status(row)})
    if not one:
        out[:0] = labelled(host)
    if by_time and groups["need"]:
        order = {k: i for i, k in enumerate(waits)}
        groups["need"].sort(key=lambda r: order.get((r["open"]["desk"], r["open"]["key"]), len(order)))
        out.insert(0, {"title": "Needs you, the longest waiting first", "rows": groups["need"]})
    out[:0] = on_every_tab(host, tab if one else next(iter(host.workers), None))
    out += [*folded(workers, groups, one), *loose(workers)]
    orch = []
    for w in workers:
        orch += [ask] if (ask := asking(host, w)) else []
        if sid := w.store.data["orch"]["session"]:
            orch.append({"text": f"Open the {w.desk.orch_title}", "open": {**session(w, sid), "desk": w.desk.id}})
    if orch:
        out.append({"title": "Orchestrators", "rows": orch})
    if not one:
        drafts = [places.to(MANAGE, f"{x['title']}: {places.DESIGNS[x['state']]}", f"design.{x['n']}") for x in host.designing("waiting") or []]
        out = [*out, {"title": "Manage desks", "rows": [*drafts, places.to(MANAGE, "Add, remove or design a desk" if host.registry else "Choose your desks", MANAGE)]}]
    return out


def on_every_tab(host, did):
    """What holds every desk up, so every tab shows it: that aoe lists no session, and places.reads_wait without what is dim. The list
    cuts a long line, so it opens a desk, whose page has the reason too; did is that desk."""
    return [*places.none_listed(host, did),
            *({"rows": [{**r, "open": {"desk": did, "key": DESK}} for r in s["rows"] if r.get("style") != "dim"]} for s in places.reads_wait(host))]


def jobs(w, row):
    """The desk's jobs as the page's All has them: the title, and under it one status with its time.
    A message whose card is open is left to that card's row, which says so too."""
    shown = [x for x in w.progress(LEFT_ROWS)[0] if not x.get("open")]
    out = []
    for x in shown:
        since = f"asked {day(x['asked'])}" if x.get("asked") else age(x.get("at"))
        out += [{"text": " ".join(f"{'#%s ' % x['num'] if x['num'] else ''}{x['title']}".split()), "open": {"desk": w.desk.id, "key": x["key"]},
                 **({"note": f"{age(x['late'])} late"} if x.get("late") else {}), **({"live": True} if x.get("live") else {})},
                {"text": " · ".join(y for y in (state.clip(x["status"], 140), since) if y), "style": "dim", "indent": 4, "more": True}]
    more = row.get("left", 0) - sum("left" in x for x in shown)
    return [*out, *([{"text": f"+{more} left for now", "style": "dim", "open": {"desk": w.desk.id, "key": DESK}}] if more > 0 else [])]


def mark(r):
    return f"{r['desk']} {r['key']} {r['n']}"


def labelled(host):
    """The labels that more than one card has, and the one just answered."""
    rows = {x["name"]: str(x["n"]) for x in host.labels.counts()}
    p = host.labels.public()
    if p and p["left"]:
        rows[p["label"]] = " · ".join(x for x in (f"{p['left']} sent, not read yet", rows.get(p["label"])) if x)
    return [{"title": "Labels", "note": "open one to answer it at once", "rows": [
        {"text": name, "note": n, "open": {"desk": ALL, "key": LABEL + name}} for name, n in rows.items()]}] if rows else []


def label(key, rows, press):
    """The cards of a label, each to tick or open, and one answer for the ticked ones."""
    to = {"desk": ALL, "key": key}
    out = [{"rows": [{"text": key[len(LABEL):], "style": "title"}, {"text": f"{count(len(rows))}. A button answers the ticked cards that have it.", "style": "dim"}]}]
    for r in rows:
        there = " / ".join(r["buttons"]) or "takes your words, or open it"
        out[0]["rows"] += [{"text": named(r), "open": {"act": "tick", **to, "id": mark(r)}},
                           {"text": " · ".join(x for x in (r.get("ask"), there) if x), "indent": 4, "open": {"desk": r["desk"], "key": r["key"]}}]
    has = Counter(b for r in rows for b in r["buttons"])  # by how many cards have it; a card has the one it recommends first
    sends = [{"text": b or "Send the reply alone", "open": {"act": "press", **to, **({"button": b} if b else {}), "cards": [
        [r["desk"], r["key"], r["n"], named(r)] for r in rows if not b or b in r["buttons"]]}} for b in [*(b for b, _ in has.most_common()), None]]
    if rows:
        out.append({"title": "Your answer", "rows": [
            {"text": "Your reply", "open": {"act": "reply", **to, "title": "Your reply", "max": WORDS_MAX, "hint": "In your own words, to each ticked card."}}, *sends]})
    if press and press["left"]:
        out.append({"rows": [{"text": f"You answered: {press['what']}. {count(press['left'])} not read yet.", "style": "head"},
                             {"text": "[ Undo ]", "open": {"act": "undo", **to, "at": press["by"], "title": f"Take back the answer to {count(press['left'])}?"}}]})
    return out


def grouped(w, waits):
    """The desk's items, a row each, by their group."""
    out = {g: [] for g in state.GROUPS}
    live = {s.get("key") for s in w.store.data["sessions"].values()
            if s.get("lastStatus") == "Running" and w.session_is_live(s)}
    for it in state.ordered(w.store.items, w.store.data["orch"]["order"]):
        yours = message(it) if not (asks_note(it) or it.get("waits")) else None
        said = f"{yours['status']} · {age(yours['at'])}" if yours else line_row(w, it)
        aside = " · ".join(x for x in (said, answer_note(it)) if x)
        line = {"text": named(it), "open": {"desk": w.desk.id, "key": it["key"]}, **({"aside": aside} if aside else {})}
        g = state.group_of(it, w.desk)
        if g == "need":
            r = waits.get((w.desk.id, it["key"])) or {}
            line.update({"sub": r.get("ask") or "", **({"note": age(r["at"])} if r.get("at") else {})})
        else:
            line.update({"note": due_note(it)} if due_note(it) else {})
            if g == "done" and it.get("result"):
                line["aside"] = state.clip(" ".join(it["result"].split()), 140)
            if g in ("wait", "late") and it["key"] in live:
                line["live"] = True
        out[g].append(line)
    return out


def line_row(w, it):
    """The item's status line (state.status_line) beside its row: not the card's question and not "Answer sent",
    which the row has, nor a stage."""
    if it.get("state") in state.ENDED:
        return asks_note(it)
    said = state.status_line(it, w.store.data["sessions"])
    if said["of"] in ("card", "answer", "stage", "none"):
        return ""
    if said["of"] == "waits":
        return waits_row(it)
    since = age(said.get("at")) if said["of"] in ("session", "idle") else ""
    return f"{said['text']}, {since}" if since else said["text"]


def due_note(it):
    """An item's promise at the end of its row: how late it is, or its time."""
    d = it.get("due") or {}
    return f"{age(d['at'])} late" if d.get("late") else f"by {when(d['at'])}" if d else ""


def answer_note(it):
    """The item's last answer and when it was given, for its row; none for an ended item."""
    a = state.last_answer(it)
    if not a:
        return ""
    word = "Sending" if state.hold_ms(it) else "Sent" if it.get("state") == "answered" else "Answered"
    ago = age(a.get("at"))
    return f"{word} {ago} ago: {a['summary']}" if ago else f"{word}: {a['summary']}"


def waits_row(it):
    return f"{waits_note(it)}, {age(it['waits']['since'])}" if it.get("waits") else ""


def folded(workers, groups, one=False):
    """The groups but the first, each with whether its desks keep it open, and what was done today."""
    out, workers = [], list(workers)
    today = sum(len(w.progress()[1]) for w in workers)
    for g, label in state.GROUPS.items():
        if g == "need" or not groups[g]:
            continue
        dids = [*dict.fromkeys(r["open"]["desk"] for r in groups[g])]
        opens = [not w.store.data["listFolds"].get(g, g in FOLDED) for w in workers if w.desk.id in dids]
        group = {"name": g, "desks": dids, "open": all(opens)}
        note = f"{today} today, {len(groups[g])} in all" if g == "done" and today and not one else str(len(groups[g]))
        out.append({"title": label, "note": note, "rows": groups[g], "fold": True, "group": group})
    return out


def loose(workers):
    """The maintainer's open PRs that no item names (look.py), each with the desk that saw it."""
    prs = {(x["repo"], x["num"]): x["untrusted"]["title"] for w in workers for x in w.loose_prs()}
    rows = [{"text": f"{repo.split('/')[-1]}#{num} {title}", "open": {"url": f"https://github.com/{repo}/pull/{num}"}}
            for (repo, num), title in prs.items()]
    return [{"title": "Open PRs on no item", "note": str(len(rows)), "rows": rows}] if rows else []


def one_desk(host, w):
    """The desk alone: what waits on it, its groups, and to ask its orchestrator."""
    waits = {(r["desk"], r["key"]): r for r in host.waiting(whole=True)}
    groups = grouped(w, waits)
    return [{"title": "Needs you", "rows": groups["need"]}, *folded([w], groups), *loose([w]), *([{"title": "Orchestrator", "rows": [ask]}] if (ask := asking(host, w)) else [])]


def asking(host, w):
    """To ask a desk's orchestrator, once the desk is set up."""
    title = w.desk.orch_title
    if not w.setting_up():
        return {"text": f"Ask the {title}", "open": {"act": "ask", "desk": w.desk.id, "title": f"Ask the {title}", "max": WORDS_MAX,
                                                                "hint": WAITS.get(host.desk_row(w.desk.id).get("state"), "")}}


# one card ------------------------------------------------------------------------------------
def card_with_panes(w, it, href, n=None, key=None, tries=3):
    """The card and the item it was built from. The panes are read with the state lock given up, so the whole
    card (body, rows and form) must come from one revision: when the item or its card changes meanwhile, read
    again from the new revision, up to `tries` times; then show the card without panes instead of mixing two.
    All the attempts share one deadline (panes.DEADLINE): a retry does not get a new budget, and when the
    deadline has passed or too little time is left, the card is built from the latest stored item without panes."""
    until = time.monotonic() + panes.DEADLINE
    for attempt in range(tries):
        if attempt and until - time.monotonic() < panes.MIN_LEFT:
            break
        before = panes.revision(it)
        snap = panes.snapshot(w, it, until).get("panes") or {}
        cur = w.store.items.get(key) if key is not None and hasattr(w, "store") else it
        if cur is None:
            return None, None
        if cur is it and panes.revision(it) == before:
            return card(w, it, href, n, snap), it
        it = cur
    latest = w.store.items.get(key) if key is not None and hasattr(w, "store") else it
    if latest is None:
        return None, None
    return card(w, latest, href, n, {}), latest


def card(w, it, href, n=None, snap=None):
    """n: the closed card to go to, which may be older than those listed. snap: the panes already read."""
    f = state.full(it, w.store.data["sessions"], w.desk)
    c, page = f.get("card") or {}, {"page": href}
    stage = next((s[1] for s in w.desk.stages if s[0] == str(it.get("stage") or "").lower()), it.get("stage"))
    word = {"answered": "Sent", "dropped": "Dropped"}.get(it.get("state"), state.GROUPS[f["group"]])
    facts = [w.desk.name, stage, word if word != stage else None, f"Card {c['n']}" if c.get("n") else None, it.get("author")]
    top = [{"text": named(it), "style": "title"},
           {"text": " · ".join(str(x) for x in facts if x), "style": "dim"}]
    if it.get("asks"):  # the session's own words, as it wrote them: shown, never acted on
        asks = is_question(it["asks"])
        top.append({"text": f"{when(it['asks'].get('at'))} Its session {'asks' if asks else 'says'}: {it['asks']['text']}".strip(),
                    "style": "warn" if asks else "dim"})
    if f.get("due"):
        late = f"; {age(f['due']['at'])} late" if f["due"].get("late") else ""
        top.append({"text": f"{f['due']['what']} by {when(f['due']['at'])}{late}", "style": "warn" if late else "dim"})
    if f.get("waits"):
        top.append({"text": f"{waits_row(it)} so far", "style": "warn" if f["waits"].get("old") else "dim"})
    if f.get("watch"):
        top.append({"text": f["watch"]["todo"], "style": "warn" if stands_out(f["watch"]) else "dim"})
    said = f.get("line") or {}
    if said.get("of") in ("session", "idle"):  # the other facts have their own lines above
        since = age(said.get("at"))
        top.append({"text": f"{said['text']}, {since}" if since else said["text"], "style": "dim"})
    top += [{"text": u, "open": {"url": u}} for u in (f.get("url"), f.get("prUrl")) if web(u)]
    if it.get("result"):
        top += text_rows(it["result"])
    out = [{"rows": top}]
    more = (f.get("watch") or {}).get("more")
    if more:
        out.append({"title": "All about its PR" + "s" * (len(more) > 1), "fold": True, "rows": [{"text": x} for x in more]})
    if c:
        out += ask(w, it, c, page)
    elif it.get("answer"):
        out.append({"title": "You answered", "rows": answer_rows(it["answer"])})
    out.append({"rows": [about(w, it)]})
    ctx = f.get("context") or {}
    why = [*text_rows(ctx.get("about")), *({"text": f"From: {r['text']}"} if i == 0 else r for i, r in enumerate(text_rows(ctx.get("origin")))),
           *([{"text": ctx["originUrl"], "open": {"url": ctx["originUrl"]}}] if web(ctx.get("originUrl")) and ctx["originUrl"] not in (f.get("url"), f.get("prUrl")) else [])]
    out += [{"title": "Now", "rows": text_rows(ctx.get("now"))}, {"title": "About", "rows": why}]
    sessions = sorted(w.item_sessions(it), key=lambda s: not w.session_is_live(s))
    out.append({"title": "Sessions", "rows": [
        {"text": f"{s.get('title') or s['session']}" + (f": {s['lastStatus']}" if s.get("lastStatus") else "")
         + ("" if w.session_is_live(s) else " · archived"), "open": session(w, s["session"])}
        for s in sessions] + ([{"text": "Work session gone", "style": "dim"}] if it.get("sessionGone") else [])})
    if snap is None:
        snap = (panes.snapshot(w, it).get("panes") or {}) if isinstance(it, dict) else {}
    if d := snap.get("diff"):
        lines = d["text"].split("\n") if d.get("text") else []
        rows = [{"text": f"{d['branch']} against {d['base']}", "style": "dim"}]
        if not lines:
            rows.append({"text": f"No changes on {d['branch']} yet.", "style": "dim"})
        rows += [{"text": x, **({"style": {"+": "add", "-": "del"}[x[:1]]} if x[:1] in ("+", "-") else {})} for x in lines[:panes.VIEW_DIFF_LINES]]
        more = len(lines) - panes.VIEW_DIFF_LINES
        if more > 0:
            rows.append({"text": f"{more} more lines; the page shows a larger excerpt.", "style": "dim"})
        if d.get("note"):  # the backend cut the diff itself: keep its note beside the page's larger excerpt
            rows.append({"text": d["note"], "style": "dim"})
        out.append({"title": "Diff", "rows": rows})
    if t := snap.get("terminal"):
        lines = t["text"].split("\n") if t.get("text") else []
        if not lines:
            rows = [{"text": t.get("note") or "The terminal shows nothing yet.", "style": "dim"}]
        else:
            rows = [{"text": x} for x in lines[-panes.VIEW_TERM_LINES:]]
            if len(lines) > panes.VIEW_TERM_LINES:
                rows.append({"text": f"Showing the last {panes.VIEW_TERM_LINES} of {len(lines)} lines; all of it is on the page.", "style": "dim"})
        out.append({"title": "Terminal", "rows": rows})
    every = it.get("history") or []  # not f's, which cuts the answers to a line
    history = [h for i, h in enumerate(every) if i >= len(every) - state.HISTORY_SHOWN or n and h.get("n") == n]
    old = {h["n"]: h for h in history if h.get("n") is not None}
    news = [x for x in f["feed"] if x.get("text") and not recorded(x, old.get(x.get("card")))]
    out.append({"title": "Updates", "rows": [r for x in reversed(news) for r in update(x)]})
    out.append({"title": "Earlier cards", "note": str(len(history)), "fold": True,
                "rows": [r for h in reversed(history) for r in record(h)]})
    return [s for s in out if s["rows"]]


def stands_out(x):
    """CI fails, it conflicts, or a changes request that no push or post has followed (watchAttention in model.ts)."""
    asks = [m for m in x["moves"] if m["state"] == "CHANGES_REQUESTED" and not (m.get("you") or m.get("headMoved") or m.get("youPosted"))] \
        if "moves" in x else x.get("changes")
    return bool(x.get("ci") == "failure" or x.get("conflict") or asks)


def about(w, it):
    """A question about the card, or about the item's last one when none is open (askedAbout in model.ts)."""
    n = (it.get("card") or {}).get("n") or max((h["n"] for h in it.get("history") or [] if h.get("n")), default=None)
    title = f"Ask about this {'card' if it.get('card') else 'item' if n is None else 'item' + chr(39) + 's last card'}"
    return {"text": title, "open": {"act": "ask", "desk": w.desk.id, "key": it["key"], **({"card": n} if n else {}), "title": title, "max": WORDS_MAX,
                                    "hint": "The answer comes in the updates here" + ("; the card stays open." if it.get("card") and not it.get("answer") else ".")}}


def ask(w, it, c, page):
    """What the card says and asks, its drafted replies, what can be answered and its pictures."""
    first = [{"text": text, "style": "warn"} for k, text in (
        ("outdated", "The PR has new commits since this card."),
        ("rewritten", "The session changed or removed its drafts after this card. These are the old ones.")) if c.get(k)]
    shows = [r for m in (it.get("card") or {}).get("media") or [] for r in picture(w, it, m)]
    out = [{"title": "Pictures and video", "rows": shows}, {"rows": [*first, *text_rows(c.get("body"))]}]
    if c.get("why"):
        out.append({"rows": reason(c)})
    if c.get("diff"):
        out.append({"title": "Change", "rows": [*places.diff_rows(c["diff"]), {"text": "Not in use until you approve it. Any agent on this "
                    "machine can propose a change: approve only one you want.", "style": "dim"}]})
    answer = it.get("answer")
    given = {a["id"]: a for a in (answer or {}).get("answers") or []}

    def do(act, **kw):
        return {} if answer else {"open": {"act": act, "desk": w.desk.id, "key": it["key"], **kw}}
    for i, q in enumerate(c.get("questions") or [], 1):
        multi, got = {"multi": True} if q.get("multi") else {}, given.get(q["id"]) or {}
        rows = []
        for o in best_first(q["options"]):
            name = f"{o['label']}{' (recommended)' if o.get('rec') else ''}"
            rows.append({"text": f"{'✓' if o['label'] in got.get('picks', []) else ' '} {name}" if answer else name, "indent": 2,
                         **do("pick", q=q["id"], label=o["label"], **multi)})
            rows += [{**r, "style": "dim", "indent": 6 + r.get("indent", 0), "more": True} for r in text_rows(o.get("text"))]
        if not answer:
            rows.append({"text": OTHER, "indent": 2, **do("other", q=q["id"], title=f"{q['header']}: {q['text']}", max=WORDS_MAX,
                                                         hint="Your own answer. Empty it to take it back.", **multi)})
        out.append({"title": f"{i}. {q['header']}: {q['text']}", "note": "pick any" if q.get("multi") else "", "rows": rows})
    out.append({"title": "Drafts", "rows": [r for d in c.get("replies") or [] for r in draft(it, d, do)]})
    if answer:
        out.append({"rows": [{"text": answered(answer), "style": "head"}, *answer_rows(answer), {"text": "The orchestrator has not read it yet.", "style": "dim"},
                             {"text": "[ Undo ]", "open": {"act": "undo", "desk": w.desk.id, "key": it["key"], "at": answer["at"],
                                                           "title": f"Take your answer back? {named(it)}"}}]})
    else:
        sends = [{"text": f"[ {b['label']} ]{' (recommended)' if b.get('rec') else ''}", **do("send", button=b["label"], title=f"Send this answer? {named(it)}")}
                 for b in best_first(c.get("buttons") or [])]
        word = "Send the answer" if c.get("questions") else "Send the reply alone" if sends else "Send the reply"
        out.append({"title": "Your answer", "rows": [
            {"text": "Your reply", **do("reply", title="Your reply", send=f"Send this answer? {named(it)}", max=WORDS_MAX, hint="In your own words, beside an answer or instead of one.")},
            *sends, {"text": f"[ {word} ]", **do("send", title=f"Send this answer? {named(it)}")}]})
    return out


def picture(w, it, m):
    """A terminal shows no picture: what it is, and where its file is, to open or copy."""
    folder = w.card_dir(it)
    at = w.media_dir / m["kept"] if m.get("kept") else folder / m["file"] if folder else None
    secs = f"{round(m['secs'])} seconds" if isinstance(m.get("secs"), (int, float)) else ""
    try:
        size = f"{max(1, round(at.stat().st_size / 1024))} KB" if at else ""
    except OSError:
        at, size = None, "its file is gone"
    return [{"text": " · ".join(x for x in (m["file"].rsplit("/", 1)[-1], m.get("caption"), secs, size, m.get("why")) if x)},
            *([{"text": str(at), "style": "code", "indent": 2, "more": True}] if at else [])]


def best_first(options):
    return sorted(options, key=lambda o: not o.get("rec"))


def draft(it, d, do):
    """A drafted text as it will be posted, marks and all, under what it is, where it goes and what it answers; then what can be done with it."""
    where = [] if d.get("kind") else [f"PR #{d.get('pr')}", "review thread" if d.get("inReplyTo") else "comment on the PR"]
    if d.get("path"):
        where.append(d["path"] + (f":{d['line']}" if d.get("line") else ""))
    link = d.get("commentUrl") or (f"https://github.com/{it['repo']}/pull/{d['pr']}#discussion_r{d['inReplyTo']}"
                                   if d.get("inReplyTo") and it.get("repo") else "")
    acts = [] if not do("edit") else [
        {"text": f"Edit {part(d).lower()}", "indent": 2, **do("edit", i=d["i"], title=part(d), max=WORDS_MAX, hint="It is posted as you leave it.")},
        {"text": f"Skip {part(d).lower()}", "indent": 2, **do("skip", i=d["i"])}]
    return [{"text": " · ".join([part(d), *where]), "style": "head"},
            *([{"text": f"What it answers: {link}", "open": {"url": link}}] if web(link) else []),
            *({**r, "part": d["i"]} for r in raw(d.get("body"))), *acts]


def answered(a):
    return "You answered in the terminal:" if a.get("from") else "You answered:"


def answer_rows(a):
    """What was picked, a row each, and the maintainer's own words whole."""
    words = raw(a.get("text"))
    if words:
        words[0]["text"] = f"Your words: {words[0]['text']}"
    return [*({"text": x} for x in ([a["summary"]] if a.get("summary") else picked(a))), *words]


def recorded(x, h):
    """Whether a closed card's record already shows this line of the feed (updatesOf in model.ts)."""
    if x.get("ask") or x.get("re"):  # a question and its answer stay in the updates
        return False
    return bool(h) and (bool(h.get("answer")) if x.get("by") == "you" else any(r.get("at") == x.get("at") for r in h.get("reports") or []))


def update(x):
    you = "You asked: " if x.get("ask") else "You: " if x.get("by") == "you" else ""
    return [{"text": f"{when(x.get('at'))} {you}{r['text']}".strip()} if i == 0 else r for i, r in enumerate(text_rows(x["text"]))]


def reason(c):
    return [{"text": f"Why it recommends this: {c['why']}", "style": "dim"}] if c.get("why") else []


def record(h):
    out = [{"text": " · ".join(x for x in (f"Card {h.get('n')}", when(h.get("at")), CLOSED.get(h.get("closed"))) if x), "style": "head", "round": h.get("n")},
           *text_rows(h.get("body")), *reason(h)]
    out += [{"text": f"{q['header']}: {q['text']}"} for q in h.get("questions") or []]
    if h.get("answer"):
        out += [{"text": answered(h["answer"])}, *answer_rows(h["answer"])]
    for r in h.get("reports") or []:
        out += update(r)
    return [*out, {"text": ""}]
