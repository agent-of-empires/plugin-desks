"""The desk instructions' history: the orchestrator keeps the instructions (it changes them
with desk.instructions.put, saved at once), the maintainer can restore an earlier version, and every
change is a version here, newest last, at most HISTORY_MAX. A version holds its full text
(for Restore) and the diff from the text before it (for the page and the orchestrator)."""
import difflib

HISTORY_MAX = 50
DIFF_MAX = 8 * 1024  # a diff's bytes in the page payload and in an event turn


def diff(old, new):
    """A unified diff of the two texts, line by line, without the file header."""
    lines = difflib.unified_diff(old.splitlines(), new.splitlines(), lineterm="", n=1)
    return "\n".join(l for l in lines if not l.startswith(("---", "+++")))


def clip_diff(d):
    b = d.encode()
    if len(b) <= DIFF_MAX:
        return d
    return b[:DIFF_MAX].decode(errors="ignore").rsplit("\n", 1)[0] + "\n… (cut)"


def add(history, *, old, new, by, kind, why, at):
    """Append a version (returns it) and drop the oldest past HISTORY_MAX. by: "orchestrator"
    (the desk command, which any agent on the machine can run) or "you" (Restore on the page); kind: "orchestrator" or "restore" ("edit" and "reset" in older history)."""
    vid = max((v.get("id", 0) for v in history), default=0) + 1
    v = {"id": vid, "at": at, "by": by, "kind": kind, "why": why, "text": new, "diff": diff(old, new)}
    if old != (history[-1]["text"] if history else ""):
        v["before"] = old  # no version holds it: a text from before the history
    history.append(v)
    del history[:-HISTORY_MAX]
    return v


def listing(history):
    """The page's list, newest first: no texts, no diffs."""
    return [{k: v.get(k) for k in ("id", "at", "by", "kind", "why")} for v in reversed(history)]


def find(history, vid):
    return next((v for v in history if v.get("id") == vid), None)


def before(history, v):
    """The text that version replaced; None when the history no longer holds it."""
    if "before" in v:
        return v["before"]
    i = history.index(v)
    return history[i - 1]["text"] if i else "" if v["id"] == 1 else None


def unseen(history, seen):
    """The page's notice: the latest version a desk command saved since the one the maintainer last saw
    (`seen`, an id; None: nothing saved since the desk began to keep it), and how many there are."""
    new = [v for v in history if seen is not None and v["id"] > seen and v["by"] == "orchestrator"]
    return {**{k: new[-1][k] for k in ("id", "at", "why")}, "n": len(new)} if new else None
