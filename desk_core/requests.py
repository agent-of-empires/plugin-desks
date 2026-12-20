"""Why a work session stopped: the newest NEED-, PLAN-, DONE-, SLOT-, READY or QUESTION line in the state files it writes in its
folder (`state`, `state.md`, `state.txt`, there or one folder down), read when it turns Idle or Waiting. The desk only
reports it, as text the session wrote: nothing acts on it."""
import hashlib
import os
import re
import stat
import unicodedata

from . import folder as folders

NAMES = ("state", "state.md", "state.txt")
DIRS_MAX = 20  # folders looked into for a `state`
TAIL = 8 * 1024  # bytes read from a file's end
LINE_MAX = 300
KEPT = 20  # lines already reported, per session
LINE = re.compile(r"^(?:(?:NEED|PLAN|DONE|SLOT)-\S|(?:READY|QUESTION)\b)")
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


def last_line(folder, rel, size):
    try:
        _, data = folders.part(folder, rel, max(0, size - TAIL), TAIL)
    except OSError:
        return None
    lines = data.decode(errors="replace").splitlines()[1 if size > TAIL else 0:]  # the first may be cut
    return next((x for x in (clean(x) for x in reversed(lines)) if LINE.match(x)), None)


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
