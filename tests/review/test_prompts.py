import unittest

from desks.review.prompts import issue_prompt, pr_prompt
from tests.review.helpers import cfg


class Isolation(unittest.TestCase):
    """Workers start in the maintainer's own checkout: every prompt must keep them out of it."""

    RULE = "never change the starting checkout's branch or files"

    def test_pr_prompt_starts_with_private_worktree(self):
        p = pr_prompt(cfg(), 6789, "", "x")
        self.assertTrue(p.startswith("FIRST"))
        head = p[: p.index("Review PR")]
        self.assertIn(self.RULE, head)
        self.assertIn("git fetch origin pull/6789/head && git worktree add --detach /tmp/rv-6789 FETCH_HEAD", head)
        self.assertIn("git worktree remove --force /tmp/rv-6789", head)
        self.assertIn("cd into /tmp/rv-6789", head)

    def test_issue_prompt_starts_with_private_worktree(self):
        p = issue_prompt(cfg(), 42, "", "x")
        head = p[: p.index("Triage GitHub issue")]
        self.assertIn(self.RULE, head)
        self.assertIn("git worktree add --detach /tmp/is-42 origin/main", head)
        self.assertIn("git worktree remove --force /tmp/is-42", head)

    def test_briefs_name_the_result_files(self):
        for p in (pr_prompt(cfg(), 1, "", "w-pr-1"), issue_prompt(cfg(), 2, "", "w-pr-1")):
            self.assertIn("w-pr-1.json in the folder that holds this brief", p)
            self.assertIn("w-pr-1.md there. Never write result files into a checkout.", p)
            self.assertNotIn(".review-desk", p)
            self.assertNotIn("exclude", p)
            self.assertNotIn("```json", p)
            self.assertIn("Do not post anything to GitHub", p)


if __name__ == "__main__":
    unittest.main()


class PostingStyle(unittest.TestCase):
    """The review's texts follow the maintainer's posting style from the desk instructions; the
    prompts set no length, banned word or sign-off of their own."""
    INS = "## Reviews\n- Be brief.\n\n## Posting style\n- Lead with the decision.\n- Under 80 words.\n\n## Sessions\n- 2."

    def test_the_section_from_the_instructions(self):
        from desks.review.prompts import style_of
        self.assertEqual(style_of(self.INS), "- Lead with the decision.\n- Under 80 words.")
        self.assertEqual(style_of("## Reviews\n- x"), "")

    def test_the_brief_carries_the_style_and_no_rules_of_its_own(self):
        for make in (pr_prompt, issue_prompt):
            p = make(cfg(), 7, "", "x", "- Under 80 words.\n- Sign as the team.")
            self.assertIn("Posting style: every text to post", p)
            self.assertIn("- Under 80 words.\n- Sign as the team.", p)
            for gone in ("_Note:", "footer", "note line", "150 words", "under 100 words", '"exactly"', "em dash"):
                self.assertNotIn(gone, p, gone)
            self.assertIn("the desk instructions give none", make(cfg(), 7, "", "x"))

    def test_a_start_puts_the_style_in_the_brief(self):
        from pathlib import Path
        from tests.review import test_worker as tw
        g = tw.Glue()
        tw.Glue.setUp(g)
        self.addCleanup(g.tmp.cleanup)
        g.w.cfg["desk_instructions"] = self.INS
        brief = Path(g.start()["brief"]).read_text()
        self.assertIn("- Under 80 words.", brief)
        brief = Path(g.start(style="- Two lines at most.", replace=True)["brief"]).read_text()
        self.assertIn("- Two lines at most.", brief)
        self.assertNotIn("- Under 80 words.", brief)
