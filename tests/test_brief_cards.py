"""The orchestrators' briefs, the starters and the session briefs: one card kind written whole,
answers carried out with the orchestrator's own tools after a re-check, page messages, the item's
context and card HTML, and nothing about the guarded effects the desks had before."""
from tests.base import Case

# the commands and words of the removed effects: no brief may name them
GONE = ("post.pr", "post.reply", "pr.ready", "merge.admin", "decision.take", "work.start", "session.answer",
        "github.read", "watch.set", "post.stack", "issue.file", "pr.labels", "review.request", "review.dismiss",
        '"kind"', '"prs"', "dry run", "dryRun", "Merge stack", "New work box", "yolo")
BANNED = ("hon" + "estly", "exa" + "ctly", "\u2014")


class Briefs(Case):
    def texts(self):
        from desk_core import orchestrator as O
        from desks.build import prompts as B
        from desks.review import DESK as REVIEW, prompts as R
        self.w.cfg["desk_instructions"] = "Rules."
        full = {d.id: O.brief_text(self.w.cfg, d, "") for d in (self.w.desk, REVIEW)}
        self.w.cfg["desk_instructions"] = ""
        setup = {d.id: O.brief_text(self.w.cfg, d, "") for d in (self.w.desk, REVIEW)}
        return full, setup, {"build.starter": B.STARTER, "build.work": B.WORK, "review.starter": R.STARTER,
                             "review.session": R.REVIEW}

    def test_the_brief_says_to_act_with_its_own_tools_after_a_re_check_and_report_on_the_feed(self):
        full, _, _ = self.texts()
        for did, text in full.items():
            for want in ("You act with your own tools: gh, git and the aoe CLI", "What needs the maintainer's OK first, and "
                         "how to post, is in the desk instructions",
                         "The desk instructions decide who posts, pushes, or merges",
                         "It does not say who acts",
                         "First re-check what it depends on", "write a new card and ask again",
                         f'{did}.item.update {{"key", "card": its number, "text"}}', "Code attaches no meaning to an option",
                         '["Done", "Can\'t do it"]', "New work reaches you here in your session: make its item", f"{did}.events",
                         '"viewing": the card the maintainer has open, on the page or in the terminal view'):
                self.assertIn(want, text, (did, want))

    def test_no_brief_speaks_of_messages_from_the_page(self):
        full, setup, _ = self.texts()
        for name, text in [*full.items(), *(("setup " + k, v) for k, v in setup.items())]:
            for gone in ("page message", "Messages from the page", '"messages"', "1 message", "typed on the page",
                         "message on an item", "on the page)?", "answers and messages"):
                self.assertNotIn(gone, text, (name, gone))

    def test_the_starters_hold_the_defaults_the_guards_enforced_as_instructions(self):
        _, setup, other = self.texts()
        for name in ("build.starter", "review.starter"):
            text = other[name]
            self.assertIn("## Asking first", text)
            self.assertIn("Post only what the maintainer approved on a card, as they approved it", text)
            self.assertIn("only after their answer on a card", text)
            self.assertIn("if the head moved since the card", text.replace("if either moved", "if the head moved"))
        for name in ("review.starter", "review.session"):  # a stranger's PR is not run with the session's credentials
            self.assertIn("OWNER, MEMBER or COLLABORATOR", other[name], name)
        self.assertIn("check out or run nothing of it", other["review.session"])
        for did, text in setup.items():
            self.assertIn('"## Asking first" section', text, did)
            self.assertIn("Start from this document", text, did)

    def test_no_brief_names_a_removed_effect(self):
        full, setup, other = self.texts()
        for name, text in [*full.items(), *(("setup " + k, v) for k, v in setup.items()), *other.items()]:
            for gone in GONE + BANNED:
                self.assertNotIn(gone, text, (name, gone))


class CardWriting(Case):
    def test_both_briefs_ask_for_the_context_and_name_the_html_a_card_may_carry(self):
        from desk_core import orchestrator as O
        from desks.build import prompts
        from desks.review import DESK as REVIEW
        self.w.cfg["desk_instructions"] = "Rules."
        for desk, cmd in ((self.w.desk, "build.item.put"), (REVIEW, "review.item.put")):
            text = O.brief_text(self.w.cfg, desk, "")
            for want in (cmd, '"about"', '"origin"', '"now"', "Keep \"now\" current", "answered from the page alone",
                         "<details><summary>", 'class="callout"', "kbd", "colspan", "GitHub renders them", "one callout"):
                self.assertIn(want, text, (desk.id, want))
        self.assertIn("its origin is its author and link", O.brief_text(self.w.cfg, REVIEW, ""))
        self.assertIn("context (about, origin, now) is written before its first card", prompts.STARTER)
        self.assertIn("<details>", prompts.WORK)
