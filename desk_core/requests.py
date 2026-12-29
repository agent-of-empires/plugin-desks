"""What a work session says of its own work: each new line that starts with a word in capitals (DONE-x, QUESTION: ..., SLOT wait)
in the state files it writes in its folder (`state`, `state.md`, `state.txt`, there or one folder down). The desk only
reports it, as text the session wrote: nothing acts on it."""
import hashlib
import os
import re
import stat
import unicodedata
from collections import Counter
from difflib import SequenceMatcher

from . import folder as folders

NAMES = ("state", "state.md", "state.txt")
DIRS_MAX = 20  # folders looked into for a `state`
TAIL = 8 * 1024  # bytes read from a file's end
LINE_MAX = 300
LINES = 100  # looked at in a file's end
TOLD = 20  # lines told at once, the newest
KEPT = 100  # files remembered, per session
LINE = re.compile(r"^[A-Z]{3}[A-Z0-9]*(?![\w/]|\.\w)")
SAYS = re.compile(r"^(?:NEED|PLAN|DONE|SLOT|READY|QUESTION)\b")  # says how the work stands: goes before a HEAD or a SHA
ESCAPE = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)?|[PX^_][^\x1b]*(?:\x1b\\)?|.)?", re.S)


def files(folder):
    """The state files in the session's folder, newest first, as (path in the folder, its stat)."""
    try:
        with folders.opened(folder, []) as d:
            below = sorted(x for x in os.listdir(d) if not x.startswith(".") and x.isprintable()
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


def end(folder, rel, size):
    """The file's end from the start of a line on, and where in the file that is."""
    at = max(0, size - TAIL)
    _, data = folders.part(folder, rel, at, size - at)
    whole = data.partition(b"\n")[2] if at else data  # the first may be cut
    return whole, at + len(data) - len(whole)


def lines(data):
    """Such lines in it, the last one last; not an indented one, such as pasted output."""
    return [y for x in data.decode(errors="replace").splitlines()
            if not x[:1].isspace() and LINE.match(y := clean(x))][-LINES:]


def added(rel, data, at, was):
    """The lines that were not there at the last look: those after its end when the file only grew, else those it did not have."""
    _, size, old = was
    cut = max(0, size - at)
    before = [digest(rel, x) for x in lines(data[:cut])]
    if at + len(data) > size and (not cut or b"\n" in (data[cut - 1:cut], data[cut:cut + 1])) \
            and before == old[len(old) - len(before):] and (at or len(before) == len(old)):
        return lines(data[cut:])
    found = lines(data)
    if at + len(data) < size and (size > TAIL or len(old) == LINES):
        # it got shorter and its start was out of sight: what comes before the lines it still has is old, back in sight
        same = SequenceMatcher(None, old, [digest(rel, x) for x in found], False).find_longest_match()
        old, found = old[same.a + same.size:], found[same.b + same.size:]
    had, out = Counter(old), []
    for line in found:
        if had[digest(rel, line)]:
            had[digest(rel, line)] -= 1
        else:
            out.append(line)
    return out


def clean(s):
    """One line with no control, format or direction characters, at most LINE_MAX."""
    s = " ".join("".join(c for c in ESCAPE.sub("", s) if unicodedata.category(c) not in ("Cc", "Cf")).split())
    return s if len(s) <= LINE_MAX else s[: LINE_MAX - 1] + "…"


def digest(rel, line):
    return hashlib.sha1(f"{rel}\0{line}".encode()).hexdigest()[:16]


def says(found):
    """The line of these that says how the work stands: the newest that starts with such a word, else the newest."""
    return next((x for x in reversed(found) if SAYS.match(x)), found[-1])


def news(folder, s, looks):
    """The lines, each with its file, that were not there at the last look of this kind, the newest last. s[looks] keeps
    [mtime, size, digests] of each file, and one whose mtime and size are the same is not read. The first look gives one
    line only, and none that a version before "lines" told."""
    if folder is None:
        return []
    first = looks not in s
    seen, out = s.setdefault(looks, {}), []
    for rel, st in reversed(files(folder)):
        at, was = [st.st_mtime_ns, st.st_size], seen.get(rel) or [0, 0, []]
        if was[:2] == at or not st.st_size:  # empty: about to be written anew
            continue
        try:
            data, start = end(folder, rel, st.st_size)
        except OSError:
            continue
        found = lines(data)
        seen.pop(rel, None)
        seen[rel] = [*at, [digest(rel, x) for x in found]]
        if first:
            out = [(says(found), rel)] if found else out
        else:
            out += [(x, rel) for x in added(rel, data, start, was)]
    for rel in list(seen)[:-KEPT]:
        del seen[rel]
    if first and out and digest(out[0][1], out[0][0]) in s.get("requests", []):
        return []
    return out


def newest(folder, s):
    """What the session stopped with, for its item; None when nothing is new since its last stop."""
    out = news(folder, s, "stops")
    return says([x for x, _ in out]) if out else None


def new(folder, s):
    """{request, file, earlier?}: the newest line since the last tick or stop, and the ones before it; None without any."""
    out = news(folder, s, "lines")
    return told([x for x, _ in out], out[-1][1]) if out else None


def told(found, rel):
    *earlier, line = found[-TOLD:]
    return {"request": line, "file": rel, **({"earlier": earlier} if earlier else {})}


def join(was, got):
    """Two of them as one: `was` is not read yet."""
    return told([*was.get("earlier", []), was["request"], *got.get("earlier", []), got["request"]], got["file"])


def is_plan(got):
    """Whether it can wait for the next message: a plan, with nothing else before it."""
    return all(re.match(r"PLAN\b", x) for x in [got["request"], *got.get("earlier", [])])
