"""The review desk's page state: every card's summary in the list's order with its group, the
focused card in full (the texts a click posts among its shown fields), whole neighbours while
they fit, and all of it under the host's 64 KiB cap. Old stores convert on import."""
import io
import json
import tempfile
import unittest

from desk_core.state import LIMIT, size
from desk_core.store import Store
from desks.review import legacy
from tests.review.compat import Worker
from tests.review.helpers import FakeGh, footer


def card(i, state="open", big=200, lists=30):
    return {"key": str(i), "kind": "pr", "num": str(i), "title": f"PR {i} " + "t" * 150, "author": "a",
            "url": f"https://github.com/o/r/pull/{i}", "head": "a" * 40, "head7": "aaaaaaa", "state": state,
            "rec": "approve", "verdict": "APPROVE", "recNote": "r" * big, "what": "w" * big,
            "body": "Approve.\n\n" + footer(), "findings": ["P3: " + "f" * 3000] * lists,
            "inline": [{"path": "p", "line": 1, "text": "x" * 3000}] * lists,
            "updatedAt": f"2026-12-{(i % 28) + 1:02d}T00:00:00Z"}


class State(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.w = Worker(io.StringIO(), io.StringIO(), gh=FakeGh(), store=Store(self.tmp.name + "/d.json"))
        self.sent = []
        self.w.send_state = lambda slot, sid, payload: sid == "review" and self.sent.append(payload)
        self.w.call = lambda m, p=None, **kw: {}
        self.w.orch = self.w.make_orch()

    def build(self, items, focus=None, order=(), placed=None, recent=()):
        d = self.w.store.data
        d["items"] = items
        d["orch"]["order"] = list(order)
        d["orch"]["view"]["cards"] = placed or {}
        d["focus"], d["recent"] = focus, list(recent)
        self.w.push()
        return self.sent[-1]

    def test_small_state_untouched(self):
        items = {"1": card(1, lists=3), "2": card(2, lists=3)}
        p = self.build(items, "1")
        shown = {s["field"]: s["text"] for s in p["focus"]["card"]["shown"]}
        self.assertEqual(shown["draft"], items["1"]["body"])
        self.assertEqual(len(shown["inline"]), 3)
        self.assertEqual(p["items"][0]["card"], {"kind": "pr", "n": 1})  # summaries only
        self.assertNotIn("findings", p["focus"])  # the review's own findings are the orchestrator's to say

    def test_details_carry_the_neighbours_then_recent_cards_whole(self):
        items = {str(i): card(i, lists=2) for i in range(1, 8)}
        items["3"]["state"] = "done"
        p = self.build(items, "2", order=[str(i) for i in range(1, 8)], recent=["6", "1", "2"])
        self.assertLessEqual(size(p), LIMIT)
        # next and previous cards in Needs you first (the done one is not there), then the latest opened
        self.assertEqual(list(p["details"]), ["4", "1", "6"])
        self.assertEqual(p["details"]["4"]["card"]["body"], "")
        self.assertNotIn("2", p["details"])  # the focused card is p["focus"]

    def test_details_never_push_the_payload_over_the_limit(self):
        items = {str(i): card(i, lists=6) for i in range(1, 6)}  # about 36 KB each in full
        p = self.build(items, "2", order=["1", "2", "3", "4", "5"], recent=["5", "4"])
        self.assertLessEqual(size(p), LIMIT)
        self.assertLess(len(p.get("details") or {}), 4)
        # a payload that is already trimmed carries no details
        p = self.build({str(i): card(i, big=2000) for i in range(400)}, "7", recent=["8"])
        self.assertNotIn("details", p)

    def test_trims_under_64k_and_keeps_focus_and_body(self):
        items = {str(i): card(i, "done" if i % 3 == 0 else "open", big=2000, lists=1) for i in range(400)}
        p = self.build(items, "7")
        self.assertLessEqual(size(p), LIMIT)
        self.assertLessEqual(len(json.dumps(p).encode()), LIMIT)
        self.assertEqual(p["focus"]["key"], "7")
        self.assertEqual(p["focus"]["card"]["shown"][0]["text"], items["7"]["body"])
        self.assertFalse(p["focus"]["card"].get("cut"))
        self.assertIn("7", [c["key"] for c in p["items"]])
        self.assertGreater(p["omitted"], 0)

    def test_huge_body_is_marked_cut(self):
        c = card(1)
        c["body"] = "word " * 30000
        p = self.build({"1": c}, "1")
        self.assertLessEqual(size(p), LIMIT)
        self.assertTrue(p["focus"]["card"]["cut"])

    def test_orchestrator_order_sections_and_notes(self):
        items = {k: card(int(k), lists=1) for k in ("1", "2", "3")}
        items["3"]["pinned"] = True
        placed = {"1": {"section": "set_aside", "note": "left to its reviewers"},
                  "3": {"section": "set_aside", "note": "dup"}}
        self.w.store.data["skips"] = [{"repo": "o/r", "kind": "pr", "num": n, "reason": "r"} for n in range(80)]
        p = self.build(items, "1", order=["2", "1"], placed=placed)
        # Needs you in the orchestrator's order, his Bring back (pinned) winning over a set aside
        self.assertEqual([c["key"] for c in p["items"]], ["2", "3", "1"])
        self.assertEqual({c["key"]: c["group"] for c in p["items"]}, {"1": "done", "2": "need", "3": "need"})
        self.assertEqual(p["items"][2]["note"], "left to its reviewers")
        self.assertEqual(p["items"][2]["status"], {"tone": "info", "title": "Set aside", "text": "left to its reviewers"})
        self.assertEqual(p["focus"]["group"], "done")
        self.assertEqual(len(p["skips"]), 50)

    def test_unknown_focus(self):
        self.assertIsNone(self.build({"1": card(1)}, "nope")["focus"])


def imported(old):
    """The old plugin's store as the Desks plugin imports it, loaded."""
    with tempfile.TemporaryDirectory() as tmp:
        with open(tmp + "/d.json", "w") as f:
            json.dump(legacy.convert(old), f)
        return Store(tmp + "/d.json").data


class SixGroupStore(unittest.TestCase):
    """A store the six-group desk wrote imports in the three-group desk's terms, with nothing lost."""

    def test_old_states_sections_and_folds_map_onto_the_new_groups(self):
        old = {"version": 3, "folds": {"wait": True, "held": False, "done": False, "removed": True},
               "cards": {k: {"key": k, "kind": "pr", "num": k, "updatedAt": "t1", "body": "b", **c} for k, c in {
                   "1": {"state": "held"},
                   "2": {"state": "asking", "decision": {"action": "ask", "reason": "Why?"}},
                   "3": {"state": "drafting", "decision": {"action": "decline", "reason": "Too broad."}},
                   "4": {"state": "draft_ready", "declineDraft": "Declining."},
                   "5": {"state": "removed", "removed": {"session": "s5", "was": "open", "revive": {"state": "failed"}}},
                   "6": {"state": "done", "doneAt": "t2", "decision": {"action": "issue_skip"}},
                   "7": {"state": "open", "askedOrch": "why?"},
                   "8": {"state": "open"},
               }.items()},
               "orch": {"terminal": True, "view": {"order": [], "skips": [], "cards": {
                   "1": {"section": "held"}, "7": {"section": "watching"}, "8": {"section": "hidden", "note": "n"}}}}}
        d = imported(old)
        cards = d["items"]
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

    def test_an_old_desk_on_the_built_in_text_keeps_it_and_a_new_one_has_none(self):
        self.assertEqual(imported({"version": 3, "instructions": None})["instructions"], legacy.LEGACY_INSTRUCTIONS)
        self.assertEqual(imported({"version": 3, "instructions": "Mine."})["instructions"], "Mine.")
        self.assertIsNone(imported({"version": 3, "instructions": None, "instructionsOwn": True})["instructions"])


if __name__ == "__main__":
    unittest.main()
