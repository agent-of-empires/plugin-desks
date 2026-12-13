import json
import unittest

from review_desk.state import LIMIT, build, size
from tests.helpers import empty_data, footer


def card(i, state="open", big=200, lists=30):
    return {"key": str(i), "kind": "pr", "num": str(i), "title": f"PR {i} " + "t" * 150, "author": "a",
            "url": f"https://github.com/o/r/pull/{i}", "head": "a" * 40, "head7": "aaaaaaa", "state": state,
            "rec": "approve", "recNote": "r" * big, "what": "w" * big, "body": "Approve.\n\n" + footer(),
            "findings": ["P3: " + "f" * 3000] * lists, "inline": [{"path": "p", "line": 1, "text": "x" * 3000}] * lists,
            "updatedAt": f"2026-12-{(i % 28) + 1:02d}T00:00:00Z"}


class State(unittest.TestCase):
    def test_small_state_untouched(self):
        data = empty_data()
        data["cards"] = {"1": card(1, lists=3), "2": card(2, lists=3)}
        p = build(data, "1")
        self.assertEqual(p["focus"]["findings"], data["cards"]["1"]["findings"])
        self.assertNotIn("findings", p["cards"][0])  # summaries only

    def test_details_carry_the_neighbours_then_recent_cards_whole(self):
        data = empty_data()
        data["cards"] = {str(i): card(i, lists=2) for i in range(1, 8)}
        data["cards"]["3"]["state"] = "done"
        view = {"order": ["1", "2", "3", "4", "5", "6", "7"]}
        p = build(data, "2", view=view, recent=["6", "1", "2"])
        self.assertLessEqual(size(p), LIMIT)
        # next and previous open cards first (the done one is skipped), then the latest opened
        self.assertEqual(list(p["details"]), ["4", "1", "6"])
        self.assertEqual(p["details"]["4"], {**data["cards"]["4"], "section": "needs_you"})
        self.assertNotIn("2", p["details"])  # the focused card is p["focus"]

    def test_details_never_push_the_payload_over_the_limit(self):
        data = empty_data()
        data["cards"] = {str(i): card(i, lists=6) for i in range(1, 6)}  # about 36 KB each in full
        p = build(data, "2", view={"order": ["1", "2", "3", "4", "5"]}, recent=["5", "4"])
        self.assertLessEqual(size(p), LIMIT)
        self.assertLess(len(p.get("details") or {}), 4)
        for k, c in (p.get("details") or {}).items():
            self.assertEqual(c["findings"], data["cards"][k]["findings"])  # whole or not at all
        # a payload that is already trimmed carries no details
        big = empty_data()
        big["cards"] = {str(i): card(i, big=2000) for i in range(400)}
        self.assertNotIn("details", build(big, "7", recent=["8"]))

    def test_trims_under_64k_and_keeps_focus_and_body(self):
        data = empty_data()
        data["cards"] = {str(i): card(i, "done" if i % 3 == 0 else "open", big=2000) for i in range(400)}
        p = build(data, "7")
        self.assertLessEqual(size(p), LIMIT)
        self.assertLessEqual(len(json.dumps(p).encode()), LIMIT)
        self.assertEqual(p["focus"]["key"], "7")
        self.assertEqual(p["focus"]["body"], data["cards"]["7"]["body"])
        self.assertFalse(p["focus"].get("bodyCut"))
        self.assertIn("7", [c["key"] for c in p["cards"]])
        self.assertGreater(p["omitted"], 0)

    def test_huge_body_is_marked_cut(self):
        data = empty_data()
        c = card(1)
        c["body"] = "word " * 30000
        data["cards"] = {"1": c}
        p = build(data, "1")
        self.assertLessEqual(size(p), LIMIT)
        self.assertTrue(p["focus"]["bodyCut"])

    def test_orchestrator_order_sections_and_notes(self):
        data = empty_data()
        data["cards"] = {k: card(int(k), lists=1) for k in ("1", "2", "3")}
        data["cards"]["3"]["pinned"] = True
        view = {"order": ["2", "1"], "cards": {"1": {"section": "set_aside", "note": "left to its reviewers"},
                                               "3": {"section": "set_aside", "note": "dup"}}}
        p = build(data, "1", view=view, extra={"orch": {"status": "idle"}, "skips": list(range(80))})
        self.assertEqual([c["key"] for c in p["cards"]], ["2", "1", "3"])
        sec = {c["key"]: c["section"] for c in p["cards"]}
        self.assertEqual(sec, {"1": "set_aside", "2": "needs_you", "3": "needs_you"})  # Bring back wins
        self.assertEqual(p["cards"][1]["note"], "left to its reviewers")
        self.assertEqual(p["focus"]["section"], "set_aside")
        self.assertEqual((p["orch"], len(p["skips"])), ({"status": "idle"}, 50))

    def test_unknown_focus(self):
        data = empty_data()
        data["cards"] = {"1": card(1)}
        self.assertIsNone(build(data, "nope")["focus"])


if __name__ == "__main__":
    unittest.main()


class SixGroupStore(unittest.TestCase):
    """A store the six-group desk wrote loads in the three-group desk's terms, with nothing lost."""

    def test_old_states_sections_and_folds_map_onto_the_new_groups(self):
        import tempfile
        from review_desk.store import Store
        old = {"version": 3, "folds": {"wait": True, "held": False, "done": False, "removed": True},
               "cards": {k: {"key": k, "kind": "pr", "num": k, "updatedAt": "t1", "body": "b", **c} for k, c in {
                   "1": {"state": "held"},
                   "2": {"state": "asking", "decision": {"action": "ask", "reason": "Why?"}},
                   "3": {"state": "drafting", "decision": {"action": "decline", "reason": "Too broad."}},
                   "4": {"state": "draft_ready", "declineDraft": "Declining."},
                   "5": {"state": "removed", "removed": {"session": "s5", "was": "open", "revive": {"state": "failed"}}},
                   "6": {"state": "done", "doneAt": "t2", "decision": {"action": "issue_skip"}},
                   "7": {"state": "open", "askedOrch": "why?"},
               }.items()},
               "orch": {"terminal": True, "view": {"order": [], "skips": [], "cards": {
                   "1": {"section": "held"}, "7": {"section": "watching"}, "8": {"section": "hidden", "note": "n"}}}}}
        with tempfile.TemporaryDirectory() as tmp:
            with open(tmp + "/d.json", "w") as f:
                json.dump(old, f)
            d = Store(tmp + "/d.json").data
        cards = d["cards"]
        self.assertEqual([cards[k]["state"] for k in "1234567"],
                         ["set_aside", "with_reviewer", "with_reviewer", "open", "closed", "set_aside", "open"])
        self.assertEqual(cards["2"]["decision"], {"action": "send_back", "reason": "Why?", "at": None})
        self.assertEqual(cards["3"]["decision"]["rewrite"], "decline")
        self.assertEqual((cards["4"]["draftFor"], cards["4"]["declineDraft"]), ("decline", "Declining."))
        self.assertEqual(cards["5"]["closed"], {"session": "s5", "was": "open"})
        self.assertEqual(cards["6"]["setAsideAt"], "t2")
        self.assertNotIn("askedOrch", cards["7"])
        self.assertEqual({k: v["section"] for k, v in d["orch"]["view"]["cards"].items()},
                         {"1": "set_aside", "7": "waiting", "8": "set_aside"})
        self.assertEqual((d["listFolds"], "folds" in d), ({"done": False}, False))


class InstructionsOnLoad(unittest.TestCase):
    """A desk from before onboarding that ran on the built-in instructions keeps them as its own;
    a desk made since has none until it is set up."""

    def load(self, data):
        import tempfile
        from review_desk.store import Store
        with tempfile.TemporaryDirectory() as tmp:
            with open(tmp + "/d.json", "w") as f:
                json.dump(data, f)
            return Store(tmp + "/d.json").data

    def test_an_old_desk_on_the_built_in_text_keeps_it_and_a_new_one_has_none(self):
        from review_desk.store import LEGACY_INSTRUCTIONS
        self.assertEqual(self.load({"version": 3, "instructions": None})["instructions"], LEGACY_INSTRUCTIONS)
        self.assertEqual(self.load({"version": 3, "instructions": "Mine."})["instructions"], "Mine.")
        self.assertIsNone(self.load({"version": 3, "instructions": None, "instructionsOwn": True})["instructions"])
