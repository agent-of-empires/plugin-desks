"""The desk store: one JSON file the plugin owns, written atomically.

The host gives a worker no data directory (it sets only AOE_PLUGIN_ID and AOE_PLUGIN_WORKER_ID,
with the plugin directory as cwd, which an update replaces), so the store lives at
~/.agent-of-empires/plugin-data/<plugin id>/<desk id>/desk.json, a folder per desk. DESK_DATA_DIR
overrides the plugin folder (tests). A store of an older version is converted once, at load, by
the desk's conversion (convert.py); nothing else reads an old shape.
"""
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

from .config import OLD_PLUGIN_ID

VERSION = 2  # 2: one card kind, answers, messages and feeds
HISTORY_MAX = 30  # closed cards kept on an item: what each showed, what was answered, what was done


def data_dir(plugin_id):
    env = os.environ.get("DESK_DATA_DIR")
    if env:
        return Path(env)
    return Path.home() / ".agent-of-empires" / "plugin-data" / plugin_id


def _has_file(path):
    """True when path holds a file or a symlink. Empty directories do not count."""
    path = Path(path)
    if path.is_symlink():
        return True
    if not path.is_dir():
        return path.exists()
    for dirpath, dirnames, filenames in os.walk(path, followlinks=False):
        if filenames:
            return True
        for name in dirnames:
            if (Path(dirpath) / name).is_symlink():
                return True
    return False


def migrate_plugin_data(new_root):
    """Copy the previous id's data tree onto new_root once, and leave the old tree.

    The host gives no data directory, so the folder name is the id. The previous tree
    is the sibling named OLD_PLUGIN_ID. Copy only when new_root has no file and that
    sibling has one. The copy keeps bytes and mode and does not rewrite files. A later
    start sees files in new_root and does nothing. DESK_DATA_DIR, when set, is new_root,
    so the live home is copied only when that override's sibling is the old id.
    """
    new_root = Path(new_root)
    old_root = new_root.parent / OLD_PLUGIN_ID
    if _has_file(new_root) or not _has_file(old_root):
        return
    tmp = new_root.with_name(new_root.name + ".migrating")
    if tmp.is_symlink():
        tmp.unlink()
    elif tmp.exists():
        shutil.rmtree(tmp)
    shutil.copytree(old_root, tmp, copy_function=shutil.copy2, symlinks=True)
    if new_root.is_symlink():
        new_root.unlink()
    elif new_root.exists():
        shutil.rmtree(new_root)
    os.rename(tmp, new_root)


def empty():
    return {
        "version": VERSION,
        "items": {},      # key -> item (docs/framework.md "Items and cards")
        "nextId": 1,      # the next item number
        "sessions": {},   # session id -> a session the desk started and tracks
        "trashed": {},    # sessions in aoe's trash, kept (and counted) until purged
        "orch": None,     # the orchestrator's state (orchestrator.empty_state)
        "status": {"lastPass": None},
        "focus": None,
        "recent": [],
        "feed": [],       # the desk's old conversation, from before the page dropped it: kept, not shown
        "paused": None,   # when the maintainer paused the desk (ISO time); None: running
        "instructions": None,  # the desk instructions; None: not set up yet
        "rulesHistory": [],
        "listFolds": {},
        "listLayout": {},  # the card list's width and hidden state, as the page last left them
    }


class Store:
    def __init__(self, path, convert=None):
        self.path = Path(path)
        self.data = self.load()
        self.converted = False
        if convert:
            self.convert(convert)

    def convert(self, fn):
        """An older store in today's shape (the desk's conversion), once; the file is written at the next save."""
        self.converted = True
        if (self.data.get("version") or 1) < VERSION:
            fn(self.data)
            self.data["version"] = VERSION

    def load(self):
        """The store, or a fresh one when there is none. A file that does not parse (cut short,
        hand-edited) is moved aside, not fatal: the worker starts empty and logs where it went."""
        try:
            with open(self.path) as f:
                data = json.load(f)
        except FileNotFoundError:
            data = {}
        except (OSError, ValueError) as e:
            data = self.set_aside(f"it does not parse ({e})")
        if not isinstance(data, dict):
            data = self.set_aside(f"it holds a {type(data).__name__}, not an object")
        base = empty()
        base.update(data)
        # a null or wrongly typed section reads as empty, like a missing one
        for k, v in empty().items():
            if v is not None and not isinstance(base.get(k), type(v)):
                base[k] = v
        from .orchestrator import empty_state
        orch = base["orch"] if isinstance(base.get("orch"), dict) else {}
        base["orch"] = {**empty_state(), **orch}
        for k, v in empty_state().items():
            if v is not None and not isinstance(base["orch"].get(k), type(v)):
                base["orch"][k] = v
        return base

    def set_aside(self, why):
        dest = self.path.with_name(f"{self.path.name}.unreadable-{int(time.time())}")
        try:
            os.replace(self.path, dest)
            print(f"desk: {self.path} is unreadable: {why}; moved to {dest}, starting empty", file=sys.stderr, flush=True)
        except OSError as e:
            print(f"desk: {self.path} is unreadable: {why}; could not move it ({e})", file=sys.stderr, flush=True)
        return {}

    def save(self):
        from .rules import HISTORY_MAX as RULES_MAX
        del self.data["rulesHistory"][:-RULES_MAX]  # the last versions only: each holds the full text
        for it in self.data["items"].values():
            if isinstance(it.get("history"), list):
                del it["history"][:-HISTORY_MAX]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".desk.", suffix=".json", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w") as f:
                json.dump(self.data, f, indent=1, sort_keys=True)
                f.flush()
                os.fsync(f.fileno())
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except FileNotFoundError:
                pass
            raise

    @property
    def items(self):
        return self.data["items"]
