"""Commands the orchestrator runs from its shell, answered at once in JSON:
`aoe [-p <profile>] plugin call <plugin id> <prefix>.<name> --params '<json>'`.

aoe sends each as the worker's `provider.<name>` request (manifest [[provider_calls]]). A refusal
is a result with ok false and the reason, since aoe drops the text of an error reply. The core's
commands read and arrange the desk; only a desk's effect commands write to GitHub, and only what
a decision asked for (flow.py)."""
import os
import re
import shlex
import shutil

from . import flow, posts, prs, question
from .config import REPO_RE
from .desk import Refused, Retry
from .facts import iso
from .gh import GhError, short_reason
from .flow import CommandError, ENDED, BUSY
from .orchestrator import BODY_MAX, MEMORY_LIMIT, clip, cut_at_line, instructions_entry, note_of, plain, words

PROFILE = re.compile(r"[A-Za-z0-9._-]{1,64}")  # an aoe profile name

HIDDEN = ENDED  # state lists them only when asked: a long-lived desk has many
STAGE_MAX = 40
BRANCH = re.compile(r"^(?!/|.*(\.\.|//|@\{|\.lock$|/$))[A-Za-z0-9._/-]{1,200}$")
CHOICE_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,19}$")
MEDIA_PICK = 4


def run(w, name, p):
    handler = w.handlers[name]
    try:
        return handler(w, p)
    except CommandError as e:
        return {"ok": False, "error": str(e), **e.extra}
    except (Refused, Retry) as e:
        return {"ok": False, "error": str(e)}


# ---- reading the desk ------------------------------------------------------------------------

def brief(w, p):
    """The orchestrator's brief, written to a file: it can run past what a shell shows."""
    from .orchestrator import brief_text
    text = brief_text(w.cfg, w.desk, w.store.data["orch"]["memory"])
    path = w.store.path.parent / "briefs" / "orchestrator.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    w.store.data["orch"]["briefed"] = True
    return {"ok": True, "file": str(path), "bytes": len(text.encode()), "note": "read the whole file and follow it"}


def events(w, p):
    out = w.orch.take()
    if any(e.get("type") == "rules_changed" for e in out["events"]):
        out["instructions"] = w.cfg["desk_instructions"]
    return {"ok": True, **out}


def item_line(w, it, full=False):
    c = it.get("card") or {}
    x = {"key": it["key"], "repo": it.get("repo"), "num": it.get("num"), "title": clip(it.get("title"), 80),
         **({"link": it["url"]} if it.get("url") and not it.get("num") else {}),
         "stage": it.get("stage"), "state": it.get("state"), "session": it.get("session"), "note": it.get("note"),
         **({"sessions": [s["session"] for s in w.item_sessions(it)]} if len(w.item_sessions(it)) > 1 else {}),
         "card": {"kind": c.get("kind"), "n": c.get("n"), "rec": c.get("rec"), "head": (c.get("head") or "")[:7],
                  "from": (c.get("source") or {}).get("file"),
                  **({"session": c["source"]["session"]} if (c.get("source") or {}).get("session") else {})} if c else None,
         "decision": (it.get("decision") or {}).get("action"), "result": clip(it.get("result"), 300 if full else 160)}
    if w.desk.facts_of:
        x["facts"] = w.desk.facts_of(w, it)
    x = {k: v for k, v in x.items() if v not in (None, "", [], {})}
    if full:
        x = {**it, **x, "buttons": flow.buttons(w.desk, it)}
    return x


def state(w, p):
    """The desk at a glance; items that ended only counted unless "states" asks for them; "key":
    one item in full, whatever its state."""
    if p.get("key"):
        return {"ok": True, "item": item_line(w, w.item(p), full=True)}
    data, o = w.store.data, w.store.data["orch"]
    want = p.get("states")
    if want is not None and (not isinstance(want, list) or not all(isinstance(x, str) for x in want)):
        raise CommandError('states: a list of item states, such as ["done"]')
    items, hidden = [], {}
    for it in sorted(w.store.items.values(), key=lambda it: it.get("updatedAt") or ""):
        st = it.get("state")
        if (st not in want) if want is not None else (st in HIDDEN or st in w.desk.hidden):
            hidden[st] = hidden.get(st, 0) + 1
            continue
        items.append(item_line(w, it))
    st = data.get("status") or {}
    return {
        "ok": True, "profile": w.cfg.get("profile") or "default", "maintainer": w.cfg["maintainer"],
        **({"setup": "needed: no desk instructions yet"} if w.setting_up() else {}),
        "paused": w.paused(), "projects": w.projects, "watch": w.watched(),
        "orchestrator": {"session": o["session"], "status": o["status"]}, "order": o["order"],
        **({"skips": data["skips"]} if w.desk.skip_kinds else {}),
        **({"factCards": data["factCards"]} if fact_kinds(w.desk) else {}),
        "items": items, **({"hidden": hidden} if hidden else {}),
        "sessions": w.session_lines(), "byTool": w.by_tool(), "sessionsCounted": w.counted_sessions(),
        **({"sessionCap": w.session_cap()} if w.session_cap() is not None else {}),
        "purge": w.to_purge(), "disk": w.disk(), "pending": len(o["events"]) + len(o["notes"]),
        "github": {"lastPass": st.get("lastPass"), "reading": bool(st.get("reading")), "quota": st.get("github"),
                   "readErrors": [e.get("repo") + ": " + str(e.get("reason")) for e in st.get("readErrors") or []]},
    }


SKIPS_MAX = 100


def num_of(v, what="num"):
    try:
        n = int(v)
    except (TypeError, ValueError):
        raise CommandError(f"{what} {v!r} is not a number") from None
    if n <= 0:
        raise CommandError(f"{what} must be positive")
    return n


def skip_of(desk, x, name, reason=True):
    """One skipped item: {repo, kind (one of the desk's skip kinds), num, reason}."""
    kinds = desk.skip_kinds
    if not isinstance(x, dict) or not REPO_RE.match(str(x.get("repo") or "")) or x.get("kind") not in kinds:
        raise CommandError(f"{name}: {str(x)[:80]} needs repo, kind ({' or '.join(kinds)}) and num")
    try:
        n = num_of(x.get("num"))
    except CommandError as e:
        raise CommandError(f"{name}: {e}") from None
    out = {"repo": x["repo"], "kind": x["kind"], "num": n}
    if reason:
        out["reason"] = words(plain(clip(str(x.get("reason") or "").strip(), 300)), 10)
    return out


def same_item(a, b):
    return (str(a.get("repo")).lower(), a.get("kind"), str(a.get("num"))) == \
        (str(b.get("repo")).lower(), b.get("kind"), str(b.get("num")))


def skip_key(s):
    """A skipped item's key on the page: its desk has no item for it."""
    return f"skip:{s['repo']}:{s['kind']}:{s['num']}"


def fact_kinds(desk):
    return [k.id for k in desk.kinds if k.fact]


def view_known(desk):
    known = {"watch", "order", "memory"}
    if desk.skip_kinds:
        known |= {"skip", "unskip", "skips"}
    if fact_kinds(desk):
        known.add("factCards")
    return known


def view_set(w, p):
    """What the desk watches, the Needs you order, the orchestrator's memory, and with a desk that
    has them its skipped items and fact cards."""
    data, o = w.store.data, w.store.data["orch"]
    known = view_known(w.desk)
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
            w.watch_changed(w.watched(), watch)
            data["watch"] = watch
            w.queue_read()
    if "factCards" in known and "factCards" in p:
        fc, kinds = p["factCards"], fact_kinds(w.desk)
        if not isinstance(fc, dict) or not all(REPO_RE.match(str(r)) and isinstance(v, dict) for r, v in fc.items()):
            raise CommandError('factCards: {"owner/repo": {' + ", ".join(f'"{k}": bool' for k in kinds) + "}}")
        extra = sorted({k for v in fc.values() for k in v} - set(kinds))
        if extra:
            # a kind of card the orchestrator writes itself, not one the desk makes from facts
            own = [k for k in extra if w.desk.kind(k)]
            warnings.append("".join(f"{k} cards are yours to write ({w.desk.prefix}.card.put kind {k}, following the "
                                    "desk instructions); " for k in own) + f"factCards takes only {', '.join(kinds)}")
        old = {r: {k: v for k, v in x.items() if k in kinds} for r, x in (data.get("factCards") or {}).items()}
        new = {**old, **{r.lower(): {**old.get(r.lower(), {}), **{k: v[k] for k in kinds if isinstance(v.get(k), bool)}}
                         for r, v in fc.items()}}
        if new != old:
            data["factCards"] = new
            w.queue_read()  # cards it turned off go with the next read
    if "skips" in known and "skips" in p:
        if not isinstance(p["skips"], list):
            raise CommandError('skips: a list of {"repo", "kind", "num", "reason"}')
        skips = []
        for x in p["skips"][:SKIPS_MAX]:
            try:
                skips.append(skip_of(w.desk, x, "skips"))
            except CommandError as e:
                warnings.append(str(e))
        data["skips"] = skips
    if "unskip" in known and "unskip" in p:
        s = skip_of(w.desk, p["unskip"], "unskip", reason=False)
        left = [x for x in data["skips"] if not same_item(x, s)]
        if len(left) == len(data["skips"]):
            warnings.append(f"unskip: {s['repo']}#{s['num']} was not skipped")
        data["skips"] = left
    if "skip" in known and "skip" in p:
        s = skip_of(w.desk, p["skip"], "skip")
        skips = [x for x in data["skips"] if not same_item(x, s)] + [s]
        if len(skips) > SKIPS_MAX:
            gone = skips[0]
            warnings.append(f"skip: at most {SKIPS_MAX}; the oldest, {gone['repo']}#{gone['num']}, is no longer skipped")
        data["skips"] = skips[-SKIPS_MAX:]
    if "order" in p:
        if not isinstance(p["order"], list):
            raise CommandError("order: a list of item keys")
        keys = [str(k) for k in p["order"][:200]]
        o["order"] = list(dict.fromkeys(k for k in keys if k in w.store.items))
        missing = [k for k in keys if k not in w.store.items]
        if missing:
            warnings.append(f"order: no item {', '.join(missing[:5])}")
    if "memory" in p:
        if not isinstance(p["memory"], str):
            raise CommandError("memory: a string")
        mem = p["memory"].encode()
        if len(mem) > MEMORY_LIMIT:
            warnings.append(f"memory: cut to {MEMORY_LIMIT} bytes from {len(mem)}")
        o["memory"] = mem[:MEMORY_LIMIT].decode(errors="ignore")
    return {"ok": True, **({"warnings": warnings} if warnings else {})}


# ---- cards -----------------------------------------------------------------------------------

def text_of(v, n, what):
    if not isinstance(v, str) or not v.strip():
        raise CommandError(f"{what}: the text, as a string")
    return v.strip()[:n]


def choices_of(p):
    cs = p.get("choices")
    if not isinstance(cs, list) or not 2 <= len(cs) <= 4:
        raise CommandError('choices: 2 to 4 of {"id", "label", "text"}')
    out, seen = [], set()
    for c in cs:
        cid = str((c or {}).get("id") or "").strip().lower() if isinstance(c, dict) else ""
        if not CHOICE_ID.match(cid) or cid in seen:
            raise CommandError(f"choices: each needs a short unique id (a-z, 0-9, - or _), not {cid!r}")
        seen.add(cid)
        out.append({"id": cid, "label": " ".join(text_of(c.get("label"), 40, "choices label").split()),
                    "text": text_of(c.get("text"), 800, "choices text")})
    pick = p.get("pick")
    if pick is not None:
        if str(pick).lower() not in seen:
            raise CommandError(f"pick: one of the choice ids ({', '.join(sorted(seen))})")
        for c in out:
            c["pick"] = c["id"] == str(pick).lower()
    return out


def ticks_of(p):
    ts_ = p.get("ticks")
    if not isinstance(ts_, list) or not 1 <= len(ts_) <= 20:
        raise CommandError('ticks: 1 to 20 of {"id", "label", "url"?, "on"?}')
    out = []
    for t in ts_:
        tid = str((t or {}).get("id") or "").strip() if isinstance(t, dict) else ""
        if not re.fullmatch(r"[A-Za-z0-9._:-]{1,60}", tid) or tid in {x["id"] for x in out}:
            raise CommandError(f"ticks: each needs a unique id, not {tid!r}")
        url = str(t.get("url") or "")
        out.append({"id": tid, "label": " ".join(text_of(t.get("label"), 120, "ticks label").split()),
                    **({"url": url} if url.startswith("https://github.com/") else {}), "on": t.get("on") is not False})
    return out


def media_of(w, item, p, sid=None):
    """The session's pick: files it wrote in its artifact folder, each with a caption."""
    picks = p.get("media")
    if not isinstance(picks, list):
        raise CommandError('media: a list of {"file", "caption"} from the session\'s own folder; [] for none')
    folder = w.session_dir(sid or item.get("session"))
    out, warnings = [], []
    for x in picks:
        f = (x.get("file") if isinstance(x, dict) else x) or ""
        f = str(f).strip()
        if folder is None or not re.fullmatch(r"[A-Za-z0-9._/-]{1,200}", f) or ".." in f.split("/") \
                or not (folder / f).is_file():
            warnings.append(f"media: {f[:120]!r} is not a file in the session's folder; left out")
            continue
        cap = x.get("caption") if isinstance(x, dict) else ""
        link = str(x.get("link") or "") if isinstance(x, dict) else ""
        if link and not re.fullmatch(r"https://github\.com/[^\s]{1,300}", link):
            warnings.append(f"media: {link[:80]!r} is not a github.com link; left out")
            link = ""
        out.append({"file": f, **({"caption": clip(plain(" ".join(str(cap).split())), 200)} if cap else {}),
                    **({"link": link} if link else {})})
    if len(out) > MEDIA_PICK:
        warnings.append(f"media: at most {MEDIA_PICK}; kept the first {MEDIA_PICK}")
        out = out[:MEDIA_PICK]
    return out, warnings


def stage_of(p):
    """The item's stage label, any short line the orchestrator picks ("building", "waiting on CI"):
    code orders nothing by it. None when not sent."""
    v = p.get("stage")
    if v is None:
        return None
    v = plain(" ".join(str(v).split()))
    if not v or len(v) > STAGE_MAX:
        raise CommandError(f"stage: a short label, 1 to {STAGE_MAX} characters, such as \"building\"")
    return v


def item_fields(w, p, it=None):
    """What an item is about, from the orchestrator: a title and, when there are, a repository,
    issue, PR, branch and link. A repository need not be watched: an effect that needs one checks
    it. An issue, PR or branch an item has keeps its value: cards and their effects are bound to it."""
    it = it if it is not None else {}
    out = {}
    if p.get("title") is not None:
        t = " ".join(str(p["title"]).split())[:200]
        if not t:
            raise CommandError("title: what the item is, in a line")
        out["title"] = t
    if p.get("repo") not in (None, ""):
        repo = str(p["repo"]).strip()
        if not REPO_RE.match(repo):
            raise CommandError("repo: owner/repo")
        if it.get("repo") and it["repo"].lower() != repo.lower() and (it.get("pr") or it.get("branch")):
            raise CommandError(f"repo: {it['key']} is about {it['repo']} already")
        out["repo"] = repo
    for k in ("issue", "pr"):
        if p.get(k) not in (None, ""):
            n = num_of(str(p[k]).lstrip("#"), k)
            if it.get(k) and it[k] != n:
                raise CommandError(f"{k}: {it['key']} has #{it[k]} already")
            out[k] = n
    if p.get("branch") not in (None, ""):
        b = str(p["branch"]).strip()
        if not BRANCH.match(b):
            raise CommandError("branch: a branch name")
        if it.get("branch") and it["branch"] != b:
            raise CommandError(f"branch: {it['key']} is on {it['branch']} already")
        out["branch"] = b
    if p.get("link") not in (None, ""):
        link = str(p["link"]).strip()
        if not re.fullmatch(r"https://[^\s]{1,500}", link):
            raise CommandError("link: an https:// URL")
        out["url"] = link
    repo = out.get("repo") or it.get("repo")
    if repo and (out.get("pr") or out.get("issue")) and not out.get("url") and not it.get("url"):
        n = out.get("pr") or out.get("issue")
        out["url"] = f"https://github.com/{repo}/{'pull' if out.get('pr') else 'issues'}/{n}"
    if out.get("pr") and not it.get("num"):
        out["num"] = out["pr"]
    elif out.get("issue") and not it.get("num") and not it.get("pr"):
        out["num"] = out["issue"]
    if "pr" in out and repo:
        out["prUrl"] = f"https://github.com/{repo}/pull/{out['pr']}"
    return out


CONTEXT_MAX = {"about": 1200, "origin": 400, "now": 400}


def context_of(p):
    """The item's context, from the orchestrator: "about" (what the work is and why), "origin"
    (where it came from: a string, or {"text", "url"}) and "now" (what has happened and what the
    session does now). Markdown and the page's HTML, stored as sent; the page shows it on every card."""
    out = {}
    for k in ("about", "now"):
        if p.get(k) is not None:
            v = str(p[k]).strip()
            if not v or len(v) > CONTEXT_MAX[k]:
                raise CommandError(f"{k}: {'what the work is and why, 2 to 4 sentences' if k == 'about' else 'what has happened and what the session does now, a line or two'}, at most {CONTEXT_MAX[k]} characters")
            out[k] = v
    o = p.get("origin")
    if o is not None:
        text, url = (o.get("text"), o.get("url")) if isinstance(o, dict) else (o, None)
        text = str(text or "").strip()
        if not text or len(text) > CONTEXT_MAX["origin"]:
            raise CommandError('origin: where the work came from (New work, an issue, a PR, a session handed over), '
                               f'as "text" or {{"text", "url"}}, at most {CONTEXT_MAX["origin"]} characters')
        out["origin"] = text
        if url not in (None, ""):
            if not re.fullmatch(r"https://[^\s]{1,500}", str(url).strip()):
                raise CommandError("origin.url: an https:// URL")
            out["originUrl"] = str(url).strip()
    return out


def needs_context(w, item, ctx):
    """The shape guard on a card: the item says what it is about and where it came from first."""
    have = {**(item or {}), **ctx}
    missing = [k for k in ("about", "origin") if not have.get(k)]
    if missing:
        key = (item or {}).get("key") or "the new item"
        raise CommandError(
            f"{key} has no {' or '.join(missing)}: write the item's context first, so the card can be answered "
            f"from the page alone ({w.desk.prefix}.item.put {{\"key\", \"about\": what the work is and why, \"origin\": "
            '{"text", "url"} where it came from, "now": what is happening}, or send them with this card.put); nothing changed')


def new_item(w, p):
    """A new item, of any job: the core's fields from the orchestrator, then the desk's own."""
    key = f"{w.desk.item_prefix}{w.next_id()}"
    stage = stage_of(p) or (w.desk.intake.stage if w.desk.intake else "new")
    item = {"key": key, "stage": stage, "state": "active", "history": [], "createdAt": iso(w.now()), "by": "orchestrator",
            "job": True, **item_fields(w, p, {"key": key}), **context_of(p)}
    if w.desk.new_item:
        item.update(w.desk.new_item(w, p) or {})
    return item


def put_item(w, p):
    """Create an item for any job (no key), or change one's stage, note and what it is about."""
    if w.setting_up():
        raise CommandError(SETTING_UP)
    if p.get("key"):
        it = w.item(p)
        if it.get("state") in ENDED:
            raise CommandError(f"{it['key']} has ended ({it['state']})")
        fields = {**item_fields(w, p, it), **context_of(p)}
        stage = stage_of(p)
        if p.get("prs") is not None:
            if it.get("state") in BUSY or it["key"] in w.deciding:
                raise CommandError(f"{it['key']}: a decision on it is being carried out; list its PRs after")
            prs.put(it, p["prs"], lambda m: (_ for _ in ()).throw(CommandError(m)))
        it.update({**fields, **({"stage": stage} if stage else {}), "updatedAt": w.stamp()})
        if "note" in p:
            it["note"] = note_of(p["note"])
        return {"ok": True, "key": it["key"], "stage": it.get("stage"),
                **({"prs": [prs.name_of(e, it) for e in prs.entries(it)]} if p.get("prs") is not None else {})}
    if not str(p.get("title") or "").strip():
        raise CommandError("title: what the item is, in a line")
    it = new_item(w, p)
    if p.get("prs") is not None:
        prs.put(it, p["prs"], lambda m: (_ for _ in ()).throw(CommandError(m)))
    if "note" in p:
        it["note"] = note_of(p["note"])
    it["updatedAt"] = w.stamp()
    w.store.items[it["key"]] = it
    return {"ok": True, "key": it["key"], "stage": it["stage"],
            "note": "write its card when it needs the maintainer, or attach a session to it"}


def end_item(w, p):
    """End an item that has nothing left on GitHub: done or dropped, with a short reason. Refused
    while it has an open card or a decision, or any of its PRs is open (it ends with its PR);
    its sessions are listed for purge."""
    item = w.item(p)
    key, st = item["key"], item.get("state")
    if st in ENDED:
        raise CommandError(f"{key} has ended already ({st})")
    if st in BUSY or key in w.deciding:
        raise CommandError(f"{key}: a decision on it is being carried out; finish or fail it first")
    if item.get("card"):
        raise CommandError(f"{key} has an open card; withdraw it with {w.desk.prefix}.card.drop first")
    how = p.get("as")
    if how not in ("done", "dropped"):
        raise CommandError('as: "done" or "dropped"')
    why = " ".join(str(p.get("why") or "").split())
    if not why or len(why) > 200:
        raise CommandError("why: a short reason, at most 200 characters, shown as its result")
    for e in prs.entries(item):
        if e.get("state") in prs.ENDED:
            continue
        try:
            if e.get("pr"):
                live = w.gh.get(f"repos/{e['repo']}/pulls/{e['pr']}", etag=False) or {}
                if live.get("state") == "open":
                    raise CommandError(f"{key}: PR #{e['pr']} is open; the item ends with it (merged or closed)")
            elif e.get("branch"):
                owner = e["repo"].split("/")[0]
                open_ = w.gh.get(f"repos/{e['repo']}/pulls?state=open&head={owner}:{e['branch']}", etag=False) or []
                if open_:
                    raise CommandError(f"{key}: PR #{open_[0].get('number')} is open for {e['branch']}; the item ends "
                                       "with it (merged or closed)")
        except GhError as x:
            raise CommandError(f"GitHub did not answer: {short_reason(x)}; try again") from None
    purge = [{"session": s["session"], "run": w.purge_cmd(s["session"])} for s in w.item_sessions(item)]
    w.end(item, how, why[0].upper() + why[1:] + ("" if why.endswith((".", "!", "?")) else "."))
    return {"ok": True, "key": key, "state": how, **({"purge": purge} if purge else {}),
            **({"note": "purge each session with its run line, then session.forget"} if purge else {})}


UPDATES_MAX, UPDATE_MAX = 30, 300


def update_item(w, p):
    """A dated line on the item's feed of updates: a result or progress, for the maintainer to
    read on its page; no card, no click. The feed keeps its last 30."""
    item = w.item(p)
    text = " ".join(str(p.get("text") or "").split())
    if not text:
        raise CommandError("text: the update, a short plain line")
    if len(text) > UPDATE_MAX:
        raise CommandError(f"text: at most {UPDATE_MAX} characters ({len(text)} sent); say the rest on a card or in "
                           "the session")
    at = iso(w.now())
    item["updates"] = [*(item.get("updates") or []), {"at": at, "text": text}][-UPDATES_MAX:]
    item["lastUpdate"] = at  # not updatedAt: a card being read stays the one clicked on
    return {"ok": True, "key": item["key"], "updates": len(item["updates"])}


def put_card(w, p):
    """Write the item's card (with "kind"), create an item (no key), or change the open card's note,
    body or rec. The core checks the shape; the desk's check_card the rest."""
    if w.setting_up():
        raise CommandError(SETTING_UP)
    desk = w.desk
    item = w.store.items.get(str(p["key"])) if p.get("key") else None
    if p.get("key") and not item:
        raise CommandError(f"no item {p['key']!r}")
    if item and (item.get("state") in BUSY or item["key"] in w.deciding):
        raise CommandError(f"{item['key']}: the maintainer decided it and the decision is {item.get('state')}; carry "
                           f"it out with its steps, or fail it with {desk.prefix}.decision.fail; nothing changed")
    if item and item.get("state") in ENDED:
        raise CommandError(f"{item['key']} has ended ({item['state']}); it takes no card")
    if "kind" not in p:
        if not item or not item.get("card"):
            raise CommandError('send "kind" and "body" to write a card')
        return place(w, item, p)
    kind = desk.kind(p.get("kind"))
    if not kind:
        raise CommandError(f"kind: one of {', '.join(k.id for k in desk.kinds)}")
    ctx = context_of(p)
    needs_context(w, item, ctx)
    stage = stage_of(p)
    warnings = []
    own = kind.id in ("question", "task")  # the core's kinds: their shape is checked here alone
    # a question card's questions say it all; its body is optional context
    optional = kind.id == "question" and not (isinstance(p.get("body"), str) and p["body"].strip())
    card = {"kind": kind.id, "body": "" if optional else cut_at_line(text_of(p.get("body"), BODY_MAX * 2, "body"), BODY_MAX),
            "asOf": iso(w.now())}
    shown = {}
    for s in kind.shown:
        v = (p.get("shown") or {}).get(s.field) if isinstance(p.get("shown"), dict) else None
        if s.optional and not v:
            continue  # the desk's own check fills it (a merge card's admin reason)
        shown[s.field] = text_of(v, 200 if s.format == "plain" else 16000, f"shown.{s.field}")
        if s.format == "plain":
            shown[s.field] = " ".join(shown[s.field].split())
    if shown:
        card["shown"] = shown
    if kind.id == "question":
        card["questions"] = question.questions(p)
        card["rec"] = "submit"
    elif kind.id == "task":
        card["steps"] = question.steps(p)
        card["rec"] = "done"
    elif kind.choices:
        card["choices"] = choices_of(p)
    if kind.ticks:
        card["ticks"] = ticks_of(p)
    if p.get("rec") is not None and not own:
        if p["rec"] not in {b.action for b in kind.buttons}:
            raise CommandError(f"rec: one of {', '.join(b.action for b in kind.buttons)}")
        card["rec"] = p["rec"]
    new = item is None
    if new:
        item = new_item(w, p)
    if p.get("from") is not None:
        card["source"] = w.source(item, str(p["from"]), str(p.get("session") or "") or None)
    if own and p.get("session") and not card.get("source"):
        sid = str(p["session"])
        if sid not in {s["session"] for s in w.item_sessions(item)}:
            raise CommandError(f"session: {sid} is not a session of {item['key']}; attach it first")
        card["session"] = sid
    if "media" in p:  # a pick of the session's own files, on any card
        card["media"], warnings = media_of(w, item, p, (card.get("source") or {}).get("session") or card.get("session"))
    if kind.id in posts.KINDS:
        card = posts.check(w, item, card, p)
    elif not own:
        card = desk.check_card(w, item, card, p)
    if not item.get("title"):
        raise CommandError("title: what the item is, in a line")
    old = item.get("card")
    if old:
        flow.close_card(w, item, None, "Replaced by a new card.")
    card["n"] = (old or {}).get("n", max([h.get("n") or 0 for h in item.get("history") or []] or [0])) + 1
    item.update({"card": card, "state": "open", "decision": None, "result": None, "updatedAt": w.stamp(),
                 **({"stage": stage} if stage else {})})
    if "note" in p:
        item["note"] = note_of(p["note"])
    item.update(ctx)
    w.store.items[item["key"]] = item
    w.show_media(item["key"])
    return {"ok": True, "key": item["key"], "card": card["n"], "stage": item["stage"],
            **({"warnings": warnings} if warnings else {})}


def place(w, item, p):
    c = item["card"]
    stage = stage_of(p)
    if stage:
        item["stage"] = stage
    if "note" in p:
        item["note"] = note_of(p["note"])
    if isinstance(p.get("body"), str) and p["body"].strip():
        c["body"] = cut_at_line(p["body"].strip(), BODY_MAX)
    if p.get("rec") is not None and c["kind"] == "question":
        raise CommandError("rec: a question card recommends an option per question; send the card again to change it")
    elif p.get("rec") is not None:
        k = w.desk.kind(c["kind"])
        if p["rec"] not in {b.action for b in k.buttons}:
            raise CommandError(f"rec: one of {', '.join(b.action for b in k.buttons)}")
        c["rec"] = p["rec"]
    item["updatedAt"] = w.stamp()
    return {"ok": True, "key": item["key"], "card": c.get("n")}


def drop_card(w, p):
    item = w.item(p)
    if item.get("state") in BUSY or item["key"] in w.deciding:
        raise CommandError(f"{item['key']}: the maintainer decided it; carry the decision out or fail it first")
    if not item.get("card"):
        raise CommandError(f"{item['key']} has no open card")
    flow.close_card(w, item, None, "Withdrawn by the orchestrator.")
    item.update({"state": "active", "updatedAt": w.stamp()})
    return {"ok": True, "key": item["key"]}


# ---- sessions --------------------------------------------------------------------------------

def attach(w, p):
    """Track a session: one the orchestrator started from a start plan (its brief goes into the
    session's aoe artifact folder), or any live aoe session it takes on, in any profile, with any
    tool, for an item ("key") or a new one ("title"). Its result files are watched in its artifact
    folder. Refused only for the orchestrator's own session, a session another item holds, or one
    aoe does not list in that profile."""
    sid = str(p.get("session") or "")
    if not sid or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", sid):
        raise CommandError("session: the aoe session id")
    role = w.desk.role(str(p.get("role") or "job"))
    if not role:
        raise CommandError(f"role: one of {', '.join(r.name for r in [*w.desk.roles, w.desk.role('job')])}")
    if sid == w.store.data["orch"]["session"]:
        raise CommandError("that is your own session")
    item = w.item(p) if p.get("key") else None
    known = w.store.data["sessions"].get(sid)
    if known:
        if item and known.get("key") == item["key"]:
            return {"ok": True, "session": sid, "key": item["key"], "note": "already tracked"}
        raise CommandError(f"session {sid} works on {known.get('key')}")
    if item and item.get("state") in ENDED:
        raise CommandError(f"{item['key']} has ended ({item['state']})")
    slug = str(p.get("brief") or "")
    src = w.store.path.parent / "briefs" / f"{slug}.md"
    if slug and (not re.fullmatch(r"[a-z0-9._-]{1,120}", slug) or not src.is_file()):
        raise CommandError(f"no brief {slug!r}: send the \"brief\" from the start plan, or none for a session you "
                           "brief yourself")
    profile, row = session_in_profile(w, sid, p)
    tool = session_tool(row, p)
    if not item:
        if w.setting_up():
            raise CommandError(SETTING_UP)
        item = new_item(w, {**p, "title": p.get("title") or row.get("title") or sid})
        item["updatedAt"] = w.stamp()
        w.store.items[item["key"]] = item
    first = item.get("session") not in w.store.data["sessions"]
    d = w.aoe_dir / "artifacts" / sid
    try:
        d.mkdir(parents=True, exist_ok=True)
        if slug:
            shutil.copyfile(src, d / "brief.md")
    except OSError as e:
        raise CommandError(f"could not put the brief in {d}: {e}") from None
    sandbox = p.get("sandbox") is True
    w.store.data["sessions"][sid] = {"session": sid, "key": item["key"], "role": role.name, "title": row.get("title") or "",
                                     "created": iso(w.now()), "state": "running", "sandbox": sandbox, "files": {},
                                     **({"tool": tool} if tool else {}), **({"profile": profile} if profile else {}),
                                     **({} if slug else {"adopted": True})}
    if first:
        item["session"] = sid
    item["updatedAt"] = w.stamp()
    inside = "/aoe/artifacts" if sandbox else str(d)
    results = {f.name: str(d / f"{f.name}.json") for f in role.files}
    files = ", ".join(f.name + ".json" for f in role.files)
    if slug:
        say = f"Read {inside}/brief.md and do what it says; write your result files in {inside}."
        out = {"ok": True, "session": sid, "key": item["key"], "tool": tool, **session_lines(w, sid, say),
               "results": results}
    else:
        say = (f"The {w.desk.title} follows this session for {item['key']}. Write your result files as JSON in "
               f"{inside}: {files}. Each one you write (or write again) reaches the desk.")
        out = {"ok": True, "session": sid, "key": item["key"], "tool": tool, "role": role.name, "folder": inside,
               "results": results, **session_lines(w, sid, say),
               "note": (f"tell it its job on {item['key']} and where its result files go ({files} in {inside}); the "
                        "send line says the second part")}
    if first and w.desk.attached:
        out.update(w.desk.attached(w, item, sid) or {})
    return out


def session_in_profile(w, sid, p):
    """The attach's profile ("profile": the one the orchestrator started the session in, else the
    plugin's own) and the session's row there; refuses when aoe has no such profile, or no live
    session sid in it. The profile comes back "" for the plugin's own."""
    profile = str(p.get("profile") or "").strip()
    if profile and not PROFILE.fullmatch(profile):
        raise CommandError("profile: the aoe profile name you started the session in (-p), or leave it out for "
                           "the plugin's own")
    if profile == (w.cfg.get("profile") or ""):
        profile = ""
    if profile:
        names = w.profiles()
        if names is None:
            raise CommandError("aoe did not list its profiles; try again")
        if profile not in names:
            raise CommandError(f"aoe has no profile {profile!r} (aoe profile list): attach with the profile you "
                               "started the session in")
    row = w.session_row(sid, profile) if profile else w.session_row(sid)
    where = f" in profile {profile}" if profile else (f" in profile {w.cfg['profile']}" if w.cfg.get("profile")
                                                      else " in the plugin's own profile")
    if row is None:
        raise CommandError(f"aoe did not list the sessions{where}; try again")
    if not row or row.get("trashed"):
        raise CommandError(f"aoe lists no live session {sid}{where}: attach with the profile you started it in")
    return profile, row


def session_tool(row, p):
    """The session's harness, as aoe lists it; an attach that names another one is refused."""
    said = str(p.get("tool") or "").strip()
    listed = str(row.get("tool") or "").strip()
    if said and listed and said.lower() != listed.lower():
        raise CommandError(f"aoe lists session {row.get('id')} with tool {listed}, not {said}")
    return clip(listed or said, 40)


def session_lines(w, sid, say):
    """The lines the orchestrator runs about a session, with its profile's -p: they read it
    through aoe (its status and pane), whatever its harness."""
    f = w.spflag(sid)
    return {**({"send": f"aoe {f}send {sid} {shlex.quote(say)}"} if say else {}),
            "status": f"aoe {f}session show {sid} --json",
            "capture": f"aoe {f}session capture {sid} --json --strip-ansi",
            "purge": w.purge_cmd(sid)}


def forget(w, p):
    sid = str(p.get("session") or "")
    o = w.store.data["orch"]
    if not sid:
        raise CommandError("session: the aoe session id")
    if sid == o["session"]:
        raise CommandError("that is your own session")
    known = sid in w.store.data["sessions"] or sid in w.store.data["trashed"] or sid in o["old"]
    row = w.session_row(sid) if known else {}
    trashed = bool(row and row.get("trashed"))
    w.gone(sid, "in aoe's trash" if trashed else "forgotten by the orchestrator", trashed=trashed)
    o["old"] = [x for x in o["old"] if x != sid]
    if not known:
        return {"ok": True, "session": sid, "note": "the desk did not track it"}
    out = {"ok": True, "session": sid}
    if trashed:
        out["purge"] = w.purge_cmd(sid)
        out["warning"] = f"it is in aoe's trash, where it still holds the disk and counts toward the cap: run {w.purge_cmd(sid)}"
    return out


# ---- GitHub and instructions ----------------------------------------------------------------

SETTING_UP = ("the desk is not set up yet: ask the maintainer how they want it to work, as your brief says, "
              "and save their instructions with instructions.put first")


def github_read(w, p):
    if w.setting_up():
        raise CommandError(SETTING_UP)
    if w.paused():
        raise CommandError("the desk is paused; the maintainer resumes it")
    w.queue_read()
    return {"ok": True, "queued": True, "note": "the read of every watched repository starts now"}


def instructions_put(w, p):
    entry, problem = instructions_entry(p)
    if problem:
        raise CommandError(problem)
    v = w.save_rules(entry["text"], "orchestrator", "orchestrator", entry["why"])
    return {"ok": True, "version": v["id"] if v else None, **({} if v else {"note": "the same text: nothing changed"})}


# name -> (handler, timeout_ms); the manifest names each with the desk's prefix
CORE = {
    "brief": (brief, 10000), "events": (events, 10000), "state": (state, 10000), "view.set": (view_set, 10000),
    "item.put": (put_item, 10000), "item.update": (update_item, 10000), "item.end": (end_item, 30000), "card.put": (put_card, 60000), "card.drop": (drop_card, 10000),
    "decision.take": (flow.take, 10000), "decision.fail": (flow.fail, 10000),
    "session.attach": (attach, 30000), "session.forget": (forget, 10000),
    "github.read": (github_read, 10000), "instructions.put": (instructions_put, 10000),
}


def handlers(desk):
    """Every command of the desk: name -> handler(worker, params). A desk's override of a core
    command takes its place."""
    out = {f"{desk.prefix}.{n}": h for n, (h, _) in CORE.items()}
    for n, h in desk.overrides.items():
        out[f"{desk.prefix}.{n}"] = h[0] if isinstance(h, tuple) else h
    for e in desk.effects:
        out[e.command] = flow.effect_command(e)
    for n, (h, _) in desk.extra.items():
        out[n] = h
    return out


def env_flag(name):
    return os.environ.get(name) == "1"
