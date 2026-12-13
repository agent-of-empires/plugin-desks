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

from . import flow
from .config import REPO_RE
from .desk import Refused, Retry
from .facts import iso
from .flow import CommandError, ENDED, BUSY
from .orchestrator import BODY_MAX, MEMORY_LIMIT, clip, cut_at_line, instructions_entry, note_of, plain, words

PROFILE = re.compile(r"[A-Za-z0-9._-]{1,64}")  # an aoe profile name

HIDDEN = ENDED  # state lists them only when asked: a long-lived desk has many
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
        "sessions": w.session_lines(), "sessionsCounted": w.counted_sessions(),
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
    warnings = []
    card = {"kind": kind.id, "body": cut_at_line(text_of(p.get("body"), BODY_MAX * 2, "body"), BODY_MAX),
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
    if kind.choices:
        card["choices"] = choices_of(p)
    if kind.ticks:
        card["ticks"] = ticks_of(p)
    if p.get("rec") is not None:
        if p["rec"] not in {b.action for b in kind.buttons}:
            raise CommandError(f"rec: one of {', '.join(b.action for b in kind.buttons)}")
        card["rec"] = p["rec"]
    new = item is None
    if new:
        fields = desk.new_item(w, p)
        item = {"stage": desk.stages[0][0], "state": "active", "history": [], "createdAt": iso(w.now()), **fields}
    if p.get("from") is not None:
        card["source"] = w.source(item, str(p["from"]), str(p.get("session") or "") or None)
    if kind.media and "media" in p:
        card["media"], warnings = media_of(w, item, p, (card.get("source") or {}).get("session"))
    card = desk.check_card(w, item, card, p)
    old = item.get("card")
    if old:
        flow.close_card(w, item, None, "Replaced by a new card.")
    card["n"] = (old or {}).get("n", max([h.get("n") or 0 for h in item.get("history") or []] or [0])) + 1
    item.update({"card": card, "state": "open", "decision": None, "result": None, "updatedAt": w.stamp(),
                 **({"stage": kind.stage} if kind.stage else {})})
    if "note" in p:
        item["note"] = note_of(p["note"])
    w.store.items[item["key"]] = item
    w.show_media(item["key"])
    return {"ok": True, "key": item["key"], "card": card["n"], "stage": item["stage"],
            **({"warnings": warnings} if warnings else {})}


def place(w, item, p):
    c = item["card"]
    if "note" in p:
        item["note"] = note_of(p["note"])
    if isinstance(p.get("body"), str) and p["body"].strip():
        c["body"] = cut_at_line(p["body"].strip(), BODY_MAX)
    if p.get("rec") is not None:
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
    """Track a session the orchestrator started from a start plan: its brief goes into the
    session's aoe artifact folder, and its result files are watched there."""
    item = w.item(p)
    sid = str(p.get("session") or "")
    role = w.desk.role(str(p.get("role") or ""))
    if not sid or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", sid):
        raise CommandError("session: the aoe session id")
    if not role:
        raise CommandError(f"role: one of {', '.join(r.name for r in w.desk.roles)}")
    if sid == w.store.data["orch"]["session"]:
        raise CommandError("that is your own session")
    known = w.store.data["sessions"].get(sid)
    if known:
        if known.get("key") == item["key"]:
            return {"ok": True, "session": sid, "note": "already tracked"}
        raise CommandError(f"session {sid} works on {known.get('key')}")
    profile, row = session_in_profile(w, sid, p)
    tool = session_tool(row, p)
    first = item.get("session") not in w.store.data["sessions"]
    slug = str(p.get("brief") or "")
    src = w.store.path.parent / "briefs" / f"{slug}.md"
    if (slug or first) and (not re.fullmatch(r"[a-z0-9._-]{1,120}", slug) or not src.is_file()):
        raise CommandError(f"no brief {slug!r}: send the \"brief\" from the start plan"
                           + ("" if first else ", or none for a further session you brief yourself"))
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
                                     **({"tool": tool} if tool else {}), **({"profile": profile} if profile else {})}
    if first:
        item["session"] = sid
    item["updatedAt"] = w.stamp()
    inside = "/aoe/artifacts" if sandbox else str(d)
    results = {f.name: str(d / f"{f.name}.json") for f in role.files}
    if slug:
        say = f"Read {inside}/brief.md and do what it says; write your result files in {inside}."
        out = {"ok": True, "session": sid, "key": item["key"], "tool": tool, **session_lines(w, sid, say),
               "results": results}
    else:
        out = {"ok": True, "session": sid, "key": item["key"], "tool": tool, **session_lines(w, sid, None),
               "folder": inside, "results": results,
               "note": (f"brief it yourself: its job on {item['key']}, and that it writes its result files "
                        f"({', '.join(f.name + '.json' for f in role.files)}) in {inside}")}
    if not first:
        return out
    if w.desk.attached:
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
    "card.put": (put_card, 60000), "card.drop": (drop_card, 10000),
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
