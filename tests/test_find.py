"""desks.find, what aoe's search (Cmd+K) gets of what is typed there, and the link of a found card: on the page and in the terminal view."""
import contextlib
import io
import threading
import time
from unittest import mock

from desk_core import find, state
from desk_terminal.__main__ import MARKED, App
from tests.helpers import REPO, page_of
from tests.test_desks import Desks


def closed(n, body, answer=None, **more):
    at = f"2026-12-{n:02}T10:00:00Z"
    return {"n": n, "at": at, "body": body, "closed": "answered" if answer else "replaced", "closedAt": at, **({"answer": {"at": at, **answer}} if answer else {}), **more}


class Finds(Desks):
    def setUp(self):
        super().setUp()
        self.host.start()
        self.build, self.notes = self.host.workers["build"], self.host.workers["notes"]
        self.put(self.build, "w90", title="Cache the plugin index per profile", num=90, repo=REPO, state="active", history=[
            closed(1, "Where does the **index** go?", {"button": "Go", "text": "In the home folder"}),
            closed(2, "Which size?"), closed(3, "The index is read on every start.", {"answers": [
                {"id": "q1", "header": "Cache", "question": "One for all?", "picks": ["One each"], "other": "Not a shared one"}]})])
        self.put(self.build, "w74", title="Ship the theme fix", num=8359, state="done", closedAt="2026-12-09T10:00:00Z", history=[
            closed(4, "The café theme is ready.", {"text": "Push now, but clear the cache first"})])
        self.put(self.notes, "w17", title="Cache of the notes", state="open", card={"n": 1, "at": "2026-12-01T10:00:00Z", "body": "Ready.", "questions": [
            {"id": "q1", "header": "Merge", "text": "Merge it now, or wait?", "options": []}]})

    def put(self, w, key, **it):
        w.store.items[key] = {"key": key, "updatedAt": "2026-12-10T10:00:00.000Z", **it}

    def find(self, query, **p):
        return self.host.provider_call("provider.desks.find", {"page_id": "desks", "query": query, **p})

    def links(self, query):
        return [r["link"] for r in self.find(query)["results"]]


class Find(Finds):
    def test_a_row_says_what_it_is_what_was_answered_and_where(self):
        got = self.find("cache")
        self.assertEqual(got["total"], 3)
        self.assertEqual(got["results"], [
            {"title": "Cache of the notes", "detail": "Merge it now, or wait?", "meta": "w17 · Notes desk", "link": "notes.w17",
             "status": {"text": "Needs you", "tone": "warn", "icon": "circle-dot"}, "at": "2026-12-01T10:00:00Z"},
            {"title": "Cache the plugin index per profile", "detail": "You: One each · Not a shared one", "meta": "#90 · Build desk", "link": "build.w90.3",
             "status": {"text": "Answered", "tone": "success", "icon": "check"}, "at": "2026-12-03T10:00:00Z"},
            {"title": "Ship the theme fix", "detail": "You: Push now, but clear the cache first", "meta": "#8359 · Build desk", "link": "build.w74.4",
             "status": {"text": "Done", "tone": "neutral", "icon": "check"}, "at": "2026-12-09T10:00:00Z"}])
        self.host.registry.pop("notes")
        self.assertEqual(self.find("8359")["results"][0]["meta"], "#8359")

    def test_every_word_has_to_be_there_and_numbers_lead(self):
        for query, want in (("index profile CACHE", ["build.w90.3"]), ("cafe thème", ["build.w74.4"]), ("home folder", ["build.w90.1"]), ("which size", ["build.w90.2"]),
                            ("cache zebra", []), ("8359", ["build.w74.4"]), ("#8359", ["build.w74.4"]), ("widgets#90", ["build.w90.3"]), ("#", []), ("ho", ["build.w90.1"]), ("om", [])):
            self.assertEqual(self.links(query), want, query)
        self.put(self.notes, "w5", title="About 8359 and w90", state="open")
        self.assertEqual(self.links("8359"), ["build.w74.4", "notes.w5"])
        self.assertEqual(self.links("W90"), ["build.w90.3", "notes.w5"])

    def test_one_wrong_letter_only_when_nothing_fits(self):
        for query in ("cahce profile", "cace profile", "cachee profile", "cabhe profile"):
            self.assertEqual(self.links(query), ["build.w90.3"], query)
        self.assertEqual(self.links("cxxhe"), [])
        self.assertEqual(self.links("8358"), [])  # another number is another card
        self.put(self.notes, "w6", title="A cachet", state="open")
        self.assertEqual(self.links("cachet"), ["notes.w6"])

    def test_the_row_has_the_answer_with_the_word_also_when_the_title_has_it(self):
        self.build.store.items["w90"]["history"][0]["answer"]["text"] = "Beside the cache"
        self.build.store.items["w90"]["updatedAt"] = "2026-12-11T10:00:00.000Z"
        self.assertIn("build.w90.1", self.links("cache"))
        self.assertIn("build.w90.3", self.links("plugin"))

    def test_an_open_card_is_found_by_an_old_answer_too(self):
        self.build.store.items["w90"].update(state="open", updatedAt="2026-12-11T10:00:00.000Z", card={"n": 4, "body": "Shall I merge?"})
        self.assertEqual(self.links("plugin index"), ["build.w90"])
        (row,) = self.find("home folder")["results"]
        self.assertEqual((row["link"], row["status"]["text"]), ("build.w90.1", "Answered"))

    def test_the_place_that_fits_is_in_view_and_the_answer_stays_small(self):
        it = self.build.store.items["w74"]
        it["history"][0]["answer"]["text"] = "wörd " * 200 + "then the needle at the end"
        it["updatedAt"] = "2026-12-12T10:00:00.000Z"
        detail = self.find("needle")["results"][0]["detail"]
        self.assertRegex(detail, r"^You: …(wörd )+then the needle at the end$")
        self.assertLess(detail.index("needle"), 60)
        for i in range(200):
            self.put(self.build, f"c{i}", title="漢字 many " * 40, note="語" * 500, state="active", num=i)
        got = self.find("many")
        self.assertEqual(got["total"], 200)
        self.assertLess(state.compact(got), 128 * 1024)
        self.assertEqual(len(self.find("many", limit=3)["results"]), 3)

    def test_what_was_typed_is_in_no_log_also_when_it_fails(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), mock.patch.object(find.Finder, "hits", side_effect=ValueError("secret words")):
            self.assertEqual(self.find("secret words"), {"ok": False, "error": "the search failed"})
        self.assertNotIn("secret", err.getvalue())

    def test_a_card_is_found_by_each_of_its_numbers(self):
        self.put(self.build, "w493", title="Two repositories", state="active", repo=REPO, num=811, pr=811, issue=800, otherPrs=[{"repo": "acme/tools", "pr": 720}])
        self.put(self.notes, "w2", title="Asked", state="active", note="See https://github.com/acme/other/issues/15.")
        for query in ("493", "#493", "811", "800", "#720", "tools#720", f"https://github.com/{REPO}/pull/811/files#diff-1", "github.com/acme/tools/pull/720"):
            self.assertEqual(self.links(query), ["build.w493"], query)
        for query, want in ((f"https://github.com/{REPO}/pull/81", []), ("https://github.com/acme/other/issues/15", ["notes.w2"]), ("https://github.com/acme/other/issues/1", [])):
            self.assertEqual(self.links(query), want, query)
        self.put(self.notes, "w4", title="A like name", state="active", repo=f"my-{REPO}", num=811)
        self.assertEqual(self.links(f"https://github.com/{REPO}/pull/811"), ["build.w493"])
        self.put(self.notes, "w3", title="Another", state="active", repo=REPO, num=493)
        self.assertEqual(sorted(self.links("#493")), ["build.w493", "notes.w3"])

    def test_a_change_and_each_update_are_found_at_once(self):
        self.links("cache")
        it = self.build.store.items["w74"]
        it.update(title="Renamed", updatedAt="2026-12-11T10:00:00.000Z")
        self.assertEqual(self.links("renamed"), ["build.w74.4"])
        for word in ("walrus", "pelican"):  # two in the same second
            it.setdefault("feed", []).append({"at": "2026-12-11T10:00:01Z", "by": "orch", "text": f"The {word} is in."})
            it["lastFeed"] = "2026-12-11T10:00:01Z"
            self.assertEqual(self.links(word), ["build.w74.4"])

    def test_a_pasted_text_is_not_looked_through_for_typing_errors(self):
        self.assertEqual(self.links("cahce plugin index per profile start"), ["build.w90.3"])
        self.assertEqual(self.links("cahce plugin index per profile start read"), [])

    def test_a_search_waits_for_the_start_and_gives_way_when_typed_on(self):
        self.host.threaded = True
        with mock.patch("desk_core.host.START_WAIT", 0.01), mock.patch("desk_core.host.LINK_WAIT", 0.01):
            self.assertEqual(self.find("cache"), {"ok": False, "error": "the desks are still starting"})
            with self.assertRaises(TimeoutError):  # the page then says that it could not ask
                self.host.media_part({"desk": "build", "link": "w90.3"})
        self.host.started.set()
        got = {}
        def ask(query):
            t = threading.Thread(target=lambda: got.update({query: self.links(query)}))
            t.start()
            return t
        with self.host.lock:
            waiting = []
            for i, query in enumerate(("cac", "home", "cache")):
                waiting.append(ask(query))
                end = time.monotonic() + 5
                while len(self.host.asking) <= i and time.monotonic() < end:
                    time.sleep(0.001)
            self.assertTrue(self.host.typed_on(0))
        for t in waiting:
            t.join(5)
        self.assertEqual((got["cac"], got["home"], len(got["cache"]), self.host.asking), ([], ["build.w90.1"], 3, {}))


class Link(Finds):
    def opened(self, link):
        return self.host.media_part({"desk": "build", "link": link})

    def test_a_link_names_a_card_and_a_closed_one_also_past_those_the_page_has(self):
        it = self.build.store.items["w90"]
        it["history"] = [closed(n, f"Question {n}?", {"text": "long " * 300}) for n in range(1, 21)]
        self.assertNotIn(2, [h["n"] for h in state.full(it)["history"]])
        got = self.opened("w90.2")
        self.assertEqual((got["key"], got["n"], got["round"]["body"]), ("w90", 2, "Question 2?"))
        self.assertIn("more", got["round"]["answer"])  # folded as the page's own
        self.assertEqual(self.opened("w90"), {"key": "w90"})
        self.assertEqual(self.opened("w90.99"), {"key": "w90", "n": 99, "gone": True})
        self.assertEqual(self.opened("w91.2"), {"gone": True})
        self.put(self.build, "acme/widgets#17", title="An old key")
        self.put(self.build, "v1.2", title="A key with a dot")
        self.put(self.build, "v1", title="Its start")
        self.assertEqual(self.opened("acme~widgets~17.3")["key"], "acme/widgets#17")
        self.assertEqual(self.opened("v1.2"), {"key": "v1.2"})

    def test_a_finished_card_the_page_had_no_room_for_comes_once_it_is_opened(self):
        for i in range(400):
            self.put(self.build, f"c{i}", title=f"{i} " + "long " * 30, state="active", note="now " * 60)
        def sent():
            self.host.handle("desk.open", {"desk": "build", "by": "p.1", "origin": "dashboard"})
            page = [p["payload"] for m, p in self.calls if m == "ui.state.set" and p["slot"] == "page"][-1]
            return [it["key"] for it in page_of(page, "build")["items"]]
        self.assertNotIn("w74", sent())
        self.assertEqual(self.opened("w74.4")["key"], "w74")
        self.host.handle("focus", {"desk": "build", "key": "w74", "origin": "dashboard"})
        self.assertIn("w74", sent())


class Terminal(Finds):
    def setUp(self):
        super().setUp()
        self.time = 100.0
        self.app = App({}, clock=lambda: self.time)

    def go(self, link):
        self.assertEqual(self.host.provider_call("plugin.page.terminal_link", {"page_id": "desks", "link": link}), {})

    def look(self, own=True):
        """One look of the program, as Feed does it, then the screen."""
        want, chosen = self.app.open, self.app.chosen()
        def view(p):
            return self.host.provider_call("provider.desks.view", p)
        card = view({"desk": want[0], "key": want[1], **chosen}) if want else None
        self.app.took(want, view({"tab": self.app.tab, **({"view": True} if own else {})}), card, "")
        return "\n".join(self.app.draw(80, 30))

    def test_the_view_opens_the_card_aoe_names_at_its_old_answer_once(self):
        self.look()
        self.build.store.items["w90"]["history"] = [closed(n, f"Question {n}?", {"text": f"Reply {n}"}) for n in range(1, 21)]
        for _ in range(2):  # the same link again leads there again
            self.go("build.w90.2")
            self.look()
            self.assertEqual((self.app.open, self.app.reading), (("build", "w90"), True))
            self.assertRegex(self.look(), r"Card 2 ")
            self.assertIn("Reply 2", " ".join(x["text"] for x in self.app.right.lines if x.get("lit")))
            self.assertNotIn("Reply 20", " ".join(x["text"] for x in self.app.right.lines if x.get("lit")))
            self.app.right.scroll(-99)
            self.time += MARKED
            self.look()
            self.assertEqual((self.app.right.top, [x for x in self.app.right.lines if x.get("lit")]), (0, []))
        self.app.press("back")
        self.look()
        self.assertFalse(self.app.reading)

    def test_the_card_itself_opens_at_its_top_after_an_old_answer_of_it(self):
        self.look()
        self.build.store.items["w90"]["history"] = [closed(n, "long " * 300, {"text": f"Reply {n}"}) for n in range(1, 13)]
        for link in ("build.w90.2", "build.w90"):
            self.go(link)
            self.look()
            self.look()
        self.assertEqual((self.app.right.top, self.app.mark), (0, None))

    def test_a_link_opens_its_card_from_another_desks_tab_and_over_the_help(self):
        self.look()
        self.app.press("tab3")
        self.look()
        self.app.press("help")
        self.go("build.w90.2")
        self.look()
        self.assertRegex(self.look(), "Card 2 ")
        self.assertEqual((self.app.tab, self.app.open, self.app.reading, self.app.help_open), ("build", ("build", "w90"), True, False))
        self.app.press("tab3")
        self.assertEqual((self.app.chosen(), self.app.open), ({}, None))  # nothing of the old answer goes along
        self.go("build.w74")
        late = self.host.provider_call("provider.desks.view", {"view": True, "tab": "notes"})
        self.app.press("tab1")
        self.app.took(None, late, None, "")  # the link comes with a list that is out of date
        self.assertEqual((self.app.tab, self.app.open, self.app.reading), ("_needs", ("build", "w74"), True))

    def test_what_is_gone_is_said(self):
        self.look()
        self.go("build.w90.9")
        self.look()
        self.assertIn("Card 9 is not kept any more", self.look())
        self.go("build.w1")
        self.assertIn("This card is not there any more", self.look())
        self.assertEqual(self.app.open, ("build", "w90"))

    def test_a_link_waits_a_minute_for_the_pages_own_view(self):
        with mock.patch("desk_core.host.time.monotonic", side_effect=lambda: self.time):
            self.go("build.w74")
            self.assertIsNone(self.host.handed(False))  # a session with the same program is not what aoe opened
            self.assertEqual(self.host.handed(True), {"desk": "build", "key": "w74"})
            self.assertIsNone(self.host.handed(True))
            self.go("build.w74")
            self.time += 6
            self.assertTrue(self.host.handed(False))  # a view from before the update does not say that it is the page's
            self.go("build.w74")
            self.time += 61
            self.assertIsNone(self.host.handed(True))
            self.go("no/link")
            self.assertIsNone(self.host.handed(True))
