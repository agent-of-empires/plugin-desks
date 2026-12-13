"""What would grow without limit on a busy desk: done cards of finished items, review.state's card
list, the skip list and the instructions' history."""
import json
import unittest
from datetime import timedelta
from unittest import mock

from tests.review.compat import commands
from desk_core import rules
from desks.review import worker as wmod
from tests.review import test_worker as tw
from tests.review.helpers import REPO, pr, sha

K17, K18, KI = f"{REPO}#17", f"{REPO}#18", f"{REPO}#i5"


def facts(prs=(), issues=()):
    return {"prs": [], "ci": {}, "open_prs": {f"{REPO}#{n}": pr(n, head="a") for n in prs},
            "open_issues": {f"{REPO}#{n}": {"number": n, "state": "open"} for n in issues}}


class Bounds(unittest.TestCase):
    def setUp(self):
        tw.Glue.setUp(self)
        self.addCleanup(self.tmp.cleanup)
        self.w.read_repos = {REPO}
        self.w.store.data["watch"] = [REPO]

    def run_(self, name, **p):
        return commands.run(self.w, name, p)

    def card(self, key, num, state="done", kind="pr", **kw):
        c = {"key": key, "repo": REPO, "kind": kind, "num": str(num), "state": state, "head": sha("a"),
             "updatedAt": "2026-12-01T00:00:00Z", **kw}
        if state == "done":
            c.update({"doneAt": "2026-12-01T00:00:00Z", "result": "Approved.", "decision": {"action": "approve"}})
        self.w.store.items[key] = c
        return c

    def at(self, days):
        """The clock `days` after now."""
        t = wmod.now() + timedelta(days=days)
        return mock.patch.object(wmod, "now", lambda: t)

    # 1. done cards of finished items ---------------------------------------------------------
    def test_a_done_card_stays_while_its_item_is_open(self):
        self.card(K17, 17)
        with self.at(60):
            self.w.apply_cards(facts(prs=[17]))
        self.assertIn(K17, self.w.store.items)
        self.assertNotIn("itemClosedAt", self.w.store.items[K17])

    def test_a_done_card_goes_14_days_after_its_item_closed_not_before(self):
        self.card(K17, 17)
        ki = self.card(KI, 5, kind="issue")
        self.w.store.data["orch"]["view"]["cards"][K17] = {"section": "needs_you"}
        self.w.store.data["orch"]["order"] = [K17, K18]
        self.w.store.data["sessions"]["S1"] = {"session": "S1", "card": K17, "state": "carded"}
        self.w.apply_cards(facts())  # merged or closed: noted when
        closed = self.w.store.items[K17]["itemClosedAt"]
        self.assertEqual(ki["itemClosedAt"], closed)
        with self.at(13):
            self.w.apply_cards(facts())
        self.assertEqual(set(self.w.store.items), {K17, KI})
        self.assertEqual(self.w.store.items[K17]["itemClosedAt"], closed)  # the first time it was seen closed
        with self.at(14.1):
            self.w.apply_cards(facts())
        self.assertEqual(self.w.store.items, {})
        o = self.w.store.data["orch"]
        self.assertNotIn(K17, o["view"]["cards"])
        self.assertEqual(o["order"], [K18])
        self.assertIsNone(self.w.store.data["sessions"]["S1"]["card"])

    def test_a_reopened_item_keeps_its_done_card(self):
        self.card(K17, 17)
        self.w.apply_cards(facts())
        self.w.apply_cards(facts(prs=[17]))
        with self.at(30):
            self.w.apply_cards(facts(prs=[17]))
        self.assertNotIn("itemClosedAt", self.w.store.items[K17])

    def test_one_item_read_gives_githubs_close_time(self):
        self.card(K17, 17)
        old = wmod.iso(wmod.now() - timedelta(days=20))
        self.w.item_changed(REPO, "pr", 17, {"state": "closed", "merged_at": old})
        self.assertNotIn(K17, self.w.store.items)  # merged 20 days ago
        self.card(K17, 17)
        self.w.item_changed(REPO, "pr", 17, {"state": "closed", "merged_at": wmod.iso(wmod.now())})
        self.assertIn(K17, self.w.store.items)

    def test_decided_and_working_cards_are_never_pruned(self):
        self.card(K17, 17, state="decided")
        self.card(K18, 18, state="working")
        with self.at(60):
            self.w.apply_cards(facts())
        self.assertEqual(set(self.w.store.items), {K17, K18})

    def test_an_unread_repo_keeps_its_done_cards(self):
        self.card("grace/gizmo#4", 4, repo="grace/gizmo")
        with self.at(60):
            self.w.apply_cards(facts())
        self.assertIn("grace/gizmo#4", self.w.store.items)
        self.assertNotIn("itemClosedAt", self.w.store.items["grace/gizmo#4"])

    # 2. review.state ---------------------------------------------------------------------------
    def test_desk_state_counts_done_and_closed_cards_and_lists_them_when_asked(self):
        self.card(K17, 17)
        self.card(K18, 18, state="closed")
        self.card(f"{REPO}#19", 19, state="open")
        out = self.run_("review.state")
        self.assertEqual([c["key"] for c in out["cards"]], [f"{REPO}#19"])
        self.assertEqual(out["hidden"], {"done": 1, "closed": 1})
        out = self.run_("review.state", states=["done"])
        self.assertEqual([c["key"] for c in out["cards"]], [K17])
        self.assertEqual(out["hidden"], {"closed": 1, "open": 1})
        out = self.run_("review.state", states=["open", "done", "closed"])
        self.assertEqual(len(out["cards"]), 3)
        self.assertNotIn("hidden", out)
        self.assertEqual(self.run_("review.state", key=K17)["card"]["state"], "done")
        self.assertIn("states: a list", self.run_("review.state", states="done")["error"])

    # 3. skips by item ------------------------------------------------------------------------
    def skips(self):
        return [(s["repo"], s["kind"], s["num"], s.get("reason")) for s in self.w.store.data["skips"]]

    def test_skip_and_unskip_change_one_item(self):
        self.run_("review.view.set", skips=[{"repo": REPO, "kind": "pr", "num": 1, "reason": "Not ours."}])
        self.assertTrue(self.run_("review.view.set", skip={"repo": REPO, "kind": "issue", "num": 2, "reason": "Spam."})["ok"])
        self.run_("review.view.set", skip={"repo": REPO, "kind": "pr", "num": 1, "reason": "Still not ours."})
        self.assertEqual(self.skips(), [(REPO, "issue", 2, "Spam."), (REPO, "pr", 1, "Still not ours.")])
        out = self.run_("review.view.set", unskip={"repo": REPO.upper(), "kind": "issue", "num": "2"})
        self.assertEqual(self.skips(), [(REPO, "pr", 1, "Still not ours.")])
        self.assertNotIn("warnings", out)
        self.assertIn("was not skipped", self.run_("review.view.set", unskip={"repo": REPO, "kind": "pr", "num": 9})["warnings"][0])
        self.assertIn("needs repo", self.run_("review.view.set", skip={"repo": REPO, "num": 3})["error"])
        for n in range(2, commands.SKIPS_MAX + 2):
            out = self.run_("review.view.set", skip={"repo": REPO, "kind": "pr", "num": n, "reason": "r"})
        self.assertEqual(len(self.skips()), commands.SKIPS_MAX)
        self.assertIn("the oldest", out["warnings"][0])
        self.assertNotIn((REPO, "pr", 1, "Still not ours."), self.skips())

    def test_a_closed_items_skip_goes(self):
        self.run_("review.view.set", skips=[{"repo": REPO, "kind": "pr", "num": 1, "reason": "a"},
                                          {"repo": REPO, "kind": "pr", "num": 2, "reason": "b"},
                                          {"repo": REPO, "kind": "issue", "num": 3, "reason": "c"},
                                          {"repo": "grace/gizmo", "kind": "pr", "num": 4, "reason": "unread"}])
        self.w.apply_cards(facts(prs=[1], issues=[3]))
        self.assertEqual([s[2] for s in self.skips()], [1, 3, 4])
        self.w.item_changed(REPO, "issue", 3, {"state": "closed"})
        self.assertEqual([s[2] for s in self.skips()], [1, 4])

    # 4. the instructions' history ------------------------------------------------------------
    def test_the_history_keeps_the_last_50_changes(self):
        hist = self.w.store.data["rulesHistory"] = [{"id": i, "text": f"v{i}", "diff": "", "at": "", "by": "you",
                                                     "kind": "restore", "why": ""} for i in range(1, 81)]
        self.w.save()
        with open(self.w.store.path) as f:
            kept = json.load(f)["rulesHistory"]
        self.assertEqual([v["id"] for v in kept], list(range(31, 81)))
        self.assertEqual(len(hist), rules.HISTORY_MAX)
        # History still works with what is kept: its list, and Restore of a kept and a dropped version
        self.w.store.data["instructions"] = "v80"
        self.assertEqual(rules.listing(hist)[0]["id"], 80)
        self.w.restore_instructions({"id": 40, "origin": "dashboard"})
        self.assertEqual(self.w.store.data["instructions"], "v40")
        self.w.restore_instructions({"id": 5, "origin": "dashboard"})
        self.assertIn("no longer in the history", self.w.msgs["instructions"][0])
        self.assertEqual(len(self.w.store.data["rulesHistory"]), rules.HISTORY_MAX)
