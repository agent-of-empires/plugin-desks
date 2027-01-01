"""The session panes of the active card: the work session's diff, its terminal, its agent status and the item's links.

The page bridge can open a session in aoe's split pane but cannot put a session's own side panels inside the page.
So the worker reads the data and the page (or the terminal view) draws it:

- diff: git diff of the item's branch against its base (or the project's HEAD when no base is set), from the
  registered project's checkout;
- terminal: the last lines of the item's session pane (`aoe session capture`);
- agent: the item's tracked sessions and their aoe status;
- links: the GitHub issue and PR links, and any other origin link (such as Linear), with the PR status line.

Only the panes relevant to the current item are made. A snapshot is kept for a few seconds so the page and the
terminal view do not run git and the aoe CLI on every request.
"""
import contextlib
import subprocess
import time

from . import plain, state

DIFF_MAX = 8000  # characters of a diff sent to the page
TERM_LINES = 40  # lines read from the session pane
TERM_MAX = 4000  # characters of them sent to the page
DEADLINE = 7.0  # seconds for the whole collection, below the 10 s provider limit (aoe-plugin.toml)
MIN_LEFT = 0.5  # seconds left needed to try a capture again
TTL = 10  # seconds a snapshot is kept while the item does not change
KEEP = 30  # snapshots kept, the oldest dropped
VIEW_DIFF_LINES = 12  # lines of the diff in the terminal view's card
VIEW_TERM_LINES = 8  # lines of the terminal in the terminal view's card
PANES = ("diff", "terminal", "agent", "links")


def _lock(w):
    lock = getattr(w, "lock", None)
    return lock.released() if lock is not None and hasattr(lock, "released") else contextlib.nullcontext()


def _text(raw):
    """Bytes of a command's output as text: undecodable bytes become U+FFFD, never an error."""
    return raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else raw


def _git(w, project, args, until=None):
    """(code, stdout, stderr) of one git command in the project, or None when git can't run or time runs out."""
    timeout = 10 if until is None else min(10, until - time.monotonic())
    if timeout <= 0:
        return None
    try:
        with _lock(w):
            r = subprocess.run(["git", "-C", project, *args], capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.returncode, _text(r.stdout), _text(r.stderr)


def diff_of(w, it, until=None):
    """The diff of the item's branch against its base, or None when there is no branch, no project or git fails."""
    branch = it.get("branch")
    repo = it.get("repo") or ""
    project = w.project_for(repo) if repo else ""
    if not branch or not project or not isinstance(branch, str):
        return None
    base = str(it.get("base") or "HEAD")
    for spec in (f"{base}...{branch}", f"{base}..{branch}"):
        got = _git(w, project, ["diff", "--no-color", "--no-ext-diff", spec, "--"], until)
        if got is None or got[0] != 0:
            continue
        text = got[1].strip("\n")
        note = ""
        if len(text) > DIFF_MAX:
            text = text[:DIFF_MAX]
            note = f"The diff is long: showing its first {DIFF_MAX} characters. Run git diff {spec} to see all of it."
        return {"branch": branch, "base": base, "text": text, **({"note": note} if note else {})}
    return None


def terminal_of(w, it, until=None):
    """The last lines of the item's session pane, or None when the item has no session or its pane can't be read."""
    sid = it.get("session")
    if not isinstance(sid, str) or not sid:
        return None
    timeout = 20 if until is None else min(20, until - time.monotonic())
    if timeout <= 0:
        return None
    prof = w.profile_of(sid) if hasattr(w, "profile_of") else None
    try:
        code, out, _err = w.run_aoe([*(["-p", prof] if prof else []), "session", "capture", sid, "-n", str(TERM_LINES), "--strip-ansi"], timeout=timeout)
    except Exception:
        return None
    if code != 0:
        return None
    text = out.rstrip("\n")
    note = ""
    if len(text) > TERM_MAX:
        text = text[-TERM_MAX:]
        note = "Showing the last lines of the session's terminal."
    status = next((s.get("lastStatus") for s in w.item_sessions(it) if s.get("session") == sid), None)
    return {"session": sid, **({"status": status} if status else {}), "text": text, **({"note": note} if note else {})}


def agent_of(w, it):
    """The item's sessions and their aoe status, or None when the item has no session."""
    sid = it.get("session")
    if not isinstance(sid, str) or not sid:
        return None
    live = w.session_is_live if hasattr(w, "session_is_live") else (lambda s: not s.get("archived"))
    rows = []
    for s in sorted(w.item_sessions(it), key=lambda s: not live(s)):
        rows.append({"id": s["session"], **{k: s[k] for k in ("role", "title") if s.get(k)},
                     **({"status": s["lastStatus"]} if s.get("lastStatus") else {}),
                     "state": state.session_state(s), "live": bool(live(s)), "current": s["session"] == sid})
    if not rows:
        rows = [{"id": sid, "current": True}]
    return {"session": sid, "sessions": rows}


def _link_rows(it):
    url, pr = state.links(it)
    out = []
    if plain.web(url):
        out.append({"label": f"#{it['num']}" if it.get("num") else "Item", "url": url})
    if pr and plain.web(pr):
        out.append({"label": "Pull request", "url": pr})
    origin = it.get("originUrl")
    if plain.web(origin) and all(origin != x["url"] for x in out):
        label = " ".join(str(it.get("origin") or "").split()) or "Origin"
        out.append({"label": label[:40], "url": origin})
    return out


def links_of(w, it):
    """The item's GitHub/Linear links and its PR status line, or None when it has neither."""
    items = _link_rows(it)
    todo = (it.get("watch") or {}).get("todo")
    if not items and not todo:
        return None
    return {"items": items, **({"todo": todo} if todo else {})}


def available(w, it):
    """The panes the item can have, in the order the page shows them. No subprocess runs here."""
    out = []
    if it.get("branch") and it.get("repo") and w.project_for(it["repo"]):
        out.append("diff")
    if it.get("session"):
        out += ["terminal", "agent"]
    if _link_rows(it) or (it.get("watch") or {}).get("todo"):
        out.append("links")
    return out


def revision(it):
    """A value that changes when the item, its open card or its answer is replaced."""
    c = it.get("card") if isinstance(it.get("card"), dict) else None
    a = it.get("answer") if isinstance(it.get("answer"), dict) else {}
    return (it.get("updatedAt"), id(c) if c is not None else None,
            (c or {}).get("n"), (c or {}).get("at"), bool(a), a.get("at"))


def snapshot(w, it, until=None):
    """The item's panes now, from a short-lived cache; {ok, key, session, panes}. `until` is the monotonic deadline
    for the whole collection; without one, the collection gets DEADLINE seconds from now."""
    key = str(it.get("key") or "")
    sig = (it.get("session"), it.get("branch"), it.get("base"), it.get("updatedAt"),
           (it.get("card") or {}).get("n"), (it.get("watch") or {}).get("todo"))
    cache = getattr(w, "panes_cache", None)
    if cache is None:
        cache = {}
        try:
            w.panes_cache = cache
        except Exception:
            pass
    at = time.monotonic()
    hit = cache.get(key)
    if hit and hit[0] + TTL > at and hit[1] == sig:
        return hit[2]
    if until is None:
        until = time.monotonic() + DEADLINE
    made = {}
    if it.get("branch") and it.get("repo"):
        got = diff_of(w, it, until)
        if got is not None:
            made["diff"] = got
    if it.get("session"):
        got = terminal_of(w, it, until)
        if got is not None:
            made["terminal"] = got
        got = agent_of(w, it)  # no subprocess: always collected, also when time ran out
        if got is not None:
            made["agent"] = got
    got = links_of(w, it)
    if got is not None:
        made["links"] = got
    data = {"ok": True, "key": key, "session": it.get("session") or None, "panes": made}
    cache[key] = (at, sig, data)
    for old in list(cache)[:-KEEP]:
        del cache[old]
    return data
