"""Messages from the page: about one item, from the page only; each wakes the orchestrator at
once, and the conversation (the maintainer's messages and answers, the orchestrator's replies)
shows on the item's feed, newest last, bounded. The page has no desk-wide conversation."""
from desk_core import changes
from desk_core.commands import FEED_MAX
from desk_core.worker import MESSAGE_MAX
from tests.base import CONTEXT, Case


class Messages(Case):
    def page(self):
        return [p["payload"] for m, p in self.calls if m == "ui.state.set" and p["slot"] == "page"][-1]

    def test_a_message_without_an_item_is_refused_and_nothing_lands_on_a_desk_feed(self):
        self.assertIn("goes on an item", self.message("Look at the flaky e2e run on main."))
        self.assertEqual((self.w.store.data["orch"]["events"], self.w.store.data["feed"]), ([], []))
        out = self.run_("item.update", text="Looking: w1 follows it.")
        self.assertIn("feeds on items only", out["error"])
        self.assertEqual(self.w.store.data["feed"], [])
        self.w.push()
        self.assertNotIn("feed", self.page())
        self.assertNotIn("feed", self.run_("state"))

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
        key = self.run_("item.put", title="t", **CONTEXT)["key"]
        self.assertIn("dashboard", self.message("hi", key=key, origin="socket"))
        self.assertIn("Write the message first", self.message("   ", key=key))
        self.assertIn(f"at most {MESSAGE_MAX}", self.message("x" * (MESSAGE_MAX + 1), key=key))
        self.assertIn("gone", self.message("hi", key="w9"))
        self.assertEqual((self.w.store.data["orch"]["events"], self.w.store.data["feed"]), ([], []))

    def test_the_feed_keeps_the_last_lines_newest_last(self):
        key = self.run_("item.put", title="t", **CONTEXT)["key"]
        for i in range(FEED_MAX + 5):
            (self.message(f"m{i}", key=key) if i % 2 else self.run_("item.update", key=key, text=f"m{i}"))
        feed = self.item(key)["feed"]
        self.assertEqual(len(feed), FEED_MAX)
        self.assertEqual((feed[0]["text"], feed[-1]["text"]), ("m5", f"m{FEED_MAX + 4}"))

    def test_new_work_comes_in_the_session_or_on_an_item(self):
        self.w.push()
        self.assertNotIn("intake", self.page()["desk"])
        self.w.cfg["desk_instructions"] = "Rules."
        with open(self.run_("brief")["file"]) as f:
            brief = f.read()
        self.assertIn("New work reaches you here in your session or as a message on an item", brief)
        self.assertNotIn("the desk's feed", brief)
        note = changes.since(2, "build")[0]
        self.assertIn("no desk-wide conversation", note["text"])
