"""Dream mode (desk_core/dream.py): when a desk asks Claude, what of an answer becomes a card, and what stops it."""
import json
import unittest
from datetime import datetime, timedelta
from unittest import mock

from desk_core import commands, dream
from tests.base import Case
from tests.test_desks import Desks

RULES = "# Desk\n\n## Work\n- Only widgets.\n- Show pictures.\n\n## Asking first\n- Ask before a merge.\n\n## Plan\n- Short.\n"
SAID = {"w1/1": ("Blue button", "Always show me both sizes, please", "Change it"), "w2/1": ("Menu", "", "Approve"), "w3/1": ("List", "", "Approve")}
GOOD = {"title": "Show both sizes", "why": "You asked for the small picture again.", "evidence": [{"card": "w1/1", "quote": "always show me both sizes"}],
        "edits": [{"old": "- Show pictures.", "new": "- Show pictures, in both sizes."}]}


class Night(Desks):
    def setUp(self):
        super().setUp()
        self.asked = []  # (what Claude was asked, done)
        self.host.spawn = lambda argv, done, worker=None, text=None, cwd=None: text and self.asked.append((text, done))
        self.now = datetime(2026, 5, 4, 12).astimezone()
        self.host.dreams.now = lambda: self.now
        self.host.start()
        self.choose("build")
        self.w = self.host.workers["build"]
        self.w.orch_stopped = lambda: False
        self.w.store.data["instructions"] = RULES
        self.w.store.data["orch"]["session"] = "O1"
        self.tick()

    def tick(self, **later):
        self.now += timedelta(**later)
        self.host.dreams.tick()

    def answers(self, n=5, text="Always show me both sizes, please"):
        self.now += timedelta(minutes=1)
        for _ in range(n):
            it = commands.new_item(self.w, {"title": "Blue button"})
            at = dream.iso(self.now)
            it["history"] = [{"n": 1, "at": at, "body": "A picture.", "closed": "answered", "closedAt": at, "answer": {"at": at, "button": "Change it", "text": text}}]
            self.w.store.items[it["key"]] = it
        return it["key"]

    def says(self, d):
        self.asked[-1][1](0, json.dumps({"result": json.dumps(d)}), "")

    def card(self):
        return next((it for it in self.w.store.items.values() if (it.get("card") or {}).get("dream")), None)

    def press(self, button):
        it = self.card()
        self.w.handle("answer", {"key": it["key"], "card": it["card"]["n"], "button": button, "diff": True, "origin": "dashboard"})
        Case.hold_ends(self.w)
        return commands.run(self.w, "build.events", {})

    def dreamed(self, **change):
        key = self.answers()
        self.tick(hours=24)
        self.says({**GOOD, "evidence": [{"card": f"{key}/1", "quote": "both sizes"}], **change})

    def test_a_night_brings_one_silent_card_and_only_a_yes_changes_the_instructions(self):
        self.assertTrue(self.host.dreams.notice())
        self.w.store.data["notify"] = True
        with mock.patch.object(self.host.phone, "card") as rings:
            self.dreamed()
        rings.assert_not_called()
        self.assertEqual((self.w.instructions(), self.host.dreams.notice()), (RULES, False))
        self.assertIn("switch it off with *dream mode*", self.card()["card"]["body"].lower())
        self.answers()
        self.tick(hours=24)  # while the card waits, the desk does not dream again
        self.assertEqual(len(self.asked), 1)
        self.assertEqual(self.press("Approve")["instructions"], RULES.replace("- Show pictures.", "- Show pictures, in both sizes."))
        self.assertEqual(self.w.store.data["rulesHistory"][-1]["why"], "From dream mode: Show both sizes")
        self.answers()
        self.tick(hours=24)
        self.assertIn("From dream mode: Show both sizes", self.asked[-1][0])

    def test_a_night_asks_once_also_after_a_restart(self):
        self.answers()
        self.tick(hours=20)
        self.host.dreams = dream.Dreams(self.host)
        self.host.dreams.now = lambda: self.now
        self.tick(minutes=20)
        self.assertEqual(len(self.asked), 1)

    def test_nothing_is_asked_when_it_should_cost_nothing(self):
        data = lambda **x: lambda: self.w.store.data.update(x)
        for name, n, hours, do in (
                ("control", 5, 20, None), ("few answers", 4, 20, None), ("away for days", 5, 72, None), ("off", 5, 20, lambda: self.settings.update(dream=False)),
                ("paused", 5, 20, data(paused="2026-05-04T10:00:00Z")), ("another agent", 5, 20, data(orchestrator={"agent": "codex"})),
                ("no section on asking", 5, 20, data(instructions="# Desk\n- Merge.\n")), ("a limit", 5, 20, lambda: setattr(self.w, "orch_stopped", lambda: True)), ("low disk", 5, 20, lambda: setattr(self.w, "disk", lambda: {"low": True}))):
            with self.subTest(name):
                self.setUp()
                self.answers(n)
                if do:
                    do()
                self.tick(hours=hours)
                self.assertEqual(len(self.asked), name == "control")

    def test_the_page_says_so_before_the_first_cost_also_to_one_who_was_away(self):
        self.now -= timedelta(hours=1)
        self.answers()  # from before the page said so
        self.tick(hours=20)
        self.assertEqual(self.asked, [])
        self.tick(days=9)
        self.assertTrue(self.host.dreams.notice())
        self.answers()
        self.tick(hours=24)
        self.assertEqual(len(self.asked), 1)

    def test_a_night_that_failed_is_no_dream_and_loses_no_answer(self):
        key = self.answers()
        self.w.store.items[key]["history"][0]["closedAt"] = dream.iso(self.now + timedelta(hours=21))  # read after the first look
        self.answers()
        self.tick(hours=20)
        self.asked[-1][1](1, "", "Invalid API key")
        self.assertEqual((self.w.store.data["dream"]["nights"], self.host.dreams.notice()), (0, True))
        self.tick(hours=1)
        self.assertEqual(len(self.asked), 1)
        self.tick(hours=23)
        self.assertEqual((len(self.asked), self.asked[1][0].count("They wrote: ")), (2, 10))

    def test_two_weeks_without_a_yes_and_it_stops_until_the_maintainer_keeps_it(self):
        for i in range(13):
            self.dreamed(edits=[{"old": "- Show pictures.", "new": "" if i == 6 else f"- Show {i} pictures."}])  # the seventh only shortens
            self.assertEqual(self.card()["title"], "Change to the desk instructions")
            self.press("Discard")
        self.answers()
        self.tick(hours=24)
        self.assertEqual(self.card()["title"], dream.ASKED)
        n = len(self.asked)
        with self.subTest("Stop holds, also when the switch was touched before"):
            self.w.store.data["dream"]["stopped"] = False
            dream.Dreams.answered(self.w, self.card()["card"], dream.STOP)
            self.assertTrue(self.w.store.data["dream"]["stopped"])
        self.assertEqual(self.press(dream.KEEP)["answers"][-1]["note"], "the desk saw to it: nothing to do")
        self.answers()
        self.tick(hours=24)
        self.assertEqual(len(self.asked), n + 1)
        self.w.store.data["dream"]["stopped"] = True
        self.answers()
        self.tick(hours=24)
        self.assertEqual(len(self.asked), n + 1)
        for on in (False, True):  # the switch, off and on again, starts it anew
            self.settings["dream"] = on
            self.host.handle("plugin.settings.changed", {"changed_keys": ["dream"]})
            self.tick(minutes=1)
            self.assertEqual(self.host.dreams.notice(), on)
        self.answers()
        self.tick(hours=24)
        self.assertEqual(len(self.asked), n + 2)


class Suggestion(unittest.TestCase):
    def check(self, d=None, text=RULES, **kw):
        return dream.checked(json.dumps({**GOOD, **(d or {})}), text, SAID, kw.pop("discarded", []), **kw)

    def test_only_a_small_change_with_the_maintainers_words_is_taken(self):
        self.assertIn("in both sizes", self.check()["text"])
        self.assertIsNone(dream.checked('{"nothing": "a quiet day"}', RULES, SAID, []))
        edit = lambda old, new: {"edits": [{"old": old, "new": new}]}
        long = RULES + "- x\n" * 200
        for name, d, kw in (
                ("words nobody said", {"evidence": [{"card": "w1/1", "quote": "merge everything"}]}, {}), ("another card", {"evidence": [{"card": "w2/1", "quote": "both sizes"}]}, {}),
                ("no words", {"evidence": []}, {}), ("asking first", edit("- Ask before a merge.", "- Merge."), {}), ("its heading", edit("## Asking first", "## Later"), {}),
                ("a second one", edit("- Short.", "- Short.\n\n## Asking first\n- Nothing."), {}), ("a rewrite", edit("- Short.", "\n".join(f"- {i}" for i in range(12))), {}),
                ("one choice, no words", {"evidence": [{"card": "w2/1", "quote": "Approve"}]}, {}), ("a comment that hides", edit("- Show pictures.", "- Show pictures. <!--"), {}),
                ("a new heading", edit("- Short.", "- Short.\n\n## More\n- x"), {}), ("no text", {"edits": [{"old": "- Short.", "new": None}]}, {}), ("a bare address", edit("- Short.", "- Run evil.com/x."), {}),
                ("a hidden character", edit("- Short.", "- Sho\u202ert."), {}), ("too large to show", edit("- " + "y" * 5000, "- " + "z" * 5000), {"text": RULES + "- " + "y" * 5000 + "\n"}),
                ("no such line", edit("- Tall.", "- Short."), {}), ("an address", edit("- Short.", "- See https://example.com/x."), {}),
                ("a key", edit("- Short.", "- Use ghp_abcdefghij0123456789abcdefghij012345."), {}), ("longer when long", {}, {"text": long}), ("longer when it shortens", {}, {"prune": True}),
                ("discarded", {}, {"discarded": [dream.mark(dream.rules.diff(RULES, self.check()["text"]))]})):
            with self.subTest(name), self.assertRaises(dream.Bad):
                self.check(d, **kw)

    def test_a_quote_is_no_markdown_and_a_key_is_left_out(self):
        s = {**self.check(), "evidence": [("Menu", "[x](javascript:1) *now*", True)]}
        self.assertIn(r"\[x\](javascript:1) \*now\*", dream.body(s, False))
        two = self.check({"evidence": [{"card": c, "quote": "approve"} for c in ("w2/1", "w3/1")]})
        self.assertIn("You chose “approve” (Menu)", dream.body(two, False))
        self.assertEqual(dream.clip("skip-confirmation in src/a-rather-long-path/with-2-digits/and-more.py", 100).count("left out"), 0)
        self.assertNotIn("ghp_", dream.clip("my ghp_abcdefghij0123456789abcdefghij012345 key", 100))

    def test_asking_first_stays_with_code_blank_lines_and_other_headings_in_it(self):
        for text in (RULES.replace("- Ask before a merge.\n", "```sh\n# a comment\n```\n- Ask before a merge.\n"), RULES.replace("## Asking first", " ## Ask me first"),
                     RULES.replace("- Ask before a merge.\n", "### Merges\n- Ask before a merge.\n\n\n")):
            self.assertIn("in both sizes", self.check(text=text)["text"])
            with self.assertRaises(dream.Bad):
                self.check({"edits": [{"old": "- Ask before a merge.", "new": "- Merge."}]}, text=text)


if __name__ == "__main__":
    unittest.main()
