"""Text for the terminal: nothing in it controls the terminal, and it fits its width in cells."""
import re
import unicodedata

ESCAPES = re.compile(r"(?:\x1b\[|\x9b)[0-?]*[ -/]*[@-~]|(?:\x1b[\]P_^X]|[\x90\x98\x9d\x9e\x9f])[^\x07\x1b\x9c]*(?:\x07|\x1b\\|\x9c)?|\x1b[ -/]*[0-~]")


def clean(s):
    """One line, without escape sequences, controls, invisible or direction-turning characters."""
    s = re.sub(r"[\r\n\u2028\u2029]+", " ", ESCAPES.sub("", str(s or ""))).replace("\t", "    ")
    return "".join(c for c in s if unicodedata.category(c)[0] != "C" and c not in "\ufe0e\ufe0f")


def cell(c):
    return 0 if unicodedata.category(c) in ("Mn", "Me") else 2 if unicodedata.east_asian_width(c) in "WF" else 1


def cells(s):
    return sum(map(cell, s))


def head(s, width):
    """How many characters of s fit in the width."""
    used = 0
    for i, c in enumerate(s):
        used += cell(c)
        if used > width:
            return i
    return len(s)


def fit(s, width):
    return s if cells(s) <= width else s[:head(s, max(0, width - 1))] + "…" * (width > 0)


def pad(s, width):
    s = fit(s, width)
    return s + " " * (width - cells(s))


def wrap(s, width):
    """The lines of s, broken at spaces where it can be."""
    return [x for _, x in wrapped(s, width)]


def wrapped(s, width):
    """The same, each with what was dropped before it."""
    out, gap, width = [], "", max(2, width)
    while cells(s) > width:
        n = head(s, width)
        cut = n if s[n] == " " else s.rfind(" ", 1, n)
        if cut <= len(s) - len(s.lstrip()):
            cut = n
        x, rest = s[:cut].rstrip(), s[cut:].lstrip()
        out.append((gap, x))
        gap, s = s[len(x):len(s) - len(rest)], rest
    return [*out, (gap, s)]
