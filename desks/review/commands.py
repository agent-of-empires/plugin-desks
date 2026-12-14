"""The Review desk's commands, beside the core's (desk_core/commands.py): its reads of the desk
(review.state), its cards (review.card.put from a review's draft, a merge card, a placement or an
answer to Send back), its review sessions (review.review.start, review.session.attach) and the
guarded writes a decision's steps run (review.post.*, review.merge, review.merge.admin,
review.runs.approve).

The core runs the decision path: a click records the decision (flow.record, with the texts the
card showed), review.decision.take turns it "working" and lists its steps, and each effect command
passes the core's checks (the decision asks for it, in its order, once; a dismissal only for a
ticked review) before the guard here re-checks GitHub and writes. With no note from the
maintainer the text posted is the text the card showed. Posting style is the desk
instructions', never code's."""
import json
import re
import shlex
import shutil
import time

from desk_core.config import REPO_RE
from desk_core.desk import Done, Refused, Retry
from desk_core.flow import CommandError
from desk_core.gh import GhError, short_reason
from desk_core import commands as core
from desk_core.commands import session_in_profile, session_lines, session_tool
from desk_core.orchestrator import clip, plain, start_options

from .brief import card_view
from .decisions import Decider, EVENTS
from .drafts import DraftError, followup, full_head, issue_card, pr_draft
from .facts import iso, login, merge_ready
from .guard import admin_reason, canon, picked_runs, shown_text
from .keys import card_key, kind_of, repo_of
from .media import asset_id
from .media import collect as media_collect
from .prompts import MEDIA_PICK

P = "review"


def num(v, what="num"):
    try:
        n = int(v)
    except (TypeError, ValueError):
        raise CommandError(f"{what} {v!r} is not a number") from None
    if n <= 0:
        raise CommandError(f"{what} must be positive")
    return n


def existing(w, p):
    key = str(p.get("key") or "")
    c = w.store.items.get(key)
    if not c:
        raise CommandError(f"no card {key!r}")
    return key, c


def settled(w, key, c, replace=False):
    """A card no command may change now: the maintainer decided it (queued or being carried out),
    or it is done. A done card takes only a new card in its place (replace: a new draft, or a
    merge card's new body)."""
    if key in w.deciding or c.get("state") in ("decided", "working"):
        raise CommandError(f"{key}: the maintainer decided it and the decision is {c.get('state')}; carry it out "
                           f"with the decision commands, or fail it with {P}.decision.fail; nothing changed")
    if c.get("state") == "done" and not replace:
        new = '"body"' if c.get("kind") == "merge" else '"draft"'
        raise CommandError(f"{key} is done: it takes no placement, note, media, answer or fail; send a new {new} "
                           "to write a new card in its place; nothing changed")


def past_of(c):
    """A done card's history for the new card in its place: its own (qa) and the finished
    decision, the maintainer's note and the desk's result verbatim (what was posted, at which
    head), with when."""
    d = c.get("decision") or {}
    rec = {"q": d.get("note") or "", "a": c.get("result") or "", "at": c.get("doneAt") or c.get("updatedAt"),
           "done": {k: d[k] for k in ("action", "head", "at") if d.get(k)}}
    return list(c.get("qa") or []) + [rec]


# ---- state ---------------------------------------------------------------------------------

HIDDEN = ("done", "closed")  # review.state lists them only when asked: a busy desk has many


def is_job(w, p):
    """The command is about one of the desk's job items (any work beside a review card: a key
    "j12", or a question card, which only a job item holds) rather than a review card."""
    key = str(p.get("key") or "")
    from . import JOB_KINDS
    return bool((w.store.items.get(key) or {}).get("job")) or (not key and p.get("kind") in JOB_KINDS)


def state(w, p):
    """The desk at a glance; cards done or closed only counted unless "states" asks for them;
    "key": one card in full, whatever its state. Job items come under "items"."""
    if is_job(w, p):
        return core.state(w, p)
    if p.get("key"):
        key, c = existing(w, p)
        out = {k: v for k, v in w.page_card(c).items() if k not in ("qa", "card")}
        return {"ok": True, "card": out, "placed": w.view["cards"].get(key) or {}, "body": body_state(w, key, c)}
    data, o = w.store.data, w.store.data["orch"]
    want = p.get("states")
    if want is not None and (not isinstance(want, list) or not all(isinstance(x, str) for x in want)):
        raise CommandError('states: a list of card states, such as ["done"]')
    cards, hidden, jobs = [], {}, []
    for c in sorted(data["items"].values(), key=lambda c: c.get("updatedAt") or ""):
        st = c.get("state") or "open"
        if c.get("job"):
            if (st in want) if want is not None else (st not in core.HIDDEN):
                jobs.append(core.item_line(w, c))
            continue
        if (st not in want) if want is not None else (st in HIDDEN):
            hidden[st] = hidden.get(st, 0) + 1
            continue
        v = w.view["cards"].get(c["key"]) or {}
        x = {"key": c["key"], "kind": c.get("kind"), "state": c.get("state") or "open", "section": w.section(c["key"]),
             "title": clip(c.get("title"), 80), "head": c.get("head7"), "session": c.get("session"),
             "rec": v.get("rec") or c.get("rec"), "verdict": c.get("verdict"),
             "headMoved": c.get("headMoved"), "note": v.get("note"),
             "revive": (c.get("closed") or {}).get("revive"),
             "closedSession": (c.get("closed") or {}).get("session"), "result": clip(c.get("result"), 160),
             "body": body_state(w, c["key"], c) if c.get("state") not in ("done", "closed") else None}
        cards.append({k: v for k, v in x.items() if v not in (None, "", [], False)})
    sessions = [{k: s[k] for k in ("id", "role", "repo", "kind", "num", "state", "card", "key", "awaitingRemoval",
                                    "archived", "snoozed", "profile", "tool", "purge") if s.get(k) not in (None, "", False)}
                for s in w.desk_sessions()]
    st = data.get("status") or {}
    return {
        "ok": True, "profile": w.cfg.get("profile") or "default", "maintainer": w.cfg["maintainer"],
        **({"setup": "needed: no desk instructions yet"} if w.setting_up() else {}),
        "paused": w.paused(), "projects": w.projects, "watch": w.watched(), "factCards": data.get("factCards") or {},
        "orchestrator": {"session": o["session"], "status": o["status"]},
        "order": o["order"], "skips": data["skips"],
        "cards": cards, **({"hidden": hidden} if hidden else {}), **({"items": jobs} if jobs else {}),
        "sessions": sessions, "byTool": w.by_tool(), "sessionsCounted": w.counted_sessions(),
        **({"sessionCap": w.session_cap()} if w.session_cap() is not None else {}),
        "purge": w.to_purge(), "disk": w.disk(),
        "pending": len(o["events"]) + len(o["notes"]),
        "github": {"lastPass": st.get("lastPass"), "reading": bool(st.get("reading")),
                   "readPending": [r for r in w.watched() if r not in w.read_repos] if st.get("reading") else [],
                   "quota": st.get("github"),
                   "readErrors": [e.get("repo") + ": " + str(e.get("reason")) for e in st.get("readErrors") or []]},
    }


def body_state(w, key, c):
    """Whether the orchestrator's body for a card is missing, current, or outdated (written for
    another head, draft, CI or state)."""
    v = w.view["cards"].get(key) or {}
    return "missing" if not v.get("body") else "current" if v.get("bodyFor") == w.card_sig(c) else "outdated"


# ---- reviews -------------------------------------------------------------------------------

SETTING_UP = ("the desk is not set up yet: ask the maintainer how they want it to work, as your brief says, "
              f"and save their instructions with {P}.instructions.put first")


def review_start(w, p):
    if w.setting_up():
        raise CommandError(SETTING_UP)
    kind = p.get("kind") or "pr"
    st = {"repo": str(p.get("repo") or ""), "kind": kind, "num": num(p.get("num")),
          "focus": clip(str(p.get("focus") or "").strip(), 1000), "replace": p.get("replace") is True,
          "style": clip(str(p.get("style") or "").strip(), 4000)}
    opts, bad = start_options(p)
    if bad:
        raise CommandError("; ".join(bad))
    return w.start_one({**st, **opts})


# ---- cards ---------------------------------------------------------------------------------

def item_of(p):
    """(repo, card kind, num) from key, or from repo, kind and num."""
    if p.get("key"):
        key = str(p["key"])
        kind, repo = kind_of(key), repo_of(key)
        m = re.search(r"(\d+)$", key)
        if kind not in ("pr", "issue", "stale") or not m:
            raise CommandError(f"{key!r} is not a PR, stale or issue card key (owner/repo#17, #s17, #i17)")
        return repo, kind, int(m.group(1))
    kind = p.get("kind") or "pr"
    if kind not in ("pr", "issue", "stale"):
        raise CommandError("kind is pr, issue or stale")
    return str(p.get("repo") or ""), kind, num(p.get("num"))


def put_card(w, p):
    """Write or fix a card. With a "draft" (the review's result file: the keys of the brief) it
    creates or replaces the card; without one it places an existing card (section, note, body,
    rec). A card with its reviewer (the maintainer's Send back) takes the answer instead. Kind
    merge (key owner/repo#m<N>) writes a merge card from the merge facts and its "body"; "offer"
    on a PR card offers Approve and queue."""
    if is_job(w, p):
        return core.put_card(w, p)
    from . import JOB_KINDS
    if p.get("kind") in JOB_KINDS:
        raise CommandError(f"{p.get('key')} is a review card: a {p['kind']} card goes on a job item (send no key to make one)")
    if kind_of(p.get("key")) == "merge" or p.get("kind") == "merge":
        return put_merge(w, p)
    out = put_pr_or_issue(w, p)
    if "offer" in p and out.get("ok") and "back" not in out:
        warn = offer(w, out["card"], p["offer"])
        if warn:
            out["warnings"] = (out.get("warnings") or []) + [warn]
        else:
            out["offer"] = w.store.items[out["card"]].get("offer") or []
    return out


def context(w, key, c, p, writing):
    """The card's context: the orchestrator's "about" and "now" (kept from the card before when not
    sent); its origin is the PR's or issue's author and link unless the orchestrator says otherwise.
    A card written with no "about" is refused (the shape guard the core has)."""
    ctx = core.context_of(p)
    kept = {k: (c or {})[k] for k in ("about", "origin", "originUrl", "now") if (c or {}).get(k)}
    if writing and not (ctx.get("about") or kept.get("about")):
        raise CommandError(
            f"{key} has no about: write what the PR or issue is and why it matters, 2 to 4 sentences, as \"about\" "
            "(and \"now\": where the review stands) with this card.put, so the card can be answered from the page "
            "alone; nothing changed")
    return {**kept, **ctx}


def origin(c, kind):
    who = f"@{c['author']}" if c.get("author") else "someone"
    return {"origin": f"{'Filed' if kind == 'issue' else 'Opened'} by {who}", "originUrl": c.get("url")}


def put_pr_or_issue(w, p):
    repo, kind, n = item_of(p)
    key = card_key(repo, kind, n)
    c = w.store.items.get(key)
    ctx = context(w, key, c, p, isinstance(p.get("draft"), dict) and "answer" not in p and "decline" not in p
                  and not (c and c.get("state") == "with_reviewer"))
    if c:
        settled(w, key, c, replace=isinstance(p.get("draft"), dict) and "answer" not in p and "decline" not in p)
        if c.get("state") == "with_reviewer":
            return answer(w, key, c, p)
        if "answer" in p or "decline" in p:
            raise CommandError(f"{key} waits on no answer (it is {c.get('state') or 'open'}); nothing changed")
        if c.get("state") == "closed" and not isinstance(p.get("draft"), dict):
            raise CommandError(f"{key}: its review session closed; it stays set aside until the maintainer brings "
                               "it back or a new review writes it")
    view, problems = card_view(key, p, kind, need_section=False)
    if view is None or problems:
        raise CommandError("; ".join(problems))
    if not isinstance(p.get("draft"), dict):
        if not c:
            raise CommandError(f"no card {key}; send a \"draft\" to write one")
        warnings = []
        if "media" in p:
            warnings = set_media(w, key, c, p["media"], c.get("session"))
            show_media(w, key)
        place(w, key, c, view)
        c.update(ctx)
        c["updatedAt"] = w.stamp()
        return {"ok": True, "card": key, **({"warnings": warnings} if warnings else {})}
    try:
        raw = w.lookup(repo, "issue" if kind == "issue" else "pr", n)
    except w.LookupFailed as e:
        raise CommandError(str(e)) from None
    card, warnings = build(w, repo, kind, n, p["draft"], raw)
    done = c if c and c.get("state") == "done" else None
    # a done card's new card starts clean: only its history and its old session (to retire) carry
    sid = session_of(w, p, None if done else c, repo, kind, n)
    old = {"qa": past_of(done), "session": done.get("session")} if done else c or {}
    card.update({
        "key": key, "repo": repo, "title": clip(raw.get("title") or old.get("title") or f"#{n}", 300),
        "author": clip(login(raw) or old.get("author") or "", 100),
        "url": raw.get("html_url") or f"https://github.com/{repo}/{'issues' if kind == 'issue' else 'pull'}/{n}",
        "state": card.get("state") or "open", "decision": None, "qa": list(old.get("qa") or []),
        "asOf": card.get("asOf") or iso(w.now()), "createdAt": old.get("createdAt") or iso(w.now()),
        "updatedAt": w.stamp(), **({"session": sid} if sid else {}),
    })
    for k in ("checks", "waitOn", "stack"):
        if old.get(k) and old.get("head") == card.get("head"):
            card[k] = old[k]
    card.update({**origin(card, kind), **ctx})
    if kind == "pr":
        w.review_blockers(card, repo, n, card["author"])
    if kind == "issue":
        card["opened"] = raw.get("created_at")
    prev = w.store.data["sessions"].get(old.get("session") or "")
    if prev and prev["session"] != sid:
        prev["state"] = "replaced"
    if sid and sid in w.store.data["sessions"]:
        w.store.data["sessions"][sid].update({"card": key, "key": key, "state": "carded"})
    # the review's pick of the media that show the change; the orchestrator's "media" wins
    picked = p["media"] if "media" in p else p["draft"].get("media") or []
    if "media" not in p and not isinstance(picked, list):
        warnings.append("media: the review's results gave no list; the card shows none")
        picked = []
    warnings += set_media(w, key, card, picked, sid)
    w.store.items[key] = card
    if "section" not in view and not card.get("headMoved") and not (w.view["cards"].get(key) or {}).get("section"):
        view["section"] = "needs_you"
    place(w, key, card, view)
    show_media(w, key)
    out = {"ok": True, "card": key, "head": card.get("head"), "session": sid}
    if warnings:
        out["warnings"] = warnings
    return out


def item_media(w, repo, kind, n, sid):
    """The item's own media, people's only: the index its review session got, else read now
    (no downloads)."""
    idx = w.aoe_dir / "artifacts" / sid / "media" / "index.json" if sid else None
    if idx is not None and idx.is_file():
        try:
            rows = json.loads(idx.read_text())
            if isinstance(rows, list):
                return [r for r in rows if isinstance(r, dict) and r.get("id")]
        except (OSError, ValueError):
            pass
    try:
        return media_collect(w.media_sources(repo, "issue" if kind == "issue" else "pr", n))
    except GhError as e:
        raise CommandError(f"media: GitHub did not answer ({short_reason(e)}); send it again") from None


def set_media(w, key, c, wanted, sid):
    """The card's media: at most MEDIA_PICK of the item's own screenshots and videos, each with
    a one-line caption, in the order given. A list of URLs keeps the captions they had; [] shows
    none. Returns warnings for what it dropped."""
    if not isinstance(wanted, list):
        raise CommandError('media: a list of {"url", "caption"} (or of URLs) from the item\'s own media; [] for none')
    if not wanted:
        c.pop("media", None)
        return []
    old = {m.get("id"): m for m in c.get("media") or []}
    rows = {r["id"]: r for r in item_media(w, c.get("repo") or "", c.get("kind"), c.get("num"), sid)}
    picks, warnings, seen = [], [], set()
    for x in wanted:
        url = x if isinstance(x, str) else (x.get("url") if isinstance(x, dict) else None)
        aid = asset_id(str(url)) if url else None
        r = rows.get(aid)
        if not r:
            warnings.append(f"media: {str(url)[:120]} is not one of the item's own images or videos; left out")
            continue
        if aid in seen:
            continue
        seen.add(aid)
        caption = x.get("caption") if isinstance(x, dict) else (old.get(aid) or {}).get("caption")
        picks.append({"id": aid, "url": r.get("url") or r.get("link") or str(url), "kind": r.get("kind") or "image",
                      **({"by": r["by"]} if r.get("by") else {}), **({"where": r["where"]} if r.get("where") else {}),
                      **({"caption": clip(plain(str(caption).strip()), 200)} if caption and str(caption).strip() else {})})
    if len(picks) > MEDIA_PICK:
        warnings.append(f"media: at most {MEDIA_PICK}; kept the first {MEDIA_PICK}")
        picks = picks[:MEDIA_PICK]
    if picks:
        c["media"] = picks
    else:
        c.pop("media", None)
    return warnings


def show_media(w, key):
    """The page's media follow a new pick at once when the card is open."""
    if w.store.data.get("focus") == key and key in w.store.items:
        w.want_media(key)


def merge_item(p):
    """(repo, num) of a merge card from key (owner/repo#m17) or repo and num."""
    if p.get("key"):
        m = re.match(r"^(.+)#m(\d+)$", str(p["key"]))
        if not m:
            raise CommandError(f"{p['key']!r} is not a merge card key (owner/repo#m17)")
        return m.group(1), int(m.group(2))
    return str(p.get("repo") or ""), num(p.get("num"))


def put_merge(w, p):
    """A merge card for an open PR of a watched repository, with the orchestrator's body; the
    facts (approvals, checks, base, merge queue) are read now. Whose PRs get one is the desk
    instructions' call. Without "body" it places an existing merge card."""
    repo, n = merge_item(p)
    if not REPO_RE.match(repo):
        raise CommandError("repo: owner/repo")
    match = [r for r in w.watched() if r.lower() == repo.lower()]
    if not match:
        raise CommandError(f"{repo} is not watched; merge cards are for open PRs of the watched repositories")
    repo = match[0]
    key = card_key(repo, "merge", n)
    c = w.store.items.get(key)
    body = p.get("body") if isinstance(p.get("body"), str) else ((p.get("draft") or {}).get("body")
                                                                 if isinstance(p.get("draft"), dict) else None)
    if c:
        settled(w, key, c, replace=bool((body or "").strip()))
    ctx = context(w, key, c, p, bool((body or "").strip()))
    view, problems = card_view(key, {**{k: v for k, v in p.items() if k in ("section", "note", "rec")},
                                     **({"body": body} if body else {})}, "merge", need_section=False)
    if view is None or problems:
        raise CommandError("; ".join(problems))
    if not (body or "").strip():
        if not c:
            raise CommandError(f"no card {key}; send \"body\": what the maintainer reads before he merges")
        place(w, key, c, view)
        c.update(ctx)
        c["updatedAt"] = w.stamp()
        return {"ok": True, "card": key}
    try:
        f = merge_ready(w.gh, repo, n, w.cfg["maintainer"])
    except GhError as e:
        raise CommandError(f"GitHub did not answer: {short_reason(e)}") from None
    if f.get("state") != "open":
        raise CommandError(f"{repo}#{n} is not an open pull request; no merge card")
    adm = admin_of(p)
    if not f["ready"] and not adm:
        raise CommandError(f"{repo}#{n} cannot merge now: {'; '.join(f['missing'])}; no merge card "
                           f"({P}.merge.ready shows the facts; an admin merge needs \"admin\": {{\"why\", \"bypasses\"}})")
    if adm:
        hard = [m for m in f["missing"] if m.startswith(("it is a draft", "changes requested", "a merge conflict",
                                                         "it is not open"))]
        if hard:
            raise CommandError(f"{repo}#{n}: an admin merge does not go past {'; '.join(hard)}; no merge card")
    card = {
        "key": key, "kind": "merge", "repo": repo, "num": str(n), "title": clip(f["title"] or f"#{n}", 300),
        "author": clip(f["author"], 100), "url": f["url"] or f"https://github.com/{repo}/pull/{n}",
        "head": f["head"], "head7": f["head7"], "rec": "merge", "approved": f["approved"],
        "dismissed": f["dismissed"], "checks": {k: f["checks"][k] for k in ("state", "failing", "pending", "required")},
        "base": f["base"], "queue": f["queue"], "methods": f["methods"], "state": "open", "decision": None,
        "asOf": iso(w.now()), "createdAt": (c or {}).get("createdAt") or iso(w.now()), "updatedAt": w.stamp(),
        "ready": f["ready"], "missing": f["missing"],
        **({"admin": adm, "offer": ["merge_admin"]} if adm else {}),
        **({"qa": past_of(c)} if c and c.get("state") == "done" else {}),
    }
    if not f["ready"]:
        card["rec"] = "merge_admin"
    card.update({**origin(card, "pr"), **ctx})
    w.store.items[key] = card
    if "section" not in view and not (w.view["cards"].get(key) or {}).get("section"):
        view["section"] = "needs_you"
    place(w, key, card, view)
    return {"ok": True, "card": key, "head": f["head"], "queue": f["queue"]}


def admin_of(p):
    """The admin merge the orchestrator offers on a merge card: why it is needed and which rule
    it bypasses, both said, or None. A malformed one is refused."""
    a = p.get("admin")
    if a is None:
        return None
    if not isinstance(a, dict):
        raise CommandError('admin: {"why": why an admin merge is needed, "bypasses": the rule it goes past}')
    why, by = (clip(plain(str(a.get(k) or "").strip()), 300) for k in ("why", "bypasses"))
    if not why or not by:
        raise CommandError('admin: say "why" an admin merge is needed and which rule it "bypasses"; no merge card')
    return {"why": why, "bypasses": by}


def offer(w, key, wanted):
    """Approve and queue on a PR card, only while the maintainer's approval is the one thing its
    merge misses. [] takes it back. Returns why not, or None."""
    c = w.store.items.get(key) or {}
    if not isinstance(wanted, list) or any(x != "approve_queue" for x in wanted):
        return 'offer: a list, ["approve_queue"] or []; nothing offered'
    if not wanted:
        c.pop("offer", None)
        return None
    if c.get("kind") != "pr":
        return "offer: Approve and queue is for PR review cards; nothing offered"
    if c.get("headMoved") or c.get("noDraft") or c.get("state") not in ("open", "failed"):
        return "offer: the card cannot post as it is; nothing offered"
    if w.written_for(c) != "approve":
        return "offer: the draft is not an approval; nothing offered"
    try:
        f = merge_ready(w.gh, c["repo"], c["num"], w.cfg["maintainer"])
    except GhError as e:
        return f"offer: GitHub did not answer ({short_reason(e)}); nothing offered"
    if f.get("head") != c.get("head"):
        return "offer: the PR has moved past the card's head; nothing offered"
    if not f["approvalLast"]:
        return ("offer: the maintainer's approval is not the one thing missing (" + ("; ".join(f["missing"]) or
                "it merges without it") + "); nothing offered")
    c.update({"offer": ["approve_queue"], "queue": f["queue"], "base": f["base"], "updatedAt": w.stamp()})
    return None


def answer(w, key, c, p):
    """The answer to the maintainer's Send back, which went to the orchestrator as a followup
    event: the card goes back to the top of his Needs you, marked revised or answered."""
    d = c.get("decision") or {}
    rewrite = d.get("rewrite")
    src = {**(p.get("draft") if isinstance(p.get("draft"), dict) else {}),
           **({"answer": p["answer"]} if p.get("answer") else {}), **({"body": p["decline"]} if p.get("decline") else {})}
    try:
        fu = followup(src, rewrite)
    except DraftError as e:
        raise CommandError(f"{key} waits on the answer to the maintainer's note: {e}; send "
                           '{"key", "answer": "<plain and short>", "draft": {"body", "inline", "recNote", "rec", "verdict"}}'
                           + (f" with the body written as {rewrite}" if rewrite else "")) from None
    if fu.get("inline") and c.get("kind") == "pr":
        check_inline(w, c.get("repo") or "", c["num"], c.get("head") or "", fu["inline"])
    if rewrite == "decline":
        c["declineDraft"] = fu.pop("body")
    c.update({k: v for k, v in fu.items() if k in ("rec", "recNote", "body", "inline")})
    if fu.get("verdict"):
        c.update({"verdict": fu["verdict"], "draftVerdict": fu["verdict"]})
    if rewrite:
        c["draftFor"] = rewrite
    elif "body" in fu or fu.get("verdict"):
        c.pop("draftFor", None)
    q = (f"Rewrite as {rewrite.replace('_', ' ')}" + (f": {d['reason']}" if d.get("reason") else "")) if rewrite \
        else d.get("reason") or ""
    t = iso(w.now())
    c["qa"] = (c.get("qa") or []) + [{"q": q, "a": fu.get("answer") or "Revised the draft.", "at": t}]
    revised = bool(rewrite or "body" in fu or fu.get("verdict"))
    c.update({"state": "open", "decision": None, "result": None, "updatedAt": w.stamp(),
              "back": {"kind": "revised" if revised else "answered", "at": t}})
    o = w.store.data["orch"]
    o["order"] = [key] + [k for k in o["order"] if k != key]
    return {"ok": True, "card": key, "back": c["back"]["kind"]}


def place(w, key, c, view):
    w.place(key, view)
    if view.get("body"):
        w.view["cards"][key]["bodyFor"] = w.card_sig(c)


def build(w, repo, kind, n, draft, raw):
    """The card's posting content from the review's draft, held to what posting needs: a head
    that is a commit of the PR, a verdict and recommendation the page can post, text to post,
    and inline comments on lines of the PR's diff."""
    d = dict(draft)
    if kind == "issue":
        try:
            return issue_card(d, n), []
        except DraftError as e:
            raise CommandError(f"draft: {e}") from None
    d.setdefault("kind", "stale" if kind == "stale" else "pr_review")
    if (d["kind"] == "stale") != (kind == "stale"):
        raise CommandError(f"draft kind {d['kind']!r} does not fit a {kind} card")
    live = (raw.get("head") or {}).get("sha") or ""
    heads = [live]
    for more in (False, True):
        if more:
            heads += pr_commits(w, repo, n)
        try:
            d["head"] = full_head(d.get("head"), heads)
            if d["head"] in heads:
                break
            if more:
                raise DraftError(f"head {d['head']} is not a commit of {repo}#{n}")
        except DraftError as e:
            if more:
                raise CommandError(f"draft: {e}; the PR's head is {live}") from None
    try:
        card = pr_draft(d, n, heads)
    except DraftError as e:
        raise CommandError(f"draft: {e}") from None
    if kind == "pr" and not card.get("body") and card.get("rec") not in ("decline", "dismiss_stale"):
        raise CommandError("draft: body is empty; a review posts its body")
    sent = d.get("inline") if isinstance(d.get("inline"), list) else []
    warnings = [f"inline: {len(sent) - len(card.get('inline') or [])} of {len(sent)} dropped; each needs "
                "path, line (a number above 0) and text"] if len(sent) > len(card.get("inline") or []) else []
    if card["head"] != live:
        card.update({"headMoved": True, "movedTo": live[:7], "state": "failed",
                     "result": f"New commits: the PR is at {live[:7]}, and the draft reviewed {card['head'][:7]}."})
        return card, warnings + [f"the draft reviews {card['head'][:7]}, the PR is at {live[:7]}: the card shows it can't post"]
    if card.get("inline"):
        check_inline(w, repo, n, live, card["inline"])
    return card, warnings


def check_inline(w, repo, n, head, inline):
    lines = w.diff_lines_at(repo, n, head)
    bad = [{"path": x["path"], "line": x["line"],
            "why": "file not in the diff" if x["path"] not in lines else "line not in the diff"}
           for x in inline if x["line"] not in lines.get(x["path"], ())]
    if bad:
        raise CommandError("inline comments on lines outside the PR's diff at its head; GitHub refuses those, so "
                           "move them into the body or onto changed lines; nothing written", notInDiff=bad)


def pr_commits(w, repo, n):
    try:
        return [x.get("sha") for x in w.gh.get_all(f"repos/{repo}/pulls/{n}/commits", etag=False) if x.get("sha")]
    except GhError as e:
        raise CommandError(f"GitHub could not list {repo}#{n}'s commits: {short_reason(e)}") from None


def session_of(w, p, c, repo, kind, n):
    """The card's review session: the one named, none (null), else the newest attached session
    of the item still without a card, else the card's own."""
    sessions = w.store.data["sessions"]
    if "session" in p:
        sid = p["session"]
        if sid in (None, "", False):
            return None
        sid = str(sid)
        ws = sessions.get(sid)
        if not ws:
            raise CommandError(f"the desk does not track session {sid}; attach it first ({P}.session.attach)")
        if ws.get("repo") != repo or str(ws.get("num")) != str(n) or (ws["kind"] == "issue") != (kind == "issue"):
            raise CommandError(f"session {sid} reviews {ws.get('repo')}#{ws.get('num')}, not this card's item")
        return sid
    fresh = [x for x in sessions.values() if x["state"] == "running" and x.get("repo") == repo
             and str(x.get("num")) == str(n) and (x["kind"] == "issue") == (kind == "issue")]
    if fresh:
        return max(fresh, key=lambda x: x.get("created") or "")["session"]
    return (c or {}).get("session")


def drop(w, p):
    if is_job(w, p):
        return core.drop_card(w, p)
    key, c = existing(w, p)
    if key in w.deciding or c.get("state") in ("decided", "working"):
        raise CommandError(f"{key}: the maintainer decided it; carry the decision out or fail it first")
    w.forget(key)
    return {"ok": True, "dropped": key}


def fail(w, p):
    key, c = existing(w, p)
    settled(w, key, c)
    why = clip(str(p.get("why") or "").strip(), 300)
    if not why:
        raise CommandError("why: say in one line why the card fails")
    c.update({"state": "failed", "noDraft": True, "result": why, "updatedAt": w.stamp()})
    c.pop("closed", None)
    ws = w.store.data["sessions"].get(c.get("session") or "")
    if ws and ws["state"] == "running":
        ws["state"] = "carded"
    return {"ok": True, "card": key, "state": "failed"}


def revive(w, p):
    key, c = existing(w, p)
    if c.get("state") != "closed":
        raise CommandError(f"{key} has a review session; nothing to revive")
    if p.get("failed"):
        w.renew(c, "Its review session could not be restored: " + clip(str(p["failed"]).strip(), 300))
        return {"ok": True, "card": key, "revive": "failed", "note": "a review_again event asks you for a new review"}
    return w.revive(c, "orchestrator")


# ---- sessions ------------------------------------------------------------------------------

def attach(w, p):
    """Track a session the orchestrator started (aoe add) as the review of one item: the desk
    tells the orchestrator when it goes Idle, Waiting, Stopped or Error, and the item's card
    links to it. With no PR or issue number, any session it takes on for a job item (the core's
    attach)."""
    if is_job(w, p) or p.get("num") in (None, ""):
        return core.attach(w, p)
    sid = str(p.get("session") or "")
    kind = p.get("kind") or "pr"
    repo, n = str(p.get("repo") or ""), num(p.get("num"))
    if kind not in ("pr", "issue"):
        raise CommandError("kind is pr or issue")
    if not sid:
        raise CommandError("session: the aoe session id")
    if sid == w.store.data["orch"]["session"]:
        raise CommandError("that is your own session")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", sid):
        raise CommandError(f"{sid!r} is not an aoe session id")
    role = str(p.get("role") or "review").strip()
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,23}", role):
        raise CommandError("role: a short name for the session's job (review, the default; second-review, ...)")
    sessions = w.store.data["sessions"]
    if sid not in sessions:
        profile, row = session_in_profile(w, sid, p)
        tool = session_tool(row, p)
    ws = sessions.get(sid)
    if ws:
        if ws.get("repo") == repo and str(ws.get("num")) == str(n):
            return {"ok": True, "session": sid, "state": ws["state"], "card": ws.get("card"), "note": "already tracked"}
        raise CommandError(f"session {sid} already reviews {ws.get('repo')}#{ws.get('num')}")
    try:
        raw = w.lookup(repo, kind, n)
    except w.LookupFailed as e:
        raise CommandError(str(e)) from None
    i = w.review_item(repo, kind, n, "", raw)
    ws = sessions[sid] = w.worker_record(i, sid, row.get("title") or "")
    ws.update({"role": role, "sandbox": p.get("sandbox") is True, **({"tool": tool} if tool else {}),
               **({"profile": profile} if profile else {})})
    try:
        handed = hand_brief(w, sid, p) if p.get("brief") else {}
    except CommandError:
        sessions.pop(sid, None)
        raise
    if handed:
        ws["results"] = handed["results"]["json"]
    elif isinstance(p.get("results"), str) and p["results"]:
        ws["results"] = clip(p["results"], 500)
    c = w.store.items.get(card_key(repo, kind, n))
    if c and not c.get("session") and c.get("state") not in ("done", "closed"):
        c.update({"session": sid, "updatedAt": w.stamp()})
        c.pop("sessionClosed", None)  # a new review session holds it now
        ws.update({"card": c["key"], "key": c["key"], "state": "carded"})
    others = [x["session"] for x in sessions.values() if x["session"] != sid and x.get("repo") == repo
              and str(x.get("num")) == str(n) and x["state"] in ("running", "carded")]
    return {"ok": True, "session": sid, "state": ws["state"], "card": ws.get("card"), "head": i.get("head"),
            "role": role, "tool": tool, **session_lines(w, sid, None), **handed,
            **({"alongside": others} if others else {})}


def hand_brief(w, sid, p):
    """Put the plan's brief in the session's aoe artifact folder, the one host folder outside
    every checkout that a sandboxed session also sees (as /aoe/artifacts): nothing goes into the
    repository or its .git."""
    slug = str(p["brief"])
    src = w.store.path.parent / "briefs" / f"{slug}.md"
    if not re.fullmatch(r"[a-z0-9._-]{1,120}", slug) or not src.is_file():
        raise CommandError(f"no brief {slug!r}: send the \"brief\" from the plan {P}.review.start gave")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", sid):
        raise CommandError(f"{sid!r} is not an aoe session id")
    d = w.aoe_dir / "artifacts" / sid
    media = src.parent / f"{slug}-media"
    try:
        d.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, d / "brief.md")
        if media.is_dir():  # the files the brief lists, moved: they are big
            shutil.rmtree(d / "media", ignore_errors=True)
            shutil.move(str(media), str(d / "media"))
    except OSError as e:
        raise CommandError(f"could not put the brief in {d}: {e}") from None
    inside = "/aoe/artifacts" if p.get("sandbox") is True else str(d)
    say = f"Read {inside}/brief.md and do what it says; write your result files in {inside}."
    return {**session_lines(w, sid, say), "results": {"json": str(d / f"{slug}.json"), "md": str(d / f"{slug}.md")}}


def forget(w, p):
    sid = str(p.get("session") or "")
    o = w.store.data["orch"]
    if not sid:
        raise CommandError("session: the aoe session id")
    if sid == o["session"]:
        raise CommandError("that is your own session")
    sessions, trash = w.store.data["sessions"], w.store.data["trashed"]
    cards = [k for k, c in w.store.items.items() if c.get("session") == sid and c.get("state") != "done"]
    known = sid in sessions or sid in o["old"] or cards or sid in trash
    review = sid in sessions or sid in trash
    row = w.session_row(sid) if review else {}
    trashed = bool(row and row.get("trashed"))  # removed without --purge: still counts until purged
    w.gone(sid, "in aoe's trash" if trashed else "forgotten by the orchestrator", trashed=trashed)
    o["old"] = [x for x in o["old"] if x != sid]
    if not known:
        return {"ok": True, "session": sid, "note": "the desk did not track it"}
    out = {"ok": True, "session": sid, "cards": cards}
    if trashed:
        out["purge"] = w.purge_cmd(sid)
        out["warning"] = (f"it is in aoe's trash, where its container still holds the disk and it still counts "
                          f"toward the session cap: run {w.purge_cmd(sid)}")
    if cards:
        out["note"] = ("its cards stay as they are; one with no usable draft is marked and waits for a new review "
                       "(review_again) if it still matters")
    return out


# ---- GitHub --------------------------------------------------------------------------------

def github_read(w, p):
    if w.setting_up():
        raise CommandError(SETTING_UP)
    if p.get("num") is None:
        if w.paused():
            raise CommandError("the desk is paused; the maintainer resumes it")
        w.queue_read()
        return {"ok": True, "queued": True,
                "note": "the read of every watched repository starts now; its facts come in your next refresh turn"}
    kind = p.get("kind") or "pr"
    repo, n = str(p.get("repo") or ""), num(p.get("num"))
    if kind not in ("pr", "issue"):
        raise CommandError("kind is pr or issue")
    try:
        raw = w.read_one(repo, kind, n)
    except w.LookupFailed as e:
        raise CommandError(str(e), cards=[k for k, c in w.store.items.items() if c.get("repo") == repo
                                          and str(c.get("num")) == str(n)]) from None
    item = {"repo": repo, "kind": kind, "num": n, "state": raw.get("state"), "title": raw.get("title"),
            "author": login(raw), "updated": raw.get("updated_at"), "labels": [x.get("name") for x in raw.get("labels") or []]}
    if kind == "pr":
        item.update({"head": (raw.get("head") or {}).get("sha"), "base": (raw.get("base") or {}).get("ref"),
                     "draft": bool(raw.get("draft")),
                     "requested": [u.get("login") for u in raw.get("requested_reviewers") or []],
                     "teams": [t.get("slug") for t in raw.get("requested_teams") or []]})
    cards = {k: {"state": c.get("state"), "head": c.get("head7"), "headMoved": c.get("headMoved")}
             for k, c in w.store.items.items() if c.get("repo") == repo and str(c.get("num")) == str(n)}
    return {"ok": True, "item": item, "cards": cards}


def merge_ready_cmd(w, p):
    """The merge facts of one PR, read now, so the orchestrator does not work them out itself."""
    if p.get("key"):
        repo, n = merge_item(p) if kind_of(p["key"]) == "merge" else item_of({"key": p["key"]})[::2]
    else:
        repo, n = str(p.get("repo") or ""), num(p.get("num"))
    if not REPO_RE.match(repo):
        raise CommandError("repo: owner/repo, and num; or key")
    try:
        f = merge_ready(w.gh, repo, n, w.cfg["maintainer"])
    except GhError as e:
        raise CommandError(f"GitHub did not answer: {short_reason(e)}") from None
    return {"ok": True, **f}


# ---- the decision's effects ------------------------------------------------------------------
# Each runs after the core's checks (flow.deciding). A refusal (decisions.Refused, HeadMoved,
# Gone) fails the decision with its words; GitHub not answering is a Retry.

def decider(w, c):
    def sleep(s):
        with w.lock.released():
            (getattr(w, "sleep", None) or time.sleep)(s)
    return Decider(w.gh, c.get("repo") or "", sleep)


def guarded(run):
    try:
        return run()
    except GhError as e:
        raise Retry(f"GitHub refused it: {short_reason(e)}. A retry never posts a text twice") from None


def post_review(w, c, d, p, dry):
    shown = d.get("shown") or {}
    body = str(shown_text(d, "body", p.get("body"), shown.get("body")) or "").strip()
    inline = shown_text(d, "inline", p.get("inline"), shown.get("inline") or [])
    inline = [{"path": a, "line": b, "text": t} for a, b, t in canon(inline)]
    if not body:
        raise CommandError("body: the review is empty; nothing posted")
    if canon(inline) != canon(shown.get("inline") or []) and inline:
        check_inline(w, c.get("repo") or "", c["num"], c["head"], inline)
    over = [e["who"] for e in d.get("effects") or [] if e.get("effect") == "dismiss" and e.get("ok")]
    changed = body != str(shown.get("body") or "").strip() or canon(inline) != canon(shown.get("inline") or [])
    line = guarded(lambda: decider(w, c).review(c, d["action"], body, inline, dry, over))
    return Done(line, text=body, changed=changed)


def post_dismiss(w, c, d, p, dry):
    who = str(p["_who"])
    entry = next((x for x in c.get("stale") or [] if x.get("login") == who), None)
    if not entry:
        raise CommandError(f"the card has no stale review of {who}")
    shown = ((d.get("shown") or {}).get("dismiss") or {}).get(who) or entry.get("message")
    message = str(shown_text(d, "message", p.get("message"), shown) or "").strip()
    if not message:
        raise CommandError("message: a dismissal needs its message")
    try:
        line = guarded(lambda: decider(w, c).dismiss(c, entry, message, dry))
    except Refused as e:
        if hasattr(e, "head"):
            raise
        raise Refused(f"Dismissal of {who} refused: {e}") from None
    return Done(line, text=message, changed=message != str(shown or "").strip())


def post_comment(w, c, d, p, dry):
    shown = (d.get("shown") or {}).get("body")
    body = str(shown_text(d, "body", p.get("body"), shown) or "").strip()
    if not body:
        raise CommandError("body: the comment is empty; nothing posted")
    line = guarded(lambda: decider(w, c).comment(c, d["action"], body, w.cfg["maintainer"], dry))
    return Done(line, text=body, changed=body != str(shown or "").strip())


def post_close(w, c, d, p, dry):
    if any(e.get("effect") == "comment" and e.get("ok") is False for e in d.get("effects") or []):
        raise CommandError("the comment did not post; nothing to close after it")
    return Done(guarded(lambda: decider(w, c).close(c, d["action"], dry)))


def merge(w, c, d, p, dry):
    """Only a merge or Approve and queue decision merges: the core's plan check refuses an
    approve, and anything else."""
    settle = 3 if d.get("action") == "approve_queue" else 0
    return Done(guarded(lambda: decider(w, c).merge(c, dry, settle)))


def merge_admin(w, c, d, p, dry):
    """Only an Admin merge decision: the card's reason and the rule it bypasses, as the
    maintainer saw them, go with it; without them nothing merges."""
    why, bypasses = admin_reason(d)
    return Done(guarded(lambda: decider(w, c).merge_admin(c, why, bypasses, dry)))


def runs_approve(w, c, d, p, dry):
    """The runs of the ticked fork PRs. A refusal leaves the decision as it is (nothing was
    approved), to run again or fail."""
    try:
        picked = picked_runs(d, p.get("picks"))
        shown = {str(i["num"]): i for i in (d.get("shown") or {}).get("items") or []}
        card = {**c, "items": [shown.get(x) or i for x in picked for i in c.get("items") or [] if str(i["num"]) == x]}
        return Done(guarded(lambda: "\n".join(decider(w, c).approve_runs(card, picked, dry))))
    except Refused as e:
        if hasattr(e, "head"):
            raise
        raise CommandError(str(e)) from None
