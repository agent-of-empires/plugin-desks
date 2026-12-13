"""Commands the orchestrator runs from its shell, answered at once in JSON. They are how it reads
the desk (brief, events, state) and changes it (cards, view, sessions, instructions):
`aoe [-p <profile>] plugin call dev.njbrake.review-desk <name> --params '<json>'`.

aoe sends each as the worker's `provider.<name>` request (manifest [[provider_calls]]). A
refusal is a result with ok false and the reason, since aoe drops the text of an error reply.
Only the decision commands write to GitHub, and only what the maintainer decided on the page: a
click records a decision on its card ("decided"); the orchestrator takes it (desk.decision.take,
"working") and carries it out with one guarded command per effect (desk.post.review,
desk.post.dismiss, desk.post.comment, desk.post.close, desk.merge, desk.merge.admin,
desk.runs.approve), each of which re-checks GitHub, refuses anything the decision did not ask for
(guard.py), and writes its result to the card. With no note from the maintainer the text posted
is the text the card showed. Posting style is the desk instructions', never code's.
"""
import json
import re
import shlex
import shutil

from .config import REPO_RE
from .decisions import Decider, Gone, HeadMoved, Refused
from .drafts import DraftError, followup, full_head, issue_card, pr_draft
from .facts import iso, login, merge_ready
from .gh import GhError, short_reason
from . import guard
from .guard import EFFECT_COMMAND, admin_reason, canon, picked_runs, plan_of, shown_text
from .media import asset_id
from .media import collect as media_collect
from .prompts import MEDIA_PICK
from .rpc import log
from .keys import card_key, kind_of, repo_of
from .orchestrator import (MEMORY_LIMIT, WORDS, brief_text, card_view, clip, instructions_entry, plain,
                           start_options, words)

# name -> timeout_ms in the manifest; aoe allows at most 60 s
COMMANDS = {
    "desk.brief": 10000,
    "desk.events": 10000,
    "desk.state": 10000,
    "desk.view.set": 10000,
    "desk.review.start": 60000,
    "desk.card.put": 60000,
    "desk.card.drop": 10000,
    "desk.card.fail": 10000,
    "desk.card.revive": 30000,
    "desk.session.attach": 30000,
    "desk.session.forget": 10000,
    "desk.github.read": 60000,
    "desk.instructions.put": 10000,
    "desk.decision.take": 10000,
    "desk.decision.fail": 10000,
    "desk.post.review": 60000,
    "desk.post.dismiss": 60000,
    "desk.post.comment": 60000,
    "desk.post.close": 60000,
    "desk.merge": 60000,
    "desk.merge.admin": 60000,
    "desk.merge.ready": 30000,
    "desk.runs.approve": 60000,
}


class CommandError(Exception):
    def __init__(self, msg, **extra):
        super().__init__(msg)
        self.extra = extra


def run(w, name, p):
    try:
        return HANDLERS[name](w, p)
    except CommandError as e:
        return {"ok": False, "error": str(e), **e.extra}
    except guard.Refused as e:
        return {"ok": False, "error": str(e)}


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
    c = w.store.cards.get(key)
    if not c:
        raise CommandError(f"no card {key!r}")
    return key, c


def settled(w, key, c, replace=False):
    """A card no command may change now: the maintainer decided it (queued or being carried out),
    or it is done. A done card takes only a new card in its place (replace: a new draft, or a
    merge card's new body)."""
    if key in w.deciding or c.get("state") in ("decided", "working"):
        raise CommandError(f"{key}: the maintainer decided it and the decision is {c.get('state')}; carry it out "
                           "with the decision commands, or fail it with desk.decision.fail; nothing changed")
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

HIDDEN = ("done", "closed")  # desk.state lists them only when asked: a busy desk has many


def state(w, p):
    """The desk at a glance; cards done or closed only counted unless "states" asks for them;
    "key": one card in full, whatever its state."""
    if p.get("key"):
        key, c = existing(w, p)
        out = {k: v for k, v in w.page_card(c).items() if k not in ("qa",)}
        return {"ok": True, "card": out, "placed": w.store.data["orch"]["view"]["cards"].get(key) or {},
                "body": body_state(w, key, c)}
    data, o = w.store.data, w.store.data["orch"]
    want = p.get("states")
    if want is not None and (not isinstance(want, list) or not all(isinstance(x, str) for x in want)):
        raise CommandError('states: a list of card states, such as ["done"]')
    cards, hidden = [], {}
    for c in sorted(data["cards"].values(), key=lambda c: c.get("updatedAt") or ""):
        st = c.get("state") or "open"
        if (st not in want) if want is not None else (st in HIDDEN):
            hidden[st] = hidden.get(st, 0) + 1
            continue
        v = o["view"]["cards"].get(c["key"]) or {}
        x = {"key": c["key"], "kind": c.get("kind"), "state": c.get("state") or "open", "section": w.section(c["key"]),
             "title": clip(c.get("title"), 80), "head": c.get("head7"), "session": c.get("session"),
             "rec": v.get("rec") or c.get("rec"), "verdict": c.get("verdict"),
             "headMoved": c.get("headMoved"), "note": v.get("note"),
             "revive": (c.get("closed") or {}).get("revive"),
             "closedSession": (c.get("closed") or {}).get("session"), "result": clip(c.get("result"), 160),
             "body": body_state(w, c["key"], c) if c.get("state") not in ("done", "closed") else None}
        cards.append({k: v for k, v in x.items() if v not in (None, "", [], False)})
    sessions = [{k: s[k] for k in ("id", "role", "repo", "kind", "num", "state", "card", "awaitingRemoval",
                                    "archived", "snoozed") if s.get(k) not in (None, "", False)}
                for s in w.desk_sessions()]
    st = data.get("status") or {}
    return {
        "ok": True, "profile": w.cfg.get("profile") or "default", "maintainer": w.cfg["maintainer"],
        **({"setup": "needed: no desk instructions yet"} if w.setting_up() else {}),
        "paused": w.paused(), "projects": w.projects, "watch": w.watched(), "factCards": data.get("factCards") or {},
        "orchestrator": {"session": o["session"], "status": o["status"]},
        "order": o["view"]["order"], "skips": o["view"]["skips"],
        "cards": cards, **({"hidden": hidden} if hidden else {}),
        "sessions": sessions, "sessionsCounted": w.counted_sessions(),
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
    v = w.store.data["orch"]["view"]["cards"].get(key) or {}
    return "missing" if not v.get("body") else "current" if v.get("bodyFor") == w.card_sig(c) else "outdated"


def brief(w, p):
    """The orchestrator's brief, written to a file: it can run past what a shell shows of one
    command's output."""
    text = brief_text(w.cfg, w.store.data["orch"]["memory"])
    path = w.store.path.parent / "briefs" / "orchestrator.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    w.store.data["orch"]["briefed"] = True
    return {"ok": True, "file": str(path), "bytes": len(text.encode()), "note": "read the whole file and follow it"}


def events(w, p):
    """What happened since the orchestrator last asked; reading them clears them."""
    out = w.orch.take()
    if any(e.get("type") == "rules_changed" for e in out["events"]):
        out["instructions"] = w.cfg["desk_instructions"]
    return {"ok": True, **out}


SKIPS_MAX = 100


def skip_of(x, name, reason=True):
    """One skipped item: {repo, kind (pr or issue), num, reason}."""
    if not isinstance(x, dict) or not REPO_RE.match(str(x.get("repo") or "")) or x.get("kind") not in ("pr", "issue"):
        raise CommandError(f"{name}: {str(x)[:80]} needs repo, kind (pr or issue) and num")
    try:
        n = num(x.get("num"))
    except CommandError as e:
        raise CommandError(f"{name}: {e}") from None
    out = {"repo": x["repo"], "kind": x["kind"], "num": n}
    if reason:
        out["reason"] = words(plain(clip(str(x.get("reason") or "").strip(), 300)), WORDS["reason"])
    return out


def same_item(a, b):
    return (str(a.get("repo")).lower(), a.get("kind"), str(a.get("num"))) == \
        (str(b.get("repo")).lower(), b.get("kind"), str(b.get("num")))


def view_set(w, p):
    """What the desk watches and how the page orders and hides things: any of watch, factCards,
    order, skips (the whole list), skip and unskip (one item) and memory."""
    data, view = w.store.data, w.store.data["orch"]["view"]
    known = {"watch", "factCards", "order", "skips", "skip", "unskip", "memory"}
    if not known & set(p):
        raise CommandError(f"send one of {', '.join(sorted(known))}")
    warnings = []
    if "watch" in p:
        if not isinstance(p["watch"], list) or not all(isinstance(r, str) and REPO_RE.match(r.strip()) for r in p["watch"]):
            raise CommandError("watch: a list of owner/repo")
        watch = []
        for r in p["watch"][:20]:
            if r.strip().lower() not in {x.lower() for x in watch}:
                watch.append(r.strip())
        if watch != w.watched():
            log(f"watch: {w.watched()} -> {watch}")
            dropped = {r.lower() for r in w.watched()} - {r.lower() for r in watch}
            for key in [k for k, c in w.store.cards.items() if (c.get("repo") or "").lower() in dropped
                        and c.get("state") not in ("decided", "working") and k not in w.deciding]:
                del w.store.cards[key]  # it stopped watching the repo: its cards go
            data["watch"] = watch
            w.queue_read()
    if "factCards" in p:
        fc = p["factCards"]
        if not isinstance(fc, dict) or not all(REPO_RE.match(str(r)) and isinstance(v, dict) for r, v in fc.items()):
            raise CommandError('factCards: {"owner/repo": {"ci": bool}}')
        if any("merge" in v for v in fc.values()):
            warnings.append("merge cards are yours to write now (desk.card.put kind merge, following the desk "
                            "instructions); factCards takes only ci")
        old = {r: {k: v for k, v in x.items() if k == "ci"} for r, x in (data.get("factCards") or {}).items()}
        new = {**old, **{r.lower(): {**old.get(r.lower(), {}), **({"ci": v["ci"]} if isinstance(v.get("ci"), bool) else {})}
                         for r, v in fc.items()}}
        if new != old:
            log(f"factCards: {new}")
            data["factCards"] = new
            w.queue_read()  # cards it turned off go with the next read
    if "order" in p:
        if not isinstance(p["order"], list):
            raise CommandError("order: a list of card keys")
        order = [str(k) for k in p["order"][:200] if str(k) in w.store.cards]
        view["order"] = list(dict.fromkeys(order))
        missing = [str(k) for k in p["order"][:200] if str(k) not in w.store.cards]
        if missing:
            warnings.append(f"order: no card {', '.join(missing[:5])}")
    if "skips" in p:
        if not isinstance(p["skips"], list):
            raise CommandError('skips: a list of {"repo", "kind", "num", "reason"}')
        skips = []
        for x in p["skips"][:SKIPS_MAX]:
            try:
                skips.append(skip_of(x, "skips"))
            except CommandError as e:
                warnings.append(str(e))
        view["skips"] = skips
    if "unskip" in p:
        s = skip_of(p["unskip"], "unskip", reason=False)
        left = [x for x in view["skips"] if not same_item(x, s)]
        if len(left) == len(view["skips"]):
            warnings.append(f"unskip: {s['repo']}#{s['num']} was not skipped")
        view["skips"] = left
    if "skip" in p:
        s = skip_of(p["skip"], "skip")
        skips = [x for x in view["skips"] if not same_item(x, s)] + [s]
        if len(skips) > SKIPS_MAX:
            gone = skips[0]
            warnings.append(f"skip: at most {SKIPS_MAX}; the oldest, {gone['repo']}#{gone['num']}, is no longer skipped")
        view["skips"] = skips[-SKIPS_MAX:]
    if "memory" in p:
        if not isinstance(p["memory"], str):
            raise CommandError("memory: a string")
        mem = p["memory"].encode()
        if len(mem) > MEMORY_LIMIT:
            warnings.append(f"memory: cut to {MEMORY_LIMIT} bytes from {len(mem)}")
        w.store.data["orch"]["memory"] = mem[:MEMORY_LIMIT].decode(errors="ignore")
    view["at"] = iso(w.now())
    return {"ok": True, **({"warnings": warnings} if warnings else {})}


# ---- reviews -------------------------------------------------------------------------------

SETTING_UP = ("the desk is not set up yet: ask the maintainer how they want it to work, as your brief says, "
              "and save their instructions with desk.instructions.put first")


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
    if kind_of(p.get("key")) == "merge" or p.get("kind") == "merge":
        return put_merge(w, p)
    out = put_pr_or_issue(w, p)
    if "offer" in p and out.get("ok") and "back" not in out:
        warn = offer(w, out["card"], p["offer"])
        if warn:
            out["warnings"] = (out.get("warnings") or []) + [warn]
        else:
            out["offer"] = w.store.cards[out["card"]].get("offer") or []
    return out


def put_pr_or_issue(w, p):
    repo, kind, n = item_of(p)
    key = card_key(repo, kind, n)
    c = w.store.cards.get(key)
    if c:
        settled(w, key, c, replace=isinstance(p.get("draft"), dict) and "answer" not in p and "decline" not in p)
        if c.get("state") == "with_reviewer":
            return answer(w, key, c, p)
        if "answer" in p or "decline" in p:
            raise CommandError(f"{key} waits on no answer (it is {c.get('state') or 'open'}); nothing changed")
        if c.get("state") == "closed" and not isinstance(p.get("draft"), dict):
            raise CommandError(f"{key}: its review session closed; it stays set aside until the maintainer brings "
                               "it back or a new review writes it")
    view, problems = card_view(key, p, need_section=False)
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
        "asOf": card.get("asOf") or iso(w.now()),
        "updatedAt": w.stamp(), **({"session": sid} if sid else {}),
    })
    for k in ("checks", "waitOn", "stack"):
        if old.get(k) and old.get("head") == card.get("head"):
            card[k] = old[k]
    if kind == "pr":
        w.review_blockers(card, repo, n, card["author"])
    if kind == "issue":
        card["opened"] = raw.get("created_at")
    prev = w.store.data["workers"].get(old.get("session") or "")
    if prev and prev["session"] != sid:
        prev["state"] = "replaced"
    if sid and sid in w.store.data["workers"]:
        w.store.data["workers"][sid].update({"card": key, "state": "carded"})
    # the review's pick of the media that show the change; the orchestrator's "media" wins
    picked = p["media"] if "media" in p else p["draft"].get("media") or []
    if "media" not in p and not isinstance(picked, list):
        warnings.append("media: the review's results gave no list; the card shows none")
        picked = []
    warnings += set_media(w, key, card, picked, sid)
    w.store.cards[key] = card
    if "section" not in view and not card.get("headMoved") \
            and not (w.store.data["orch"]["view"]["cards"].get(key) or {}).get("section"):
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
    if w.store.data.get("focus") == key and key in w.store.cards:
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
    c = w.store.cards.get(key)
    body = p.get("body") if isinstance(p.get("body"), str) else ((p.get("draft") or {}).get("body")
                                                                 if isinstance(p.get("draft"), dict) else None)
    if c:
        settled(w, key, c, replace=bool((body or "").strip()))
    view, problems = card_view(key, {**{k: v for k, v in p.items() if k in ("section", "note", "rec")},
                                     **({"body": body} if body else {})}, need_section=False)
    if view is None or problems:
        raise CommandError("; ".join(problems))
    if not (body or "").strip():
        if not c:
            raise CommandError(f"no card {key}; send \"body\": what the maintainer reads before he merges")
        place(w, key, c, view)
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
                           "(desk.merge.ready shows the facts; an admin merge needs \"admin\": {\"why\", \"bypasses\"})")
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
        "asOf": iso(w.now()), "updatedAt": w.stamp(), "ready": f["ready"], "missing": f["missing"],
        **({"admin": adm, "offer": ["merge_admin"]} if adm else {}),
        **({"qa": past_of(c)} if c and c.get("state") == "done" else {}),
    }
    if not f["ready"]:
        card["rec"] = "merge_admin"
    w.store.cards[key] = card
    if "section" not in view and not (w.store.data["orch"]["view"]["cards"].get(key) or {}).get("section"):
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
    c = w.store.cards.get(key) or {}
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
    order = w.store.data["orch"]["view"]["order"]
    w.store.data["orch"]["view"]["order"] = [key] + [k for k in order if k != key]
    return {"ok": True, "card": key, "back": c["back"]["kind"]}


def place(w, key, c, view):
    w.orch.place(key, view)
    if view.get("body"):
        w.store.data["orch"]["view"]["cards"][key]["bodyFor"] = w.card_sig(c)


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
    if "session" in p:
        sid = p["session"]
        if sid in (None, "", False):
            return None
        sid = str(sid)
        ws = w.store.data["workers"].get(sid)
        if not ws:
            raise CommandError(f"the desk does not track session {sid}; attach it first (desk.session.attach)")
        if ws.get("repo") != repo or str(ws.get("num")) != str(n) or (ws["kind"] == "issue") != (kind == "issue"):
            raise CommandError(f"session {sid} reviews {ws.get('repo')}#{ws.get('num')}, not this card's item")
        return sid
    fresh = [x for x in w.store.data["workers"].values() if x["state"] == "running" and x.get("repo") == repo
             and str(x.get("num")) == str(n) and (x["kind"] == "issue") == (kind == "issue")]
    if fresh:
        return max(fresh, key=lambda x: x.get("created") or "")["session"]
    return (c or {}).get("session")


def drop(w, p):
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
    ws = w.store.data["workers"].get(c.get("session") or "")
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
    links to it."""
    sid = str(p.get("session") or "")
    kind = p.get("kind") or "pr"
    repo, n = str(p.get("repo") or ""), num(p.get("num"))
    if kind not in ("pr", "issue"):
        raise CommandError("kind is pr or issue")
    if not sid:
        raise CommandError("session: the aoe session id")
    if sid == w.store.data["orch"]["session"]:
        raise CommandError("that is your own session")
    row = w.session_row(sid)
    if row is None:
        raise CommandError("aoe did not list its sessions; try again")
    if not row or row.get("trashed"):
        raise CommandError(f"aoe lists no live session {sid}")
    ws = w.store.data["workers"].get(sid)
    if ws:
        if ws.get("repo") == repo and str(ws.get("num")) == str(n):
            return {"ok": True, "session": sid, "state": ws["state"], "card": ws.get("card"), "note": "already tracked"}
        raise CommandError(f"session {sid} already reviews {ws.get('repo')}#{ws.get('num')}")
    try:
        raw = w.lookup(repo, kind, n)
    except w.LookupFailed as e:
        raise CommandError(str(e)) from None
    i = w.item(repo, kind, n, "", raw)
    handed = hand_brief(w, sid, p) if p.get("brief") else {}
    ws = w.store.data["workers"][sid] = w.worker_record(i, sid, row.get("title") or "")
    if handed:
        ws["results"] = handed["results"]["json"]
    elif isinstance(p.get("results"), str) and p["results"]:
        ws["results"] = clip(p["results"], 500)
    c = w.store.cards.get(card_key(repo, kind, n))
    if c and not c.get("session") and c.get("state") not in ("done", "closed"):
        c.update({"session": sid, "updatedAt": w.stamp()})
        c.pop("sessionClosed", None)  # a new review session holds it now
        ws.update({"card": c["key"], "state": "carded"})
    return {"ok": True, "session": sid, "state": ws["state"], "card": ws.get("card"), "head": i.get("head"),
            "status": row.get("status"), **handed}


def hand_brief(w, sid, p):
    """Put the plan's brief in the session's aoe artifact folder, the one host folder outside
    every checkout that a sandboxed session also sees (as /aoe/artifacts): nothing goes into the
    repository or its .git."""
    slug = str(p["brief"])
    src = w.store.path.parent / "briefs" / f"{slug}.md"
    if not re.fullmatch(r"[a-z0-9._-]{1,120}", slug) or not src.is_file():
        raise CommandError(f"no brief {slug!r}: send the \"brief\" from the plan desk.review.start gave")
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
    return {"send": f"aoe {w.pflag()}send {sid} {shlex.quote(say)}",
            "results": {"json": str(d / f"{slug}.json"), "md": str(d / f"{slug}.md")}}


def forget(w, p):
    sid = str(p.get("session") or "")
    o = w.store.data["orch"]
    if not sid:
        raise CommandError("session: the aoe session id")
    if sid == o["session"]:
        raise CommandError("that is your own session")
    cards = [k for k, c in w.store.cards.items() if c.get("session") == sid and c.get("state") != "done"]
    known = sid in w.store.data["workers"] or sid in o["old"] or cards or sid in w.store.data.get("trashed", {})
    review = sid in w.store.data["workers"] or sid in w.store.data.get("trashed", {})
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


# ---- GitHub and instructions --------------------------------------------------------------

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
        raise CommandError(str(e), cards=[k for k, c in w.store.cards.items() if c.get("repo") == repo
                                          and str(c.get("num")) == str(n)]) from None
    item = {"repo": repo, "kind": kind, "num": n, "state": raw.get("state"), "title": raw.get("title"),
            "author": login(raw), "updated": raw.get("updated_at"), "labels": [x.get("name") for x in raw.get("labels") or []]}
    if kind == "pr":
        item.update({"head": (raw.get("head") or {}).get("sha"), "base": (raw.get("base") or {}).get("ref"),
                     "draft": bool(raw.get("draft")),
                     "requested": [u.get("login") for u in raw.get("requested_reviewers") or []],
                     "teams": [t.get("slug") for t in raw.get("requested_teams") or []]})
    cards = {k: {"state": c.get("state"), "head": c.get("head7"), "headMoved": c.get("headMoved")}
             for k, c in w.store.cards.items() if c.get("repo") == repo and str(c.get("num")) == str(n)}
    return {"ok": True, "item": item, "cards": cards}


def instructions_put(w, p):
    entry, problem = instructions_entry(p)
    if problem:
        raise CommandError(problem)
    v = w.save_rules(entry["text"], "orchestrator", "orchestrator", entry["why"])
    return {"ok": True, "version": v["id"] if v else None, **({} if v else {"note": "the same text: nothing changed"})}



# ---- decisions -----------------------------------------------------------------------------
def steps(c, d):
    """The plan as the orchestrator runs it: one command line each, with what is done."""
    done = {(e.get("effect"), e.get("who")) for e in d.get("effects") or []}
    out = []
    for effect, who in plan_of(d):
        x = {"command": EFFECT_COMMAND[effect], "params": {"key": c["key"], **({"login": who} if who else {})}}
        if (effect, who) in done:
            x["done"] = True
        out.append(x)
    return out


def take(w, p):
    """decided -> working: the orchestrator carries the decision out now. Answers with what the
    maintainer decided, the text the card showed and the commands to run."""
    key, c = existing(w, p)
    st = c.get("state")
    if st == "working" and p.get("resume") is True:
        pass  # a new orchestrator session picks up one an earlier one took
    elif st == "working":
        raise CommandError(f"{key} is being carried out already (taken {(c.get('decision') or {}).get('takenAt')}); "
                           'send "resume": true if no one else is carrying it out')
    elif st != "decided":
        raise CommandError(f"{key} has no decision waiting (it is {st or 'open'}): the maintainer may have undone it")
    d = c["decision"]
    if st == "decided":
        d["takenAt"] = iso(w.now())
        c.update({"state": "working", "updatedAt": w.stamp()})
    shown = d.get("shown") or {}
    out = {"ok": True, "card": key, "kind": c.get("kind"), "repo": c.get("repo"), "num": c.get("num"),
           "action": d["action"], "head": d.get("head"), "steps": steps(c, d),
           "note": d.get("note") or None, "shown": shown, "effects": d.get("effects") or []}
    for k in ("dismiss", "picks"):
        if d.get(k):
            out[k] = d[k]
    if d.get("note"):
        out["what"] = ("the maintainer's note is his instruction: re-check, change the text to do what it says, "
                       "show it with dry, then post it; the card shows what was posted")
    else:
        out["what"] = "no note: post the text the card showed, unchanged; re-check first and dry-run each command"
    return out


def fail_decision(w, p):
    """The orchestrator could not carry it out (its re-check found a reason, or a command refused
    for good): the card fails with why; with "head" it waits for a new review."""
    key, c = existing(w, p)
    if c.get("state") not in ("decided", "working"):
        raise CommandError(f"{key} has no decision being carried out (it is {c.get('state') or 'open'})")
    why = clip(str(p.get("why") or "").strip(), 600)
    if not why:
        raise CommandError("why: say in a line or two why it could not be done")
    if key in w.deciding:
        raise CommandError(f"{key}: a command on it is running now")
    done = [e["line"] for e in (c.get("decision") or {}).get("effects") or [] if e.get("ok") and e.get("line")]
    result = why + (f" Done before that: {'; '.join(done)}." if done else "")
    if p.get("head") and c.get("kind") in ("pr", "stale"):
        w.moved(c, str(p["head"]), result)
    else:
        c.update({"state": "failed", "result": result, "updatedAt": w.stamp()})
    return {"ok": True, "card": key, "state": "failed"}


def deciding(w, p, effect):
    """The card being carried out, its decision, and the planned step for this effect; refuses
    what the decision did not ask for."""
    key, c = existing(w, p)
    d = c.get("decision") or {}
    if c.get("state") == "decided":
        raise CommandError(f"{key}: take the decision first with desk.decision.take")
    if c.get("state") != "working":
        raise CommandError(f"{key} has no decision being carried out (it is {c.get('state') or 'open'})")
    if key in w.deciding:
        raise CommandError(f"{key}: another command on it is running now")
    who = None
    if effect == "dismiss":
        who = str(p.get("login") or "")
        if who not in (d.get("dismiss") or []):
            raise CommandError(f"the maintainer did not pick {who or 'anyone'} to dismiss "
                               f"(picked: {', '.join(d.get('dismiss') or []) or 'nobody'}); nothing posted")
    plan = plan_of(d)
    if (effect, who) not in plan:
        raise CommandError(f"the maintainer decided {d.get('action')}; it asks for no {EFFECT_COMMAND[effect]} "
                           f"(it asks for {', '.join(EFFECT_COMMAND[e] for e, _ in plan) or 'nothing'}); nothing posted")
    done = {(e.get("effect"), e.get("who")): e for e in d.get("effects") or []}
    if (effect, who) in done and done[(effect, who)].get("ok") is not False or (effect == "dismiss" and (effect, who) in done):
        raise CommandError(f"done already: {done[(effect, who)].get('line')}")
    for e, x in plan[:plan.index((effect, who))]:
        if (e, x) not in done:
            raise CommandError(f"run {EFFECT_COMMAND[e]}{f' for {x}' if x else ''} first, as the decision orders")
        if e == "comment" and done[(e, x)].get("ok") is False:
            raise CommandError("the comment did not post; nothing to close after it")
    return key, c, d


def text_for(d, p, field, shown):
    return shown_text(d, field, p.get(field), shown)


def act(w, key, c, d, effect, who, dry, run, posted=None, changed=False):
    """Run one guarded write with the lock given up while GitHub answers, then write its result
    to the card: the effect done, the card done once the plan is, or failed for good when GitHub
    says the decision no longer holds."""
    w.deciding.add(key)
    try:
        with w.lock.released():
            line = run()
    except HeadMoved as e:
        return finish_failed(w, c, d, effect, who, str(e), moved=e)
    except (Gone, Refused) as e:
        if effect == "dismiss":
            return record(w, key, c, d, effect, who, False, f"Dismissal of {who} refused: {e}")
        if effect == "runs":
            raise
        return finish_failed(w, c, d, effect, who, str(e))
    except GhError as e:
        raise CommandError(f"GitHub refused it: {short_reason(e)}. Try again (a retry never posts a text twice), or "
                           "fail the decision with desk.decision.fail") from None
    finally:
        w.deciding.discard(key)
    if dry:
        return {"ok": True, "dry": True, "card": key, "would": line, **({"text": posted} if posted else {})}
    return record(w, key, c, d, effect, who, True, line, posted, changed)


def record(w, key, c, d, effect, who, ok, line, posted=None, changed=False):
    e = {"effect": effect, "ok": ok, "line": line, "at": iso(w.now())}
    if who:
        e["who"] = who
    if posted is not None:
        e["text"] = posted
    if changed:
        e["changed"] = True
    d["effects"] = (d.get("effects") or []) + [e]
    c["updatedAt"] = w.stamp()
    left = [s for s in steps(c, d) if not s.get("done")]
    out = {"ok": ok, "card": key, "line": line, **({"error": line} if not ok else {}),
           "next": [s["command"] + (f" {s['params']['login']}" if s["params"].get("login") else "") for s in left]}
    if not left:
        finish(w, c, d)
        out["state"] = c["state"]
    return out


def finish(w, c, d):
    """Every effect ran: the card is done, its result what was posted and at which head, with
    any text the orchestrator adjusted in full."""
    effects = d.get("effects") or []
    lines = [e["line"] for e in effects]
    adjusted = [e for e in effects if e.get("ok") and e.get("text") is not None and e.get("changed")]
    result = ". ".join(x.rstrip(".") for x in lines) + "."
    for e in adjusted:
        result += f"\n\nPosted text ({e['effect']}, adjusted to your note):\n\n{e['text']}"
    ok = any(e.get("ok") for e in effects)
    if d.get("action") == "ci_approve":
        ok = not any(" refused:" in ln or " error:" in ln for ln in lines)
    gone = [e["who"] for e in effects if e.get("effect") == "dismiss" and e.get("ok")]
    if gone:
        c["stale"] = [x for x in c.get("stale") or [] if x.get("login") not in gone]
        if c.get("blocked"):
            c["blocked"] = " and ".join(x for x in c["blocked"].split(" and ") if not any(x.startswith(f"{g}'") for g in gone))
    if d.get("action") == "dismiss_stale" and ok and (c.get("stale") and not c.get("dismissOnly")):
        # other buttons still apply: the card stays open with what was done
        c.update({"state": "open", "decision": None, "result": result, "updatedAt": w.stamp()})
        return
    c.update({"state": "done" if ok else "failed", "result": result, "updatedAt": w.stamp(),
              **({"doneAt": iso(w.now())} if ok else {})})
    if d.get("action") == "ci_approve" and any(" nothing to approve" in ln for ln in lines):
        w.last_refresh = 0.0  # GitHub disagrees with the card: read it again at the next tick


def finish_failed(w, c, d, effect, who, why, moved=None):
    done = [e["line"] for e in d.get("effects") or [] if e.get("ok")]
    result = why + (f" Done before that: {'; '.join(done)}." if done else "")
    d["effects"] = (d.get("effects") or []) + [{"effect": effect, "ok": False, "line": why, "at": iso(w.now()),
                                                **({"who": who} if who else {})}]
    if moved is not None and moved.head and c.get("kind") in ("pr", "stale"):
        w.moved(c, moved.head, result)  # new commits: it waits for a new review
    elif moved is not None and c.get("kind") == "issue":  # a new comment: the draft is out of date
        c.update({"state": "failed", "headMoved": True, "result": result, "updatedAt": w.stamp()})
    else:
        c.update({"state": "failed", "result": result, "updatedAt": w.stamp()})
    return {"ok": False, "card": c["key"], "state": "failed", "error": why,
            "note": "the card failed with this reason; nothing more to do for this decision"}


def decider(w, c):
    return Decider(w.gh, c.get("repo") or "", getattr(w, "sleep", None) or __import__("time").sleep)


def post_review(w, p):
    key, c, d = deciding(w, p, "review")
    shown = d.get("shown") or {}
    body = str(text_for(d, p, "body", shown.get("body")) or "").strip()
    inline = text_for(d, p, "inline", shown.get("inline") or [])
    inline = [{"path": a, "line": b, "text": t} for a, b, t in canon(inline)]
    if not body:
        raise CommandError("body: the review is empty; nothing posted")
    if canon(inline) != canon(shown.get("inline") or []) and inline:
        check_inline(w, c.get("repo") or "", c["num"], c["head"], inline)
    over = [e["who"] for e in d.get("effects") or [] if e.get("effect") == "dismiss" and e.get("ok")]
    changed = body != str(shown.get("body") or "").strip() or canon(inline) != canon(shown.get("inline") or [])
    out = act(w, key, c, d, "review", None, p.get("dry") is True,
              lambda: decider(w, c).review(c, d["action"], body, inline, p.get("dry") is True, over), body, changed)
    return out


def post_dismiss(w, p):
    key, c, d = deciding(w, p, "dismiss")
    who = str(p["login"])
    entry = next((x for x in c.get("stale") or [] if x.get("login") == who), None)
    if not entry:
        raise CommandError(f"the card has no stale review of {who}")
    shown = ((d.get("shown") or {}).get("dismiss") or {}).get(who) or entry.get("message")
    message = str(text_for(d, p, "message", shown) or "").strip()
    if not message:
        raise CommandError("message: a dismissal needs its message")
    return act(w, key, c, d, "dismiss", who, p.get("dry") is True,
               lambda: decider(w, c).dismiss(c, entry, message, p.get("dry") is True), message,
               message != str(shown or "").strip())


def post_comment(w, p):
    key, c, d = deciding(w, p, "comment")
    shown = (d.get("shown") or {}).get("body")
    body = str(text_for(d, p, "body", shown) or "").strip()
    if not body:
        raise CommandError("body: the comment is empty; nothing posted")
    out = act(w, key, c, d, "comment", None, p.get("dry") is True,
              lambda: decider(w, c).comment(c, d["action"], body, w.cfg["maintainer"], p.get("dry") is True), body,
              body != str(shown or "").strip())
    return out


def post_close(w, p):
    key, c, d = deciding(w, p, "close")
    return act(w, key, c, d, "close", None, p.get("dry") is True,
               lambda: decider(w, c).close(c, d["action"], p.get("dry") is True))


def merge(w, p):
    """Only a merge or Approve and queue decision merges: the plan check in deciding() refuses
    an approve, and anything else."""
    key, c, d = deciding(w, p, "merge")
    settle = 3 if d.get("action") == "approve_queue" else 0
    return act(w, key, c, d, "merge", None, p.get("dry") is True,
               lambda: decider(w, c).merge(c, p.get("dry") is True, settle))


def merge_admin(w, p):
    """Only an Admin merge decision: the card's reason and the rule it bypasses, as the
    maintainer saw them, go with it; without them nothing merges."""
    key, c, d = deciding(w, p, "admin")
    why, bypasses = admin_reason(d)
    return act(w, key, c, d, "admin", None, p.get("dry") is True,
               lambda: decider(w, c).merge_admin(c, why, bypasses, p.get("dry") is True))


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


def runs_approve(w, p):
    key, c, d = deciding(w, p, "runs")
    picked = picked_runs(d, p.get("picks"))
    shown = {str(i["num"]): i for i in (d.get("shown") or {}).get("items") or []}
    card = {**c, "items": [shown.get(x) or i for x in picked for i in c.get("items") or [] if str(i["num"]) == x]}
    out = act(w, key, c, d, "runs", None, p.get("dry") is True,
              lambda: "\n".join(decider(w, c).approve_runs(card, picked, p.get("dry") is True)))
    return out


HANDLERS = {
    "desk.brief": brief, "desk.events": events, "desk.view.set": view_set,
    "desk.state": state, "desk.review.start": review_start, "desk.card.put": put_card, "desk.card.drop": drop,
    "desk.card.fail": fail, "desk.card.revive": revive, "desk.session.attach": attach,
    "desk.session.forget": forget, "desk.github.read": github_read,
    "desk.instructions.put": instructions_put,
    "desk.decision.take": take, "desk.decision.fail": fail_decision,
    "desk.post.review": post_review, "desk.post.dismiss": post_dismiss, "desk.post.comment": post_comment,
    "desk.post.close": post_close, "desk.merge": merge, "desk.runs.approve": runs_approve,
    "desk.merge.ready": merge_ready_cmd, "desk.merge.admin": merge_admin,
}
assert set(HANDLERS) == set(COMMANDS)
