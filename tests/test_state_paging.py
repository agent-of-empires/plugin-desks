"""The state command: a call without limit, cursor or concise answers as it always did; limit pages the item
list, and concise cuts one item's feed, history and findings to their last 3."""
from unittest import mock

from tests.base import CONTEXT, REPO, Case

TOP = {"ok", "profile", "maintainer", "paused", "projects", "orchestrator", "order", "items", "sessions", "byTool",
       "sessionsCounted", "purge", "disk", "github", "pending"}
ROW = {"key", "repo", "num", "title", "stage", "state"}
ITEM = {"key", "stage", "state", "history", "feed", "createdAt", "title", "repo", "issue", "url", "num", "about", "origin",
        "updatedAt"}


class Paging(Case):
    def jobs(self, n=30):
        for i in range(1, n + 1):
            self.assertTrue(self.run_("item.put", title=f"Job {i}", repo=REPO, issue=i, **CONTEXT)["ok"])

    def keys(self, out):
        return [i["key"] for i in out["items"]]

    def test_a_call_without_the_new_fields_answers_as_before(self):
        self.jobs()
        out = self.run_("state")
        self.assertEqual((set(out), len(out["items"])), (TOP, 30))
        self.assertEqual({k for row in out["items"] for k in row}, ROW)
        item = self.run_("state", key="w1")["item"]
        self.assertEqual(set(item), ITEM)

    def test_pages_hold_every_item_once_in_the_order_of_the_whole_list(self):
        self.jobs()
        whole = self.run_("state")
        got, p = [], {"limit": 7}
        for page in range(5):
            out = self.run_("state", **p)
            got += self.keys(out)
            self.assertEqual({k: v for k, v in out.items() if k not in ("items", "more")},
                             {k: v for k, v in whole.items() if k != "items"})
            if page < 4:
                self.assertEqual(out["more"], {"cursor": got[-1], "left": 30 - len(got)})
                p = {"limit": 7, "cursor": out["more"]["cursor"]}
        self.assertEqual((len(out["items"]), "more" in out), (2, False))
        self.assertEqual(got, self.keys(whole))
        self.assertEqual(len(set(got)), 30)

    def test_a_limit_that_covers_the_list_has_no_more(self):
        self.jobs(5)
        for limit in (5, 6, "50"):
            out = self.run_("state", limit=limit)
            self.assertEqual((len(out["items"]), "more" in out), (5, False))

    def test_cursor_and_limit_refusals(self):
        self.jobs(3)
        for p, says in (({"limit": 2, "cursor": "nope"}, "cursor: no item 'nope'"), ({"cursor": "w1"}, "cursor needs limit"),
                        ({"limit": 0}, "limit: a number above 0"), ({"limit": "x"}, "limit: a number above 0"),
                        ({"limit": -3}, "limit: a number above 0"), ({"concise": True}, "concise: only with a key"),
                        ({"key": "w1", "limit": 2}, "not one item")):
            out = self.run_("state", **p)
            self.assertFalse(out["ok"], p)
            self.assertIn(says, out["error"])


class Concise(Case):
    def read(self, feed, history, findings, **p):
        key = self.work_item()
        self.item(key)["feed"] = [{"at": "t", "by": "orch", "text": f"f{i}"} for i in range(feed)]
        self.item(key)["history"] = [{"n": i} for i in range(history)]
        self.item(key)["pr"] = 7
        found = [{"id": f"t{i}", "text": "x"} for i in range(findings)]
        with mock.patch("desk_core.commands.watch.findings", return_value=found):
            return self.run_("state", key=key, **p)["item"]

    def test_the_last_three_of_each_long_list_stay_and_capped_gives_the_totals(self):
        item = self.read(10, 10, 5, concise=True)
        self.assertEqual([x["text"] for x in item["feed"]], ["f7", "f8", "f9"])
        self.assertEqual([h["n"] for h in item["history"]], [7, 8, 9])
        self.assertEqual([f["id"] for f in item["findings"]], ["t2", "t3", "t4"])
        self.assertEqual(item["capped"], {"feed": 10, "history": 10, "findings": 5})

    def test_only_the_lists_that_were_cut_are_listed(self):
        item = self.read(10, 3, 0, concise=True)
        self.assertEqual((len(item["feed"]), len(item["history"]), "findings" in item), (3, 3, False))
        self.assertEqual(item["capped"], {"feed": 10})

    def test_an_item_with_three_or_fewer_has_no_capped(self):
        item = self.read(3, 2, 1, concise=True)
        self.assertEqual((len(item["feed"]), len(item["history"]), len(item["findings"])), (3, 2, 1))
        self.assertNotIn("capped", item)

    def test_without_concise_the_item_is_whole(self):
        for p in ({}, {"concise": False}):
            item = self.read(10, 10, 5, **p)
            self.assertEqual((len(item["feed"]), len(item["history"]), len(item["findings"])), (10, 10, 5))
            self.assertNotIn("capped", item)
