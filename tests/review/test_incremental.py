"""A long GitHub read is incremental: the page shows progress and what is known after each repo,
review.state names the repos not read yet, and startup never waits for the read."""
import io
import tempfile
import unittest

from tests.review.compat import commands
from desk_core.config import Config
from desk_core.store import Store
from tests.review.compat import Worker
from tests.review.helpers import FakeGh, pr, t

A, B = "acme/widgets", "grace/gizmo"


class IncrementalRead(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.gh = FakeGh()
        for repo in (A, B):
            self.gh[f"repos/{repo}/pulls?state=open"] = [
                {**pr(n, updated=t(hours=n)), "html_url": f"https://github.com/{repo}/pull/{n}"} for n in (1, 2)]
            self.gh[f"repos/{repo}/issues?state=open"] = []
        w = self.w = Worker(io.StringIO(), io.StringIO(), gh=self.gh, store=Store(tmp.name + "/d.json"))
        w.cfg = Config({"repo": "", "maintainer": "alice"})
        w.call = lambda m, p=None, **kw: {}
        w.orch = w.make_orch()
        w.store.data["watch"] = [A, B]
        self.pushes = []
        real_push = w.push

        def push():
            r = w.store.data["status"].get("reading")
            read = {f"{p['repo']}#{p['num']}" for p in w.facts["prs"]}
            self.pushes.append({"reading": dict(r) if r else None, "prs": {k: k in read for k in w.facts["open_prs"]}})
            real_push()
        w.push = push

    def test_progress_on_the_page(self):
        self.w.read_github()
        reading = [p["reading"] for p in self.pushes if p["reading"]]
        self.assertEqual(reading[0], {**reading[0], "repos": 2, "done": 0, "requests": 0})
        after_a = next(r for r in reading if r["done"] == 1)
        self.assertEqual(after_a["requests"], sum(1 for r in self.gh.reads if r.startswith(f"repos/{A}/")))
        counts = [r["requests"] for r in reading]
        self.assertEqual(counts, sorted(counts))
        self.assertIsNone(self.w.store.data["status"]["reading"])
        self.assertEqual(self.w.read_repos, {A, B})

    def test_a_first_read_shows_the_listing_before_the_details(self):
        self.w.read_github()
        # A's listing: its open PRs, before any per-PR read
        first = next(p for p in self.pushes if p["prs"])
        self.assertEqual(first["prs"], {f"{A}#1": False, f"{A}#2": False})
        # once A is read, its PRs have their facts and B shows its listing
        self.assertIn({f"{A}#1": True, f"{A}#2": True, f"{B}#1": False, f"{B}#2": False}, [p["prs"] for p in self.pushes])

    def test_a_reread_shows_no_listing_step(self):
        self.w.read_github()
        self.pushes.clear()
        self.w.read_github()
        self.assertTrue(all(all(p["prs"].values()) for p in self.pushes if p["prs"]))

    def test_desk_state_names_the_repos_not_read_yet(self):
        states = []
        real = self.w.read_progress
        self.w.read_progress = lambda base: (real(base), states.append(commands.run(self.w, "review.state", {})["github"]))
        self.w.read_github()
        self.assertEqual(states[0]["readPending"], [A, B])
        self.assertIn([B], [s["readPending"] for s in states])
        self.assertEqual(commands.run(self.w, "review.state", {})["github"]["readPending"], [])


class StartupBeforeTheRead(unittest.TestCase):
    def test_a_threaded_start_leaves_the_read_to_its_own_job(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        w = Worker(io.StringIO(), io.StringIO(), gh=FakeGh(), store=Store(tmp.name + "/d.json"))
        w.call = lambda m, p=None, **kw: {}
        w.orch = w.make_orch()
        order = []
        w.refresh = lambda force: order.append("read")
        w.threaded = True
        w.start()
        self.assertEqual(order, [])


if __name__ == "__main__":
    unittest.main()
