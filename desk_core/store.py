"""The desk store: one JSON file the plugin owns, written atomically.

The host gives a worker no data directory (it sets only AOE_PLUGIN_ID and AOE_PLUGIN_WORKER_ID,
with the plugin directory as cwd, which an update replaces), so the store lives at
~/.agent-of-empires/plugin-data/<plugin id>/<desk id>/desk.json, a folder per desk. DESK_DATA_DIR
overrides the plugin folder (tests); a relative one is read from the home folder, for the worker and
the terminal view alike. A store of an older version, from before the first release,
is moved aside like one that does not parse.
"""
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

VERSION = 2  # 2: one card kind, answers, messages and feeds
HISTORY_MAX = 30  # closed cards kept on an item: what each showed, what was answered, what was done


def data_dir(plugin_id):
    env = os.environ.get("DESK_DATA_DIR")
    if env:
        return Path.home() / env
    return Path.home() / ".agent-of-empires" / "plugin-data" / plugin_id


def empty():
    return {
        "version": VERSION,
        "items": {},      # key -> item (docs/framework.md "Items and cards")
        "nextId": 1,      # the next item number
        "sessions": {},   # session id -> a session the desk started and tracks
        "trashed": {},    # sessions in aoe's trash, their records kept (and counted) until purged or restored
        "relays": [],     # not yet in their session: answers read {session, key, card, text}, PR notices {session, key, text, news}
        "prFiles": {},    # session id -> {file: the read in it}: its item's PRs in its folder (handout.py)
        "acpSaid": {},    # session id -> how many notices a structured session's history held at the last one raised; "<id>:rl" -> the seq of the last quota frame raised
        "orch": None,     # the orchestrator's state (orchestrator.empty_state)
        "status": {"lastPass": None},
        "look": {},       # the look for new work (look.py): {repos: {repo: {etag, at}}, told}
        "focus": None,
        "aside": False,   # the maintainer says what they type is not about the focused card
        "recent": [],
        "feed": [],       # the desk's old conversation, from before the page dropped it: kept, not shown
        "paused": None,   # when the maintainer paused the desk (ISO time); None: running
        "schedule": None,  # working-hours schedule: None off; else {days, start, end}
        "scheduleHoldUntil": None,  # manual Resume holding the desk running through an off window (ISO time)
        "instructions": None,  # the desk instructions; None: not set up yet
        "rulesHistory": [],
        "dream": {},      # when it last dreamed and what came of it (dream.py)
        "notify": False,  # whether the maintainer wants a notification for each new card
        "orchestrator": {},  # {agent?, model?}: this desk's orchestrator session overrides over the global settings
        "every": None,    # minutes between two batches of them (times.EVERY); None: as all desks
        "batch": [],      # what waits for the next batch (phone.py): {kind, key, n, at, every, text?}
        "listFolds": {},
        "listLayout": {},  # the card list's width and hidden state, as the page last left them
    }


def write_json(path, data, compact=False):
    write_text(path, json.dumps(data, separators=(",", ":"), sort_keys=True) if compact else json.dumps(data, indent=1, sort_keys=True))


def write_text(path, text):
    """A file only its owner reads, whole or not at all: a temporary file beside it, then a rename."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".desk.", suffix=path.suffix, dir=path.parent)
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass
        raise


def set_aside(path, why):
    """A file that can't be used, out of the way of the next save."""
    dest = path.with_name(f"{path.name}.unreadable-{int(time.time())}")
    try:
        os.replace(path, dest)
        print(f"desk: {path} is unreadable: {why}; moved to {dest}, starting empty", file=sys.stderr, flush=True)
    except OSError as e:
        print(f"desk: {path} is unreadable: {why}; could not move it ({e})", file=sys.stderr, flush=True)


def held(data):
    """Every dict and list in it, each with what it holds now, for put_back."""
    out, todo = [], [data]
    while todo:
        x = todo.pop()
        out.append((x, x.copy()))
        todo += [v for v in (x.values() if isinstance(x, dict) else x) if isinstance(v, (dict, list))]
    return out


def put_back(was):
    """Each holds again what it held. They are the same ones: whoever had one goes on with it."""
    for x, had in was:
        x.clear()
        (x.update if isinstance(x, dict) else x.extend)(had)


class Damaged(ValueError):
    """The store's file was read and is no store: it stays as it is."""


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.data = self.load()
        self.written = self.on_disk()
        self.closed = False  # no save from here on: its desk was removed, or another store has its place

    def load(self):
        """The store, or a fresh one when there is none. A file that does not parse (cut short, hand-edited) is Damaged,
        and one that can't be read at all an OSError: what it holds may be whole."""
        try:
            with open(self.path) as f:
                data = json.load(f)
        except FileNotFoundError:
            data = {}
        except (ValueError, RecursionError) as e:
            raise Damaged(f"it does not parse ({type(e).__name__}: {e})") from None
        if not isinstance(data, dict):
            raise Damaged(f"it holds a {type(data).__name__}, not an object")
        if data.get("version") == 1:
            data = self.set_aside("it is of version 1, from before the first release")
        data.pop("rulesSeen", None)  # from when the page gave notice of a change to the instructions
        base = empty()
        base.update(data)
        # a null or wrongly typed section reads as empty, like a missing one
        for k, v in empty().items():
            if v is not None and not isinstance(base.get(k), type(v)):
                base[k] = v
        from .orchestrator import empty_state
        orch = base["orch"] if isinstance(base.get("orch"), dict) else {}
        orch.pop("fresh", None)  # a handover under way when the plugin still had Fresh orchestrator
        base["orch"] = {**empty_state(), **orch}
        for k, v in empty_state().items():
            if v is not None and not isinstance(base["orch"].get(k), type(v)):
                base["orch"][k] = v
        # left by the compile line of 0.7: nothing else ends such a wait
        for it in base["items"].values():
            if isinstance(it, dict) and isinstance(it.get("waits"), dict) and it["waits"].get("line"):
                it["waits"] = None
        for s in base["sessions"].values():
            if isinstance(s, dict):
                s.pop("slot", None)
        # a working-hours schedule must have the right shape and usable times; otherwise treat it as off
        sched = base.get("schedule")
        hhmm = r"([01]\d|2[0-3]):[0-5]\d"
        start = sched.get("start") if isinstance(sched, dict) else None
        end = sched.get("end") if isinstance(sched, dict) else None
        ok = (isinstance(sched, dict) and isinstance(sched.get("days"), list)
              and all(isinstance(d, int) and not isinstance(d, bool) and 0 <= d <= 6 for d in sched["days"])
              and isinstance(start, str) and isinstance(end, str)
              and re.fullmatch(hhmm, start.strip()) is not None and re.fullmatch(hhmm, end.strip()) is not None
              and start.strip() < end.strip())
        if sched is not None and not ok:
            base["schedule"] = None
        if not isinstance(base.get("scheduleHoldUntil"), (str, type(None))):
            base["scheduleHoldUntil"] = None
        return base

    def on_disk(self):
        """Which file is there now; each save makes a new one."""
        try:
            at = self.path.stat()
        except OSError:
            return None
        return at.st_ino, at.st_mtime_ns, at.st_size

    def current(self):
        """Whether the file is still the one this store read or wrote last."""
        return self.on_disk() == self.written

    def set_aside(self, why):
        set_aside(self.path, why)
        return {}

    def save(self):
        if self.closed:
            return
        from .rules import HISTORY_MAX as RULES_MAX
        from .state import ENDED
        from .watch import slim
        del self.data["rulesHistory"][:-RULES_MAX]  # the last versions only: each holds the full text
        for it in self.data["items"].values():
            if isinstance(it.get("history"), list):
                del it["history"][:-HISTORY_MAX]
            if it.get("state") in ENDED:
                slim(it)
        write_json(self.path, self.data, compact=True)
        self.written = self.on_disk()

    @property
    def items(self):
        return self.data["items"]
