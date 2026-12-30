"""The final drafts file an answered card leaves for whoever posts, and the mark on a card whose session wrote
its drafts again."""
import json
from pathlib import Path

from desk_core import view, watch
from desk_core.state import build
from tests.base import ask
from tests.helpers import REPO
from tests.test_review_card import RESULT, Drafts

REWRITTEN = "The session changed or removed its drafts after this card. These are the old ones."


class Final(Drafts):
    def final(self):
        (a,) = self.run_("events")["answers"]
        return a, json.loads(Path(a["final"]).read_text())

    def test_it_holds_the_edited_text_and_not_the_skipped_one(self):
        self.card()
        self.assertEqual(self.answer(button="Comment", replies=[{"i": 0, "body": "Please add a test."}, {"i": 2, "skip": True}]), "")
        _, got = self.final()
        self.assertEqual([(r["i"], r["body"]) for r in got["replies"]],
                         [(0, "Please add a test."), (1, "This key has no profile in it.")])
        self.assertEqual((got["key"], got["card"], got["button"], got["head"]), ("w1", 1, "Comment", RESULT["head"]))
        self.assertEqual((got["replies"][1]["path"], got["replies"][1]["line"]), ("src/cache.py", 10))

    def test_the_cards_record_keeps_its_path(self):
        self.card()
        self.answer(button="Comment")
        a, _ = self.final()
        (rec,) = self.run_("state", key="w1")["item"]["history"]
        self.assertEqual(rec["final"], a["final"])

    def test_undo_while_the_answer_is_held_writes_no_file(self):
        self.card()
        self.answer(held=True, button="Comment")
        self.assertEqual(self.run_("events")["answers"], [])
        self.w.undo({"key": "w1", "origin": "dashboard"})
        self.assertIsNone(self.item().get("answer"))
        self.assertFalse(self.w.final_path("w1", 1).parent.exists())

    def test_it_is_written_when_the_cards_session_is_gone(self):
        self.card()
        self.w.gone("S1", "purged")
        self.answer(button="Comment", replies=[{"i": 0, "body": "Please add a test."}])
        _, got = self.final()
        self.assertEqual(got["replies"][0]["body"], "Please add a test.")

    def test_a_failed_write_says_to_post_nothing(self):
        self.card()
        (self.w.store.path.parent / "final").write_text("in the way")
        self.answer(button="Comment")
        (a,) = self.run_("events")["answers"]
        self.assertIn("post nothing", a["finalLost"])
        self.assertNotIn("final", a)
        (rec,) = self.run_("state", key="w1")["item"]["history"]
        self.assertEqual(rec["finalLost"], a["finalLost"])
        text = (self.w.aoe_dir / "artifacts" / "S1" / "answers" / "1-card-1.md").read_text()
        self.assertIn("Post nothing from this card", text)

    def test_drafts_and_questions_too_large_for_the_page_are_refused(self):
        wide = "中"
        q = [ask(f"H{i}", wide * 300, *({"label": f"{wide * 50}{j}", "description": wide * 200} for j in range(4))) for i in range(4)]
        out = self.card({"draft": wide * 5600}, buttons=None, rec=None, questions=q)
        self.assertIn("with the body and questions, at most", out["error"])
        self.assertIsNone(self.item().get("card"))

    def test_a_replies_card_with_questions_at_the_limit_is_not_cut_for_the_page(self):
        self.started()
        wide, wider = "中", "\U0001F600"  # 6 and 12 bytes each as the page gets them
        self.write_file("replies", [{"pr": 12, "body": wide * 990}] * 6)
        out = self.run_("card.put", key="w1", body=wide * 2000, session="S1", replies=True, about=wider * 1200,
                        origin=wider * 400, now=wider * 400, questions=[ask("Post", "Post them?", "Yes", "No")])
        self.assertTrue(out["ok"], out)
        self.assertFalse(build(self.w.store.data, "w1")["focus"]["card"].get("cut"))

    def test_a_body_too_large_beside_the_drafts_is_refused(self):
        self.started()
        self.write_file("replies", [{"pr": 12, "body": "中" * 990}] * 6)
        for asked in ({"buttons": ["Post all"]}, {"questions": [ask("Post", "Post them?", "Yes", "No")]}):
            out = self.run_("card.put", key="w1", body="\U0001F600" * 2000, session="S1", replies=True, **asked)
            self.assertIn("replies: with the body and questions, at most", out["error"])
        self.assertIsNone(self.item().get("card"))

    def test_a_removed_item_takes_its_files(self):
        self.card()
        self.answer(button="Comment")
        a, _ = self.final()
        self.w.forget("w1")
        self.assertFalse(Path(a["final"]).exists())


class Rewritten(Drafts):
    def rewrite(self, **result):
        self.write_file("result", {**RESULT, **result})
        self.w.watch_files()

    def test_the_mark_stays_through_a_pr_read_and_the_file_has_the_cards_text(self):
        self.card()
        self.rewrite(draft="Something else.")
        self.assertTrue(self.item()["card"]["rewritten"])
        self.item()["watch"] = {"pr": f"{REPO}#12"}
        watch.mark_card(self.w, self.item(), f"{REPO}#12", "b" * 40)
        card = build(self.w.store.data, "w1")["focus"]["card"]
        self.assertEqual((card["outdated"], card["rewritten"]), (True, True))
        rows = [r.get("text") for s in view.ask(self.w, self.item(), self.item()["card"], None) for r in s["rows"]]
        self.assertIn(REWRITTEN, rows)
        self.answer(button="Comment")
        (a,) = self.run_("events")["answers"]
        got = json.loads(Path(a["final"]).read_text())
        self.assertEqual((a["rewritten"], got["rewritten"], got["replies"][0]["body"]), (True, True, RESULT["draft"]))

    def test_the_same_drafts_written_again_mark_nothing(self):
        self.card()
        self.rewrite(summary="Reworded.")
        self.assertFalse(self.item()["card"].get("rewritten"))

    def test_drafts_that_no_longer_parse_mark_the_card(self):
        self.card()
        (self.w.aoe_dir / "artifacts" / "S1" / "result.json").write_text("[{")
        self.w.watch_files()
        self.assertTrue(self.item()["card"]["rewritten"])


class ReplyRound(Drafts):
    """The same for a review round's replies.json."""

    def card(self):
        self.started()
        self.write_file("replies", [{"pr": 12, "in_reply_to": 5, "body": "Fixed."}, {"pr": 12, "body": "Thanks."}])
        self.assertTrue(self.run_("card.put", key="w1", body="Post these?", session="S1", replies=True, buttons=["Post all"])["ok"])

    def test_post_all_writes_the_edited_reply_and_not_the_skipped_one(self):
        self.card()
        self.assertEqual(self.answer(button="Post all", replies=[{"i": 1, "body": "Fixed in abc1234."}, {"i": 2, "skip": True}]), "")
        (a,) = self.run_("events")["answers"]
        self.assertEqual(json.loads(Path(a["final"]).read_text())["replies"],
                         [{"i": 1, "pr": 12, "inReplyTo": 5, "body": "Fixed in abc1234."}])

    def test_only_a_change_to_the_replies_marks_the_card(self):
        self.card()
        self.write_file("replies", [{"pr": 12, "in_reply_to": 5, "body": "Fixed."}, {"pr": 12, "body": "Thanks."}])
        self.w.watch_files()
        self.assertFalse(self.item()["card"].get("rewritten"))
        self.write_file("replies", [{"pr": 12, "body": "Something else."}])
        self.w.watch_files()
        self.assertTrue(self.item()["card"]["rewritten"])
