"""Page actions never wait behind a GitHub read: the worker's lock is given up while gh runs."""
import io
import tempfile
import threading
import time
import unittest

from desks.build import DESK
from desk_core.config import Config
from desk_core.gh import Gh
from desk_core.store import Store
from desk_core.worker import Worker
from tests.helpers import REPO
from tests.test_budget import NOW, P, Host


class SlowHost(Host):
    """A GitHub that takes `delay` seconds to answer the pulls list."""

    def __init__(self, delay):
        super().__init__()
        self.delay, self.reading = delay, threading.Event()

    def __call__(self, args, stdin=None):
        if args[-1].split("?")[0] == f"{P}/pulls":
            self.reading.set()
            time.sleep(self.delay)
        return super().__call__(args, stdin)


class Concurrent(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.host = SlowHost(2.0)
        self.gh = Gh(executor=self.host, clock=lambda: NOW)
        w = self.w = Worker(DESK, io.StringIO(), io.StringIO(), gh=self.gh, store=Store(self.tmp.name + "/d.json"))
        w.cfg = Config({"maintainer": "alice"})
        self.sent = []
        w.call = lambda m, p=None, **kw: self.sent.append((m, p)) or {}
        w.orch = w.make_orch()
        w.store.data["watch"] = [REPO]
        self.key = "w1"
        w.store.items[self.key] = {"key": self.key, "repo": REPO, "title": "t", "stage": "start", "state": "open",
                                   "card": {"kind": "start", "n": 1, "body": "Start it?"},
                                   "updatedAt": "2026-12-10T10:00:00.000Z"}

    def reading(self, fn):
        """Run fn on a 'main loop' thread holding the worker's lock, the way job() does."""
        w = self.w

        def main():
            w.main_thread = threading.get_ident()
            with w.lock:
                fn()

        th = threading.Thread(target=main)
        th.start()
        self.assertTrue(self.host.reading.wait(5), "the read never started")
        return th

    def test_a_focus_runs_while_a_read_waits_on_github(self):
        th = self.reading(lambda: self.gh.get(f"{P}/pulls"))
        t0 = time.monotonic()
        self.w.job("focus", {"key": self.key})
        took = time.monotonic() - t0
        th.join()
        self.assertLess(took, 0.5, f"focus waited {took:.2f}s behind the read")
        self.assertEqual(self.w.store.data["focus"], self.key)
        self.assertIn("ui.state.set", [m for m, _ in self.sent])

    def test_a_post_does_not_meet_the_reads_quota_floor(self):
        self.host.remaining = 1200  # below the read's floor

        def read():
            self.gh.floor = 1500
            self.gh.get(f"{P}/pulls")

        th = self.reading(read)
        self.assertEqual(self.gh.floor, 0)  # this thread (a click's) has no floor
        self.gh.check_budget()  # does not raise
        th.join()

    def test_a_message_asked_for_on_a_click_thread_goes_to_the_main_loop(self):
        w = self.w
        w.threaded, w.main_thread = True, -1  # some other thread is the main loop
        w.orch.st.update({"session": "orch-1", "briefed": True})
        w.orch.host_status = "Idle"
        w.orch.event({"type": "head_moved", "key": self.key})
        self.assertEqual(w.jobs.get_nowait(), ("__nudge__", {"desk": "build"}))
        self.assertNotIn("sessions.message.send", [m for m, _ in self.sent])
        w.handle("__nudge__", {})
        self.assertIn("sessions.message.send", [m for m, _ in self.sent])

    def test_a_second_click_while_the_first_posts_posts_nothing(self):
        w = self.w
        w.deciding.add(self.key)
        calls = len(self.host.calls)
        w.decide({"key": self.key, "action": "start", "origin": "dashboard", "reason": "",
                  "seen": {"updatedAt": "2026-12-10T10:00:00.000Z", "head7": ""}})
        self.assertEqual(len(self.host.calls), calls)
        self.assertEqual(w.msgs[self.key][0], "A command on this item is running now; try again in a moment.")
        self.assertEqual(w.store.items[self.key]["state"], "open")

    def test_pushes_send_the_newest_payload_only(self):
        w = self.w
        w.threaded = True  # no sender thread here: the outbox keeps what it would send
        w.send_state("page", "desk", {"rev": 1})
        w.send_state("page", "desk", {"rev": 2})
        self.assertEqual(w.outbox, {("page", "desk"): {"rev": 2}})


if __name__ == "__main__":
    unittest.main()
