"""An item's hand-written words against what the desk knows."""
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from desk_core import facts
from desk_core.times import iso, ts
from tests.base import Case
from tests.helpers import REPO

T0 = "2026-12-14T09:00:00Z"
MERGED = "2026-12-14T10:00:00Z"
LATER = "2026-12-14T11:00:00Z"


class Facts(Case):
    def setUp(self):
        super().setUp()
        self.started()
        self.run_("item.put", key="w1", stage="working")
        self.run_("item.put", title="The cache", repo=REPO, pr=41)
        self.item("w2")["watch"] = {"pr": f"{REPO}#41", "state": "merged", "endedAt": MERGED}
        self.item("w2")["card"] = {"n": 1}  # it may stay: the maintainer has something to answer
        self.session = self.w.store.data["sessions"]["S1"]
        self.session.update({"lastStatus": "Running", "statusAt": T0})

    def wrong(self, key="w1", at=LATER):
        with mock.patch("desk_core.facts.time.time", return_value=ts(at).timestamp()):
            return next((r["what"] for r in self.w.contradictions() if r["key"] == key), [])

    def test_a_text_that_names_a_pr_merged_after_it_was_written(self):
        for text, at, hit in (("Waits for #41.", T0, "#41"), ("After widgets#41 and #7", T0, "widgets#41"), (f"See https://github.com/{REPO}/pull/41.", T0, "pull/41"),
                              ("After other#41", T0, ""), ("#41 is in, install next", LATER, ""), ("Waits for #410", T0, "")):
            self.item().update({"note": text, "noteAt": at})
            got = self.wrong()
            self.assertEqual([x for x in got if hit and hit in x and "merged after it was written" in x], got, text)
            self.assertEqual(len(got), bool(hit), text)

    def test_a_short_name_is_the_items_own_repository_or_the_only_owner(self):
        own, other, third = ((f"{x}-owner/widgets", 42) for x in ("local", "other", "third"))
        merged, closed = ("merged", MERGED), ("closed", MERGED)
        for repo, prs, hit in (("local-owner/widgets", {other: closed}, ""), ("local-owner/widgets", {other: closed, own: merged}, "merged"),
                               ("local-owner/app", {other: closed}, "was closed"), ("local-owner/app", {other: closed, third: closed}, "")):
            it = {**self.item(), "repo": repo, "note": "Waiting for widgets#42", "noteAt": T0}
            got = facts.wrong(self.w, it, prs, ts(LATER).timestamp())
            self.assertEqual(got, [f'"note" names widgets#42, which {hit} after it was written'] * bool(hit), (repo, prs))

    def test_a_short_name_of_two_owners_counts_for_nothing_while_one_is_open(self):
        self.item().update({"repo": "local-owner/app", "note": "Waiting for widgets#41", "noteAt": T0})
        self.assertEqual(self.wrong(), ['"note" names widgets#41, which merged after it was written'])
        self.item()["otherPrs"] = [{"repo": "third-owner/widgets", "pr": 41}]
        self.assertEqual(self.wrong(), [])

    def test_a_pr_two_items_read_apart(self):
        self.item().update({"note": "Waits for #41", "noteAt": T0, "otherPrs": [{"repo": REPO, "pr": 41}]})
        for state, late, theirs, hit in (("closed", True, "open", "was closed"), ("closed", False, "open", ""), ("closed", False, None, "was closed"),
                                         ("merged", False, "open", "merged")):  # merged is not read again, and a failed read of the other renews its time
            self.item("w2")["watch"] = {"pr": f"{REPO}#41", "state": state, "endedAt": MERGED, "t": 3 if late else 1}
            self.item()["watches"] = {f"{REPO}#41": {"pr": f"{REPO}#41", "t": 2, **({"state": theirs} if theirs else {})}}
            got = [x for x in self.wrong() if "names #41" in x]
            self.assertEqual(got, [f'"note" names #41, which {hit} after it was written'] * bool(hit), (state, late, theirs))

    def test_a_wait_that_is_over(self):
        self.run_("item.put", key="w1", pr=12, waits={"for": "the checks of #12", "on": "checks", "since": T0})
        for state, ci, hit in (("open", "pending", False), ("open", "", False), ("open", "success", True)):
            self.item()["watch"] = {"pr": f"{REPO}#12", "state": state, "ci": ci, "ciStill": T0}
            self.assertEqual(["it waits for the checks of #12, and no check runs"] * hit, self.wrong(), ci)
        for since in ("", "2026-12-14T10:50:00Z"):
            self.item()["watch"]["ciStill"] = since
            self.assertEqual(self.wrong(), [], "a check runs, or ended just now")
        self.item()["watch"]["ciStill"] = T0
        for text, hit in (("the checks of widgets#12", True), ("the release build", False), ("the checks of #12 and #77", False)):
            self.run_("item.put", key="w1", waits={"for": text, "on": "checks", "since": T0})
            self.assertEqual(len(self.wrong()), hit, text)
        self.run_("item.put", key="w1", waits={"for": "#41 to merge", "since": T0})
        self.assertEqual(self.wrong(), ['"waits" names #41, which merged after it was written'])

    def test_the_same_words_sent_again_keep_their_date(self):
        self.run_("item.put", key="w1", note="Waits for #41")
        self.item()["noteAt"] = T0
        self.run_("item.put", key="w1", note="Waits for #41")
        self.assertEqual(self.item()["noteAt"], T0)
        self.run_("item.put", key="w1", note="Installs it")
        self.assertGreater(self.item()["noteAt"], T0)

    def test_an_item_whose_prs_are_all_over_and_a_stage_its_sessions_do_not_bear_out(self):
        self.assertEqual(self.wrong("w2"), [])
        self.item("w2")["card"] = None
        self.assertEqual(self.wrong("w2", at="2026-12-14T10:20:00Z"), [], "it may be about to end")
        over = ["every PR of it has merged or closed, and it is still open"]
        self.assertEqual(self.wrong("w2"), over)
        self.item("w2")["watch"] = {"pr": f"{REPO}#41", "state": "merged", "t": ts(MERGED).timestamp()}
        self.assertEqual(self.wrong("w2"), over, "merged before its time was kept")
        for stage, status, hit in (("working", "Running", ""), ("working", "Idle", "none of its sessions runs"),
                                   ("queued", "Running", "S1 runs"), ("queued", "Idle", "")):
            self.item().update({"stage": stage, "stageAt": T0})
            self.session["lastStatus"] = status
            self.assertEqual([hit in x for x in self.wrong()], [True] * bool(hit), (stage, status))

    def test_a_stage_just_set_or_a_card_just_closed_has_its_time(self):
        self.session["lastStatus"] = "Idle"
        self.item()["stageAt"] = T0
        self.assertEqual(len(self.wrong()), 1)
        soon = iso(datetime.now(timezone.utc) + timedelta(minutes=5))
        self.run_("item.put", key="w1", stage="queued")
        self.run_("item.put", key="w1", stage="working")
        self.assertEqual(self.wrong(at=soon), [])
        self.item()["stageAt"] = T0
        self.run_("card.put", key="w1", body="Start?", buttons=["Start"])
        self.w.close_card(self.item(), "answered")
        self.assertEqual(self.wrong(at=soon), [])

    def test_only_new_ones_are_told(self):
        def told():
            with mock.patch("desk_core.facts.time.time", return_value=ts(LATER).timestamp()):
                facts.check(self.w)
            return [x["key"] for e in self.events()["events"] if e["type"] == "contradictions" for x in e["items"]]
        self.events()
        self.assertEqual(told(), [])
        self.item().update({"note": "Waits for #41.", "noteAt": T0})
        self.assertEqual([told(), told()], [["w1"], []])


if __name__ == "__main__":
    unittest.main()
