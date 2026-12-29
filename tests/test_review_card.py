"""A drafted PR review on one card: the session's result.json gives the review text and the inline
comments, each editable or skippable, and the answer says what became of each part."""
import json

from desk_core.state import LIMIT, MARGIN, build
from tests.base import Case, answers, ask
from tests.test_github_watch import P, Watched, pr

HEAD = "a1b2c3d4" * 5
RESULT = {"verdict": "REQUEST_CHANGES", "head": HEAD, "summary": "One blocking bug.", "findings": [],
          "draft": "The cache never expires. Please add a test.",
          "inline": [{"path": "src/cache.py", "line": 10, "text": "This key has no profile in it."},
                     {"path": "README.md", "text": "Say what the default is."}]}
BUTTONS = ["Request changes", "Comment", "Hold"]


class Drafts(Case):
    def card(self, result=None, **kw):
        if not self.listed:
            self.started()
        self.item()["pr"] = 12
        self.write_file("result", {**RESULT, **(result or {})})
        return self.run_("card.put", **{"key": "w1", "body": "**Request changes.** The cache never expires.", "session": "S1",
                                        "review": True, "buttons": BUTTONS, "rec": "Request changes", **kw})

    def parts(self):
        return self.item()["card"]["replies"]


class ReviewCard(Drafts):
    def test_the_card_holds_the_review_text_each_inline_comment_and_the_head(self):
        out = self.card()
        self.assertTrue(out["ok"], out)
        self.assertEqual(self.parts(), [
            {"i": 0, "kind": "review", "pr": 12, "body": "The cache never expires. Please add a test."},
            {"i": 1, "kind": "inline", "pr": 12, "path": "src/cache.py", "line": 10, "body": "This key has no profile in it."},
            {"i": 2, "kind": "inline", "pr": 12, "path": "README.md", "body": "Say what the default is."}])
        self.assertEqual(self.item()["card"]["head"], HEAD)
        self.assertEqual(build(self.w.store.data, "w1")["focus"]["card"]["replies"], self.parts())

    def test_the_answer_says_what_became_of_each_part_and_the_session_gets_each_text(self):
        self.card()
        self.assertEqual(self.answer(button="Comment", replies=[{"i": 0, "body": "Please add a test."}, {"i": 2, "skip": True}]), "")
        left = "review text edited; comment 1 as drafted; comment 2 skipped"
        shown = build(self.w.store.data, "w1")["focus"]["answer"]
        self.assertEqual((shown["review"], shown["replies"]), (left, [{"i": 0}, {"i": 2, "skip": True}]))
        (a,) = self.run_("events")["answers"]
        self.assertEqual((a["button"], a["review"], a["head"]), ("Comment", left, HEAD))
        self.assertEqual(a["replies"], [{"i": 0, "body": "Please add a test."}, {"i": 2, "skip": True}])
        text = (self.w.aoe_dir / "artifacts" / "S1" / "answers" / "1-card-1.md").read_text()
        self.assertIn("The review on the card, as the maintainer left it:", text)
        self.assertIn("--- Review text: PR #12: edited by the maintainer:\nPlease add a test.\n--- end of review text", text)
        self.assertIn("--- Comment 1: PR #12, inline on src/cache.py:10: as drafted:\nThis key has no profile in it.", text)
        self.assertIn("--- Comment 2: PR #12, inline on README.md: skipped by the maintainer.", text)
        self.assertEqual(self.item()["feed"][-1]["text"], f"Comment; {left}")
        rec = build(self.w.store.data, "w1")["focus"]["history"][-1]
        self.assertEqual((rec["answer"]["review"], "replies" in rec), (left, False))
        self.assertEqual(len(self.item()["history"][-1]["replies"]), 3)  # {P}.state "key" has every part

    def test_a_skipped_review_text_is_told_whatever_the_button(self):
        self.card()
        self.assertEqual(self.answer(button="Request changes", replies=[{"i": 0, "skip": True}]), "")
        self.assertEqual(self.item()["answer"]["review"], "comments 1, 2 as drafted; review text skipped")

    def test_edits_are_checked_by_part(self):
        self.card()
        self.assertIn("Review text is empty", self.answer(button="Hold", replies=[{"i": 0, "body": " "}]))
        self.assertIn("Comment 2 is empty", self.answer(button="Hold", replies=[{"i": 2, "body": " "}]))
        self.assertIn("Comment 1 has 20,001", self.answer(button="Hold", replies=[{"i": 1, "body": "x" * 20_001}]))
        self.assertEqual(self.answer(button="Hold", replies=[{"i": 0, "body": "x" * 20_000}]), "")

    def test_each_limit_refuses_the_card_by_name_and_leaves_no_card(self):
        inline = lambda n, text: [{"path": "a.py", "line": 1, "text": text}] * n
        for result, why in (({"draft": "x" * 8001}, "review text (draft) is at most 8000 characters (8001"),
                            ({"inline": inline(1, "x" * 4001)}, "inline[1].text: 1 to 4000 characters (4001"),
                            ({"inline": inline(30, "x")}, "at most 30 parts"),
                            ({"draft": "x" * 8000, "inline": inline(5, "x" * 3300)}, "at most 24000 characters in all (24500"),
                            ({"draft": "中" * 7000}, "at most 36864 bytes as the page gets it"),
                            ({"draft": "", "inline": []}, "no draft and no inline comments"),
                            ({"inline": [{"line": 1, "text": "x"}]}, 'inline[1]: {"path", "line", "text"}'),
                            ({"inline": [{"path": "a.py", "line": "ten", "text": "x"}]}, "inline[1].line: a number"),
                            ({"head": "main"}, "result.json's head: the commit sha")):
            with self.subTest(why):
                self.assertIn(why, self.card(result)["error"])
                self.assertIsNone(self.item().get("card"))
        self.assertTrue(self.card({"draft": "x" * 8000, "inline": inline(29, "x" * 551)})["ok"])
        self.assertEqual(len(self.parts()), 30)

    def test_questions_go_on_the_card_and_one_answer_returns_both(self):
        q = [ask("Verdict", "Which review?", "Request changes", "Hold"), ask("Follow-up", "File an issue?", "Yes", "No")]
        self.assertTrue(self.card(buttons=None, rec=None, questions=q)["ok"])
        self.assertEqual(self.answer(**answers("Request changes", "Yes")), "")
        (a,) = self.run_("events")["answers"]
        self.assertEqual([x["picks"] for x in a["answers"]], [["Request changes"], ["Yes"]])
        self.assertEqual(a["review"], "review text and comments 1, 2 as drafted")

    def test_a_written_result_wakes_the_orchestrator_at_once(self):
        from desks.review import REVIEW
        self.assertTrue(next(f for f in REVIEW.watched if f.name == "result").urgent)

    def test_what_goes_with_it(self):
        q = [{"header": "H", "question": "q", "options": ["a", "b"]}]
        self.assertIn('name the "session"', self.card(session=None)["error"])
        self.assertIn("replies or review, not both", self.card(replies=True)["error"])
        self.assertIn('"review" is true or false', self.card(review="yes")["error"])
        self.item().pop("pr")
        self.assertIn('has no PR; send its "pr"', self.run_("card.put", key="w1", body="b", session="S1", review=True)["error"])

    def test_the_largest_draft_is_never_cut_on_a_full_desk(self):
        wide = lambda n: "中" * n
        self.assertTrue(self.card({"draft": wide(5600)}, body=wide(2000), about=wide(1200), origin=wide(400), now=wide(400))["ok"])
        for i in range(60):
            self.run_("item.put", title=f"{i} " + wide(190), note=wide(200))
        for _ in range(30):
            self.run_("item.update", key="w1", text=wide(1000))
        p = build(self.w.store.data, "w1")
        self.assertLessEqual(len(json.dumps(p)), LIMIT - MARGIN)
        self.assertNotIn("cut", p["focus"]["card"])
        self.assertEqual((p["focus"]["card"]["replies"], p["focus"]["card"]["body"]), (self.parts(), wide(2000)))
        self.assertIn("w1", [it["key"] for it in p["items"]])


class Outdated(Watched, Drafts):
    def test_a_push_after_the_review_marks_the_card(self):
        self.assertTrue(self.card()["ok"])
        for head, outdated in ((HEAD, False), ("b" * 40, True)):
            self.gh.routes[f"{P}/pulls/12"] = pr(head=head)
            self.poll()
            self.assertEqual(bool(self.item()["card"].get("outdated")), outdated)
        self.assertTrue(build(self.w.store.data, "w1")["focus"]["card"]["outdated"])
