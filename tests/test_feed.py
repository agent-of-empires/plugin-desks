"""An item's feed is the orchestrator's progress, read-only on the page: the maintainer talks to it
in its own session. Which card they have open is in <prefix>.state, so "this one" needs no key."""
import io
import json
from unittest import mock

from desk_core import commands, state
from desk_core.commands import FEED_MAX
from desk_core.config import Config
from desk_core.store import Store
from desk_core.worker import PAGE_ACTIONS, Worker
from desks.review import DESK as REVIEW
from desk_core.state import build
from tests.base import CONTEXT, Case, ask
from tests.helpers import FakeGh, page_of


class Feed(Case):
    def page(self):
        return page_of([p["payload"] for m, p in self.calls if m == "ui.state.set" and p["slot"] == "page"][-1])

    def test_a_feed_line_needs_an_item_and_nothing_lands_on_a_desk_feed(self):
        out = self.run_("item.update", text="Looking: w1 follows it.")
        self.assertIn("feeds on items only", out["error"])
        self.assertEqual(self.w.store.data["feed"], [])
        self.w.push()
        self.assertNotIn("feed", self.page())
        self.assertNotIn("feed", self.run_("state"))

    def test_the_page_sends_no_messages(self):
        self.assertNotIn("message", PAGE_ACTIONS)
        key = self.run_("item.put", title="t", **CONTEXT)["key"]
        self.w.handle("message", {"key": key, "text": "hi", "origin": "dashboard"})  # an old page's
        self.assertFalse(self.item(key).get("feed"))
        self.assertEqual(self.w.store.data["orch"]["events"], [])

    def test_a_message_kept_from_before_the_update_still_shows_and_reaches_the_orchestrator(self):
        key = self.run_("item.put", title="Add a thing", **CONTEXT)["key"]
        at = "2026-12-14T10:00:00Z"
        commands.add_feed(self.item(key), {"at": at, "by": "you", "text": "Use the v2 parser."})
        self.w.store.data["orch"]["events"] = [{"type": "message", "key": key, "title": "Add a thing",
                                                "text": "Use the v2 parser.", "at": at, "now": True}]
        out = self.run_("events")
        self.assertNotIn("messages", out)
        (m,) = out["events"]
        self.assertEqual((m["type"], m["key"], m["text"]), ("message", key, "Use the v2 parser."))
        self.run_("item.update", key=key, text="Switched the session to the v2 parser.")
        self.w.focus({"key": key, "origin": "dashboard"})
        self.assertEqual([(f["by"], f["text"]) for f in self.page()["focus"]["feed"]],
                         [("you", "Use the v2 parser."), ("orch", "Switched the session to the v2 parser.")])

    def test_the_feed_keeps_the_last_lines_newest_last(self):
        key = self.run_("item.put", title="t", **CONTEXT)["key"]
        for i in range(FEED_MAX + 5):
            self.run_("item.update", key=key, text=f"m{i}")
        feed = self.item(key)["feed"]
        self.assertEqual(len(feed), FEED_MAX)
        self.assertEqual((feed[0]["text"], feed[-1]["text"]), ("m5", f"m{FEED_MAX + 4}"))

    def test_the_page_gets_the_last_lines_of_the_desk_until_there_is_no_room(self):
        feeds = {"w1": ["10:00", "10:05", "10:06"], "w2": ["09:00"], "w3": []}
        items = {k: {"key": k, "title": k, "state": "active", "feed": [{"at": f"2026-12-10T{t}:00Z", "by": "orch", "text": f"**{k}** at {t}"} for t in ts]}
                 for k, ts in feeds.items()}
        lines = state.latest(items)
        self.assertEqual([x["text"] for x in lines], ["w1 at 10:06", "w1 at 10:05", "w2 at 09:00"])
        data = {"items": items, "orch": {}}
        whole = state.build(data, latest=lines)
        self.assertEqual(whole["latest"], lines)
        self.assertNotIn("latest", state.build(data, latest=lines, limit=state.size(whole) - 1))
        full = state.build(data, latest=lines, recent=["w1"])
        tight = state.build(data, latest=lines, recent=["w1"], limit=state.size(full) - 1)
        self.assertEqual((list(tight["details"]), "latest" in tight), (["w1"], False))  # a card's details come first

    def test_the_focused_items_last_answer_drops_before_any_row(self):
        focus = {"key": "w1", "title": "Focus", "state": "active", "updatedAt": "2026-12-01T00:00:00Z",
                 "answer": {"button": "Start", "at": "2026-12-01T00:00:00Z"}}
        items = {focus["key"]: focus}
        for i in range(20):
            items[f"w{i + 2}"] = {"key": f"w{i + 2}", "title": f"Item {i}", "state": "active",
                                    "updatedAt": f"2026-12-01T00:00:{i:02d}Z"}
        data = {"items": items, "orch": {"order": list(items.keys())}, "sessions": {}}
        full_size = state.size(state.build(data, focus_key="w1", limit=10_000_000))
        found = None
        for limit in range(full_size, full_size - 500, -1):
            page = state.build(data, focus_key="w1", limit=limit)
            if page["omitted"] == 0 and "lastAnswer" not in page["focus"]:
                found = limit
                break
        self.assertIsNotNone(found, "no limit drops the focused marker without dropping a row")
        page = state.build(data, focus_key="w1", limit=found)
        self.assertEqual(page["omitted"], 0)
        self.assertEqual(len(page["items"]), len(items))

class Viewing(Case):
    """<prefix>.state "viewing": the stored focus, when it is an item."""

    def desk(self, which):
        if which == "build":
            return self.w, self.calls
        w = Worker(REVIEW, io.StringIO(), io.StringIO(), gh=FakeGh(), store=Store(self.tmp.name + "/r.json"))
        w.cfg = Config({"maintainer": "alice", "group": REVIEW.group, "desk_instructions": "Rules."})
        calls = []
        w.call = lambda m, p=None, **kw: calls.append((m, p)) or {}
        w.orch = w.make_orch()
        w.disk_free_gb = lambda: 500.0
        return w, calls

    def test_it_follows_the_open_card_and_wakes_nobody(self):
        for which in ("build", "review"):
            with self.subTest(desk=which):
                w, calls = self.desk(which)
                run = lambda name, **p: commands.run(w, f"{which}.{name}", p)
                a, b = (run("item.put", title=t, **CONTEXT)["key"] for t in ("One", "Two"))
                self.assertNotIn("viewing", run("state"))
                w.focus({"key": a, "origin": "dashboard"})
                self.assertEqual(run("state")["viewing"], a)
                w.focus({"key": b, "origin": "dashboard"})
                self.assertEqual(run("state")["viewing"], b)
                w.focus({"key": "instructions", "origin": "dashboard"})
                self.assertNotIn("viewing", run("state"))
                w.focus({"key": a, "origin": "dashboard"})
                w.focus({"key": None, "origin": "dashboard"})  # Home
                self.assertNotIn("viewing", run("state"))
                w.focus({"key": a, "aside": True, "origin": "dashboard"})  # "Anything else"
                self.assertNotIn("viewing", run("state"))
                w.focus({"key": a, "origin": "dashboard"})  # back to "This card"
                self.assertEqual(run("state")["viewing"], a)
                w.focus({"key": a, "aside": True, "origin": "dashboard"})
                w.focus({"key": b, "origin": "dashboard"})  # another card
                self.assertEqual(run("state")["viewing"], b)
                del w.store.items[b]  # gone since
                self.assertNotIn("viewing", run("state"))
                self.assertEqual(w.store.data["orch"]["events"], [])
                self.assertEqual([m for m, _ in calls if m == "sessions.message.send"], [])


class Questions(Case):
    """A question about a card from the page: on the item's feed, to the orchestrator at once, and no answer."""

    def ask(self, key, **kw):
        self.w.msgs.pop(f"ask:{key}", None)
        self.w.ask({"key": key, "origin": "dashboard", **kw})
        return self.w.msgs.get(f"ask:{key}", ("",))[0]

    def test_a_question_goes_to_the_orchestrator_and_its_answer_stays_with_it(self):
        from desk_core.orchestrator import MAX_EVENTS
        from desk_core.view import recorded
        key = self.run_("card.put", title="Add a thing", body="Merge it?", buttons=["Merge", "Hold"], **CONTEXT)["key"]
        self.read()
        self.assertEqual(self.ask(key, card=1, text="  Did CI run on the fork?  "), "")
        it = self.item(key)
        q = it["feed"][-1]
        self.assertEqual((q["by"], q["text"], q["card"], q["ask"]), ("you", "Did CI run on the fork?", 1, True))
        self.assertEqual((it["state"], it["card"]["n"], it.get("answer")), ("open", 1, None))
        ev = self.w.store.data["orch"]["events"][-1]
        self.assertTrue(ev.get("now"), "it wakes the orchestrator at once")
        for i in range(MAX_EVENTS + 5):  # never dropped to make room
            self.w.orch.event({"type": "changed", "n": i}, wake=False)
        (got,) = [e for e in self.read()["events"] if e["type"] == "question"]
        self.assertEqual((got["key"], got["card"], got["text"]), (key, 1, "Did CI run on the fork?"))
        self.assertIn("item.update", got["reply"])
        self.assertIn("not an answer", got["reply"])

        self.run_("item.update", key=key, card=1, text="Yes, green on abc123.")
        self.run_("item.update", key=key, card=1, text="Rebased on main.")
        a, b = it["feed"][-2:]
        self.assertEqual((a.get("re"), b.get("re")), (q["at"], None), "only the first line after it answers it")
        self.assertEqual([r["text"] for r in it["card"]["reports"]], ["Rebased on main."])
        self.assertEqual(self.answer(key, button="Merge"), "")
        self.read()
        (h,) = it["history"]
        self.assertFalse(any(recorded(x, h) for x in (q, a)), "the question and its answer stay in Updates")
        self.assertTrue(recorded(b, h))

    def test_a_question_on_a_queued_or_done_item_is_on_its_feed_and_wakes_the_orchestrator(self):
        for start in ("queued", "done"):
            key = self.run_("item.put", title=f"Job {start}", stage="queued" if start == "queued" else "working")["key"]
            if start == "done":
                self.run_("item.end", key=key, why="finished", **{"as": "done"})
            self.read()
            self.assertEqual(self.ask(key, text="  Please reopen and check CI.  "), "")
            it = self.item(key)
            q = it["feed"][-1]
            self.assertEqual((q["by"], q["text"], q["ask"]), ("you", "Please reopen and check CI.", True))
            self.assertEqual(it["state"], "done" if start == "done" else "active")
            self.assertTrue(self.w.store.data["orch"]["events"][-1].get("now"), "it wakes the orchestrator at once")
            (got,) = [e for e in self.read()["events"] if e["type"] == "question" and e["key"] == key]
            self.assertEqual((got["key"], got["text"]), (key, "Please reopen and check CI."))
            self.assertIn("item.update", got["reply"])

    def ask_desk(self, text, **kw):
        self.w.handle("ask", {"text": text, "origin": "dashboard", "desk": "build", **kw})
        return self.w.msgs.get("ask:", ("",))[0]

    def test_a_question_asked_of_the_desk_is_an_item_whose_card_answers_it(self):
        text = "Which PRs wait on CI,\nand " + "which of them do not? " * 5
        self.assertEqual(self.ask_desk(f"  {text}"), "")
        (it,) = self.w.store.items.values()
        key = it["key"]
        self.assertEqual((it["state"], it["stage"], it["about"]), ("active", "asked", text.strip()))
        self.assertLessEqual(len(it["title"]), 80)
        self.assertTrue(it["title"].startswith("Which PRs wait on CI, and which"))
        self.assertEqual(self.w.under_way(), [it])
        self.assertTrue(self.w.store.data["orch"]["events"][-1].get("now"), "it wakes the orchestrator at once")
        self.w.save()
        kept = Store(self.w.store.path)  # a restart
        self.assertEqual((list(kept.items), kept.data["orch"]["events"][-1]["key"]), ([key], key))
        (got,) = [e for e in self.read()["events"] if e["type"] == "question"]
        self.assertEqual((got["key"], got["text"], got.get("card")), (key, text.strip(), None))
        self.assertIn("card.put", got["reply"])

        said = lambda: [(r["key"], r["title"], r["status"], r["at"], r["open"]) for r in self.w.progress()[0]]
        self.run_("item.put", key=key, title="PRs that wait on CI")
        sent = it["feed"][0]["at"] = "2026-12-14T09:00:00Z"
        self.assertEqual(said(), [(key, "PRs that wait on CI", "You asked · answering", sent, False)])
        self.run_("card.put", key=key, body="None do.", buttons=["Got it"])
        self.assertEqual((it["state"], it["feed"][0]["answered"]), ("open", 1))
        self.assertEqual(said(), [(key, "PRs that wait on CI", "You asked · answered in a card", sent, True)])
        it["asks"] = {"text": "DONE-LOOKUP", "session": "S1", "at": sent}  # a finished report, for the orchestrator
        self.assertEqual(said()[0][2], "You asked · answered in a card")
        self.assertEqual(self.answer(key, text="And tomorrow?"), "")
        self.assertEqual(said()[0][2:], ("You asked · answering", it["answer"]["at"], False))  # a reply is the next question
        self.read()
        self.assertEqual(said()[0][2:], ("You asked · answering", it["history"][-1]["answer"]["at"], False))
        self.run_("card.put", key=key, body="Ask me then.", buttons=["Got it"])
        self.assertEqual((it["card"]["n"], it["feed"][0]["answered"]), (2, 1))
        self.assertEqual(self.answer(key, button="Got it"), "")
        self.assertEqual(said()[0][2:], ("You asked · answered in a card", it["history"][0]["answer"]["at"], False))
        self.read()
        self.run_("item.put", key=key, stage="build")  # it became work: a job like any other
        self.assertEqual(self.w.progress()[0][0]["status"], "Build")

    def test_a_message_stays_the_maintainers_through_many_lines_and_says_what_its_session_asks(self):
        self.ask_desk("Which PRs wait on CI?")
        (it,) = self.w.store.items.values()
        said = lambda: self.w.progress()[0][0]
        asked = it["feed"][0]["at"] = "2026-12-01T08:00:00Z"
        for i in range(40):
            self.run_("item.update", key=it["key"], text=f"Line {i}")
        self.assertEqual([x["text"] for x in it["feed"]], [f"Line {i}" for i in range(10, 40)])  # the last 30, as the brief says
        self.assertEqual((said()["status"], said()["at"]), ("You asked · answering", asked))
        self.run_("card.put", key=it["key"], body="None.", buttons=["Got it"])
        self.answer(it["key"], text="And tomorrow?")
        self.read()
        for body in ("Two.", "Three."):  # the second takes the first one's place
            self.run_("card.put", key=it["key"], body=body, buttons=["Got it"])
            self.assertEqual(said()["at"], it["history"][0]["answer"]["at"])
        self.run_("card.drop", key=it["key"])
        it["waits"] = {"for": "CI", "since": "2026-12-14T09:00:00Z"}
        self.assertEqual((said()["status"], said()["you"]), ("Waits for CI", True))
        it["asks"] = {"text": "QUESTION: which base?", "session": "S1", "at": "2026-12-14T09:00:00Z"}
        self.assertEqual((said()["status"], said()["you"]), ("Asks: QUESTION: which base?", True))

    def test_a_long_text_is_whole_for_the_orchestrator_and_the_page_gets_the_rest_when_it_asks(self):
        long = ("Schöne Grüße 😀, dictated.\n" * 1000)[:20_000].strip()
        self.run_("card.put", title="Add a thing", body="Which one?", questions=[ask("Pick", "Which?", "a", "b")], **CONTEXT)
        for i in range(29):
            self.assertEqual(self.ask("w1", text=f"{i} {long[:19_000]}"), "")
        self.assertEqual(self.ask("w1", text=long), "")
        self.assertEqual(self.item()["feed"][-1]["text"], long)
        self.assertEqual(self.read()["events"][-1]["text"], long)
        self.assertEqual(self.answer(text=f"2 {long[2:]}", answers={"q1": {"picks": [], "other": f"1 {long[2:]}"}}), "")

        def rest(x):
            size, b = self.w.picture_part(x["more"]["id"], 0, 1 << 20)
            self.assertEqual((size, len(b)), (x["more"]["size"], x["more"]["size"]))
            return b.decode()
        p = build(self.w.store.data, "w1")
        self.assertEqual((len(p["items"]), p["focus"]["card"].get("cut"), len(p["focus"]["feed"])), (1, None, 30))
        self.assertEqual(rest(p["focus"]["feed"][-1]), long)
        a = p["focus"]["answer"]
        self.assertEqual((rest(a), rest(a["answers"][0])), (f"2 {long[2:]}", f"1 {long[2:]}"))

        (got,) = self.read()["answers"]
        self.assertEqual((got["text"], got["answers"][0]["other"]), (f"2 {long[2:]}", f"1 {long[2:]}"))
        self.assertIn(f"1 {long[2:]}\n\n2 {long[2:]}", self.item()["feed"][-1]["text"])
        a = build(self.w.store.data, "w1")["focus"]["history"][-1]["answer"]
        self.assertEqual((rest(a), rest(a["others"][0])), (f"2 {long[2:]}", f"1 {long[2:]}"))
        self.assertIsNone(self.w.picture_part("words0", 0, 1 << 20))

    def test_an_answer_too_long_is_refused_whole_and_never_cut(self):
        self.run_("card.put", title="Add a thing", body="Which one?", questions=[ask("Pick", "Which?", "a", "b")], **CONTEXT)
        for kw in ({"text": "x" * 20_001}, {"answers": {"q1": {"picks": [], "other": "x" * 20_001}}}):
            self.assertIn("20,001 characters", self.answer(**kw))
            self.assertIsNone(self.item().get("answer"))

    def test_a_question_the_browser_sends_again_is_taken_once(self):
        """Firefox repeats a request whose answer was cut off, up to ten times."""
        self.assertIn("signed-in", self.ask_desk("What is queued?", id="a", origin="token"))
        for _ in range(10):
            self.assertEqual(self.ask_desk("What is queued?", id="a"), "")
        (it,) = self.w.store.items.values()
        self.ask_desk("What is queued?", id="b")
        self.assertEqual(len(self.w.store.items), 2, "asked anew")
        for _ in range(10):
            self.w.handle("ask", {"key": it["key"], "text": "And now?", "id": "c", "origin": "dashboard", "desk": "build"})
        self.assertEqual([x["text"] for x in it["feed"]], ["What is queued?", "And now?"])

    def test_a_repeat_saves_the_question_whose_save_failed(self):
        def saved():
            return [[x["text"] for x in it["feed"]] for it in json.loads(self.w.store.path.read_text())["items"].values()]
        self.w.save()
        for q, after in (({"text": "Queued?"}, [["Queued?"]]), ({"text": "And now?"}, [["Queued?", "And now?"]])):
            q = {**q, "id": q["text"], "origin": "dashboard", "desk": "build", "key": next(iter(self.w.store.items), None)}
            with mock.patch.object(self.w.store, "save", side_effect=OSError(28, "No space left")), self.assertRaises(OSError):
                self.w.handle("ask", q)
            self.assertNotEqual(saved(), after)
            self.w.handle("ask", q)
            self.assertEqual(saved(), after, "saved by the repeat, and once")

    def test_a_question_of_the_desk_that_is_refused_makes_no_item(self):
        self.assertIn("signed-in", self.ask_desk("?", origin="token"))
        self.assertIn("first", self.ask_desk(" "))
        self.assertIn("20,001 characters", self.ask_desk("x" * 20_001))
        self.w.setting_up = lambda: True
        self.assertIn("not set up", self.ask_desk("?"))
        self.assertEqual((dict(self.w.store.items), self.w.store.data["orch"]["events"]), ({}, []))
        del self.w.setting_up
        self.assertEqual(self.ask_desk("?", key=""), "", "the refusal before it is gone; an empty key asks the desk")
        self.assertEqual(len(self.w.store.items), 1)

    def test_a_card_leaves_a_question_about_an_item_or_its_card_to_the_feed(self):
        key = self.run_("card.put", title="t", body="b", buttons=["Go"], **CONTEXT)["key"]
        bare = self.run_("item.put", title="u", **CONTEXT)["key"]  # no card yet: the question names none
        for k, n in ((key, 1), (bare, None)):
            self.assertEqual(self.ask(k, **({"card": n} if n else {}), text="Why?"), "")
            self.run_("card.put", key=k, body="c", buttons=["Go"])
            self.assertNotIn("answered", self.item(k)["feed"][0], k)

    def test_what_is_refused(self):
        key = self.run_("card.put", title="t", body="b", buttons=["Go"], **CONTEXT)["key"]
        self.w.store.data["orch"]["events"] = []
        for kw, why in (({"text": "?", "origin": "token"}, "signed-in"), ({"text": " "}, "first"),
                        ({"text": "x" * 20_001}, "20,001 characters"), ({"text": "?", "card": 2}, "card changed")):
            with self.subTest(why=why):
                self.w.msgs.pop(f"ask:{key}", None)
                self.w.ask({"key": key, "origin": "dashboard", "card": 1, **kw})
                self.assertIn(why, self.w.msgs[f"ask:{key}"][0])
        self.assertEqual(self.w.store.data["orch"]["events"], [])
        self.assertFalse(self.item(key).get("feed"))
        self.assertIn("ask", PAGE_ACTIONS)
