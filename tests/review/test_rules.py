"""The orchestrator keeps the desk instructions: review.instructions.put saves them at once; the
maintainer's restores reach the orchestrator's events with their diff and the text; the history
keeps the last 50 versions."""
import unittest

from tests.review.compat import commands
from desk_core import rules
from desk_core.config import INSTRUCTIONS_MAX
from tests.review import test_worker as tw

RULES = "## What to watch\n- acme/widgets only."


class Rules(unittest.TestCase):
    def setUp(self):
        tw.Glue.setUp(self)
        self.addCleanup(self.tmp.cleanup)
        self.w.store.data["watch"] = ["acme/widgets"]
        self.w.store.data["orch"]["session"] = "orch-1"

    def put(self, params):
        return commands.run(self.w, "review.instructions.put", params)

    def history(self):
        return self.w.store.data.get("rulesHistory") or []

    def test_the_instructions_it_puts_are_saved_and_in_its_next_brief(self):
        self.assertTrue(self.put({"text": RULES, "why": "Only widgets, as asked"})["ok"])
        self.assertEqual(self.w.store.data["instructions"], RULES)
        self.assertEqual(self.w.cfg["desk_instructions"], RULES)
        (v,) = self.history()
        self.assertEqual((v["by"], v["kind"], v["why"]), ("orchestrator", "orchestrator", "Only widgets, as asked"))
        self.assertIn("+- acme/widgets only.", v["diff"])
        # no rules_changed event back to the orchestrator: it wrote them
        self.assertFalse([e for e in self.w.store.data["orch"]["events"] if e["type"] == "rules_changed"])
        with open(commands.run(self.w, "review.brief", {})["file"]) as f:
            self.assertIn(RULES, f.read())
        self.assertIn("the same text", self.put({"text": RULES, "why": "again"})["note"])

    def test_bad_or_oversized_instructions_are_not_saved_and_it_hears_why(self):
        self.assertIn("over the 32 KB limit", self.put({"text": "x" * (INSTRUCTIONS_MAX + 1), "why": "big"})["error"])
        self.assertIn('expected {"text"', self.put({"why": "no text"})["error"])
        self.assertEqual(self.w.store.data["instructions"], "Test desk rules.\n- Keep at most 3 work sessions at a time.")

    def test_restore_is_a_version_and_reaches_its_events_with_the_reason_and_text(self):
        self.put({"text": RULES, "why": "Only widgets"})
        self.w.handle("instructions.restore", {"id": 1, "why": "x", "origin": "dashboard"})
        self.assertIn("is the text in use", self.w.msgs["instructions"][0])
        self.w.handle("instructions.restore", {"id": 99, "origin": "dashboard"})
        self.assertIn("Nothing restored", self.w.msgs["instructions"][0])
        self.put({"text": RULES + "\n- And gadgets.", "why": "Gadgets too"})
        self.w.handle("instructions.restore", {"id": 1, "why": "Back to widgets only", "origin": "dashboard"})
        self.assertEqual(self.w.store.data["instructions"], RULES)
        v = self.history()[-1]
        self.assertEqual((v["by"], v["kind"], v["why"]), ("you", "restore", "Restored version 1: Back to widgets only"))
        out = commands.run(self.w, "review.events", {})
        ev = [e for e in out["events"] if e["type"] == "rules_changed"][-1]
        self.assertEqual((ev["kind"], ev["why"]), ("restore", "Restored version 1: Back to widgets only"))
        self.assertIn("-- And gadgets.", ev["diff"])
        self.assertEqual(out["instructions"], RULES)

    def test_history_keeps_the_last_50_and_the_page_gets_the_list_and_one_diff(self):
        for i in range(55):
            self.w.save_rules(f"{RULES}\n- rule {i}", "orchestrator", "orchestrator", f"rule {i}")
        h = self.history()
        self.assertEqual(len(h), rules.HISTORY_MAX)
        self.assertEqual((h[0]["id"], h[-1]["id"]), (6, 55))
        self.w.focus({"key": "instructions", "version": 55})
        pushed = [p["payload"] for m, p in self.calls if m == "ui.state.set" and p["slot"] == "page" and p["id"] == "review"][-1]
        ins = pushed["instructions"]
        self.assertEqual([v["id"] for v in ins["history"]][:2], [55, 54])
        self.assertNotIn("text", ins["history"][0])
        self.assertEqual(ins["version"]["id"], 55)
        self.assertIn("+- rule 54", ins["version"]["diff"])

    def test_the_brief_says_the_orchestrator_keeps_the_rules(self):
        from tests.review.compat import brief_text
        from tests.review.helpers import cfg
        BRIEF = brief_text({**cfg(), "desk_instructions": "x"}, "")
        for needle in ("you keep them", "change only what was asked", "merge or drop stale rules", "under 32 KB",
                       "rules_changed", "Change with the orchestrator", "review.instructions.put"):
            self.assertIn(needle, BRIEF)


if __name__ == "__main__":
    unittest.main()
