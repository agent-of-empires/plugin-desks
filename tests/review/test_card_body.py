"""Card bodies are the orchestrator's markdown; code owns the header, the buttons and a CI chip."""
import unittest

from tests.review.compat import commands
from desks.review import brief as O
from desks.review import page
from tests.review import test_worker as tw
from tests.review.test_worker import K17, REPO

M5 = f"{REPO}#m5"


class View(unittest.TestCase):
    def test_body_and_a_pick_the_card_offers(self):
        card, problems = O.card_view(K17, {"section": "needs_you", "note": "x",
                                           "body": "**Verdict:** approve.\n**Checks:** green.", "rec": "comment"}, "pr")
        self.assertEqual((card["body"], card["rec"], problems), ("**Verdict:** approve.\n**Checks:** green.", "comment", []))

    def test_a_pick_the_card_does_not_offer_is_refused(self):
        card, problems = O.card_view(M5, {"section": "needs_you", "rec": "approve"}, "merge")
        self.assertNotIn("rec", card)
        self.assertIn("cannot recommend 'approve'", problems[0])

    def test_a_long_body_is_cut_at_a_line(self):
        body = "\n".join(f"line {i} " + "x" * 90 for i in range(40))
        card, _ = O.card_view(K17, {"section": "needs_you", "body": body}, "pr")
        self.assertLessEqual(len(card["body"]), O.BODY_MAX)
        self.assertTrue(card["body"].endswith("x"))  # a whole line, not a cut word
        self.assertTrue(body.startswith(card["body"]))

    def test_the_brief_tells_about_bodies(self):
        for needle in ('"body"', "600 characters", "## Card style", '"outdated"', "rewrite an outdated one"):
            self.assertIn(needle, O.RULES)


class Worker(unittest.TestCase):
    def setUp(self):
        tw.Glue.setUp(self)
        self.addCleanup(self.tmp.cleanup)
        self.card = {"key": K17, "repo": REPO, "kind": "pr", "num": 17, "title": "t", "state": "draft_ready",
                     "head": "a" * 40, "head7": "aaaaaaa", "verdict": "APPROVE", "rec": "approve", "body": "LGTM",
                     "findings": ["P3: a nit"], "updatedAt": "2026-12-10T10:00:00.000Z"}
        self.w.store.items[K17] = self.card

    def put(self, **view):
        out = commands.run(self.w, "review.card.put", {"key": K17, **view})
        self.assertTrue(out["ok"], out)

    def body(self):
        (row,) = [c for c in commands.run(self.w, "review.state", {})["cards"] if c["key"] == K17]
        return row["body"]

    def test_missing_then_current_then_outdated_when_the_head_moves(self):
        self.assertEqual(self.body(), "missing")
        self.assertEqual(commands.run(self.w, "review.state", {"key": K17})["card"]["findings"], ["P3: a nit"])
        self.put(section="needs_you", body="**Verdict:** approve.")
        self.assertEqual(self.body(), "current")
        self.card.update({"head": "b" * 40, "head7": "bbbbbbb"})
        self.assertEqual(self.body(), "outdated")

    def test_a_placement_without_a_body_keeps_the_last(self):
        self.put(section="needs_you", body="**Verdict:** approve.", rec="comment")
        self.put(section="watching", note="waits on CI")
        v = self.w.store.data["orch"]["view"]["cards"][K17]
        self.assertEqual((v["section"], v["body"], v["rec"], v["note"]), ("waiting", "**Verdict:** approve.", "comment",
                                                                          "waits on CI"))

    def test_the_body_goes_in_the_full_card_only_and_the_pick_in_the_summary(self):
        self.put(section="needs_you", note="n", body="**Verdict:** approve.", rec="comment")
        self.card["state"] = "open"
        self.w.focus({"key": K17})
        p = [p["payload"] for m, p in self.calls if m == "ui.state.set" and p["id"] == "review"][-1]
        (s,) = p["items"]
        self.assertNotIn("body", s.get("card") or {})
        self.assertEqual(self.card["card"]["rec"], "comment")  # the orchestrator's pick wins over the review's
        # the filled button is one the card offers: a draft written as an approval offers no Comment
        self.assertEqual(s["rec"], "approve")
        self.assertEqual(p["focus"]["card"]["body"], "**Verdict:** approve.")

    def test_ci_at_the_cards_head_becomes_its_checks(self):
        facts = {"prs": [{"repo": REPO, "num": 17, "head": "aaaaaaa",
                          "ci": {"state": "failing", "failing": ["lint: failure"], "pending": [], "waitingApproval": 0}}],
                 "merges": {}, "ci": {}, "open_prs": self.w.facts["open_prs"], "open_issues": {}}
        self.w.read_repos = {REPO}
        self.w.store.data["watch"] = [REPO]
        self.w.apply_cards(facts)
        self.assertEqual(self.card["checks"], {"state": "failing", "failing": ["lint: failure"], "pending": []})
        self.assertEqual(page.wait_reason(self.card), "ci")  # placed waiting, it says "Waiting on CI"
        # CI at another head is not this card's
        del self.card["checks"]
        facts["prs"][0]["head"] = "ccccccc"
        self.w.apply_cards(facts)
        self.assertNotIn("checks", self.card)


if __name__ == "__main__":
    unittest.main()
