"""A review round's replies on one card: the session writes them all in replies.json, the card
shows each editable or skippable, and the answer brings every final text back to the session."""
import json

from desk_core import state
from desk_core.state import build
from tests.base import Case

ROUND = [
    {"pr": 12, "in_reply_to": 555, "path": "src/a.py", "line": 10, "body": "Fixed in abc1234."},
    {"pr": 12, "comment": "https://github.com/acme/widgets/pull/12#issuecomment-9", "body": "Good catch, done."},
    {"pr": 12, "body": "Rebased on main."},
]


class Replies(Case):
    def card(self, rows=ROUND, name="replies", **kw):
        self.started()
        self.write_file(name, rows)
        self.w.watch_files()
        self.w.orch.take()
        return self.run_("card.put", **{"key": "w1", "body": "Three replies to the review.", "session": "S1",
                                        "replies": True, "buttons": ["Post all", "Hold"], "rec": "Post all", **kw})

    def test_one_card_holds_every_reply_of_the_round(self):
        out = self.card()
        self.assertTrue(out["ok"], out)
        c = self.item()["card"]
        self.assertEqual(c["replies"], [
            {"i": 1, "pr": 12, "inReplyTo": 555, "path": "src/a.py", "line": 10, "body": "Fixed in abc1234."},
            {"i": 2, "pr": 12, "commentUrl": "https://github.com/acme/widgets/pull/12#issuecomment-9",
             "body": "Good catch, done."},
            {"i": 3, "pr": 12, "body": "Rebased on main."}])
        page = build(self.w.store.data, "w1")["focus"]["card"]
        self.assertEqual(len(page["replies"]), 3)

    def test_twelve_replies_are_still_one_card(self):
        rows = [{"pr": 6858, "in_reply_to": 100 + i, "body": f"Reply {i}: " + "x" * 300} for i in range(12)]
        self.assertTrue(self.card(rows)["ok"])
        self.assertEqual((len(self.item()["card"]["replies"]), self.item()["card"]["n"]), (12, 1))

    def test_a_single_reply_json_works_too_and_the_body_may_be_empty(self):
        out = self.card({"pr": 3, "in_reply_to": 7, "body": "Thanks."}, name="reply", body="")
        self.assertTrue(out["ok"], out)
        self.assertEqual(self.item()["card"]["replies"], [{"i": 1, "pr": 3, "inReplyTo": 7, "body": "Thanks."}])

    def test_refusals_name_what_to_fix(self):
        self.started()
        put = lambda **kw: self.run_("card.put", **{"key": "w1", "body": "b", "buttons": ["Post all"], **kw})
        self.assertIn('name the "session"', put(replies=True)["error"])
        self.assertIn("wrote no replies.json", put(replies=True, session="S1")["error"])
        self.write_file("replies", [{"pr": 12, "body": ""}])
        self.assertIn("replies[1].body", put(replies=True, session="S1")["error"])
        self.write_file("replies", [{"pr": "x", "body": "b"}])
        self.assertIn("replies[1].pr: a number", put(replies=True, session="S1")["error"])
        self.write_file("replies", [{"pr": 1, "body": "b"}] * 31)
        self.assertIn("1 to 30 replies", put(replies=True, session="S1")["error"])
        self.write_file("replies", [{"pr": 1, "body": "y" * 4000}] * 7)
        self.assertIn("at most 24000", put(replies=True, session="S1")["error"])
        (self.w.aoe_dir / "artifacts" / "S1" / "replies.json").write_text("[{")
        self.assertIn("is not JSON", put(replies=True, session="S1")["error"])
        self.write_file("replies", ROUND)
        self.assertIn('"replies" is true or false', put(replies="yes", session="S1")["error"])
        self.assertIsNone(self.item().get("card"))

    def test_post_all_with_edits_and_skips_reaches_the_session_with_each_final_text(self):
        self.card()
        why = self.answer(button="Post all", replies=[{"i": 2, "body": "Good catch, fixed in abc1234."},
                                                      {"i": 3, "skip": True}, {"i": 1, "body": "Fixed in abc1234."}])
        self.assertEqual(why, "")
        a = self.item()["answer"]
        self.assertEqual(a["replies"], [{"i": 2, "body": "Good catch, fixed in abc1234."}, {"i": 3, "skip": True}])
        (ev,) = self.run_("events")["answers"]
        self.assertEqual(ev["replies"], a["replies"])
        text = (self.w.aoe_dir / "artifacts" / "S1" / "answers" / "1-card-1.md").read_text()
        self.assertIn("They pressed: Post all", text)
        self.assertIn("The replies on the card, as the maintainer left them:", text)
        self.assertIn("--- Reply 1: PR #12, in the review thread of comment 555 (src/a.py:10): as drafted:\n"
                      "Fixed in abc1234.\n--- end of reply 1", text)
        self.assertIn("edited by the maintainer:\nGood catch, fixed in abc1234.", text)
        self.assertIn("--- Reply 3: PR #12, as a comment on the PR: skipped by the maintainer.", text)
        self.assertNotIn("Rebased on main.", text)
        for gone in ("post this text", "do not post it", "post it yourself", "who posts"):
            self.assertNotIn(gone, text)
        rec = self.item()["history"][-1]
        self.assertEqual((rec["closed"], len(rec["replies"]), rec["answer"]["replies"][1]), ("answered", 3, {"i": 3, "skip": True}))
        self.assertEqual(self.item()["feed"][-1]["text"], "Post all; replies: 1 edited, 1 skipped")
        self.assertEqual(build(self.w.store.data, "w1")["focus"]["history"][-1]["replies"], 3)

    def test_edits_are_checked(self):
        self.card()
        self.assertIn("Reply 2 is empty", self.answer(button="Post all", replies=[{"i": 2, "body": "  "}]))
        self.assertIn("not on the card", self.answer(button="Post all", replies=[{"i": 9, "body": "x"}]))
        self.assertIn("not on the card", self.answer(button="Post all", replies=[{"i": True, "body": "x"}]))
        self.assertIn("Reply 1 has 20,001 characters", self.answer(button="Post all", replies=[{"i": 1, "body": "z" * 20_001}]))
        self.assertIn("Press one of the card's buttons", self.answer(replies=[{"i": 1, "body": "z"}]))
        self.assertIsNone(self.item().get("answer"))
        # edits on a card with no replies are refused, not dropped
        self.run_("card.put", key="w1", body="plain", buttons=["Ok"])
        self.assertIn("reload the page", self.answer(button="Ok", replies=[{"i": 1, "body": "z"}]))

    def test_a_reason_makes_way_before_a_draft_or_the_text_is_cut(self):
        it = {"key": "w1", "title": "t" * 81, "stage": "review", "state": "open", "updatedAt": "2026-12-10T10:00:00Z",
              "card": {"n": 1, "body": "Q" * 81, "buttons": [{"label": "Post", "rec": True}], "replies": [{"i": 1, "pr": 7, "body": "x" * 1000, "kind": "review"}]}}
        data = {"items": {"w1": it}, "orch": {}}
        enough = state.size(state.build(data, "w1"))
        it["card"]["why"] = "All checks pass. " * 10
        for spare in range(0, 30, 5):  # a summary that is shortened can grow: its "…" is six bytes
            p = state.build(data, "w1", limit=enough + spare)
            self.assertEqual((p["focus"]["card"].get("cut"), len(p["focus"]["card"]["replies"][0]["body"]), "why" in p["focus"]["card"], len(p["items"][0]["title"])), (None, 1000, False, 81))
        self.assertIn("why", state.build(data, "w1")["focus"]["card"])
        self.assertIn("why", it["card"])

    def test_a_too_large_payload_cuts_the_replies_and_the_page_sends_no_answer(self):
        rows = [{"pr": 1, "in_reply_to": i + 1, "body": "w" * 2000} for i in range(12)]
        self.card(rows)
        p = build(self.w.store.data, "w1", limit=20000)
        self.assertTrue(p["focus"]["card"]["cut"])
        self.assertTrue(all(len(r["body"]) <= 400 for r in p["focus"]["card"]["replies"]))
        self.assertLessEqual(len(json.dumps(p)), 20000)
