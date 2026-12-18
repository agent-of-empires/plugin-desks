"""What the terminal program shows (desk_terminal/), from `desks.view {desk?, key?}`: the list across the desks, or one
card whole. Read only: it changes no state, and not which card is open on the page. Every word, group and order is
decided here; the program draws what it gets and knows no desk.

{ok, head, page, sections: [{title?, note?, fold?, rows: [{text, style?, indent?, sub?, aside?, more?, live?, open?}]}]}. `head` is the
count of what waits, the same words in both views: the manifest's rule for the row's Waiting reads it. `page` is the same thing
on the dashboard. `sub` is what a card that waits asks, only on those; `aside` what the item's session said it stopped for. `style` is title, head, dim, code, warn, add, del or answer
(one to pick, on the page). `more`: the row goes with the one above. `open` is what Enter does: {desk, key} a card, or with the
key "instructions" a change to the desk's instructions that waits; {url} an address, {page} a place on the dashboard, {session,
profile?} an aoe session. `fold`: the rows start hidden. A waiting change is approved only on the page: a key here is a key any
agent can type through tmux."""
from datetime import datetime

from . import rules, slots, state
from .state import asks_note
from .card import part, picked
from .plain import raw, web
from .plain import rows as text_rows
from .times import ts

STATES = {"off": "Off", "held": "Not started", "setup": "Not set up", "paused": "Paused", "stopped": "Stopped",
          "waits": "Its session shows a prompt"}
FOLDED = ("waiting", "queued", "park", "done")
CI = {"success": "CI passing", "failure": "CI failing", "approval": "CI awaiting approval", "cancelled": "CI cancelled", "pending": "CI running"}
INSTRUCTIONS = "instructions"  # the page's own name for the view, never an item's key
PROPOSED = "A change to the desk instructions waits for your approval"
CLOSED = {"replaced": "replaced by the next card", "withdrawn": "withdrawn", "ended": "the item ended", "set aside": "set aside"}


def view(host, params):
    p = params if isinstance(params, dict) else {}
    need = host.front()["desks"]["need"]
    w = host.workers.get(p.get("desk")) if isinstance(p.get("desk"), str) else None
    page = slots.PAGE
    if p.get("key") is None:
        sections = listed(host)
    elif w and p["key"] == INSTRUCTIONS:
        page = f"{slots.PAGE}?link={w.desk.id}.{INSTRUCTIONS}"
        sections = proposal(w, page)
    elif w and isinstance(p["key"], str) and p["key"] in w.store.items:
        page = slots.link(w.desk, p["key"])
        sections = card(w, w.store.items[p["key"]], page)
    else:
        sections = [{"rows": [{"text": "This item is not there any more."}]}]
    return {"ok": True, "head": slots.need_text(need), "page": page, "sections": [s for s in sections if s.get("title") or s["rows"]]}


def named(it):
    """The item's issue or PR as the page names it (refOf in model.ts) and its title. Its key is an internal id, shown
    only for an item with neither."""
    ref = f"{str(it.get('repo') or '').split('/')[-1]}#{it['num']}" if it.get("num") else ""
    return " ".join(x for x in (ref, it.get("title")) if x) or it["key"]


def when(iso):
    try:
        at = ts(iso).astimezone()
    except (ValueError, TypeError, AttributeError):
        return ""
    return at.strftime("%H:%M" if at.date() == datetime.now().astimezone().date() else "%b %d %H:%M")


# the list ------------------------------------------------------------------------------------
def listed(host):
    out, groups = [], {g: [] for g in state.GROUPS}
    asks = {}
    for r in host.waiting():
        asks[r["desk"], r["key"]] = r.get("ask")
    for did in host.registry:
        row, w = host.desk_row(did), host.workers.get(did)
        rows = [{"text": row["why"], "style": "warn"}] if row.get("why") else []
        if w and w.store.data.get("proposed"):
            rows.append({"text": PROPOSED, "style": "warn", "open": {"desk": did, "key": INSTRUCTIONS}})
        if w:
            which = f"{w.desk.title.removesuffix(' desk')} · " if len(host.workers) > 1 else ""
            live = {s.get("key") for s in w.store.data["sessions"].values() if s.get("lastStatus") == "Running"}
            for it in state.ordered(w.store.items, w.store.data["orch"]["order"]):
                line = {"text": named(it), "open": {"desk": did, "key": it["key"]}, **({"aside": asks_note(it)} if it.get("asks") else {})}
                g = state.group_of(it, w.desk)
                if g == "need":
                    rows.append({**line, "sub": asks.get((did, it["key"])) or ""})
                else:
                    groups[g].append({**line, "text": which + line["text"], **({"live": True} if g == "wait" and it["key"] in live else {})})
        out.append({"title": row["title"], "rows": rows,
                    "note": STATES.get(row.get("state")) or slots.need_text(row.get("need", 0))})
    drafts = host.designing("waiting") or []
    if drafts or not host.registry:
        out.append({"title": "New desks", "rows": [
            {"text": x["title"], "open": {"page": f"{slots.PAGE}?link=manage"}}
            for x in drafts or [{"title": "Choose your desks on the Desks page"}]]})
    out += [{"title": label, "note": str(len(groups[g])), "rows": groups[g], **({"fold": True} if g in FOLDED else {})}
            for g, label in state.GROUPS.items() if groups[g]]
    orch = [{"text": w.desk.orch_title, "open": session(w, sid)}
            for w in host.workers.values() if (sid := w.store.data["orch"]["session"])]
    return [*out, {"title": "Sessions", "rows": orch}] if orch else out


def session(w, sid):
    profile = w.profile_of(sid)
    return {"session": sid, **({"profile": profile} if profile else {})}


def proposal(w, href):
    """A change a desk command proposed, as the page's Instructions view shows it, and where to approve it."""
    prop = w.store.data.get("proposed")
    if not prop:
        return [{"rows": [{"text": "No change to the desk instructions waits."},
                          {"text": "The instructions on the Desks page", "open": {"page": href}}]}]
    d = rules.diff(w.instructions(), prop["text"])
    change = [diff_row(l) for l in rules.clip_diff(d).split("\n")] if d.strip() else [{"text": "No change to the text.", "style": "dim"}]
    act = ("Approve or discard it on the Desks page" if rules.whole(d) else
           "Too long to show whole, so it can't be approved: discard it on the Desks page")
    return [{"rows": [{"text": PROPOSED, "style": "title"},
                      {"text": f"{w.desk.title} · Proposed {when(prop['at'])}, not in use yet", "style": "dim"},
                      {"text": f"{prop.get('why') or 'No reason given.'} A desk command sent it, which any agent on this machine can run: "
                               "approve only a change you asked for."}]},
            {"title": "Change", "rows": change},
            {"rows": [{"text": act, "open": {"page": href}},
                      {"text": "Only a signed-in click on the page approves it, not a key here.", "style": "dim"}]}]


def diff_row(line):
    if line.startswith("@@"):
        return {"text": "⋯", "style": "dim"}
    style = {"+": "add", "-": "del"}.get(line[:1])
    return {"text": line, **({"style": style} if style else {})}


# one card ------------------------------------------------------------------------------------
def card(w, it, href):
    f = state.full(it, w.store.data["sessions"], w.desk)
    c, page = f.get("card") or {}, {"page": href}
    stage = next((s[1] for s in w.desk.stages if s[0] == str(it.get("stage") or "").lower()), it.get("stage"))
    word = {"answered": "Sent", "dropped": "Dropped"}.get(it.get("state"), state.GROUPS[f["group"]])
    facts = [w.desk.title, stage, word if word != stage else None, f"Card {c['n']}" if c.get("n") else None, it.get("author")]
    top = [{"text": named(it), "style": "title"},
           {"text": " · ".join(str(x) for x in facts if x), "style": "dim"}]
    if it.get("asks"):  # the session's own words, as it wrote them: shown, never acted on
        top.append({"text": f"{when(it['asks'].get('at'))} Its session asks: {it['asks']['text']}".strip(), "style": "warn"})
    if f.get("watch"):
        top.append(watch_row(f["watch"]))
    top += [{"text": u, "open": {"url": u}} for u in (f.get("url"), f.get("prUrl")) if web(u)]
    if it.get("result"):
        top += text_rows(it["result"])
    out = [{"rows": top}]
    if c:
        out += ask(it, c, f.get("answer"), page)
    elif it.get("answer"):
        out.append({"title": "You answered", "rows": answer_rows(it["answer"])})
    ctx = f.get("context") or {}
    about = [*text_rows(ctx.get("about")), *({"text": f"From: {r['text']}"} if i == 0 else r for i, r in enumerate(text_rows(ctx.get("origin")))),
             *([{"text": ctx["originUrl"], "open": {"url": ctx["originUrl"]}}] if web(ctx.get("originUrl")) else [])]
    out += [{"title": "Now", "rows": text_rows(ctx.get("now"))}, {"title": "About", "rows": about}]
    out.append({"title": "Sessions", "rows": [
        {"text": f"{s.get('title') or s['session']}" + (f": {s['lastStatus']}" if s.get("lastStatus") else ""), "open": session(w, s["session"])}
        for s in w.item_sessions(it)]})
    history = (it.get("history") or [])[-state.HISTORY_SHOWN:]  # not f's, which cuts the answers to a line
    old = {h["n"]: h for h in history if h.get("n") is not None}
    news = [x for x in f["feed"] if x.get("text") and not recorded(x, old.get(x.get("card")))]
    out.append({"title": "Updates", "rows": [r for x in reversed(news) for r in update(x)]})
    out.append({"title": "Earlier cards", "note": str(len(history)), "fold": True,
                "rows": [r for h in reversed(history) for r in record(h)]})
    return [s for s in out if s["rows"]]


def watch_row(x):
    """The PR in a line, as the page words it (watchLine in model.ts)."""
    parts = [f"PR #{x['pr']}: {x['state']}", x["state"] == "open" and CI.get(x.get("ci")),
             x.get("approved") and f"{x['approved']} approval{'s' * (x['approved'] != 1)}",
             x.get("next") or (x.get("changes") and f"{x['changes']} change request{'s' * (x['changes'] != 1)}")]
    return {"text": " · ".join(p for p in parts if p), "style": "warn" if stands_out(x) else "dim"}


def stands_out(x):
    """CI fails, it conflicts, or a changes request that no push or post has followed (watchAttention in model.ts)."""
    asks = [m for m in x["moves"] if m["state"] == "CHANGES_REQUESTED" and not (m.get("you") or m.get("headMoved") or m.get("youPosted"))] \
        if "moves" in x else x.get("changes")
    return bool(x.get("ci") == "failure" or x.get("conflict") or asks)


def ask(it, c, answer, page):
    """What the card says and asks, its drafted replies and its pictures."""
    first = [{"text": "The PR has new commits since this card.", "style": "warn"}] if c.get("outdated") else []
    out = [{"rows": [*first, *text_rows(c.get("body"))]}]
    pick = {"open": {**page, "answer": True}, "style": "answer"}  # the terminal only reads: the page is where it is picked
    for i, q in enumerate(c.get("questions") or [], 1):
        mark = "[ ]" if q.get("multi") else "( )"
        rows = []
        for o in [*best_first(q["options"]), {"label": "Other"}]:
            rows.append({"text": f"{mark} {o['label']}{' (recommended)' if o.get('rec') else ''}", "indent": 2, **pick})
            rows += [{**r, "style": "dim", "indent": 6 + r.get("indent", 0), "more": True} for r in text_rows(o.get("text"))]
        out.append({"title": f"{i}. {q['header']}: {q['text']}", "note": "pick any" if q.get("multi") else "", "rows": rows})
    out.append({"title": "Drafts", "rows": [r for d in c.get("replies") or [] for r in draft(it, d)]})
    buttons = [{"text": f"[ {b['label']} ]{' (recommended)' if b.get('rec') else ''}", **pick} for b in best_first(c.get("buttons") or [])]
    if answer:
        buttons += [{"text": "You answered:", "style": "head"}, *answer_rows(answer)]
    out.append({"rows": [*buttons, {"text": "Undo it on the Desks page" if answer else "Answer on the Desks page: b opens it, or shows its address", "open": page}]})
    if it["card"].get("media"):
        out.append({"title": "Pictures and video", "rows": [
            {"text": " · ".join(x for x in (m["file"].rsplit("/", 1)[-1], m.get("caption")) if x), "open": page} for m in it["card"]["media"]]})
    return out


def best_first(options):
    return sorted(options, key=lambda o: not o.get("rec"))


def draft(it, d):
    """A drafted text as it will be posted, marks and all, under what it is, where it goes and what it answers."""
    where = [] if d.get("kind") else [f"PR #{d.get('pr')}", "review thread" if d.get("inReplyTo") else "comment on the PR"]
    if d.get("path"):
        where.append(d["path"] + (f":{d['line']}" if d.get("line") else ""))
    link = d.get("commentUrl") or (f"https://github.com/{it['repo']}/pull/{d['pr']}#discussion_r{d['inReplyTo']}"
                                   if d.get("inReplyTo") and it.get("repo") else "")
    return [{"text": " · ".join([part(d), *where]), "style": "head"},
            *([{"text": f"What it answers: {link}", "open": {"url": link}}] if web(link) else []), *raw(d.get("body"))]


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


def record(h):
    out = [{"text": " · ".join(x for x in (f"Card {h.get('n')}", when(h.get("at")), CLOSED.get(h.get("closed"))) if x), "style": "head"},
           *text_rows(h.get("body"))]
    out += [{"text": f"{q['header']}: {q['text']}"} for q in h.get("questions") or []]
    if h.get("answer"):
        out += [{"text": "You answered:"}, *answer_rows(h["answer"])]
    for r in h.get("reports") or []:
        out += update(r)
    return [*out, {"text": ""}]
