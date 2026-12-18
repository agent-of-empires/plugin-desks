"""desks.view, what the terminal program shows: the list, a card whole, and a card's Markdown as plain rows."""
import copy
import time

from desk_core import plain, view
from desk_core.state import GROUPS, group_of
from desk_terminal.screen import lines
from desks.build import DESK
from tests.base import CONTEXT, Case, ask
from tests.helpers import REPO
from tests.test_desks import Desks


def texts(sections, title=""):
    return [r["text"] for s in sections if s.get("title", "") == title for r in s["rows"]]


class Groups(Case):
    def test_each_item_is_in_one_group(self):
        for it, want in (({}, "need"), ({"state": "answered"}, "wait"), ({"state": "answered", "parked": True}, "wait"),
                         ({"state": "open", "parked": True}, "need"), ({"state": "done", "parked": True}, "done"),
                         ({"state": "dropped"}, "done"), ({"state": "active", "parked": True}, "park"),
                         ({"state": "active", "stage": "Parked"}, "park"), ({"state": "active", "stage": "Waiting"}, "waiting"),
                         ({"state": "active", "stage": "waiting", "parked": True}, "park"), ({"state": "active", "stage": "queued"}, "queued")):
            self.assertEqual(group_of(it, DESK), want, it)
            self.assertIn(want, GROUPS)
        self.assertEqual(group_of({"state": "active", "stage": "waiting"}), "wait")


class View(Desks):
    def setUp(self):
        super().setUp()
        self.host.start()
        self.w = self.host.workers["build"]
        self.put("item.put", title="Faster picker", repo=REPO, issue=75, stage="queued", **CONTEXT)
        self.key = self.put("card.put", title="Two windows", body="Start?", buttons=["Start", "Not now"], **CONTEXT)["key"]

    def put(self, cmd, **p):
        out = self.host.provider_call(f"provider.build.{cmd}", p)
        self.assertTrue(out["ok"], out)
        return out

    def view(self, **p):
        out = self.host.provider_call("provider.desks.view", p)
        self.assertTrue(out["ok"], out)
        return out

    def test_the_list_has_each_desk_its_cards_and_the_groups(self):
        out = self.view()
        self.assertEqual(out["head"], "1 needs you")
        desk = out["sections"][0]
        self.assertEqual((desk["title"], desk["note"]), ("Build desk", "1 needs you"))
        self.assertEqual(desk["rows"], [{"text": "Two windows", "sub": "Start?", "open": {"desk": "build", "key": self.key}}])
        self.assertEqual((out["sections"][1]["title"], out["sections"][1]["note"]), ("Notes desk", "Nothing needs you"))
        (queued,) = [s for s in out["sections"] if s["title"] == "Queued"]
        self.assertEqual((queued["note"], queued["fold"], queued["rows"][0]["text"]), ("1", True, "Build · widgets#75 Faster picker"))
        self.host.handle("desk.set", {"desk": "notes", "enabled": False, "origin": "dashboard"})
        self.assertEqual(list(self.host.workers), ["build"])
        (queued,) = [s for s in self.view()["sections"] if s["title"] == "Queued"]
        self.assertEqual(queued["rows"][0]["text"], "widgets#75 Faster picker")

    def test_looking_changes_nothing(self):
        self.look("p1", "build", key=self.key)
        before, sent = copy.deepcopy(self.w.store.data), len(self.calls)
        for p in ({}, {"desk": "build", "key": "w1"}, {"desk": "notes", "key": "w9"}, {"desk": "gone", "key": "w1"}, {"desk": [], "key": {}}):
            self.view(**p)
        self.assertEqual((self.w.store.data, len(self.calls)), (before, sent))
        self.assertEqual(texts(self.view(desk="build", key="gone")["sections"]), ["This item is not there any more."])

    def test_a_card_whole(self):
        self.put("item.update", key=self.key, text="Found the **cause**.")
        self.put("card.put", key=self.key, body="See [the PR](https://github.com/acme/widgets/pull/1).", questions=[
            ask("Scope", "One file or two?", "One", "Two", rec="Two"), ask("Tests", "Which tests?", "Unit", "e2e", multi=True)])
        out = self.view(desk="build", key=self.key)
        s = out["sections"]
        self.assertEqual(out["page"], f"/plugins/agent-of-empires.desks/desks?link=build.{self.key}")
        self.assertEqual(texts(s)[:2], ["Two windows", "Build desk · new · Needs you · Card 2"])
        self.assertIn({"text": "https://github.com/acme/widgets/pull/1", "indent": 2, "open": {"url": "https://github.com/acme/widgets/pull/1"}},
                      [r for x in s for r in x["rows"]])
        self.assertEqual(texts(s, "1. Scope: One file or two?"), ["( ) Two (recommended)", "( ) One", "( ) Other"])
        self.assertEqual(texts(s, "2. Tests: Which tests?"), ["[ ] Unit", "[ ] e2e", "[ ] Other"])
        self.assertIn("Answer on the Desks page: b opens it, or shows its address", texts(s))
        picks = [r for x in s for r in x["rows"] if r.get("style") == "answer"]  # they are picked on the page
        self.assertEqual((len(picks), [r["open"] for r in picks]), (6, [{"page": out["page"], "answer": True}] * 6))
        self.assertTrue(texts(s, "Updates")[0].endswith("Found the cause."))
        self.assertIn("replaced by the next card", texts(s, "Earlier cards")[0])

    def test_an_answer_the_pr_and_the_drafts(self):
        it = self.w.store.items[self.key]
        it.update(pr=9, repo=REPO, watch={"pr": f"{REPO}#9", "state": "open", "ci": "failure", "reviewers": {"robin": "APPROVED"}})
        it["card"].update(media=[{"file": "demo/after.png", "caption": "After"}], outdated=True, replies=[
            {"i": 1, "pr": 9, "path": "a.py", "line": 3, "inReplyTo": 77, "body": "**Done** <!-- seen -->\n[a](mailto:b)"},
            {"i": 2, "pr": 9, "commentUrl": "javascript:alert(1)", "body": "No."}])
        sections = self.view(desk="build", key=self.key)["sections"]
        self.assertIn("PR #9: open · CI failing · 1 approval", texts(sections))
        self.assertIn("The PR has new commits since this card.", texts(sections))
        self.assertEqual(texts(sections, "Drafts"), [
            "Reply 1 · PR #9 · review thread · a.py:3", f"What it answers: https://github.com/{REPO}/pull/9#discussion_r77",
            "**Done** <!-- seen -->", "[a](mailto:b)", "Reply 2 · PR #9 · comment on the PR", "No."])
        self.assertEqual(texts(sections, "Pictures and video"), ["after.png · After"])
        it.update(state="answered", answer={"n": 1, "at": "2026-12-10T12:00:00Z", "button": "Start", "text": "Keep it small.\n" + "word " * 100 + "END"})
        got = texts(self.view(desk="build", key=self.key)["sections"])
        i = got.index("You answered:")
        self.assertEqual(got[i + 1:], ["Start", "Your words: Keep it small.", "word " * 100 + "END", "Undo it on the Desks page"])
        self.assertEqual(self.view()["head"], "Nothing needs you")
        self.w.take_answer(it)
        self.assertIn("word " * 100 + "END", texts(self.view(desk="build", key=self.key)["sections"], "Earlier cards"))
        self.put("item.end", key=self.key, **{"as": "dropped", "why": "Not needed."})
        self.assertIn("Dropped", texts(self.view(desk="build", key=self.key)["sections"])[1])

    def test_a_proposed_change_to_the_instructions_shows_with_its_diff_and_where_to_approve_it(self):
        self.w.propose_rules(self.w.instructions() + "\nNever force push.", "No force pushes.")
        row = {"text": view.PROPOSED, "style": "warn", "open": {"desk": "build", "key": "instructions"}}
        self.assertIn(row, self.view()["sections"][0]["rows"])
        before = copy.deepcopy(self.w.store.data)
        out = self.view(desk="build", key="instructions")
        self.assertEqual(out["page"], "/plugins/agent-of-empires.desks/desks?link=build.instructions")
        self.assertEqual(texts(out["sections"])[0], view.PROPOSED)
        self.assertIn({"text": "+Never force push.", "style": "add"}, out["sections"][1]["rows"])
        self.assertTrue(texts(out["sections"])[2].startswith("No force pushes. A desk command sent it"))
        self.assertIn({"text": "Approve or discard it on the Desks page", "open": {"page": out["page"]}}, out["sections"][-1]["rows"])
        self.assertEqual(self.w.store.data, before)
        self.w.store.data["proposed"] = None
        self.assertNotIn(row, self.view()["sections"][0]["rows"])
        self.assertEqual(texts(self.view(desk="build", key="instructions")["sections"])[0], "No change to the desk instructions waits.")

    def test_what_its_session_asks_shows_on_its_row_and_its_card(self):
        self.w.store.items[self.key]["asks"] = {"text": "QUESTION: which base?", "session": "S1", "at": "2026-12-18T12:00:00Z"}
        (row,) = [r for r in self.view()["sections"][0]["rows"] if r["open"]["key"] == self.key]
        self.assertEqual(row["aside"], "Asks: QUESTION: which base?")
        self.assertTrue(texts(self.view(desk="build", key=self.key)["sections"])[2].endswith("Its session asks: QUESTION: which base?"))
        drawn = lines({"sections": [{"rows": [row]}]}, 60, compact=True)
        self.assertEqual([(x["text"], x["style"], "do" in x) for x in drawn][2], ("    Asks: QUESTION: which base?", "code", False))

    def test_the_pr_line_stands_out_as_on_the_page(self):
        asks = {"state": "CHANGES_REQUESTED"}
        for x, want in (({"ci": "failure"}, True), ({"conflict": True}, True), ({"changes": 1}, True), ({"changes": 0, "ci": "success"}, False),
                        ({"moves": [asks]}, True), ({"changes": 1, "moves": [{**asks, "headMoved": True}]}, False),
                        ({"moves": [{**asks, "youPosted": True}, {**asks, "you": True}, {"state": "APPROVED"}]}, False)):
            self.assertEqual(view.stands_out(x), want, x)

    def test_an_answer_is_shown_whole(self):
        a = {"answers": [{"header": "Reply", "picks": ["Yes"]}], "text": "but only after CI is green"}
        self.assertEqual([r["text"] for r in view.answer_rows(a)], ["Reply: Yes", "Your words: but only after CI is green"])


class Plain(Case):
    def test_markdown_and_html_as_rows(self):
        for text, want in (
                ("**Plan** for `a *b*`\n\n\n1. _Read_ it\n- [x] done", ["Plan for a *b*", "", "1. _Read_ it", "• ☑ done"]),
                ("| a | b |\n|---|---|\n| c | d |", ["a | b", "c | d"]),
                ("<table><tr><th>a</th><th>b</th></tr></table>", ["a | b"]),
                ("<details><summary>More</summary>x<br>y</details>", ["More", "x", "y"]),
                ("<!-- hidden\nnote -->\nshown", ["shown"]), ("use `<br>` and `<!-- x -->`", ["use <br> and <!-- x -->"]),
                ("a < b, Vec<T> &amp; <script>", ["a < b, Vec<T> & <script>"]),
                ("```\n# not a head\n```", ["# not a head"]),
                ("![shot](https://x.y/a.png)", ["shot", "https://x.y/a.png"])):
            self.assertEqual([r["text"] for r in plain.rows(text)], want, text)

    def test_only_web_addresses_open_and_each_shows_itself(self):
        for text, want in (
                ("[a](https://x.y/w_(z)) b", ["https://x.y/w_(z)"]), ("see https://x.y/a, ok", ["https://x.y/a"]),
                ("[https://github.com](https://evil.example)", ["https://evil.example"]),
                ("<a title='t' href='https://evil.example/x'>https://github.com</a>", ["https://evil.example/x"]),
                ("[a](javascript:alert(1)) [b](file:///etc/passwd) [c](/plugins) <a href='ssh://h'>d</a>", []),
                ("[GitHub](https://github.com@evil.example/a) https://github.com\\@evil.example https://x.y/@me", ["https://x.y/@me"])):
            rows = [r for r in plain.rows(text) if r.get("open")]
            self.assertEqual([(r["text"], r["open"]["url"]) for r in rows], [(u, u) for u in want], text)

    def test_odd_text_takes_no_time(self):
        for text in ("<a href='", "<img alt='"):
            start = time.perf_counter()
            plain.rows(text * 888)
            self.assertLess(time.perf_counter() - start, 0.5, text)


del Desks  # its own tests run in test_desks
