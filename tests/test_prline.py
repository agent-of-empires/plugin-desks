"""The PR's line on a card: what needs doing now and by whom, in two lines on a phone; the rest behind a tap."""
import unittest

from desk_core.prline import TODO_MAX, shown
from tests.helpers import REPO

ASKS = {"by": "carol", "state": "CHANGES_REQUESTED", "headMoved": False}


def text(by):
    return {"texts": {"r1": {"by": by, "at": "2026-12-10T10:00:00Z", "url": "", "text": "Two points."}}}


class PrLine(unittest.TestCase):
    def line(self, st, others=(), author="alice"):
        own = f"{REPO}#12"
        it = {"key": "w1", "repo": REPO, "pr": 12, "author": author, "watch": {"pr": own, "state": "open", "mine": True, "ci": "success", "threads": [], **st},
              "otherPrs": [{"repo": REPO, "pr": n} for n, _ in others], "watches": {f"{REPO}#{n}": {"pr": f"{REPO}#{n}", **x} for n, x in others}}
        return shown(it)

    def test_it_says_what_needs_doing_and_by_whom(self):
        for st, want in (
                ({}, ": open"), ({"ci": "pending"}, ": open · CI running"), ({"state": "merged"}, ": merged"),
                ({"conflict": True, "ci": "failure"}, " · The desk: resolve the conflict, fix CI"),
                ({**text("carol"), "moves": [ASKS]}, " · The desk: answer carol"),
                ({"moves": [ASKS]}, " · The desk: make the changes carol asked for"),
                ({"askAgain": ["dana"]}, " · The desk: ask dana to look again"),
                ({"requested": ["dana", "eve"]}, " · dana and eve: review"),
                ({"mine": False, "ci": "failure", "moves": [{**ASKS, "by": "njb", "you": True}]}, " · alice: fix CI, make the changes you asked for"),
                ({"mine": False, "moves": [{**ASKS, "by": "njb", "you": True, "headMoved": True}]}, " · The desk: look again")):
            with self.subTest(want):
                self.assertEqual(self.line(st)["todo"], "PR #12" + want)

    def test_several_prs_stay_short_and_the_whole_is_behind_a_tap(self):
        x = self.line({**text("carol"), "moves": [ASKS], "askAgain": ["dana"]},
                      [(13, {"state": "open", "mine": True, "ci": "failure"}), (99, {"error": "Not Found (HTTP 404)"})])
        self.assertEqual(x["todo"], "PR #12 · The desk: answer carol, ask dana to look again, fix CI on #13, check #99 (unreadable)")
        self.assertEqual([m.split(":")[0] for m in x["more"]], ["PR #12", "PR #13", "PR #99"])
        self.assertIn("1 review to answer (carol)", x["more"][0])
        many = self.line({}, [(n, {"state": "open", "mine": True, "ci": "failure", "conflict": True}) for n in range(20, 40)])["todo"]
        self.assertLessEqual(len(many), TODO_MAX + 20)
        self.assertIn("more", many)
        self.assertNotIn("more", self.line({"state": "closed"}))


if __name__ == "__main__":
    unittest.main()
