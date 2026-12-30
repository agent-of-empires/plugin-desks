"""The state command: a call without limit, cursor or concise answers as it always did; limit pages the item
list, and concise cuts one item's feed, history and findings to their last 3."""
from unittest import mock

from tests.base import CONTEXT, REPO, Case

TOP = {"ok", "profile", "maintainer", "paused", "projects", "orchestrator", "order", "items", "sessions",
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
            if page == 0:
                self.assertEqual({k: v for k, v in out.items() if k not in ("items", "more")},
                                 {k: v for k, v in whole.items() if k != "items"})
            else:
                self.assertLessEqual(set(out), {"ok", "items", "more", "viewing", "paused", "pending"})
                self.assertTrue({"ok", "items", "paused", "pending"} <= set(out))
            if page < 4:
                self.assertEqual(out["more"]["left"], 30 - len(got))
                self.assertEqual(out["more"]["cursor"].split("|", 1)[1], got[-1])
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
                        ({"limit": 0}, "limit: a number above 0"), ({"limit": "x"}, "limit: a number above 0"), ({"limit": "9" * 5000}, "limit: at most 4300 digits"), ({"limit": "\u00b2"}, "limit: a number above 0"),
                        ({"limit": -3}, "limit: a number above 0"), ({"concise": True}, "concise: only with a key"),
                        ({"key": "w1", "limit": 2}, "not one item")):
            out = self.run_("state", **p)
            self.assertFalse(out["ok"], p)
            self.assertIn(says, out["error"])

    def stamped(self, n=10):
        self.jobs(n)
        for i, k in enumerate(self.w.store.items, 1):
            self.item(k)["updatedAt"] = f"2026-12-01T00:00:{i:02d}Z"

    def walk(self, limit, between=None):
        got, p = [], {"limit": limit}
        for page in range(40):
            out = self.run_("state", **p)
            got += self.keys(out)
            if "more" not in out:
                return got
            if between:
                between(page, out["more"]["cursor"])
            p = {"limit": limit, "cursor": out["more"]["cursor"]}
        self.fail("the walk never ended")

    def test_updating_the_cursor_item_between_pages_skips_nothing(self):
        self.stamped()
        first = self.run_("state", limit=4)
        last = first["more"]["cursor"].split("|", 1)[1]
        self.assertEqual(last, self.keys(first)[-1])
        self.assertTrue(self.run_("item.put", key=last, title="Renamed", repo=REPO, issue=4, **CONTEXT)["ok"])
        second = self.run_("state", limit=4, cursor=first["more"]["cursor"])
        every = set(self.keys(self.run_("state")))
        self.assertEqual(set(self.keys(first)) | set(self.keys(second)) | {i for i in self.walk(4)}, every)
        self.assertEqual(self.keys(second), [k for k in self.keys(self.run_("state")) if k not in self.keys(first) and k != last][:4])

    def test_updating_an_earlier_item_between_pages_keeps_every_item_and_reaches_the_end(self):
        self.stamped()
        every = set(self.keys(self.run_("state")))
        first = self.keys(self.run_("state", limit=4))

        def touch(page, cursor):
            self.item(first[0])["updatedAt"] = f"2027-01-0{page + 1}T00:00:00Z"
            self.item(first[1])["updatedAt"] = f"2027-02-0{page + 1}T00:00:00Z"

        got = self.walk(4, touch)
        self.assertEqual(set(got), every)

    def test_an_unseen_item_updated_between_pages_is_still_reached(self):
        self.stamped()
        out = self.run_("state", limit=4)
        ahead = [k for k in self.keys(self.run_("state")) if k not in self.keys(out)]
        self.item(ahead[0])["updatedAt"] = "2027-03-01T00:00:00Z"
        got = self.keys(out)
        p = {"limit": 4, "cursor": out["more"]["cursor"]}
        while True:
            out = self.run_("state", **p)
            got += self.keys(out)
            if "more" not in out:
                break
            p["cursor"] = out["more"]["cursor"]
        self.assertEqual(set(got), set(self.keys(self.run_("state"))))

    def test_a_cursor_that_is_no_position_is_refused(self):
        self.stamped(3)
        for c in ("w1", "|", "2026-12-01T00:00:01Z|", 5):
            out = self.run_("state", limit=2, cursor=c)
            self.assertFalse(out["ok"], c)

    def test_items_with_no_update_time_page_through_a_cursor_with_an_empty_time(self):
        self.jobs(5)
        for k in self.w.store.items:
            self.item(k).pop("updatedAt", None)
        every = set(self.keys(self.run_("state")))
        got = self.walk(2)
        self.assertEqual((set(got), len(got)), (every, len(every)))
        self.assertTrue(self.run_("state", limit=2)["more"]["cursor"].startswith("|"))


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

    def test_concise_drops_the_heavy_watch_data_from_the_reply_only(self):
        key = self.work_item(pr=12)
        big = {"said": {str(i): {"by": "c", "text": "x" * 300} for i in range(20)}, "etags": {"pr": "W/1"}, "settled": {"r1": "t"}}
        self.item(key)["watch"] = {"pr": f"{REPO}#12", "state": "open", "ci": "success", **big}
        whole = self.run_("state", key=key)["item"]
        lean = self.run_("state", key=key, concise=True)["item"]
        said = {"untrusted": {"said": big.pop("said")}}
        self.assertEqual(whole["watch"], {"pr": f"{REPO}#12", "state": "open", "ci": "success", **big, **said})
        self.assertEqual(lean["watch"], {"pr": f"{REPO}#12", "state": "open", "ci": "success"})
        self.assertLess(len(str(lean)), len(str(whole)))
        self.assertEqual(self.item(key)["watch"], {"pr": f"{REPO}#12", "state": "open", "ci": "success", **big, **said["untrusted"]})
