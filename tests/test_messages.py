"""Messages from the page: to the whole desk or about one item, from the page only; each wakes
the orchestrator at once, and the conversation (the maintainer's messages and answers, the
orchestrator's replies) shows on the item's feed or the desk's, newest last, bounded."""
from desk_core.commands import FEED_MAX
from desk_core.worker import MESSAGE_MAX
from tests.base import CONTEXT, Case


class Messages(Case):
    def page(self):
        return [p["payload"] for m, p in self.calls if m == "ui.state.set" and p["slot"] == "page"][-1]

    def test_a_desk_message_wakes_the_orchestrator_and_shows_on_the_desk_feed(self):
        self.assertEqual(self.message("Look at the flaky e2e run on main."), "")
        (ev,) = self.w.store.data["orch"]["events"]
        self.assertEqual((ev["type"], ev["text"], ev.get("now"), "key" in ev), ("message", "Look at the flaky e2e run on main.",
                                                                              True, False))
        (m,) = self.run_("events")["messages"]
        self.assertEqual(m["text"], "Look at the flaky e2e run on main.")
        self.assertTrue(self.run_("item.update", text="Looking: w1 follows it.")["ok"])
        self.w.push()
        self.assertEqual([(f["by"], f["text"]) for f in self.page()["feed"]],
                         [("you", "Look at the flaky e2e run on main."), ("orch", "Looking: w1 follows it.")])
        self.assertEqual(len(self.run_("state")["feed"]), 2)

    def test_an_item_message_names_the_item_and_shows_on_its_feed(self):
        key = self.run_("item.put", title="Add a thing", **CONTEXT)["key"]
        self.assertEqual(self.message("Use the v2 parser.", key=key), "")
        (m,) = self.run_("events")["messages"]
        self.assertEqual((m["key"], m["title"], m["text"]), (key, "Add a thing", "Use the v2 parser."))
        self.run_("item.update", key=key, text="Switched the session to the v2 parser.")
        self.assertEqual([f["by"] for f in self.item(key)["feed"]], ["you", "orch"])
        self.assertEqual(self.w.store.data["feed"], [])  # not on the desk's
        self.w.focus({"key": key, "origin": "dashboard"})
        self.assertEqual([f["text"] for f in self.page()["focus"]["feed"]],
                         ["Use the v2 parser.", "Switched the session to the v2 parser."])

    def test_only_from_the_page_and_within_bounds(self):
        self.assertIn("dashboard", self.message("hi", origin="socket"))
        self.assertIn("Write the message first", self.message("   "))
        self.assertIn(f"at most {MESSAGE_MAX}", self.message("x" * (MESSAGE_MAX + 1)))
        self.assertIn("gone", self.message("hi", key="w9"))
        self.assertEqual((self.w.store.data["orch"]["events"], self.w.store.data["feed"]), ([], []))

    def test_the_feed_keeps_the_last_lines_newest_last(self):
        key = self.run_("item.put", title="t", **CONTEXT)["key"]
        for i in range(FEED_MAX + 5):
            (self.message(f"m{i}", key=key) if i % 2 else self.run_("item.update", key=key, text=f"m{i}"))
        feed = self.item(key)["feed"]
        self.assertEqual(len(feed), FEED_MAX)
        self.assertEqual((feed[0]["text"], feed[-1]["text"]), ("m5", f"m{FEED_MAX + 4}"))
        for i in range(FEED_MAX + 2):
            self.run_("item.update", text=f"d{i}")
        self.assertEqual(len(self.w.store.data["feed"]), FEED_MAX)

    def test_new_work_is_a_message(self):
        self.message("Add dark mode to the settings page.")
        self.w.push()
        self.assertNotIn("intake", self.page()["desk"])
        self.w.cfg["desk_instructions"] = "Rules."
        with open(self.run_("brief")["file"]) as f:
            self.assertIn("New work is a message", f.read())
