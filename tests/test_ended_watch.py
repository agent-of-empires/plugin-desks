"""An ended item keeps what its PR line shows and its settled marks, and drops the rest of its watch data; the store saves compact JSON,
and a file written before either (indented, with the whole watch) loads unchanged."""
import json
from pathlib import Path

from desk_core import prs, state as S, watch
from desk_core.gh import GhError
from desk_core.prline import shown
from desk_core.store import Store, write_json
from tests.base import REPO, Case

PR = f"{REPO}#12"
BIG = {"said": {str(i): {"by": "carol", "text": "x" * 300} for i in range(50)}, "etags": {"pr": "W/\"1\""}, "settled": {"r1": "2026-12-10T10:00:00Z"}}
READ = {"pr": PR, "state": "merged", "ci": "success", "mine": True, "t": 1.0, "head": "a" * 40, "shape": 4,
        "reviewers": {"carol": "APPROVED"}, "moves": [{"by": "carol", "state": "APPROVED", "at": "2026-12-10T10:00:00Z", "headMoved": False}]}
KEPT = {**READ, "settled": BIG["settled"]}  # an ended item keeps its settled marks


class EndedWatch(Case):
    def merged(self, **extra):
        key = self.work_item(pr=12)
        self.item(key)["watch"] = {**READ, **BIG, **extra}
        return key

    def test_ending_keeps_what_the_pr_line_shows(self):
        key = self.merged()
        it = self.item(key)
        before = (watch.line(it), shown(it), S.full(it)["watch"])
        self.run_("item.end", key=key, **{"as": "done"}, why="Merged.")
        self.assertEqual(self.item(key)["watch"], KEPT)
        self.assertEqual((watch.line(it), shown(it), S.full(it)["watch"]), before)

    def test_save_slims_an_ended_item_once_and_leaves_a_live_one(self):
        ended, live = self.merged(), self.work_item(issue=8, pr=13)
        self.item(live)["watch"] = {**READ, "pr": f"{REPO}#13", "state": "open", **BIG}
        self.item(ended).update({"state": "done"})
        was = json.dumps(self.item(live)["watch"], sort_keys=True)
        self.w.store.save()
        first = self.w.store.path.read_text()
        self.assertEqual(self.item(ended)["watch"], KEPT)
        self.assertEqual(json.dumps(self.item(live)["watch"], sort_keys=True), was)
        self.w.store.save()
        self.assertEqual(self.w.store.path.read_text(), first)

    def test_the_other_prs_of_an_ended_item_are_slimmed_too(self):
        key = self.merged()
        other = f"{REPO}#13"
        self.item(key)["watches"] = {other: {**READ, "pr": other, **BIG}}
        it = self.item(key)
        before = (watch.line(it), shown(it))
        it["state"] = "done"
        self.w.store.save()
        self.assertEqual(it["watches"], {other: {**KEPT, "pr": other}})
        self.assertEqual((watch.line(it), shown(it)), before)
        first = self.w.store.path.read_text()
        self.w.store.save()
        self.assertEqual(self.w.store.path.read_text(), first)

    def test_slim_keeps_the_settled_findings_so_a_poll_in_flight_cannot_reopen_them(self):
        it = {"watch": {**READ, **BIG}, "watches": {f"{REPO}#13": {**READ, **BIG}}}
        watch.slim(it)
        self.assertEqual(it["watch"]["settled"], BIG["settled"])
        self.assertEqual(it["watches"][f"{REPO}#13"]["settled"], BIG["settled"])
        self.assertTrue(all(k not in it["watch"] for k in ("said", "etags")))

    def test_a_file_written_indented_loads_unchanged_and_is_saved_compact(self):
        ended, live = self.merged(), self.work_item(issue=8)
        self.item(ended)["state"] = "done"
        path = Path(self.tmp.name) / "old.json"
        write_json(path, self.w.store.data)
        self.assertIn("\n", path.read_text())
        s = Store(str(path))
        self.assertEqual(s.items, self.w.store.items)
        s.save()
        text = path.read_text()
        self.assertNotIn("\n", text)
        self.assertEqual(json.loads(text)["items"][live], s.items[live])
        self.assertEqual(json.loads(text)["items"][ended]["watch"], KEPT)

    def test_an_ended_item_with_no_watch_reads_and_shows(self):
        key = self.work_item(pr=12)
        self.run_("item.end", key=key, **{"as": "dropped"}, why="No.")
        self.item(key).pop("watch", None)
        self.w.store.save()
        self.assertEqual(self.run_("state", key=key)["item"]["key"], key)
        self.assertEqual(self.run_("state")["ok"], True)
        self.assertIsNone(S.full(self.item(key)).get("watch"))
        self.w.push()

    def test_other_files_keep_their_indent(self):
        path = Path(self.tmp.name) / "x.json"
        write_json(path, {"a": 1})
        self.assertIn("\n", path.read_text())

    def test_a_failed_page_read_with_no_etags_raises_the_gh_error_not_a_key_error(self):
        st = {}  # as slim leaves an ended item's watch while a read is in flight

        def get(page, path):
            if page == "reviews:2":
                raise GhError("boom")
            return [{}] * prs.FULL_PAGE

        with self.assertRaises(GhError):
            prs.pages(get, st, "reviews", "repos/o/r/pulls/1/reviews?per_page=100")
