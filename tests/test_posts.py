"""Cards that write to GitHub (desk_core.posts): a new issue and a comment, each posted as shown
and only in a repository the desk instructions name; labels on the item's PR (add, remove, and
off-and-on in one effect); a review re-requested from someone who reviewed before; a stale change
request dismissed, after which an admin merge goes past it. Each guard's refusals included."""
from desk_core import commands
from desk_core.gh import GhError
from tests.base import BRANCH, Case
from tests.helpers import REPO, sha
from tests.test_prs import pull

OTHER = "acme/docs"


def rv(rid, who, state_, commit, at="2026-12-12T09:00:00Z"):
    return {"id": rid, "user": {"login": who}, "state": state_, "commit_id": sha(commit), "submitted_at": at}


class Posts(Case):
    def setUp(self):
        super().setUp()
        self.w.cfg["desk_instructions"] = f"## Repositories\n- {REPO}: build here.\n- {OTHER}: issues only.\n"
        self.gh[f"repos/{REPO}"] = {"default_branch": "main", "allow_squash_merge": True}
        self.gh[f"repos/{OTHER}/labels"] = [{"name": "bug"}, {"name": "docs"}]
        self.gh[f"repos/{REPO}/labels"] = [{"name": "ready"}, {"name": "ci"}]

    def take(self, action, key="w1", **kw):
        self.assertEqual(self.click(action, key=key, **kw), "")
        return self.run_("decision.take", key=key)


class Issues(Posts):
    def card(self, **kw):
        return self.run_("card.put", kind="new_issue", body="Found while building w1.", **{
            "repo": OTHER, "shown": {"title": "Docs: the flag is missing", "body": "The --dry-run flag has no docs."}, **kw})

    def test_a_new_issue_in_a_named_repository_posts_as_shown_and_names_the_issue(self):
        self.assertIn("do not name acme/other", self.card(repo="acme/other")["error"])
        self.assertIn("has no label wontfix", self.card(labels=["bug", "wontfix"])["error"])
        self.gh.read_errors[f"repos/{OTHER}/assignees/nobody"] = GhError("Not Found", status=404)
        self.assertIn("nobody cannot be assigned", self.card(assignee="nobody")["error"])
        out = self.card(labels=["docs"], assignee="grace")
        self.assertTrue(out["ok"], out)
        k = out["key"]
        it = self.item(k)
        self.assertEqual((it["title"], it["card"]["shown"]["labels"], it["card"]["shown"]["assignee"]),
                         ("Docs: the flag is missing", "docs", "grace"))
        self.take("post_issue", key=k)
        self.assertIn("the body posted is the one the card showed", self.run_("issue.file", key=k, body="x")["error"])
        self.gh.answers[f"repos/{OTHER}/issues"] = {"number": 88, "html_url": "https://github.com/acme/docs/issues/88"}
        self.assertIn("Would file an issue in acme/docs", self.run_("issue.file", key=k, dry=True)["would"])
        out = self.run_("issue.file", key=k)
        self.assertEqual((out["issue"], out["repo"]), (88, OTHER))
        self.assertEqual(self.gh.writes, [("POST", f"repos/{OTHER}/issues", {
            "title": "Docs: the flag is missing", "body": "The --dry-run flag has no docs.", "labels": ["docs"],
            "assignees": ["grace"]})])
        self.assertIn("Filed acme/docs#88", self.item(k)["result"])

    def test_an_instruction_change_or_a_label_gone_refuses_at_the_click(self):
        self.card(labels=["docs"])
        self.take("post_issue")
        self.gh[f"repos/{OTHER}/labels"] = [{"name": "bug"}]
        self.assertIn("Not filed: acme/docs has no label docs", self.run_("issue.file", key="w1")["error"])
        self.setUp()
        self.card()
        self.take("post_issue")
        self.w.cfg["desk_instructions"] = f"- {REPO} only"
        self.assertIn("no longer name acme/docs", self.run_("issue.file", key="w1")["error"])
        self.assertEqual(self.gh.writes, [])

    def test_change_it_goes_back_to_the_orchestrator(self):
        self.card()
        out = self.take("change_it", note="Say it is the CLI flag.")
        self.assertEqual((out["steps"], out["note"], self.item()["state"]), ([], "Say it is the CLI flag.", "active"))


class Comments(Posts):
    def test_a_comment_on_any_open_issue_in_a_named_repository(self):
        self.gh[f"repos/{OTHER}/issues/5"] = {"state": "closed"}
        out = self.run_("card.put", kind="comment", body="b", repo=OTHER, number=5, shown={"comment": "Thanks."})
        self.assertIn("acme/docs#5 is closed", out["error"])
        self.gh[f"repos/{OTHER}/issues/5"] = {"state": "open", "title": "Typo", "html_url": "u5"}
        self.gh[f"repos/{OTHER}/issues/5/comments"] = [{"created_at": "2026-12-12T09:00:00Z"}]
        out = self.run_("card.put", kind="comment", body="b", repo=OTHER, number=5, shown={"comment": "Fixed in #41."})
        self.assertTrue(out["ok"], out)
        k = out["key"]
        self.assertEqual(self.item(k)["title"], "Comment on acme/docs#5: Typo")
        self.take("post_comment", key=k)
        self.gh[f"repos/{OTHER}/issues/5/comments"] = [{"created_at": "2026-12-12T10:00:00Z"}]
        self.assertIn("someone commented on acme/docs#5 since the card", self.run_("issue.comment", key=k)["error"])
        self.assertEqual(self.gh.writes, [])

    def test_it_posts_as_shown(self):
        self.gh[f"repos/{OTHER}/issues/5"] = {"state": "open", "pull_request": {}, "html_url": "u5"}
        self.run_("card.put", kind="comment", body="b", repo=OTHER, number=5, shown={"comment": "Fixed in #41."})
        self.take("post_comment")
        self.assertTrue(self.run_("issue.comment", key="w1")["ok"])
        self.assertEqual(self.gh.writes, [("POST", f"repos/{OTHER}/issues/5/comments", {"body": "Fixed in #41."})])


class OnThePr(Posts):
    def setUp(self):
        super().setUp()
        self.started()
        self.item().update({"pr": 41, "num": 41, "head": sha("b")})
        self.gh[f"repos/{REPO}/pulls/41"] = pull(41, BRANCH, "b")


class Labels(OnThePr):
    def test_add_remove_and_off_and_on_in_one_effect(self):
        self.assertIn("has no label nope", self.run_("card.put", key="w1", kind="labels", body="b", add=["nope"])["error"])
        self.assertIn("add, remove", self.run_("card.put", key="w1", kind="labels", body="b")["error"])
        out = self.run_("card.put", key="w1", kind="labels", body="Rerun the guard.", add=["ci", "ready"], remove=["ci"])
        self.assertTrue(out["ok"], out)
        self.assertEqual(self.item()["card"]["shown"]["change"], "Take off and put back: ci. Add: ready.")
        self.take("set_labels")
        self.gh[f"repos/{REPO}/issues/41/labels"] = [{"name": "ci"}]
        self.assertTrue(self.run_("pr.labels", key="w1")["ok"])
        self.assertEqual(self.gh.writes, [("DELETE", f"repos/{REPO}/issues/41/labels/ci", None),
                                          ("POST", f"repos/{REPO}/issues/41/labels", {"labels": ["ci", "ready"]})])

    def test_a_label_not_on_it_is_noted_and_a_fork_or_a_closed_pr_refuses(self):
        self.run_("card.put", key="w1", kind="labels", body="b", remove=["ready"])
        self.take("set_labels")
        self.gh[f"repos/{REPO}/issues/41/labels"] = []
        out = self.run_("pr.labels", key="w1")
        self.assertIn("(ready was not on it)", out["line"])
        self.assertEqual(self.gh.writes, [])
        for live, why in ((pull(41, BRANCH, "b", src="eve/widgets"), "comes from eve/widgets"),
                          (pull(41, BRANCH, "b", state_="closed"), "PR #41 is closed")):
            self.setUp()
            self.run_("card.put", key="w1", kind="labels", body="b", add=["ready"])
            self.take("set_labels")
            self.gh[f"repos/{REPO}/pulls/41"] = live
            self.assertIn(why, self.run_("pr.labels", key="w1")["error"])
            self.assertEqual(self.gh.writes, [])


class Rerequest(OnThePr):
    def test_only_someone_who_reviewed_before_and_nothing_else_posts(self):
        self.gh[f"repos/{REPO}/pulls/41/reviews"] = [rv(1, "grace", "COMMENTED", "a")]
        out = self.run_("card.put", key="w1", kind="rerequest", body="b", reviewers=["grace", "heidi"])
        self.assertIn("heidi has not reviewed #41", out["error"])
        self.assertTrue(self.run_("card.put", key="w1", kind="rerequest", body="Fixed what she asked.", reviewers=["grace"])["ok"])
        self.take("rerequest")
        self.assertTrue(self.run_("review.request", key="w1")["ok"])
        self.assertEqual(self.gh.writes, [("POST", f"repos/{REPO}/pulls/41/requested_reviewers", {"reviewers": ["grace"]})])

    def test_a_closed_pr_refuses(self):
        self.gh[f"repos/{REPO}/pulls/41/reviews"] = [rv(1, "grace", "APPROVED", "a")]
        self.run_("card.put", key="w1", kind="rerequest", body="b", reviewers=["grace"])
        self.take("rerequest")
        self.gh[f"repos/{REPO}/pulls/41"] = pull(41, BRANCH, "b", state_="closed")
        self.assertIn("Not re-requested: PR #41 is closed", self.run_("review.request", key="w1")["error"])


class Dismiss(OnThePr):
    def card(self):
        return self.run_("card.put", key="w1", kind="dismiss", body="Her point was fixed in bbbbbbb.", reviewer="grace",
                         shown={"message": "Addressed in bbbbbbb; she is away this week."})

    def test_only_a_change_request_on_an_older_commit(self):
        for reviews, why in (([], "grace has no review standing"),
                             ([rv(1, "grace", "APPROVED", "a")], "is approved, not a change request"),
                             ([rv(1, "grace", "CHANGES_REQUESTED", "b")], "at its head bbbbbbb; that is not stale")):
            self.gh[f"repos/{REPO}/pulls/41/reviews"] = reviews
            self.assertIn(why, self.card()["error"])

    def test_the_guard_rechecks_the_head_and_the_review(self):
        self.gh[f"repos/{REPO}/pulls/41/reviews"] = [rv(1, "grace", "CHANGES_REQUESTED", "a")]
        self.assertTrue(self.card()["ok"])
        self.take("dismiss_review")
        self.gh[f"repos/{REPO}/pulls/41"] = pull(41, BRANCH, "c")
        self.assertIn("#41 is at ccccccc now; the card showed bbbbbbb", self.run_("review.dismiss", key="w1")["error"])
        self.setUp()
        self.gh[f"repos/{REPO}/pulls/41/reviews"] = [rv(1, "grace", "CHANGES_REQUESTED", "a")]
        self.card()
        self.take("dismiss_review")
        self.gh[f"repos/{REPO}/pulls/41/reviews"] = [rv(1, "grace", "CHANGES_REQUESTED", "a"),
                                                     rv(2, "grace", "CHANGES_REQUESTED", "a", "2026-12-12T10:00:00Z")]
        self.assertIn("reviewed #41 again since the card", self.run_("review.dismiss", key="w1")["error"])
        self.assertEqual(self.gh.writes, [])

    def test_dismissed_then_an_admin_merge_goes_past_it_but_not_past_one_on_the_head(self):
        self.gh[f"repos/{REPO}/pulls/41/reviews"] = [rv(1, "grace", "CHANGES_REQUESTED", "a")]
        admin = {"why": "Grace is away; her point is fixed", "bypasses": "the required approval"}
        self.assertIn("does not go past changes requested",
                      self.run_("card.put", key="w1", kind="merge", body="b", admin=admin)["error"])
        self.card()
        self.take("dismiss_review")
        out = self.run_("review.dismiss", key="w1")
        self.assertTrue(out["ok"], out)
        self.assertEqual(self.gh.writes, [("PUT", f"repos/{REPO}/pulls/41/reviews/1/dismissals",
                                           {"message": "Addressed in bbbbbbb; she is away this week.", "event": "DISMISS"})])
        self.gh[f"repos/{REPO}/pulls/41/reviews"] = [{**rv(1, "grace", "CHANGES_REQUESTED", "a"), "state": "DISMISSED"}]
        self.assertTrue(self.run_("card.put", key="w1", kind="merge", body="b", admin=admin)["ok"])
        self.take("merge_admin", switches={"merge_admin": True})
        self.assertTrue(self.run_("merge.admin", key="w1")["ok"])
        self.assertEqual(self.gh.merges, [(REPO, "41", sha("b"), "squash", "admin")])
        # a change request on the head itself still stops an admin merge
        self.setUp()
        self.gh[f"repos/{REPO}/pulls/41/reviews"] = [{**rv(1, "grace", "CHANGES_REQUESTED", "a"), "state": "DISMISSED"}]
        self.run_("card.put", key="w1", kind="merge", body="b", admin=admin)
        self.take("merge_admin", switches={"merge_admin": True})
        self.gh[f"repos/{REPO}/pulls/41/reviews"] = [rv(2, "heidi", "CHANGES_REQUESTED", "b", "2026-12-12T11:00:00Z")]
        self.assertIn("heidi requested changes", self.run_("merge.admin", key="w1")["error"])
        self.assertEqual(self.gh.merges, [])


class ReviewDesk(Case):
    """The Review desk's job items take a new issue, a comment and labels."""

    def test_a_job_item_files_an_issue_and_labels_its_pr(self):
        from desks.review import DESK as REVIEW
        from desks.review.worker import ReviewWorker
        import io
        from desk_core.store import Store
        w = ReviewWorker(REVIEW, io.StringIO(), io.StringIO(), gh=self.gh, store=Store(self.tmp.name + "/r.json"))
        w.cfg, w.call = self.w.cfg, self.w.call
        w.orch = w.make_orch()
        w.cfg["desk_instructions"] = f"- {REPO}"
        self.gh[f"repos/{REPO}/labels"] = [{"name": "ready"}]
        run = lambda name, **p: commands.run(w, f"review.{name}", p)  # noqa: E731
        out = run("card.put", kind="new_issue", body="b", repo=REPO, shown={"title": "T", "body": "B"})
        self.assertTrue(out["ok"], out)
        self.assertTrue(out["key"].startswith("j"))
        self.assertIn("review.issue.file", w.desk.commands())
        self.assertNotIn("review.review.dismiss", w.desk.commands())
        run("item.put", key=out["key"], pr=41)
        self.gh[f"repos/{REPO}/pulls/41"] = pull(41, "fix", "a")
        out = run("card.put", key=out["key"], kind="labels", body="b", add=["ready"])
        self.assertTrue(out["ok"], out)
        self.assertIn("is a review card", run("card.put", key=f"{REPO}#41", kind="labels", body="b")["error"])

