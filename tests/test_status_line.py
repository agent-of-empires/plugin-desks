"""The one status line of an item (state.status_line), and that the overview and the terminal show it."""
import unittest

from desk_core import state, view
from tests.base import Case
from tests.helpers import REPO


def red(st="failure"):
    return {"pr": f"{REPO}#12", "state": "open", "ci": st, "mine": True}


class StatusLine(Case):
    def setUp(self):
        super().setUp()
        self.started()
        self.run_("item.put", key="w1", stage="building", pr=12)
        self.it, self.s = self.item(), self.w.store.data["sessions"]["S1"]

    def line(self):
        said = state.status_line(self.it, self.w.store.data["sessions"])
        return said["of"], said["text"]

    def row(self):
        return next(r for rows in view.grouped(self.w, {}).values() for r in rows if r["open"]["key"] == "w1")

    def test_a_red_pr_says_so_over_the_stage_in_the_overview_and_the_terminal(self):
        self.it["watch"] = red()
        said = state.summary(self.it, sessions=self.w.store.data["sessions"])["line"]
        self.assertEqual((said["of"], "fix CI" in said["text"]), ("pr", True), said)
        self.assertIn("fix CI", self.w.progress()[0][0]["status"])
        self.assertIn("fix CI", self.row()["aside"])

    def test_a_session_that_stopped_working_takes_the_work_under_way_off_the_row(self):
        self.w.session_status("S1", "Running")
        self.assertEqual(self.line(), ("session", "Session working"))
        self.assertTrue(self.s["statusAt"])
        self.w.session_status("S1", "Idle")
        self.assertEqual(self.line(), ("idle", "Session idle"))
        self.w.session_status("S1", "Error")
        self.assertEqual(self.line(), ("session", "Session in error"))

    def test_an_answer_and_a_withdrawn_card_move_the_line_to_the_next_fact(self):
        self.it["note"], self.it["watch"] = "Plan ready", red()
        self.run_("card.put", key="w1", body="Go?", buttons=["Start"])
        self.assertEqual(self.line(), ("card", "Plan ready"))
        self.answer(button="Start", held=True)
        self.assertEqual(self.line(), ("answer", "Answer sent"))
        self.hold_ends(self.w)
        self.read()
        self.assertEqual(self.line()[0], "pr")

    def test_typed_text_never_outranks_a_fact_and_is_shown_where_none_speaks(self):
        self.s.pop("lastStatus", None)
        self.run_("item.put", key="w1", note="Plan ready")
        self.assertEqual(self.line(), ("note", "Plan ready"))
        self.it["watch"] = red()
        self.assertEqual(self.line()[0], "pr")
        self.it["watch"] = red("success")
        self.assertEqual(self.line(), ("note", "Plan ready"))
        self.it["note"] = None
        self.assertEqual(self.line(), ("stage", "Building"))

    def test_a_wait_outranks_the_pr_job_and_a_stopped_session(self):
        self.it["watch"] = red()
        self.w.session_status("S1", "Stopped")
        self.run_("item.put", key="w1", waits={"for": "dana's review", "on": "people"})
        self.assertEqual(self.line(), ("waits", "Waits for dana's review"))
        self.assertIn("Waits for dana's review, ", self.row()["aside"])
        self.it["note"] = "Waits for dana's review"  # the page still needs the line, for its age and colour
        self.assertEqual(state.summary(self.it, sessions=self.w.store.data["sessions"])["line"]["of"], "waits")

    def test_a_session_that_shows_a_prompt_is_not_idle(self):
        self.w.session_status("S1", "Waiting")
        self.assertEqual(self.line(), ("stage", "Building"))

    def test_an_ended_item_has_no_line(self):
        self.run_("item.end", key="w1", **{"as": "done", "why": "merged"})
        self.assertNotIn("line", state.summary(self.item()))


if __name__ == "__main__":
    unittest.main()
