"""Two Desks programs on one data folder (desk_core/alone.py): the second one says so, and does nothing else."""
import contextlib
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from desk_core import alone
from desk_core.host import Host
from desks.build import DESK
from tests.helpers import FakeGh, page_of

HOLDER = "import sys, pathlib; from desk_core import alone; f = alone.take(pathlib.Path(sys.argv[1])); print(bool(f), flush=True); sys.stdin.read()"


class Aoe:
    """aoe on the other end of a program's pipes: the worker's run() on a thread of its own."""

    def __init__(self, root):
        (inp, self.to), (self.back, out) = os.pipe(), os.pipe()
        self.to, self.asked, self.replies = os.fdopen(self.to, "w"), [], {}
        self.gh = FakeGh()
        self.host = Host({"build": DESK}, os.fdopen(inp), os.fdopen(out, "w"), gh=self.gh, root=root)
        self.host.disk_free_gb = lambda: 500.0
        self.ended = threading.Thread(target=self.host.run, daemon=True)
        threading.Thread(target=self.read, daemon=True).start()
        self.ended.start()

    def send(self, **msg):
        self.to.write(json.dumps({"jsonrpc": "2.0", **msg}) + "\n")
        self.to.flush()

    def read(self):
        for line in os.fdopen(self.back):
            msg = json.loads(line)
            if "method" not in msg:
                self.replies[msg["id"]] = msg["result"]
                continue
            self.asked.append((msg["method"], msg["params"]))
            with contextlib.suppress(ValueError, BrokenPipeError):  # aoe is gone
                self.send(id=msg["id"], result={"sessions": [], "projects": [], "value": None})

    def command(self, name, **params):
        rid = f"c{len(self.replies)}"
        self.send(id=rid, method=f"provider.{name}", params=params)
        until(lambda: rid in self.replies)
        return self.replies[rid]

    def shown(self, slot="page"):
        return next((p["payload"] for m, p in reversed(self.asked) if m == "ui.state.set" and p["slot"] == slot), None)


def until(what, seconds=10):
    end = time.monotonic() + seconds
    while not what():
        if time.monotonic() > end:
            raise AssertionError("it never came")
        time.sleep(0.01)


class Alone(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "data"
        (self.root / "build").mkdir(parents=True)
        (self.root / "build" / "definition.json").write_text(json.dumps({"version": 1, "starter": "build", "enabled": True}))
        for p in (mock.patch.object(alone, "LOOK_EVERY", 0.02), mock.patch("desk_core.worker.Worker.spawn", lambda *a: None)):
            p.start()
            self.addCleanup(p.stop)

    def program(self):
        aoe = Aoe(self.root)
        self.addCleanup(lambda: (aoe.to.close(), aoe.ended.join(10)))
        return aoe

    def files(self):
        return {str(f.relative_to(self.root)): (f.stat().st_mtime_ns, f.read_bytes()) for f in self.root.rglob("*") if f.is_file()}

    @mock.patch.multiple(alone, SAY_AFTER=0.1, GIVE_UP=0.3)
    def test_the_second_program_says_so_and_does_nothing_else(self):
        held = alone.take(self.root)
        before, second = self.files(), self.program()
        self.assertEqual(second.command("build.state")["error"], alone.STARTING)
        until(lambda: second.host.elsewhere and second.shown("home-pane"))
        self.assertEqual(second.shown()["desks"]["elsewhere"], alone.SAID)
        rows = [r["text"] for r in second.command("desks.view")["sections"][0]["rows"]]
        self.assertEqual((" ".join(rows), max(map(len, rows)) < 60), (alone.SAID, True))  # the terminal cuts a longer line
        for name in ("build.item.put", "desk.state", "desks.act", "desks.media", "desks.attach", "desks.find"):
            self.assertEqual(second.command(name, title="x", desk="build"), {"ok": False, "error": alone.SAID})
        second.send(method="desk.set", params={"desk": "build", "enabled": False, "origin": "dashboard"})
        self.assertEqual((self.files(), second.gh.reads, {m for m, _ in second.asked}), (before, [], {"ui.state.set"}))
        self.assertEqual(second.command("build.state"), {"ok": False, "error": alone.SAID})
        self.assertEqual((second.host.actions.qsize(), second.host.jobs.qsize()), (0, 1))  # nothing piles up but its own start
        held.close()  # the first one is updated: the next program there has the desks, not this one
        until(self.program().host.started.is_set)
        self.assertIsNone(alone.take(self.root))  # and keeps the lock
        second.to.close()
        second.ended.join(10)
        self.assertFalse(second.ended.is_alive())

    def test_it_waits_for_one_that_ends_and_then_takes_what_came_meanwhile(self):
        held, late = alone.take(self.root), self.program()
        until(lambda: late.host.barred)
        late.send(method="desk.set", params={"desk": "build", "enabled": False, "origin": "dashboard"})
        held.close()
        until(lambda: late.host.started.is_set() and not late.host.workers)
        self.assertFalse(json.loads((self.root / "build" / "definition.json").read_text())["enabled"])
        self.assertNotIn("elsewhere", page_of(late.shown())["desks"])
        self.assertIn("is off", late.command("build.state")["error"])

    def orphan(self, hang):
        """A program with a card, whose job at hand hangs when its aoe goes: how it left."""
        left, go = [], threading.Event()
        aoe = self.program()
        until(aoe.host.started.is_set)
        handle, w = aoe.host.handle, aoe.host.workers["build"]
        aoe.host.handle = lambda method, params: hang(aoe.host.lock, go) if method == "__hang__" else handle(method, params)
        w.store.items["w1"] = {"key": "w1", "title": "x", "state": "open", "card": {"n": 1, "body": "Go?", "buttons": [{"label": "Yes"}]}}

        def leave():
            file = self.root / "build" / "desk.json"
            left.append(((json.loads(file.read_text())["items"].get("w1") or {}).get("answer") if file.exists() else None, aoe.host.lock.owner == threading.get_ident()))
        p = mock.patch.object(alone, "leave", leave)
        p.start()
        self.addCleanup(p.stop)
        aoe.host.jobs.put(("__hang__", {}))
        return aoe, left, go

    @mock.patch.multiple(alone, END_AFTER=0.1)
    def test_a_program_whose_aoe_is_gone_ends_while_github_does_not_answer_and_saves_the_answers_first(self):
        def waits(lock, go):
            with lock.released():
                go.wait(10)
        aoe, left, go = self.orphan(waits)
        real, slow = os.fsync, lambda fd: (time.sleep(0.4), real(fd))  # the end comes in the middle of the save
        with mock.patch("desk_core.store.os.fsync", slow):
            aoe.send(method="answer", params={"desk": "build", "key": "w1", "card": 1, "button": "Yes", "origin": "dashboard"})
            aoe.to.close()
            until(lambda: left)
        self.assertEqual((left[0][0]["button"], left[0][1], len(left)), ("Yes", True, 1))
        go.set()

    @mock.patch.multiple(alone, END_AFTER=0.1, END_MOST=0.1)
    def test_it_ends_also_when_something_keeps_the_state_lock(self):
        aoe, left, go = self.orphan(lambda lock, go: go.wait(10))
        aoe.to.close()
        until(lambda: left)
        self.assertEqual(left, [(None, False)])
        go.set()
        until(lambda: len(left) == 2 or not aoe.ended.is_alive())

    def test_one_that_ends_by_itself_is_not_ended_again(self):
        with mock.patch.multiple(alone, END_AFTER=5), mock.patch.object(alone, "leave") as leave:
            aoe = self.program()
            until(aoe.host.started.is_set)
            aoe.to.close()
            aoe.ended.join(10)
            self.assertTrue(aoe.host.over.is_set())
            leave.assert_not_called()

    def test_the_lock_goes_with_the_program_that_has_it(self):
        env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parent.parent)}
        first = subprocess.Popen([sys.executable, "-c", HOLDER, str(self.root)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env)
        self.addCleanup(lambda: (first.stdin.close(), first.stdout.close()))
        self.assertEqual(first.stdout.readline(), "True\n")
        self.assertIsNone(alone.take(self.root))
        first.send_signal(signal.SIGKILL)
        first.wait(10)
        mine = alone.take(self.root)
        self.addCleanup(mine.close)
        self.assertTrue(mine)

    def test_a_folder_that_has_no_locks_starts_as_ever(self):
        with mock.patch("fcntl.flock", side_effect=OSError(95, "Operation not supported")):
            alone.take(self.root).close()


if __name__ == "__main__":
    unittest.main()
