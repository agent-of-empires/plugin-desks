"""One-time copy of the previous plugin id's data tree. The old tree stays; files are not rewritten."""
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from desk_core.config import OLD_PLUGIN_ID
from desk_core.host import Host
from desk_core.store import migrate_plugin_data
from desk_core.worker import Worker
from desks.build import DESK
from tests.helpers import FakeGh

NEW = "agent-of-empires.desks"
SESSION = "sess-keep"


def put(path, data, mode=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data.encode() if isinstance(data, str) else data)
    if mode is not None:
        os.chmod(path, mode)


def files(root):
    """rel -> (kind, bytes or link target, mode). Empty directories are listed with a trailing slash."""
    root = Path(root)
    out = {}
    if not root.exists():
        return out
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        for name in dirnames:
            p = Path(dirpath) / name
            rel = p.relative_to(root).as_posix() + "/"
            if p.is_symlink():
                out[rel] = ("link", os.readlink(p), p.lstat().st_mode & 0o777)
        for name in filenames:
            p = Path(dirpath) / name
            rel = p.relative_to(root).as_posix()
            if p.is_symlink():
                out[rel] = ("link", os.readlink(p), p.lstat().st_mode & 0o777)
            else:
                out[rel] = ("file", p.read_bytes(), p.stat().st_mode & 0o777)
    return out


class Migrate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.parent = Path(self.tmp.name)
        self.old = self.parent / OLD_PLUGIN_ID
        self.new = self.parent / NEW

    def desk(self):
        """A store the live tree's shape stands in for: instructions still name the old id."""
        body = {
            "version": 2,
            "instructions": "Back up plugin-data/dev.njbrake.desks before a change.\n",
            "orch": {"session": SESSION, "briefVersion": 4, "briefed": True, "settings": {}},
            "sessions": {"S1": {"session": "S1"}},
            "items": {"w1": {"key": "w1"}},
        }
        put(self.old / "build" / "desk.json", json.dumps(body), 0o600)
        put(self.old / "build" / "briefs" / "orchestrator.md", "old brief\n", 0o644)
        put(self.old / "review" / "orchestrator" / "tools" / "start.sh",
            "aoe -p personal plugin call dev.njbrake.desks review.state\n", 0o755)
        (self.old / "review" / "orchestrator" / "empty").mkdir()
        os.symlink("desk.json", self.old / "build" / "link-to-desk")

    def test_old_present_and_new_missing_copies_bytes_and_leaves_the_old_tree(self):
        self.desk()
        before = files(self.old)
        migrate_plugin_data(self.new)
        self.assertEqual(files(self.old), before)
        self.assertEqual(files(self.new), before)
        copied = json.loads((self.new / "build" / "desk.json").read_text())
        self.assertEqual(copied["orch"]["session"], SESSION)
        self.assertIn("dev.njbrake.desks", copied["instructions"])
        self.assertEqual((self.new / "build" / "desk.json").stat().st_mode & 0o777, 0o600)
        self.assertEqual((self.new / "review" / "orchestrator" / "tools" / "start.sh").stat().st_mode & 0o777, 0o755)
        self.assertTrue((self.new / "review" / "orchestrator" / "empty").is_dir())
        self.assertEqual(os.readlink(self.new / "build" / "link-to-desk"), "desk.json")
        self.assertFalse((self.parent / f"{NEW}.migrating").exists())

    def test_new_empty_directories_still_copy(self):
        self.desk()
        (self.new / "build" / "briefs").mkdir(parents=True)
        migrate_plugin_data(self.new)
        self.assertEqual(files(self.new), files(self.old))
        self.assertFalse((self.parent / f"{NEW}.migrating").exists())

    def test_both_present_does_not_copy_or_modify_either_tree(self):
        self.desk()
        put(self.new / "build" / "desk.json", '{"kept": true}\n', 0o600)
        before_old, before_new = files(self.old), files(self.new)
        migrate_plugin_data(self.new)
        self.assertEqual(files(self.old), before_old)
        self.assertEqual(files(self.new), before_new)

    def test_neither_creates_nothing(self):
        migrate_plugin_data(self.new)
        self.assertFalse(self.new.exists())
        self.assertFalse(self.old.exists())

    def test_an_old_directory_with_no_files_creates_nothing(self):
        (self.old / "build").mkdir(parents=True)
        migrate_plugin_data(self.new)
        self.assertFalse(self.new.exists())
        self.assertTrue((self.old / "build").is_dir())

    def test_a_crash_leftover_is_redone_when_new_is_empty(self):
        self.desk()
        (self.new / "build").mkdir(parents=True)
        junk = self.parent / f"{NEW}.migrating"
        put(junk / "partial" / "junk", "nope")
        migrate_plugin_data(self.new)
        self.assertFalse(junk.exists())
        self.assertFalse((self.new / "partial").exists())
        self.assertEqual(files(self.new), files(self.old))

    def test_a_second_run_keeps_an_edit_and_does_not_touch_the_old_tree(self):
        self.desk()
        migrate_plugin_data(self.new)
        target = self.new / "build" / "desk.json"
        target.write_bytes(b"edited")
        os.chmod(target, 0o600)
        old_bytes = (self.old / "build" / "desk.json").read_bytes()
        (self.old / "build" / "desk.json").write_bytes(old_bytes + b"\n")
        touched = files(self.old)
        migrate_plugin_data(self.new)
        self.assertEqual(target.read_bytes(), b"edited")
        self.assertEqual(files(self.old), touched)


class HostStart(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.parent = Path(self.tmp.name)
        self.old = self.parent / OLD_PLUGIN_ID
        self.new = self.parent / NEW
        body = {
            "version": 2,
            "instructions": "still says dev.njbrake.desks\n",
            "orch": {"session": SESSION, "briefVersion": 4, "briefed": True, "settings": {}},
            "sessions": {"S1": {"session": "S1", "key": "w1", "role": "work", "files": {}}},
        }
        put(self.old / "build" / "desk.json", json.dumps(body), 0o600)
        self.old_bytes = (self.old / "build" / "desk.json").read_bytes()

    def host(self):
        host = Host({"build": DESK}, io.StringIO(), io.StringIO(), gh=FakeGh(), root=self.new)
        self.spawned = []

        def call(m, p=None, **kw):
            if m == "config.get":
                return {"value": None}
            if m == "sessions.list":
                return {"sessions": [{"id": SESSION, "status": "Idle"}, {"id": "S1", "status": "Idle"}]}
            if m == "projects.list":
                return {"projects": []}
            return {}

        host.call = call
        host.disk_free_gb = lambda: 500.0
        return host

    def test_start_copies_before_the_worker_loads(self):
        host = self.host()
        with mock.patch.object(Worker, "spawn", lambda w, argv, done: self.spawned.append(argv)):
            host.start()
        w = host.workers["build"]
        self.assertEqual(w.store.data["orch"]["session"], SESSION)
        self.assertIn("dev.njbrake.desks", w.instructions())
        self.assertEqual(self.old_bytes, (self.old / "build" / "desk.json").read_bytes())
        self.assertEqual(self.spawned, [])

    def test_a_fixed_host_does_not_migrate(self):
        host = self.host()
        host.fixed = True
        host.start()
        self.assertEqual(host.workers, {})
        self.assertFalse(self.new.exists())
        self.assertEqual(self.old_bytes, (self.old / "build" / "desk.json").read_bytes())


if __name__ == "__main__":
    unittest.main()
