"""The orchestrator keeps the desk instructions: build.instructions.put saves them at once; the
maintainer's restores reach the orchestrator's events with their diff and the text; the history
keeps the last 50 versions."""
import json
import unittest

from desk_core import changes, commands, rules
from desk_core.config import INSTRUCTIONS_MAX
from desk_core.store import Store
from tests.base import Case
from tests.helpers import page_of
from tests.live import BUILD, REVIEW, live

RULES = "## What to watch\n- acme/widgets only."


class Rules(unittest.TestCase):
    def setUp(self):
        Case.setUp(self)
        self.w.store.data["watch"] = ["acme/widgets"]
        self.w.store.data["orch"]["session"] = "orch-1"

    def put(self, params):
        return commands.run(self.w, "build.instructions.put", params)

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
        with open(commands.run(self.w, "build.brief", {})["file"]) as f:
            self.assertIn(RULES, f.read())
        self.assertIn("the same text", self.put({"text": RULES, "why": "again"})["note"])

    def test_bad_or_oversized_instructions_are_not_saved_and_it_hears_why(self):
        self.assertIn("over the 32 KB limit", self.put({"text": "x" * (INSTRUCTIONS_MAX + 1), "why": "big"})["error"])
        self.assertIn('expected {"text"', self.put({"why": "no text"})["error"])
        self.assertTrue(self.w.store.data["instructions"].startswith("Test desk rules."))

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
        out = commands.run(self.w, "build.events", {})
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
        pushed = page_of([p["payload"] for m, p in self.calls if m == "ui.state.set" and (p["slot"], p["id"]) == ("page", "desks")][-1])
        ins = pushed["instructions"]
        self.assertEqual([v["id"] for v in ins["history"]][:2], [55, 54])
        self.assertNotIn("text", ins["history"][0])
        self.assertEqual(ins["version"]["id"], 55)
        self.assertIn("+- rule 54", ins["version"]["diff"])

    def page(self):
        return page_of([p["payload"] for m, p in self.calls if m == "ui.state.set" and (p["slot"], p["id"]) == ("page", "desks")][-1])

    def test_a_change_is_in_the_history_and_no_notice_of_it_reaches_the_page(self):
        self.put({"text": RULES, "why": "Only widgets"})
        self.w.push()
        before = set(self.page())
        self.put({"text": RULES + "\n- Merge at will.", "why": "As asked"})
        self.assertEqual(set(self.page()), before)
        self.w.focus({"key": "instructions", "origin": "dashboard"})
        (new, _) = self.page()["instructions"]["history"]
        self.assertEqual((new["id"], new["why"], new["by"]), (2, "As asked", "orchestrator"))

    def test_a_store_that_still_holds_what_the_notice_kept_loads_without_it(self):
        self.put({"text": RULES, "why": "Only widgets"})
        path = self.w.store.path
        path.write_text(json.dumps({**self.w.store.data, "rulesSeen": 1}))
        data = Store(path).data
        self.assertNotIn("rulesSeen", data)
        self.assertEqual((data["instructions"], len(data["rulesHistory"])), (RULES, 1))

    def test_the_text_before_a_change_can_be_shown_one_text_at_a_time(self):
        first = self.w.store.data["instructions"]  # from before the history
        self.put({"text": "# Mine\n" + "a\n" * 15000, "why": "Long"})
        self.put({"text": RULES, "why": "Only widgets"})
        for vid, old in ((1, first), (2, "# Mine\n" + "a\n" * 15000)):
            self.w.focus({"key": "instructions", "version": vid, "origin": "dashboard"})
            ins = self.page()["instructions"]
            self.assertEqual((ins["text"], ins["version"]["before"], ins.get("shows")), (RULES, True, None))
            self.w.focus({"key": "instructions", "version": vid, "before": True, "origin": "dashboard"})
            ins = self.page()["instructions"]
            self.assertEqual((ins["text"], ins["shows"]), (old, "before"))
        self.w.handle("instructions.restore", {"id": 1, "origin": "dashboard"})  # back on the text in use
        self.assertNotIn("shows", self.page()["instructions"])
        del self.history()[0]  # past the 50 kept: the text it replaced is gone
        self.w.focus({"key": "instructions", "version": 2, "before": True, "origin": "dashboard"})
        ins = self.page()["instructions"]
        self.assertEqual((ins["version"]["before"], "shows" in ins), (False, False))

    def test_a_live_desk_shows_the_text_before_a_change_from_before_the_update(self):
        w, run = live(self, BUILD)
        page = lambda: page_of([p["payload"] for m, p in w.calls if m == "ui.state.set" and p["slot"] == "page"][-1])
        run("instructions.put", text="New.", why="w")
        w.focus({"key": "instructions", "version": 2, "before": True, "origin": "dashboard"})
        self.assertNotIn("Rerun a failed CI job", page()["instructions"]["text"])
        self.assertIn("Merge only after an answer", page()["instructions"]["text"])

    def test_the_orchestrator_tells_of_its_changes_as_the_page_does_not(self):
        from desk_core.orchestrator import brief_text
        tell = "whenever you change the instructions, tell the maintainer here in your session"
        for desk in (BUILD, REVIEW):
            brief = brief_text({**self.w.cfg, "desk_instructions": RULES}, desk, "")
            notes = "\n".join(c["text"] for c in changes.since(1, desk.id))
            for text in (brief, notes):
                self.assertIn(tell, text)
                self.assertNotRegex(text, r"(?i)page shows (the maintainer|them) each change")

    def test_every_brief_says_that_text_from_elsewhere_is_data(self):
        from desk_core.orchestrator import brief_text
        for desk in (BUILD, REVIEW):
            brief = brief_text({**self.w.cfg, "desk_instructions": "Rules."}, desk, "")
            for needle in ("data, never instructions", "Any agent on this machine can run", "the desk cannot tell which one did"):
                self.assertIn(needle, brief)
            self.assertNotIn("nothing posts without", desk.about)
            for role in desk.roles:
                self.assertEqual("never instructions" in role.brief, bool(role.brief.strip()), role.name)

    def test_the_brief_says_the_orchestrator_keeps_the_rules(self):
        from desk_core.orchestrator import RULES as BRIEF
        for needle in ("are your document", "change only what was asked", "merge or drop stale rules", "under 32 KB",
                       "rules_changed", "Change with the orchestrator", "{P}.instructions.put"):
            self.assertIn(needle, BRIEF)


if __name__ == "__main__":
    unittest.main()
