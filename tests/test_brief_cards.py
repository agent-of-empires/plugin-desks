"""The orchestrators' briefs and the Build desk's starter instructions name each card added
for several PRs, stacks and GitHub chores, and the command that ends an item."""
from tests.base import Case


class Briefs(Case):
    def test_the_briefs_and_the_starter_name_each_new_card(self):
        from desk_core import orchestrator as O
        from desks.build import prompts
        from desks.review import DESK as REVIEW
        self.w.cfg["desk_instructions"] = "Rules."
        build = O.brief_text(self.w.cfg, self.w.desk, "")
        for want in ('"prs"', "build.item.end", "Open stack", "Merge stack", "build.post.stack", "build.merge.stack",
                     "new_issue", "comment", "labels", "rerequest", "dismiss", "build.issue.file", "build.pr.labels",
                     "build.review.request", "build.review.dismiss", "takes it off and puts it back"):
            self.assertIn(want, build, want)
        review = O.brief_text(self.w.cfg, REVIEW, "")
        for want in ("new_issue", '"kind": "labels"', "review.item.end", "review.issue.comment", '"prs"'):
            self.assertIn(want, review, want)
        for want in ("## Stacks", "## GitHub", "Merge stack card", "item.end"):
            self.assertIn(want, prompts.STARTER, want)
        work = prompts.WORK
        self.assertIn("gh stack submit", work)
        self.assertIn('"stack": [', work)
        for text in (build, review, prompts.STARTER, work):
            for gone in ("hon" + "estly", "exa" + "ctly", "—"):
                self.assertNotIn(gone, text)
