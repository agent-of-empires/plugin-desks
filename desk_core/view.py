"""What the terminal program shows (desk_terminal/), from `desks.view {desk?, key?}`: the list across the desks, or one
card whole. Looking changes no state, and not which card is open on the page. Every word, group and order is
decided here; the program draws what it gets and knows no desk.

{ok, head, page, sections: [{title?, note?, fold?, rows: [{text, style?, indent?, sub?, aside?, more?, live?, part?, open?}]}], form?}. `head` is the
count of what waits, the same words in both views: the manifest's rule for the row's Waiting reads it. `page` is the same thing
on the dashboard. `sub` is what a card that waits asks, only on those; `aside` what the item's session said it stopped for. `style` is title, head, dim, code, warn, add or del.
`more`: the row goes with the one above. `fold`: the rows start hidden. `open` is what Enter does: {desk, key} a card, or with the
key "instructions" a change to the desk's instructions that waits; {url} an address, {page} a place on the dashboard, {session,
profile?} an aoe session; or {act, desk, key?, ...}, a part of what the maintainer sends with `desks.act` (Host.act): the program
marks it, or asks for the words (`title`, `hint`, `max`), and sends it after a confirm.

  pick {q, label, multi?}    an option; its mark is the program's
  other {q, multi?}          the question's own answer, in words
  reply {}                   words beside the answer, or instead of one
  edit, skip {i}             a drafted text; `part` on its rows is the same i, so that the program shows the changed one
  send {button?}             the answer with all of that, or a button of the card
  undo {}                    takes the answer back
  ask {card?}                a question about the item, or with no key to the desk

`form` is what the open card takes: {card: its number, questions: [{id, header, labels}], drafts: [{i, name, body}]}."""
from datetime import datetime

from . import rules, slots, state
from .card import OTHER, REPLY_BODY_MAX, REPLY_MAX, REVIEW_TEXT_MAX, part, picked
from .state import asks_note
from .plain import raw, web
from .plain import rows as text_rows
from .times import ts
from .worker import ASK_MAX

STATES = {"off": "Off", "held": "Not started", "setup": "Not set up", "paused": "Paused", "stopped": "Stopped",
          "waits": "Its session shows a prompt"}
FOLDED = ("waiting", "queued", "park", "done")
CI = {"success": "CI passing", "failure": "CI failing", "approval": "CI awaiting approval", "cancelled": "CI cancelled", "pending": "CI running"}
ACTS = {"answer", "undo", "ask"}  # the page's actions that the terminal has too
OTHER_MAX = 1000
# why a question to a desk waits (ASK_WAITS in model.ts)
WAITS = {"paused": "The desk is paused: your question waits until you resume it.",
         "stopped": "Its orchestrator stopped: your question waits until you retry it.",
         "waits": "Its orchestrator shows a prompt in its session: your question waits until you answer that."}
INSTRUCTIONS = "instructions"  # the page's own name for the view, never an item's key
PROPOSED = "A change to the desk instructions waits for your approval"
CLOSED = {"replaced": "replaced by the next card", "withdrawn": "withdrawn", "ended": "the item ended", "set aside": "set aside"}


def view(host, params):
    p = params if isinstance(params, dict) else {}
    need = host.front()["desks"]["need"]
    w = host.workers.get(p.get("desk")) if isinstance(p.get("desk"), str) else None
    page, more = slots.PAGE, {}
    if p.get("key") is None:
        sections = listed(host)
    elif w and p["key"] == INSTRUCTIONS:
        page = f"{slots.PAGE}?link={w.desk.id}.{INSTRUCTIONS}"
        sections = proposal(w, page)
    elif w and isinstance(p["key"], str) and p["key"] in w.store.items:
        page = slots.link(w.desk, p["key"])
        sections = card(w, w.store.items[p["key"]], page)
        more = form(w.store.items[p["key"]])
    else:
        sections = [{"rows": [{"text": "This item is not there any more."}]}]
    return {"ok": True, "head": slots.need_text(need), "page": page, "sections": [s for s in sections if s.get("title") or s["rows"]], **more}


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
    orch = [r for w in host.workers.values() for r in orchestrator(host, w)]
    return [*out, {"title": "Orchestrators", "rows": orch}] if orch else out


def orchestrator(host, w):
    """A desk's orchestrator: to ask, once the desk is set up, and its session."""
    sid, title = w.store.data["orch"]["session"], w.desk.orch_title
    if not w.setting_up():
        yield {"text": f"Ask the {title}", "open": {"act": "ask", "desk": w.desk.id, "title": f"Ask the {title}", "max": ASK_MAX, "hint": " ".join(
            ["The answer comes back as a card on this desk.", *filter(None, [WAITS.get(host.desk_row(w.desk.id).get("state"))])])}}
    if sid:
        yield {"text": f"{title}: open its session", "open": session(w, sid)}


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
        out += ask(w, it, c, page)
    elif it.get("answer"):
        out.append({"title": "You answered", "rows": answer_rows(it["answer"])})
    out.append({"rows": [about(w, it)]})
    ctx = f.get("context") or {}
    why = [*text_rows(ctx.get("about")), *({"text": f"From: {r['text']}"} if i == 0 else r for i, r in enumerate(text_rows(ctx.get("origin")))),
           *([{"text": ctx["originUrl"], "open": {"url": ctx["originUrl"]}}] if web(ctx.get("originUrl")) else [])]
    out += [{"title": "Now", "rows": text_rows(ctx.get("now"))}, {"title": "About", "rows": why}]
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


def about(w, it):
    """A question about the card, or about the item's last one when none is open (askedAbout in model.ts)."""
    n = (it.get("card") or {}).get("n") or max((h["n"] for h in it.get("history") or [] if h.get("n")), default=None)
    title = f"Ask about this {'card' if it.get('card') else 'item' if n is None else 'item' + chr(39) + 's last card'}"
    return {"text": title, "open": {"act": "ask", "desk": w.desk.id, "key": it["key"], **({"card": n} if n else {}), "title": title, "max": ASK_MAX,
                                    "hint": "The answer comes in the updates here" + ("; the card stays open." if it.get("card") and not it.get("answer") else ".")}}


def ask(w, it, c, page):
    """What the card says and asks, its drafted replies, what can be answered and its pictures."""
    first = [{"text": "The PR has new commits since this card.", "style": "warn"}] if c.get("outdated") else []
    out = [{"rows": [*first, *text_rows(c.get("body"))]}]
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
            rows.append({"text": OTHER, "indent": 2, **do("other", q=q["id"], title=f"{q['header']}: {q['text']}", max=OTHER_MAX,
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
            {"text": "Your reply", **do("reply", title="Your reply", send=f"Send this answer? {named(it)}", max=REPLY_MAX, hint="In your own words, beside an answer or instead of one.")},
            *sends, {"text": f"[ {word} ]", **do("send", title=f"Send this answer? {named(it)}")}]})
    if it["card"].get("media"):
        out.append({"title": "Pictures and video", "rows": [
            {"text": " · ".join(x for x in (m["file"].rsplit("/", 1)[-1], m.get("caption")) if x), "open": page} for m in it["card"]["media"]]})
    return out


def best_first(options):
    return sorted(options, key=lambda o: not o.get("rec"))


def draft(it, d, do):
    """A drafted text as it will be posted, marks and all, under what it is, where it goes and what it answers; then what can be done with it."""
    where = [] if d.get("kind") else [f"PR #{d.get('pr')}", "review thread" if d.get("inReplyTo") else "comment on the PR"]
    if d.get("path"):
        where.append(d["path"] + (f":{d['line']}" if d.get("line") else ""))
    link = d.get("commentUrl") or (f"https://github.com/{it['repo']}/pull/{d['pr']}#discussion_r{d['inReplyTo']}"
                                   if d.get("inReplyTo") and it.get("repo") else "")
    most = REVIEW_TEXT_MAX if d.get("kind") == "review" else REPLY_BODY_MAX
    acts = [] if not do("edit") else [
        {"text": f"Edit {part(d).lower()}", "indent": 2, **do("edit", i=d["i"], title=part(d), max=most, hint="It is posted as you leave it.")},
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


def record(h):
    out = [{"text": " · ".join(x for x in (f"Card {h.get('n')}", when(h.get("at")), CLOSED.get(h.get("closed"))) if x), "style": "head"},
           *text_rows(h.get("body"))]
    out += [{"text": f"{q['header']}: {q['text']}"} for q in h.get("questions") or []]
    if h.get("answer"):
        out += [{"text": answered(h["answer"])}, *answer_rows(h["answer"])]
    for r in h.get("reports") or []:
        out += update(r)
    return [*out, {"text": ""}]
