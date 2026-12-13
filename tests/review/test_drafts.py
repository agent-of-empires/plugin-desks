import unittest

from desks.review.drafts import DraftError, followup, issue_card, pr_card, pr_draft
from tests.review.helpers import footer, sha


PR = {"kind": "pr_review", "pr": 7, "head": sha("b"), "verdict": "REQUEST_CHANGES", "what": "Adds X.",
      "impact": "New flag.", "fit": "fits", "fitNote": "ok",
      "findings": [{"sev": "P2", "text": "src/a.rs:3 panics"}, {"sev": "P3", "text": "nit"}],
      "rec": "request_changes", "recNote": "fix the panic", "body": "Request changes.\n\n" + footer(),
      "inline": [{"path": "src/a.rs", "line": "3", "text": "panics on empty"}, {"path": "x", "line": 0, "text": "bad"}],
      "stale": [{"login": "erin", "reviewId": 5, "head7": "aaaaaaa", "why": "fixed", "allFixed": True,
                 "message": "Fixed in bbbbbbb. Re-request if anything still stands.\n\n" + footer("dismissal")},
                {"login": "bob", "reviewId": 6, "allFixed": False, "message": "x"}]}


class Drafts(unittest.TestCase):
    def test_pr_card(self):
        c = pr_card(PR, 7)
        self.assertEqual(c["head7"], sha("b")[:7])
        self.assertEqual(c["findings"][0], "P2: src/a.rs:3 panics")
        self.assertEqual(c["levels"], "P2x1 P3x1")
        self.assertEqual(c["inline"], [{"path": "src/a.rs", "line": 3, "text": "panics on empty"}])
        self.assertEqual([s["login"] for s in c["stale"]], ["erin"])

    def test_pr_card_wrong_pr_or_bad_head(self):
        with self.assertRaises(DraftError):
            pr_card(PR, 8)
        with self.assertRaises(DraftError):
            pr_card({**PR, "head": "abc"}, 7)

    def test_recommendation_is_the_drafts_own(self):
        # judgement belongs to the review session and the orchestrator, not to code
        c = pr_card({**PR, "rec": "approve", "verdict": "APPROVE"}, 7)
        self.assertEqual(c["rec"], "approve")

    def test_stale_draft(self):
        obj = {"kind": "stale", "pr": 7, "head": "b" * 40, "stage": "nudge", "what": "CI fails.",
               "waitingSince": "2026-12-01T00:00:00Z", "body": "Still failing: clippy.\n\n" + footer("comment")}
        c = pr_draft(obj, 7)
        self.assertEqual((c["kind"], c["rec"], c["head7"]), ("stale", "stale_nudge", "bbbbbbb"))
        self.assertEqual(pr_draft({**obj, "stage": "close"}, 7)["rec"], "stale_close")
        for bad in ({"stage": "later"}, {"body": ""}, {"pr": 8}, {"head": "b"}):
            with self.assertRaises(DraftError):
                pr_draft({**obj, **bad}, 7)

    def test_issue_card(self):
        obj = {"kind": "issue_triage", "issue": 9, "decision": "READY_FOR_AGENT", "asOf": "2026-12-10T10:00:00Z",
               "body": "Accepted: X.\n\n" + footer("comment"), "maxWords": 900}
        c = issue_card(obj, 9)
        self.assertEqual(c["rec"], "issue_ready")
        self.assertNotIn("maxWords", c)  # length is the posting style's, not the card's

    def test_issue_no_reply_allows_empty_body(self):
        self.assertEqual(issue_card({"issue": 9, "decision": "NO_REPLY"}, 9)["rec"], "issue_skip")
        with self.assertRaises(DraftError):
            issue_card({"issue": 9, "decision": "REPLY", "body": ""}, 9)

    def test_followups(self):
        self.assertEqual(followup({"kind": "answer", "answer": "Yes.", "rec": "approve"}),
                         {"answer": "Yes.", "rec": "approve"})
        self.assertEqual(followup({"body": "No."}, "decline"), {"body": "No."})
        self.assertEqual(followup({"body": "B", "inline": [], "verdict": "comment"}), {"body": "B", "inline": [], "verdict": "COMMENT"})
        for bad, rewrite in (({"kind": "answer"}, None), ({"answer": "Sure."}, "request_changes")):
            with self.assertRaises(DraftError):
                followup(bad, rewrite)


if __name__ == "__main__":
    unittest.main()
