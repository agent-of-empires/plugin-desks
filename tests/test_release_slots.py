"""Releasing a desk's tracked session slots when an item is waiting, needs you or queued, and the
invariant that a needs-you or asked item carries an open card."""
from desk_core import commands
from tests.base import Case, BRANCH, REPO


class ReleaseSlots(Case):
    def test_counted_excludes_idle_session_of_waiting_item(self):
        self.started()
        self.w.session_status("S1", "Idle")
        self.run_("item.put", key="w1", stage="waiting")
        self.assertEqual(self.w.counted_sessions(), 0)
        # an actively running session still counts
        self.w.store.data["sessions"]["S1"]["lastStatus"] = "Running"
        self.w.store.data["sessions"]["S1"]["state"] = "running"
        self.assertEqual(self.w.counted_sessions(), 1)

    def test_counted_excludes_idle_session_of_needs_you_item(self):
        self.started()
        self.w.session_status("S1", "Idle")
        self.item()["state"] = "open"
        self.assertEqual(self.w.counted_sessions(), 0)

    def test_counted_excludes_idle_session_of_queued_item(self):
        self.started()
        self.w.session_status("S1", "Idle")
        self.run_("item.put", key="w1", stage="queued")
        self.assertEqual(self.w.counted_sessions(), 0)

    def test_needs_you_without_card_is_reported(self):
        key = self.work_item()
        it = self.item(key)
        it["state"] = "open"
        it["card"] = None
        self.assertTrue(self.w.contradictions())
        self.assertIn("contradictions", self.run_("state"))

    def test_asked_transition_without_card_is_prevented(self):
        key = self.work_item()
        out = self.run_("item.put", key=key, stage="asked")
        self.assertFalse(out.get("ok"))
        self.assertIn("open card", out.get("error", ""))

    def test_release_keeps_item_branch_and_pr_and_slot_reusable(self):
        self.started()
        self.run_("item.put", key="w1", branch=BRANCH, pr=12, repo=REPO)
        self.w.session_status("S1", "Idle")
        self.run_("item.put", key="w1", stage="waiting")
        it = self.item()
        self.assertIn("w1", self.w.store.items)
        self.assertEqual(it.get("branch"), BRANCH)
        self.assertEqual(it.get("pr"), 12)
        self.assertEqual(self.w.counted_sessions(), 0)
        # a later wake reuses the slot
        plan = self.run_("session.plan", key="w1", role="work", slug="add-a-thing")
        self.assertTrue(plan.get("ok"))
        self.listed.append({"id": "S2", "title": "w1: Add a thing", "tool": "claude", "status": "Running"})
        self.run_("session.attach", **{**plan["plan"]["attach"], "session": "S2", "sandbox": False})
        self.assertEqual(self.w.counted_sessions(), 1)
