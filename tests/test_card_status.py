"""What a card says about itself: its title and author even when the facts lacked its item at
the start, the head the PR moved to, where it sits in a stack, what the desk is doing about a
draft that can't be used, and Set aside on a pull request."""
import unittest

from review_desk.state import build, summary
from review_desk.worker import moved_text, stack_of, wait_on
from tests import test_worker as tw
from tests.helpers import pr
from tests.test_worker import K17, REPO

SID = "98c4077e8b4a4d4d"


def facts(open_prs):
    return {"prs": [], "issues": [], "merges": {}, "ci": {}, "open_prs": open_prs, "open_issues": {}}


class Naming(unittest.TestCase):
    def setUp(self):
        tw.Glue.setUp(self)
        self.addCleanup(self.tmp.cleanup)

    def test_a_start_before_the_first_read_reads_the_item_from_github(self):
        self.w.facts = facts({})  # a restart: the orchestrator's first turn comes before the read
        self.w.gh[f"repos/{REPO}/pulls/17"] = pr(17, author="grace", head="b", title="Add --dry-run")
        plan = self.w.start_one({"repo": REPO, "kind": "pr", "num": 17, "focus": "fit"})
        self.assertEqual((plan["title"], plan["head"]), ("#17 Add --dry-run", "b" * 40))
        self.assertEqual(self.w.facts["open_prs"][K17]["user"]["login"], "grace")

    def test_github_unreadable_keeps_what_the_old_card_knew(self):
        self.w.facts = facts({})
        self.w.store.cards[K17] = {"key": K17, "repo": REPO, "kind": "pr", "num": 17, "title": "Add --dry-run",
                                   "author": "grace", "state": "failed", "headMoved": True}
        i = self.w.item(REPO, "pr", 17)
        self.assertEqual((i["title"], i["author"]), ("Add --dry-run", "grace"))

    def test_a_card_named_only_by_its_number_gets_its_title_at_the_next_read(self):
        self.w.store.cards[K17] = {"key": K17, "repo": REPO, "kind": "pr", "num": "17", "title": "#17", "author": "",
                                   "state": "open", "head": "a" * 40, "head7": "aaaaaaa"}
        self.w.store.data["workers"][SID] = {"session": SID, "state": "running", "kind": "pr", "num": "17",
                                             "repo": REPO, "title": "#17", "author": ""}
        self.w.read_repos, self.w.store.data["watch"] = {REPO}, [REPO]
        self.w.apply_cards(facts({K17: pr(17, author="grace", head="a", title="Add --dry-run")}))
        c, w = self.w.store.cards[K17], self.w.store.data["workers"][SID]
        self.assertEqual((c["title"], c["author"]), ("Add --dry-run", "grace"))
        self.assertEqual((w["title"], w["author"]), ("Add --dry-run", "grace"))


class HeadMove(unittest.TestCase):
    def setUp(self):
        tw.Glue.setUp(self)
        self.addCleanup(self.tmp.cleanup)
        self.card = {"key": K17, "repo": REPO, "kind": "pr", "num": "17", "title": "t", "author": "grace",
                     "state": "open", "head": "a" * 40, "head7": "aaaaaaa", "session": SID, "body": "LGTM",
                     "verdict": "APPROVE", "updatedAt": "2026-12-10T10:00:00.000Z"}
        self.w.store.cards[K17] = self.card
        self.w.store.data["workers"][SID] = {"session": SID, "state": "carded", "kind": "pr", "num": "17",
                                             "repo": REPO, "card": K17, "title": "t", "author": "grace",
                                             "head": "a" * 40, "key": "pr-acme_widgets-17-aaaaaaa"}
        self.w.read_repos, self.w.store.data["watch"] = {REPO}, [REPO]

    def payload_card(self):
        self.w.push()
        sent = [p for m, p in self.calls if m == "ui.state.set" and p.get("slot") == "page"]
        return next(c for c in sent[-1]["payload"]["cards"] if c["key"] == K17)

    def test_the_card_names_both_heads_and_says_the_draft_cannot_post(self):
        self.w.apply_cards(facts({K17: pr(17, head="c")}))
        self.assertEqual((self.card["state"], self.card["movedTo"]), ("failed", "ccccccc"))
        self.assertEqual(self.card["result"], moved_text("a" * 40, "c" * 40))
        self.assertIn("ccccccc", self.card["result"])
        self.assertIn("aaaaaaa", self.card["result"])
        self.assertIn("can't be posted", self.card["result"])
        self.assertEqual(summary(self.card)["movedTo"], "ccccccc")

    def test_what_the_desk_does_about_it(self):
        self.w.apply_cards(facts({K17: pr(17, head="c")}))
        self.assertEqual(self.payload_card()["again"], {"state": "waiting"})
        self.w.decide({"key": K17, "action": "review_again", "reason": "", "origin": "dashboard"})
        self.assertEqual(self.payload_card()["again"]["state"], "asked")
        item = {"repo": REPO, "kind": "pr", "num": 17, "title": "t", "author": "a", "url": "u", "head": "c" * 40}
        self.w.store.data["workers"]["N1"] = self.w.worker_record(item, "N1", "#17 t")  # the orchestrator attached it
        a = self.payload_card()["again"]
        self.assertEqual((a["state"], a["head7"]), ("running", "ccccccc"))

    def test_an_open_card_has_no_again(self):
        self.assertNotIn("again", self.payload_card())

    def test_a_post_click_on_it_says_what_to_do(self):
        self.w.apply_cards(facts({K17: pr(17, head="c")}))
        self.w.decide({"key": K17, "action": "approve", "reason": "", "origin": "dashboard",
                       "seen": {"updatedAt": self.card["updatedAt"], "head7": "aaaaaaa"}})
        self.assertIn("Review it again", self.w.msgs[K17][0])

    def test_new_commits_move_a_card_out_of_needs_you_until_the_orchestrator_places_it_again(self):
        self.w.store.data["orch"]["view"]["cards"][K17] = {"section": "needs_you", "note": "n"}
        self.w.apply_cards(facts({K17: pr(17, head="c")}))
        self.assertEqual(self.w.section(K17), "")
        self.w.orch.place(K17, {"section": "needs_you"})
        self.assertEqual(self.w.section(K17), "needs_you")

    def test_set_aside_posts_nothing_and_tells_the_orchestrator(self):
        self.w.apply_cards(facts({K17: pr(17, head="c")}))
        self.w.decide({"key": K17, "action": "set_aside", "reason": "", "origin": "dashboard"})
        self.assertEqual(self.card["state"], "set_aside")
        self.assertEqual([e["type"] for e in self.w.store.data["orch"]["events"]], ["set_aside"])
        self.assertFalse(self.w.gh.writes)


class Stack(unittest.TestCase):
    def prs(self):
        a = pr(30, head="a", fork=False)
        b = pr(31, head="b", fork=False)
        b["base"] = {"ref": a["head"]["ref"], "repo": {"default_branch": "main"}}
        c = pr(32, head="c", fork=False)
        c["base"] = {"ref": b["head"]["ref"]}
        f = pr(33, head="d", fork=True)
        f["base"] = {"ref": b["head"]["ref"]}  # a fork PR based on #31's branch builds on it too
        return {f"{REPO}#{p['number']}": p for p in (a, b, c, f)}

    def test_a_pr_in_the_middle_names_both_sides(self):
        s = stack_of(self.prs(), REPO, 31)
        self.assertEqual(s, {"on": 30, "next": [32, 33], "base": "branch-30"})

    def test_the_bottom_pr_names_what_builds_on_it(self):
        self.assertEqual(stack_of(self.prs(), REPO, 30), {"next": [31]})

    def test_a_fork_branch_named_like_the_base_is_not_the_parent(self):
        prs = self.prs()
        f = pr(34, head="e", fork=True)
        f["head"]["ref"] = "branch-x"
        p = pr(35, head="f", fork=False)
        p["base"] = {"ref": "branch-x"}
        prs.update({f"{REPO}#34": f, f"{REPO}#35": p})
        self.assertNotIn("on", stack_of(prs, REPO, 35) or {})

    def test_a_lone_pr_on_the_default_branch_has_none(self):
        self.assertIsNone(stack_of({f"{REPO}#40": pr(40)}, REPO, 40))

    def test_a_base_other_than_the_default_branch_is_named(self):
        p = pr(41)
        p["base"] = {"ref": "release-1.2", "repo": {"default_branch": "main"}}
        self.assertEqual(stack_of({f"{REPO}#41": p}, REPO, 41), {"base": "release-1.2"})


class Payload(unittest.TestCase):
    def test_the_summary_carries_the_status_fields(self):
        c = {"key": K17, "kind": "pr", "num": 17, "state": "failed", "headMoved": True, "movedTo": "ccccccc",
             "again": {"state": "waiting"}, "stack": {"on": 30}, "noDraft": True}
        s = summary(c)
        for k in ("movedTo", "again", "stack", "noDraft"):
            self.assertIn(k, s)
        self.assertEqual(build({"cards": {K17: c}})["cards"][0]["again"], {"state": "waiting"})


class Home(unittest.TestCase):
    """What the page's home needs beyond the cards: whom a PR waits on and when the next read is."""

    def test_whom_a_pr_waits_on(self):
        self.assertIsNone(wait_on(None, "me"))
        self.assertIsNone(wait_on({"requested": ["me"]}, "me"))
        self.assertEqual(wait_on({"reviews": [{"state": "CHANGES_REQUESTED", "atHead": True}],
                                  "requested": ["ada"]}, "me"), "author")
        self.assertEqual(wait_on({"reviews": [{"state": "CHANGES_REQUESTED", "atHead": False}],
                                  "requested": ["ada"]}, "me"), "review")
        self.assertEqual(wait_on({"teams": {"core": True}}, "me"), "review")

    def test_the_page_hears_when_the_next_read_is_and_not_while_paused(self):
        tw.Glue.setUp(self)
        self.addCleanup(self.tmp.cleanup)
        page = lambda: [p["payload"] for m, p in self.calls if m == "ui.state.set" and p["slot"] == "page"][-1]
        self.w.last_refresh, self.w.refresh_minutes = 1_800_000_000.0, 15
        self.w.push()
        self.assertEqual(page()["status"]["nextPass"], "2027-01-15T08:15:00Z")
        self.w.store.data["paused"] = "2026-12-10T10:00:00Z"
        self.w.push()
        self.assertNotIn("nextPass", page()["status"])


if __name__ == "__main__":
    unittest.main()
