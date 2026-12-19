"""What a work session says in the state files it writes in its folder (`state`, `state.md`, `state.txt`, there or one
folder down). Why it stopped: the newest NEED-, PLAN-, DONE-, SLOT-, READY or QUESTION line, read when it turns Idle or
Waiting. And whether it asks for a turn to compile, in whatever words, read at each tick. The desk only reports both,
as text the session wrote: nothing acts on it."""
import hashlib
import os
import re
import stat
import time
import unicodedata
from datetime import datetime, timezone

from . import folder as folders
from .times import iso

NAMES = ("state", "state.md", "state.txt")
DIRS_MAX = 20  # folders looked into for a `state`
TAIL = 8 * 1024  # bytes read from a file's end
LINE_MAX = 300
KEPT = 20  # lines already reported, per session
LINE = re.compile(r"^(?:(?:NEED|PLAN|DONE|SLOT)-\S|(?:READY|QUESTION)\b)")
TURN = r"\b(?:rust|compile|build)[ _-]?slots?\b|\bcompile line\b"
# a line on a turn to compile, and those that say one is had or over
ABOUT_TURN = re.compile(rf"^SLOT\b|^READY\W*$|^(?:READY|NEED)\b.*\b(?:slots?|compil\w*|builds?|cargo|rust|bench\w*|measur\w*)\b|{TURN}", re.I)
TURN_HAD = re.compile(r"^DONE\b|^SLOT-(?:done|over|free|end|taken|got|has|running)", re.I)
ASK_FRESH = 24 * 3600  # seconds back that a session's first read still takes an ask
ESCAPE = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)?|[PX^_][^\x1b]*(?:\x1b\\)?|.)?", re.S)


def files(folder):
    """The state files in the session's folder, newest first, as (path in the folder, its stat)."""
    try:
        with folders.opened(folder, []) as d:
            below = sorted(x for x in os.listdir(d) if not x.startswith(".")
                           and stat.S_ISDIR(os.stat(x, dir_fd=d, follow_symlinks=False).st_mode))[:DIRS_MAX]
    except OSError:
        below = []
    names = [*NAMES, *(f"{d}/{name}" for d in below for name in NAMES)]
    out = []
    for rel in names:
        try:
            out.append((rel, folders.stat(folder, rel)))
        except OSError:
            continue  # absent, a link, a pipe: none of them is read
    return sorted(out, key=lambda x: x[1].st_mtime, reverse=True)


def tail(folder, rel, size):
    """The lines at the file's end, the last one first."""
    try:
        _, data = folders.part(folder, rel, max(0, size - TAIL), TAIL)
    except OSError:
        return []
    lines = data.decode(errors="replace").splitlines()[1 if size > TAIL else 0:]  # the first may be cut
    return [clean(x) for x in reversed(lines)]


def last_line(folder, rel, size):
    return next((x for x in tail(folder, rel, size) if LINE.match(x)), None)


def clean(s):
    """One line with no control, format or direction characters, at most LINE_MAX."""
    s = " ".join("".join(c for c in ESCAPE.sub("", s) if unicodedata.category(c) not in ("Cc", "Cf")).split())
    return s if len(s) <= LINE_MAX else s[: LINE_MAX - 1] + "…"


def newest(folder, s):
    """{request, file} for the newest such line not reported for this session yet; None when there is none. Marks it
    reported."""
    if folder is None:
        return None
    for rel, st in files(folder):
        line = last_line(folder, rel, st.st_size)
        if not line:
            continue
        mark = hashlib.sha1(f"{rel}\0{line}".encode()).hexdigest()[:16]
        seen = s.setdefault("requests", [])
        if mark in seen:
            return None
        seen.append(mark)
        del seen[:-KEPT]
        return {"request": line, "file": rel}
    return None


def slot_ask(folder, s, now=None):
    """Keep in s["slot"] the turn to compile the session asks for, {request, file, at}: the last line on a turn in the
    file that changed last. It stands until its file says that the turn is over or is rewritten without it. The same
    words count again when they are added once more, or in a file rewritten since its turn was dealt with ("had"), not
    in one that only grew."""
    if folder is None:
        return
    now, first = now or time.time(), "slot" not in s
    slot = s.setdefault("slot", {"seen": {}, "ask": None})
    new = None
    for rel, st in files(folder):
        line, count, at, *end = slot["seen"].get(rel) or (None, 0, 0)
        if st.st_mtime == at:
            continue
        lines = tail(folder, rel, st.st_size)
        got = next((x for x in lines if ABOUT_TURN.search(x)), None)
        n = lines.count(got) if got else 0
        slot["seen"][rel] = [got, n, st.st_mtime, st.st_size, end_of(folder, rel, st.st_size)]
        grew = bool(end) and st.st_size > end[0] and end_of(folder, rel, end[0]) == end[1]
        again = got == line and n <= count and (grew or rel not in slot.get("had", ()))
        if not grew and rel in slot.get("had", ()):
            slot["had"].remove(rel)
        if (TURN_HAD.match(got) if got else not grew) and (slot["ask"] or {}).get("file") == rel:
            slot["ask"] = None
        if not got or TURN_HAD.match(got) or again or (first and now - st.st_mtime > ASK_FRESH):
            continue
        new = new or {"request": got, "file": rel, "at": iso(datetime.fromtimestamp(st.st_mtime, timezone.utc))}  # files come newest first
    if new:
        slot["ask"] = {**new, **{k: v for k, v in (slot["ask"] or {}).items() if k in ("at", "told", "words")}}


def end_of(folder, rel, size):
    """A mark of the bytes before `size`: the same one when the file only grew since."""
    try:
        return hashlib.sha1(folders.part(folder, rel, max(0, size - TAIL), min(size, TAIL))[1]).hexdigest()[:16]
    except OSError:
        return ""
