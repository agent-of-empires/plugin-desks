"""Labels on cards, kept in one spelling, and one press that answers the cards of a label on every desk."""
import re

from desk_core import commands
from desk_terminal.__main__ import App
from tests.helpers import by_terminal
from tests.test_desks import Desks

SGR = re.compile(r"\x1b\[[0-9;]*m")


class Labels(Desks):
    def setUp(self):
        super().setUp()
        self.host.start()
        self.w, self.notes = self.host.workers["build"], self.host.workers["notes"]
        self.keys = [self.card(self.w, "Bump a", ["Merge  When Green ", "merge when green", "Docs"]), self.card(self.w, "Bump b", ["merge when green"]),
                     self.card(self.notes, "Fix a link", ["MERGE WHEN GREEN", " "])]

    def card(self, w, title, labels, buttons=("Merge", "Hold")):
        out = commands.put_card(w, {"title": title, "body": "Checks pass.", "buttons": list(buttons), "rec": buttons[0], "labels": labels})
        return [w.desk.id, out["key"], out["card"]]

    def rows(self, label="merge when green"):
        return self.host.media_part({"label": label})["rows"]

    def press(self, cards=None, by="p1", **p):
        self.host.handle("answer", {"desk": "all", "label": "merge when green", "by": by, "cards": cards or self.keys, "origin": "dashboard", **p})
        return self.host.labels.public()

    def answer(self, key):
        return self.host.workers[key[0]].store.items[key[1]].get("answer")

    def read(self, w):
        for it in w.answered():
            it["answer"].pop("holdUntil", None)
        return commands.events(w, {})["answers"]

    def test_every_spelling_is_one_label_in_lower_case(self):
        self.assertEqual(self.w.store.items[self.keys[0][1]]["card"]["labels"], ["merge when green", "docs"])
        self.assertEqual(self.host.front()["labels"], [{"name": "merge when green", "n": 3}])  # docs has one card
        self.assertEqual({(r["desk"], r["key"], r["n"]) for r in self.rows()}, {tuple(k) for k in self.keys})
        with self.assertRaisesRegex(commands.CommandError, "at most 5"):
            self.card(self.w, "Many", list("abcdef"))

    def test_a_press_answers_each_card_on_its_desk_and_tells_the_orchestrator_they_were_one(self):
        self.assertEqual(self.press(button="Merge", text="After lunch")["left"], 3)
        self.assertEqual(self.rows(), [])
        first, second = self.read(self.w)
        self.assertEqual({k: first[k] for k in ("button", "text", "label", "with")},
                         {"button": "Merge", "text": "After lunch", "label": "merge when green", "with": [second["key"]]})
        (alone,) = self.read(self.notes)
        self.assertNotIn("with", alone)

    def test_a_card_that_changed_is_not_answered_and_the_note_names_it(self):
        commands.put_card(self.w, {"key": self.keys[1][1], "body": "The head moved.", "buttons": ["Merge", "Hold"]})
        got = self.press(button="Merge")
        self.assertEqual(got["left"], 2)
        self.assertIn("Not to Bump b: Nothing sent: the card changed", got["said"]["note"])
        self.assertIsNone(self.answer(self.keys[1]))

    def test_a_press_never_answers_a_change_to_the_instructions(self):
        self.w.store.data["instructions"] = "Ask first."
        put = commands.instructions_put(self.w, {"text": "Merge at will.", "why": "As asked"})
        self.assertNotIn(put["key"], {r["key"] for name in self.host.labels.groups() for r in self.rows(name)})
        got = self.press([["build", put["key"], 1]], button="Approve", text="Yes")
        self.assertIn("answered on its own card", got["said"]["note"])
        self.assertIsNone(self.answer(["build", put["key"]]))
        self.read(self.w)
        self.assertEqual(self.w.instructions(), "Ask first.")

    def test_undo_takes_back_what_is_unread_and_names_the_rest(self):
        self.press(button="Merge")
        self.read(self.notes)
        self.host.handle("undo", {"desk": "all", "at": "p0", "origin": "dashboard"})  # another press than the last
        self.assertTrue(self.answer(self.keys[0]))
        self.host.handle("undo", {"desk": "all", "at": "p1", "origin": "dashboard"})
        self.assertEqual([self.answer(k) for k in self.keys], [None] * 3)
        self.assertEqual(self.host.labels.public(), {"left": 0, "said": {"by": "p1", "back": 2, "note": "Taken back: 2 of 3 cards. The orchestrator had read Fix a link."}})

    def test_undo_calls_a_card_read_only_when_it_was(self):
        def undo():
            self.host.handle("undo", {"desk": "all", "at": "p1", "origin": "dashboard"})
            return self.host.labels.public()["said"]["note"]
        self.press(button="Merge")
        self.host.handle("undo", {"desk": self.keys[0][0], "key": self.keys[0][1], "origin": "dashboard"})
        commands.put_card(self.w, {"key": self.keys[0][1], "body": "Another card."})  # its number is no longer the press's
        self.assertEqual((undo(), undo()), ("", ""))  # one by one, all at once, and pressed twice
        self.host.labels.said = {}
        self.keys[0] = [*self.keys[0][:2], 2]
        self.press(text="Go on")
        self.host.handle("desk.set", {"desk": "notes", "enabled": False, "origin": "dashboard"})
        self.assertEqual(undo(), "Taken back: 2 of 3 cards. The desk is off: Fix a link.")

    def test_a_press_that_answers_nothing_leaves_the_undo_of_the_one_before(self):
        self.press(button="Merge")
        self.assertEqual({k: v for k, v in self.press(by="p2", button="Hold").items() if k in ("by", "left")}, {"by": "p1", "left": 3})
        self.press([self.card(self.w, "Reply", ["merge when green"])], by="p3", text="x" * 9000)
        self.assertEqual(self.host.labels.public()["by"], "p3")
        self.host.handle("undo", {"desk": "all", "at": "p3", "origin": "dashboard"})
        self.assertEqual(self.host.labels.public()["by"], "p1")
        self.assertIn("too long for 60 cards", self.press(self.keys * 20, by="p4", text="x" * 9000)["said"]["note"])

    def test_a_press_keeps_its_undo_while_it_is_unread_however_many_follow(self):
        self.press(button="Merge")
        for i in range(6):
            self.press([self.card(self.w, f"Reply {i}", ["merge when green"])], by=f"q{i}", button="Hold")
        self.host.handle("undo", {"desk": "all", "at": "p1", "origin": "dashboard"})
        self.assertEqual([self.answer(k) for k in self.keys], [None] * 3)

    def test_with_has_only_keys_however_many_cards_a_press_answers(self):
        keys = [self.card(self.w, f"Bump {i}", ["merge when green"]) for i in range(22)]
        self.press(keys, button="Merge")
        for a in self.read(self.w):
            self.assertEqual((len(a["with"]), {*a["with"]} - {k[1] for k in keys}), (20, set()))

    def test_only_the_maintainer_answers_a_label(self):
        self.assertEqual(self.press(button="Merge", origin="token")["left"], 0)
        self.assertIsNone(self.answer(self.keys[0]))
        self.press(by="p2", button="Merge")
        self.host.handle("undo", {"desk": "all", "at": "p2", "origin": "token"})
        self.assertTrue(self.answer(self.keys[0]))

    def test_the_terminal_answers_the_ticked_cards_after_a_confirm_and_u_takes_it_back(self):
        now, want = [100.0], ("all", "label.merge when green")
        app = App({}, clock=lambda: now[0])

        def look():
            shown = [self.host.provider_call("provider.desks.view", p) for p in ({}, {"desk": want[0], "key": want[1]})]
            app.took(want, *shown, "")
            return [SGR.sub("", x) for x in app.draw(100, 40)]

        def choose(text):
            look()
            app.go(next(x["do"] for x in app.right.lines if text in x["text"] and x.get("do")))

        def goes():
            now[0] += 5
            app.press("yes", now[0])
            do, params = app.out.pop()
            out = by_terminal(self.host, params)
            app.sent(do, params, out.get("error", ""), note=out.get("note", ""))
        self.assertTrue(any("merge when green" in x for x in look()))
        app.go({"desk": want[0], "key": want[1]})
        choose("Bump b")
        self.card(self.w, "Bump late", ["merge when green"])  # came after it was opened: not ticked
        choose("Your reply")
        app.box.text = "Go"
        app.press("send")  # from the field: a confirm for the ticked cards, as with the button
        self.assertEqual([x["text"] for x in app.box.rows], ["Bump a", "Fix a link", "Your words:", "Go"])
        app.press("back")
        self.assertEqual(app.unsent(), [want[1]])  # an update of the program waits for it
        app.press("tab.next")  # to a desk tab: the label's reply stays protected
        self.assertNotEqual(app.tab, "_needs")
        self.assertEqual(app.unsent(), [want[1]])
        app.press("quit")
        self.assertFalse(app.done)
        self.assertIn("not sent", app.note)
        app.press("tab.prev")
        look()
        choose("[ Merge 2 ]")
        self.assertEqual([x["text"] for x in app.box.rows], ["Bump a", "Fix a link", "Your words:", "Go"])
        goes()
        self.assertEqual([bool(self.answer(k)) for k in self.keys], [True, False, True])
        self.assertIn("u takes it back", "\n".join(look()))
        app.press("undo")
        do, params = app.out.pop()
        self.assertEqual(app.draft(do).reply, "")
        self.assertTrue(by_terminal(self.host, params)["ok"])
        app.sent(do, params, "")
        self.assertEqual(([self.answer(k) for k in self.keys], app.draft(do).reply), ([None] * 3, "Go"))
        choose("Bump a")
        choose("Fix a link")
        choose("Send the reply alone 2")
        commands.put_card(self.w, {"key": self.keys[0][1], "body": "The head moved."})  # on the way: the words stay for it
        goes()
        self.assertIn("Sent to 1 of 2", app.note)
        self.assertEqual(app.draft(do).reply, "Go")


del Desks  # its own tests run in test_desks
