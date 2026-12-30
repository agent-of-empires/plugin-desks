"""One reader for all desks (desk_core/prs.py): GitHub is asked for a PR once, each desk still hears of all that is new to it, and
the rows outlive a restart."""
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from desk_core import commands, picture, prs, watch
from desk_core.gh import GhError
from desk_core.host import Host
from desks import registry
from tests.helpers import REPO, cfg
from tests.test_github_watch import P, WatchGh, comment, pr, review

TALK = f"{P}/issues/12/comments?per_page=100"


class GitHub(WatchGh):
    """It reads a repository's name in any spelling."""

    def get_cached(self, path, etag=None):
        return super().get_cached(path.replace(REPO.upper(), REPO), etag)


class Desks(unittest.TestCase):
    """The Build and the Review desk, both with PR 12, the second in another spelling."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root, self.clock, self.gh = Path(tmp.name), 1000.0, GitHub()
        self.gh.routes = {f"{P}/pulls/12": pr(), f"{P}/pulls/12/reviews?per_page=100": [review(1, "carol", "COMMENTED", "Looks good.")],
                          TALK: [comment(5, "carol", "First.")]}
        self.start()
        for desk, repo in (("build", REPO), ("review", REPO.upper())):
            out = commands.put_item(self.host.workers[desk], {"title": "Add a thing", "repo": repo, "pr": 12})
            self.assertTrue(out["ok"], out)

    def start(self):
        """The plugin starts, with what is on the disk."""
        self.host = Host(registry(), io.StringIO(), io.StringIO(), gh=self.gh, root=self.root)
        from desk_core.worker import Worker
        for did, desk in registry().items():
            w = self.host.workers[did] = Worker(desk, host=self.host)
            w.cfg, w.orch, w.call = cfg(), w.make_orch(), lambda *a, **k: {}

    def read(self, advance=watch.WATCH_EVERY):
        """One round: {desk: what is new}, and the reads GitHub got as self.asked."""
        self.clock += advance
        self.gh.reads.clear()
        with mock.patch("time.time", return_value=self.clock):
            watch.tick(self.host)
        self.asked = [status for _, status in self.gh.reads]
        return {did: [(x["what"], (x.get("untrusted") or {}).get("text")) for e in w.orch.take()["events"] if e["type"] == "github" for x in e["new"]]
                for did, w in self.host.workers.items()}

    def item(self, desk):
        return next(iter(self.host.workers[desk].store.items.values()))

    def test_a_pr_is_read_once_and_each_desk_hears_of_it(self):
        self.assertEqual((self.read(), self.asked), ({"build": [], "review": []}, [200] * 4))
        self.gh.routes[TALK].append(comment(6, "dave", "Any update?"))
        news = [("comment", "Any update?")]
        self.assertEqual((self.read(), sorted(self.asked)), ({"build": news, "review": news}, [200, 304, 304, 304]))
        self.assertEqual((self.read(), self.asked), ({"build": [], "review": []}, [304] * 4))
        tag = self.item("build")["watch"]["etags"]["ic"]
        self.assertEqual(self.host.prs.get(REPO, 12, "ic", TALK, tag, 0), (None, tag))

    def test_desks_out_of_step_get_into_one_rhythm(self):
        self.read()
        self.item("review").pop("watch")
        self.read(60)  # it is new there
        self.read(240)
        self.assertEqual([self.item(d)["watch"]["t"] for d in ("build", "review")], [self.clock] * 2)

    def test_so_many_prs_a_tick_and_ten_in_a_query(self):
        for n in range(20, 50):
            commands.put_item(self.host.workers["build"], {"title": f"#{n}", "repo": REPO, "pr": n})
        self.gh.routes = {f"{P}/pulls/{n}": pr() for n in range(12, 50)}
        with mock.patch.object(picture, "read", side_effect=lambda gh, prs, ours: (sizes.append(len(prs)), ({}, None))[1]):
            for want in ([10, 2], [10, 2], [7]):
                sizes = []
                self.read(30)
                self.assertEqual(sizes, want)

    def test_a_number_github_cannot_have_is_refused(self):
        out = commands.run(self.host.workers["build"], "build.item.put", {"title": "x", "repo": REPO, "pr": 2 ** 31})
        self.assertIn("a number GitHub gives", out["error"])

    def test_a_desk_that_comes_later_hears_what_is_new_since_its_own_last_read(self):
        self.read()
        self.host.workers["review"].store.data["paused"] = "2026-12-30T10:00:00+00:00"
        self.gh.routes[TALK].append(comment(6, "dave", "Any update?"))
        news = [("comment", "Any update?")]
        self.assertEqual(self.read(), {"build": news, "review": []})
        self.host.workers["review"].store.data["paused"] = None
        self.assertEqual((self.read(), self.asked), ({"build": [], "review": news}, [304] * 4))

    def test_a_clock_set_back_leaves_nothing_unread(self):
        self.read()
        self.gh.routes[TALK].append(comment(6, "dave", "Any update?"))
        self.assertEqual(self.read(-900)["review"], [("comment", "Any update?")])
        self.gh.fail = {TALK}
        self.read()
        self.gh.fail = set()
        self.gh.routes[TALK].append(comment(7, "dave", "And now?"))
        self.assertEqual(self.read(-900)["review"], [("comment", "And now?")])  # a failure from later is no answer either

    def test_after_a_restart_only_what_changed_is_read(self):
        self.read()
        for w in self.host.workers.values():
            w.save()
        self.gh.routes[TALK].append(comment(6, "dave", "Any update?"))
        self.start()
        self.assertEqual(self.read()["build"], [("comment", "Any update?")])
        self.assertEqual(sorted(self.asked), [200, 304, 304, 304])

    def test_without_the_rows_all_is_read_again_and_nothing_told_twice(self):
        """An update from a version before them, a file that is damaged, and one of another shape."""
        self.gh.merge = {12: {"updatedAt": "2026-12-30T10:00:00Z"}}  # it stands: nothing would be read again for an hour
        self.read()
        self.assertEqual((self.read(), self.asked), ({"build": [], "review": []}, []))
        (file,) = (self.root / ".prs").iterdir()
        good = json.loads(file.read_text())
        for name, text in (("none", None), ("cut short", '{"v": 1, "par'), ("a list", "[]"), ("another version", json.dumps({**good, "v": 99})),
                           ("a part of the wrong kind", json.dumps({**good, "parts": {**good["parts"], "ic": {"at": 1, "etag": "x", "body": {"a": 1}}}})),
                           ("a time that is none", json.dumps({**good, "picAt": "x"}))):
            with self.subTest(name):
                file.unlink() if text is None else file.write_text(text)
                self.host.prs.rows.clear()
                self.assertEqual((self.read(), self.asked), ({"build": [], "review": []}, [200] * 4))
                self.assertEqual(json.loads(file.read_text())["parts"]["ic"]["body"][0]["body"], "First.")

    def test_one_failure_is_asked_once_and_one_broken_desk_stops_no_other(self):
        self.read()
        self.gh.fail = {TALK}
        self.read()
        self.assertEqual([self.item(d)["watch"]["error"] for d in ("build", "review")], ["HTTP 502"] * 2)
        with mock.patch.object(self.gh, "get_cached", side_effect=self.gh.get_cached) as asked:
            self.read()
        self.assertEqual(sum(c.args[0].lower() == TALK for c in asked.call_args_list), 1)
        self.gh.fail = set()
        self.gh.routes[TALK].append(comment(6, "dave", "Any update?"))
        odd = json.loads(json.dumps({**self.item("build"), "key": "w9", "watch": {**self.item("build")["watch"], "said": []}}))
        for name, broken in (("an item that is none", {"w9": "?"}), ("a read of the wrong kind", {"w9": odd})):
            with self.subTest(name), mock.patch.dict(self.host.workers["build"].store.data["items"], broken):
                self.gh.routes[TALK].append(comment(int(self.clock), "dave", name))
                self.assertIn(("comment", name), self.read()["review"])

    def test_a_pr_that_is_gone_leaves_no_row(self):
        self.read()
        with mock.patch.object(self.gh, "get_cached", side_effect=GhError("Not Found", 404)):
            self.read()
        self.assertFalse(self.host.prs.has(REPO, 12))

    def test_the_files_have_a_limit_and_are_the_owners_alone(self):
        """A row over it is in memory, and read again after a restart."""
        there = lambda: len(list((self.root / ".prs").glob("*.json")))
        self.read()
        self.assertEqual((there(), (self.root / ".prs").stat().st_mode & 0o777), (1, 0o700))
        for i, (one, all_) in enumerate(((10_000, 10 ** 6), (10 ** 6, 10_000)), 6):
            with self.subTest(one), mock.patch.multiple(prs, ROW_MAX=one, FOLDER_MAX=all_):
                self.gh.routes[TALK].append(comment(i, "dave", "y" * 20_000))
                self.assertEqual((len(self.read()["build"]), there()), (1, 0))
                self.assertEqual((self.read(), self.asked), ({"build": [], "review": []}, [304] * 4))
        self.gh.routes[TALK].pop()
        self.read()
        self.assertEqual(there(), 1)

    def test_the_row_goes_when_no_live_item_follows_the_pr(self):
        self.read()
        for w in self.host.workers.values():
            w.store.data["paused"] = "2026-12-30T10:00:00+00:00"
        self.read()
        self.assertEqual(len(self.host.prs.rows), 1)
        self.item("build")["state"] = "done"
        self.read()
        self.assertEqual(len(list((self.root / ".prs").iterdir())), 1)
        self.item("review")["state"] = "dropped"
        self.read()
        self.assertEqual((self.host.prs.rows, list((self.root / ".prs").iterdir())), ({}, []))

    def test_a_file_whose_items_ended_while_the_plugin_was_off_goes(self):
        self.read()
        for w in self.host.workers.values():
            w.store.data["items"].clear()
            w.save()
        self.start()
        self.read()
        self.assertEqual(list((self.root / ".prs").iterdir()), [])


if __name__ == "__main__":
    unittest.main()
