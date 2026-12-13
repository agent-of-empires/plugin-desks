"""Decisions: a click records the maintainer's decision and posts nothing; the orchestrator takes
it and carries it out with one guarded command per effect, each of which re-checks GitHub,
refuses what the decision did not ask for, and writes the result. Posting style is never code's."""
import io
import json
import tempfile
import unittest
from pathlib import Path

from tests.review.compat import commands
from desk_core.config import Config
from desks.review.decisions import Decider, Gone, HeadMoved, Refused
from desk_core.store import Store
from tests.review.compat import Worker
from tests.review.helpers import REPO, FakeGh, comment, footer, review, sha, t

P = f"repos/{REPO}"
K7 = f"{REPO}#7"
AS_OF = t(days=1)


def live_pr(head="b", state="open", **kw):
    return {"state": state, "head": {"sha": sha(head)}, "base": {"ref": "main"}, **kw}


def pr_card(**kw):
    c = {"key": K7, "repo": REPO, "kind": "pr", "num": "7", "author": "outsider", "head": sha("b"), "head7": sha("b")[:7],
         "body": "Approve.\n\n" + footer(), "inline": [], "state": "open", "asOf": AS_OF, "updatedAt": "t1",
         "draftVerdict": "APPROVE", "verdict": "APPROVE", "stale": []}
    c.update(kw)
    return c


def gh_pr(**kw):
    gh = FakeGh()
    gh[f"{P}/pulls/7"] = live_pr(**kw)
    gh[f"{P}/pulls/7/reviews"] = []
    gh[f"{P}/pulls/7/comments"] = []
    gh[f"{P}/issues/7/comments"] = []
    return gh


# ---- the guarded writes ------------------------------------------------------------------------

class Reviews(unittest.TestCase):
    def test_posts_the_body_at_the_head(self):
        gh = gh_pr()
        out = Decider(gh, REPO).review(pr_card(), "approve", "Approve.\n\n" + footer(), [])
        self.assertIn("Posted an approval", out)
        method, path, payload = gh.writes[0]
        self.assertEqual((method, path, payload["commit_id"], payload["event"]), ("POST", f"{P}/pulls/7/reviews", sha("b"), "APPROVE"))

    def test_dry_writes_nothing(self):
        gh = gh_pr()
        out = Decider(gh, REPO).review(pr_card(), "comment", "Hm.\n\n" + footer(), [{"path": "a", "line": 1, "text": "x"}], dry=True)
        self.assertTrue(out.startswith("Would post a comment review"), out)
        self.assertEqual(gh.writes, [])

    def test_moved_head_and_closed_pr_are_refused(self):
        with self.assertRaises(HeadMoved) as cm:
            Decider(gh_pr(head="c"), REPO).review(pr_card(), "approve", "x", [])
        self.assertEqual(cm.exception.head, sha("c"))
        with self.assertRaises(Gone):
            Decider(gh_pr(state="closed"), REPO).review(pr_card(), "approve", "x", [])

    def test_an_approve_is_refused_while_a_change_request_stands(self):
        gh = gh_pr()
        gh[f"{P}/pulls/7/reviews"] = [review(1, "erin", "CHANGES_REQUESTED", "a", t(days=2))]
        with self.assertRaises(Refused) as cm:
            Decider(gh, REPO).review(pr_card(), "approve", "x", [])
        self.assertIn("erin", str(cm.exception))
        # approve over it is its own choice; and one dismissed in the same decision does not stand
        Decider(gh, REPO).review(pr_card(), "approve_over", "x", [])
        Decider(gh, REPO).review(pr_card(), "approve", "y", [], over=["erin"])
        self.assertEqual(len(gh.writes), 2)

    def test_inline_comments_sent_on_the_right_side(self):
        gh = gh_pr()
        Decider(gh, REPO).review(pr_card(), "comment", "b", [{"path": "a.rs", "line": 3, "text": "nit"}])
        self.assertEqual(gh.writes[0][2]["comments"], [{"path": "a.rs", "line": 3, "side": "RIGHT", "body": "nit"}])

    def test_a_retry_does_not_post_twice(self):
        gh = gh_pr()
        gh[f"{P}/pulls/7/reviews"] = [{"id": 3, "body": "same", "state": "APPROVED"}]
        self.assertIn("already on GitHub", Decider(gh, REPO).review(pr_card(), "approve_over", "same", []))
        self.assertEqual(gh.writes, [])


class Dismissals(unittest.TestCase):
    def entry(self, who="erin", rid=5):
        return {"login": who, "reviewId": rid, "message": "Fixed."}

    def test_dismisses_the_named_stale_change_request(self):
        gh = gh_pr()
        gh[f"{P}/pulls/7/reviews/5"] = {"id": 5, "user": {"login": "erin"}, "state": "CHANGES_REQUESTED", "commit_id": sha("a")}
        Decider(gh, REPO).dismiss(pr_card(), self.entry(), "Fixed.")
        self.assertEqual(gh.writes, [("PUT", f"{P}/pulls/7/reviews/5/dismissals", {"message": "Fixed.", "event": "DISMISS"})])

    def test_refusals(self):
        gh = gh_pr()
        rv = f"{P}/pulls/7/reviews/5"
        for r, why in [({"user": {"login": "carol"}, "state": "CHANGES_REQUESTED", "commit_id": sha("a")}, "not erin's"),
                       ({"user": {"login": "erin"}, "state": "APPROVED", "commit_id": sha("a")}, "not a change request"),
                       ({"user": {"login": "erin"}, "state": "CHANGES_REQUESTED", "commit_id": sha("b")}, "current head")]:
            gh[rv] = {"id": 5, **r}
            with self.assertRaises(Refused) as cm:
                Decider(gh, REPO).dismiss(pr_card(), self.entry(), "Fixed.")
            self.assertIn(why, str(cm.exception))
        # erin wrote on the PR after the card: read it first
        gh[rv] = {"id": 5, "user": {"login": "erin"}, "state": "CHANGES_REQUESTED", "commit_id": sha("a")}
        gh[f"{P}/pulls/7/comments"] = [comment("erin", t(hours=1))]
        with self.assertRaises(Refused) as cm:
            Decider(gh, REPO).dismiss(pr_card(), self.entry(), "Fixed.")
        self.assertIn("erin wrote", str(cm.exception))
        self.assertEqual(gh.writes, [])


class Merge(unittest.TestCase):
    def gh(self, **kw):
        gh = gh_pr(mergeable=True, mergeable_state="clean", **kw)
        gh[f"{P}/pulls/7/reviews"] = [review(1, "bob", "APPROVED", "b", t(hours=3))]
        gh[f"{P}/rules/branches/main"] = [{"type": "merge_queue"}]
        return gh

    def test_queued_at_the_head(self):
        gh = self.gh()
        self.assertIn("Would add #7 to the merge queue", Decider(gh, REPO).merge(pr_card(kind="merge"), dry=True))
        self.assertEqual(gh.merges, [])
        self.assertIn("merge queue", Decider(gh, REPO).merge(pr_card(kind="merge")))
        self.assertEqual(gh.merges, [(REPO, "7", sha("b"))])

    def test_rechecks_what_the_card_was_made_from(self):
        cases = [(dict(draft=True), "draft"), (dict(mergeable=False), "conflict"),
                 (dict(mergeable_state="blocked"), "blocked")]
        for kw, why in cases:
            gh = self.gh()
            gh[f"{P}/pulls/7"] = {**live_pr(mergeable=True, mergeable_state="clean"), **kw}
            with self.assertRaises(Refused) as cm:
                Decider(gh, REPO).merge(pr_card(kind="merge"))
            self.assertIn(why, str(cm.exception))
        gh = self.gh()
        gh[f"{P}/pulls/7/reviews"] = [review(1, "bob", "DISMISSED", "b", t(hours=3))]
        with self.assertRaises(Refused) as cm:
            Decider(gh, REPO).merge(pr_card(kind="merge"))
        self.assertIn("no approval", str(cm.exception))
        gh = self.gh()
        gh[f"{P}/pulls/7/reviews"] = [review(1, "bob", "APPROVED", "b", t(hours=3)),
                                      review(2, "erin", "CHANGES_REQUESTED", "b", t(hours=2))]
        with self.assertRaises(Refused):
            Decider(gh, REPO).merge(pr_card(kind="merge"))
        with self.assertRaises(HeadMoved):
            Decider(self.gh(head="c"), REPO).merge(pr_card(kind="merge"))

    def test_without_a_merge_queue_the_first_allowed_strategy(self):
        gh = self.gh()
        gh[f"{P}/rules/branches/main"] = []
        gh[P] = {"allow_squash_merge": False, "allow_merge_commit": True}
        self.assertIn("Merged (merge)", Decider(gh, REPO).merge(pr_card(kind="merge")))


class ForkRuns(unittest.TestCase):
    def setUp(self):
        self.gh = FakeGh()
        self.gh[f"{P}/pulls/1"] = live_pr(head="b")
        self.gh[f"{P}/pulls/2"] = live_pr(head="c")
        fork = {"event": "pull_request", "status": "completed", "head_sha": sha("b"),
                "head_repository": {"full_name": "outsider/widgets"}}
        self.gh[f"{P}/actions/runs?head_sha={sha('b')}"] = {"workflow_runs": [
            {**fork, "id": 11, "name": "CI", "conclusion": "action_required"},
            {**fork, "id": 12, "name": "Lint", "conclusion": "success"}]}
        self.items = [{"num": str(n), "head": sha("b")} for n in (1, 2)]

    def test_lines(self):
        lines = Decider(self.gh, REPO).approve_runs({"items": self.items}, ["1", "2", "9"])
        self.assertIn("#1 approved 1 runs", lines[0])
        self.assertIn("#2 refused: head moved", lines[1])
        self.assertIn("#9 refused: not on the card", lines[2])
        self.assertEqual(self.gh.writes, [("POST", f"{P}/actions/runs/11/approve", None)])

    def test_dry(self):
        self.assertEqual(Decider(self.gh, REPO).approve_runs({"items": self.items}, ["1"], dry=True),
                         [f"#1 would approve 1 runs at {sha('b')[:7]}"])
        self.assertEqual(self.gh.writes, [])

    def test_a_run_github_calls_not_approvable_is_nothing_to_approve(self):
        self.gh.write_errors[f"{P}/actions/runs/11/approve"] = (
            "gh: This run is not from a fork pull request or queued by the Actions bot (HTTP 403)")
        self.assertEqual(Decider(self.gh, REPO).approve_runs({"items": self.items}, ["1"]),
                         [f"#1 nothing to approve at {sha('b')[:7]}"])

    def test_review_relay_runs_are_never_approved(self):
        case = json.loads((Path(__file__).parent / "fixtures" / "fork_ci_6533.json").read_text())
        repo, head = "agent-of-empires/agent-of-empires", case["pr"]["head"]["sha"]
        gh = FakeGh()
        gh[f"repos/{repo}/pulls/6533"] = {"state": "open", "head": {"sha": head}}
        gh[f"repos/{repo}/actions/runs?head_sha={head}"] = case["runs"]
        self.assertEqual(Decider(gh, repo).approve_runs({"items": [{"num": "6533", "head": head}]}, ["6533"]),
                         ["#6533 nothing to approve at 30ffd14"])


class CommentsAndCloses(unittest.TestCase):
    def issue_gh(self, comments=()):
        gh = FakeGh()
        gh[f"{P}/issues/9"] = {"state": "open", "labels": [{"name": "needs-triage"}]}
        gh[f"{P}/issues/9/comments"] = list(comments)
        return gh

    def icard(self, **kw):
        return {"key": f"{REPO}#i9", "repo": REPO, "kind": "issue", "num": "9", "asOf": AS_OF, **kw}

    def test_an_issue_comment_after_the_card_is_refused(self):
        gh = self.issue_gh(comments=[comment("stranger", t(hours=1))])
        with self.assertRaises(HeadMoved) as cm:
            Decider(gh, REPO).comment(self.icard(), "issue_reply", "x", "alice")
        self.assertIn("stranger wrote", str(cm.exception))
        # a bot's comment or the maintainer's own is no reason
        gh = self.issue_gh(comments=[comment("dependabot[bot]", t(hours=1)), comment("alice", t(hours=1))])
        Decider(gh, REPO).comment(self.icard(), "issue_ready", "x", "alice")
        self.assertEqual([(m, p) for m, p, _ in gh.writes],
                         [("POST", f"{P}/issues/9/comments"), ("POST", f"{P}/issues/9/labels"),
                          ("DELETE", f"{P}/issues/9/labels/needs-triage")])

    def test_close(self):
        gh = self.issue_gh()
        self.assertIn("Would close", Decider(gh, REPO).close(self.icard(), "issue_close", dry=True))
        Decider(gh, REPO).close(self.icard(), "issue_close")
        self.assertEqual(gh.writes[-1][2], {"state": "closed", "state_reason": "not_planned"})

    def test_stale_refuses_activity_since_the_card(self):
        gh = gh_pr()
        gh[f"{P}/pulls/7/reviews"] = [review(1, "outsider", "COMMENTED", "b", t(hours=1))]
        with self.assertRaises(HeadMoved):
            Decider(gh, REPO).comment(pr_card(kind="stale"), "stale_nudge", "x", "alice")
        self.assertEqual(gh.writes, [])


# ---- the click and the commands ----------------------------------------------------------------

def seen(card):
    """What the page sends with a click: the version of the card on the screen."""
    out = {"updatedAt": card.get("updatedAt") or "", "head7": card.get("head7") or (card.get("head") or "")[:7]}
    if card.get("kind") == "ci":
        out["heads"] = {str(i["num"]): i.get("head7") or i["head"][:7] for i in card.get("items") or []}
    return out


class Desk(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.gh = gh_pr()
        self.w = Worker(io.StringIO(), io.StringIO(), gh=self.gh, store=Store(self.tmp.name + "/d.json"))
        self.w.cfg = Config({"repo": REPO, "maintainer": "alice"})
        self.calls = []
        self.w.call = lambda m, p=None, **kw: self.calls.append((m, p)) or {}
        self.w.orch = self.w.make_orch()
        self.orch = self.w.store.data["orch"]

    def click(self, card, **params):
        self.w.store.items.setdefault(card["key"], card)
        self.w.decide({"origin": "dashboard", "key": card["key"], "seen": seen(self.w.store.items[card["key"]]), **params})
        return self.w.store.items[card["key"]]

    def run_cmd(self, name, **p):
        return commands.run(self.w, name, p)

    def decided(self, card=None, **params):
        c = self.click(card or pr_card(), **{"action": "approve", **params})
        self.assertEqual(c["state"], "decided")
        return c


class Click(Desk):
    def test_a_click_posts_nothing_and_records_what_it_showed(self):
        c = self.decided(reason="say thanks for the test")
        self.assertEqual((self.gh.writes, self.gh.merges, self.gh.reads), ([], [], []))
        d = c["decision"]
        self.assertEqual((d["action"], d["note"], d["head"], d["version"]), ("approve", "say thanks for the test", sha("b"), "t1"))
        self.assertEqual(d["shown"], {"body": "Approve.\n\n" + footer(), "inline": []})
        self.assertEqual(self.orch["events"][-1]["type"], "decided")

    def test_the_orchestrator_is_told_at_once(self):
        self.orch.update({"session": "O1", "briefed": True})
        self.w.orch.host_status = "Idle"
        self.decided()
        sends = [p for m, p in self.calls if m == "sessions.message.send"]
        self.assertEqual(len(sends), 1)
        self.assertIn("1 decision", sends[0]["message"])
        self.assertIn("review.events", sends[0]["message"])
        ev = commands.run(self.w, "review.events", {})
        self.assertEqual([e["key"] for e in ev["decisions"]], [K7])

    def test_undo_while_decided_and_not_after(self):
        c = self.decided()
        c = self.click(c, action="undo")
        self.assertEqual((c["state"], c["decision"]), ("open", None))
        self.assertEqual(self.orch["events"][-1]["type"], "undone")
        self.assertFalse(self.run_cmd("review.decision.take", key=K7)["ok"])
        c = self.decided(c)
        self.assertTrue(self.run_cmd("review.decision.take", key=K7)["ok"])
        c = self.click(c, action="undo")
        self.assertEqual(c["state"], "working")
        self.assertIn("Too late", self.w.msgs[K7][0])

    def test_a_stale_click_and_a_decided_card_are_refused(self):
        self.w.store.items[K7] = pr_card(updatedAt="t2")
        self.w.decide({"origin": "dashboard", "key": K7, "action": "approve", "seen": seen(pr_card(updatedAt="t1"))})
        self.assertEqual(self.w.store.items[K7]["state"], "open")
        self.assertIn("changed since you read it", self.w.msgs[K7][0])
        c = self.decided(self.w.store.items[K7])
        for a in ("approve", "set_aside", "send_back", "bring_back"):
            self.click(c, action=a, reason="x")
            self.assertEqual(self.w.store.items[K7]["state"], "decided")

    def test_a_verdict_other_than_the_drafts_is_refused(self):
        c = self.click(pr_card(), action="request_changes")
        self.assertEqual(c["state"], "open")
        self.assertIn("written as an approval", self.w.msgs[K7][0])

    def test_a_click_off_the_dashboard_is_refused(self):
        self.w.store.items[K7] = pr_card()
        self.w.decide({"origin": "socket", "key": K7, "action": "approve"})
        self.assertEqual(self.w.store.items[K7]["state"], "open")

    def test_the_orchestrator_cannot_rewrite_a_decided_card(self):
        self.decided()
        out = self.run_cmd("review.card.put", key=K7, section="waiting")
        self.assertFalse(out["ok"])
        self.assertIn("decided", out["error"])
        self.assertFalse(self.run_cmd("review.card.drop", key=K7)["ok"])


class Carry(Desk):
    def test_take_then_dry_then_post_with_no_note_posts_the_shown_text(self):
        self.decided()
        took = self.run_cmd("review.decision.take", key=K7)
        self.assertEqual((took["action"], took["head"], took["note"]), ("approve", sha("b"), None))
        self.assertEqual(took["steps"], [{"command": "review.post.review", "params": {"key": K7}}])
        self.assertEqual(self.w.store.items[K7]["state"], "working")
        dry = self.run_cmd("review.post.review", key=K7, dry=True)
        self.assertTrue(dry["dry"])
        self.assertEqual(self.gh.writes, [])
        out = self.run_cmd("review.post.review", key=K7)
        self.assertTrue(out["ok"], out)
        self.assertEqual(self.gh.writes[0][2]["body"], "Approve.\n\n" + footer())
        c = self.w.store.items[K7]
        self.assertEqual(c["state"], "done")
        self.assertIn(f"Posted an approval at {sha('b')[:7]}", c["result"])
        self.assertNotIn("Posted text", c["result"])
        self.assertFalse(self.run_cmd("review.post.review", key=K7)["ok"])  # once only

    def test_no_note_means_no_other_text(self):
        self.decided()
        self.run_cmd("review.decision.take", key=K7)
        out = self.run_cmd("review.post.review", key=K7, body="Approve, with thanks.\n\n" + footer())
        self.assertFalse(out["ok"])
        self.assertIn("the one the card showed", out["error"])
        out = self.run_cmd("review.post.review", key=K7, inline=[{"path": "a", "line": 1, "text": "x"}])
        self.assertFalse(out["ok"])
        self.assertEqual(self.gh.writes, [])
        self.assertEqual(self.w.store.items[K7]["state"], "working")

    def test_with_a_note_the_adjusted_text_posts_and_shows_in_full(self):
        self.decided(reason="thank them for the test")
        took = self.run_cmd("review.decision.take", key=K7)
        self.assertEqual(took["note"], "thank them for the test")
        body = "Approve. Thanks for adding the test.\n\n" + footer()
        out = self.run_cmd("review.post.review", key=K7, body=body)
        self.assertTrue(out["ok"], out)
        self.assertEqual(self.gh.writes[0][2]["body"], body)
        c = self.w.store.items[K7]
        self.assertEqual(c["state"], "done")
        self.assertIn("Posted text (review, adjusted to your note):\n\n" + body, c["result"])

    def test_style_is_not_code_s_to_check(self):
        """Posting style is the person's, in the desk instructions: the command posts the text the
        card showed whatever its punctuation, length or sign-off."""
        body = "Approve, exactly right -- " + " ".join(["word"] * 200) + " — no sign-off"
        self.decided(pr_card(body=body))
        self.run_cmd("review.decision.take", key=K7)
        out = self.run_cmd("review.post.review", key=K7)
        self.assertTrue(out["ok"], out)
        self.assertEqual(self.gh.writes[0][2]["body"], body)

    def test_an_empty_text_posts_nothing(self):
        self.decided(pr_card(body=""))
        self.run_cmd("review.decision.take", key=K7)
        self.assertIn("the review is empty", self.run_cmd("review.post.review", key=K7)["error"])
        self.assertEqual(self.gh.writes, [])

    def test_a_moved_head_fails_the_card_for_a_new_review(self):
        self.decided()
        self.run_cmd("review.decision.take", key=K7)
        self.gh[f"{P}/pulls/7"] = live_pr(head="c")
        out = self.run_cmd("review.post.review", key=K7, dry=True)
        self.assertFalse(out["ok"])
        c = self.w.store.items[K7]
        self.assertEqual((c["state"], c["headMoved"], c["movedTo"]), ("failed", True, sha("c")[:7]))
        self.assertIn("moved to", c["result"])
        self.assertEqual(self.gh.writes, [])

    def test_an_approve_cannot_become_anything_else(self):
        self.decided()
        self.run_cmd("review.decision.take", key=K7)
        for name in ("review.merge", "review.post.comment", "review.post.close", "review.runs.approve"):
            out = self.run_cmd(name, key=K7)
            self.assertFalse(out["ok"], name)
            self.assertIn("it asks for no", out["error"])
        out = self.run_cmd("review.post.dismiss", key=K7, login="erin")
        self.assertIn("did not tick erin", out["error"])
        self.assertEqual((self.gh.writes, self.gh.merges), ([], []))

    def test_nothing_runs_before_it_is_taken(self):
        self.decided()
        out = self.run_cmd("review.post.review", key=K7)
        self.assertIn("take the decision first", out["error"])
        self.w.store.items["x"] = pr_card(key="x")
        self.assertIn("no decision", self.run_cmd("review.post.review", key="x")["error"])

    def test_dismiss_first_then_the_review(self):
        self.gh[f"{P}/pulls/7/reviews/5"] = {"id": 5, "user": {"login": "erin"}, "state": "CHANGES_REQUESTED",
                                             "commit_id": sha("a")}
        self.gh[f"{P}/pulls/7/reviews"] = [review(5, "erin", "CHANGES_REQUESTED", "a", t(days=2))]
        card = pr_card(stale=[{"login": "erin", "reviewId": 5, "message": "Fixed in bbbbbbb."}], blocked="erin's change request")
        # a card blocked by a change request offers only Approve (over it); erin is ticked to dismiss
        self.assertIn("approve", self.click(card, action="approve", dismiss=["erin"]) and self.w.msgs[K7][0])
        self.decided(card, action="approve_over", dismiss=["erin"])
        took = self.run_cmd("review.decision.take", key=K7)
        self.assertEqual([s["command"] for s in took["steps"]], ["review.post.dismiss", "review.post.review"])
        self.assertIn("first", self.run_cmd("review.post.review", key=K7)["error"])
        out = self.run_cmd("review.post.dismiss", key=K7, login="erin")
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["next"], ["review.post.review"])
        # erin's change request was dismissed in this decision: the approve goes through
        out = self.run_cmd("review.post.review", key=K7)
        self.assertTrue(out["ok"], out)
        c = self.w.store.items[K7]
        self.assertEqual((c["state"], c["stale"], c["blocked"]), ("done", [], ""))
        self.assertIn("Dismissed erin's review. Posted an approval", c["result"])

    def test_a_merge(self):
        self.gh[f"{P}/pulls/7"] = live_pr(mergeable=True, mergeable_state="clean")
        self.gh[f"{P}/pulls/7/reviews"] = [review(1, "bob", "APPROVED", "b", t(hours=3))]
        self.gh[f"{P}/rules/branches/main"] = [{"type": "merge_queue"}]
        m = {"key": f"{REPO}#m7", "repo": REPO, "kind": "merge", "num": "7", "state": "open", "head": sha("b"),
             "head7": sha("b")[:7], "updatedAt": "t1"}
        self.click(m, action="merge")
        self.assertEqual(self.gh.merges, [])
        self.run_cmd("review.decision.take", key=m["key"])
        self.assertIn("asks for no review.post.review", self.run_cmd("review.post.review", key=m["key"])["error"])
        self.assertTrue(self.run_cmd("review.merge", key=m["key"], dry=True)["ok"])
        self.assertEqual(self.gh.merges, [])
        self.assertTrue(self.run_cmd("review.merge", key=m["key"])["ok"])
        self.assertEqual(self.gh.merges, [(REPO, "7", sha("b"))])
        self.assertEqual(self.w.store.items[m["key"]]["state"], "done")

    def test_fork_runs_only_the_ticked_ones(self):
        self.gh[f"{P}/pulls/12"] = live_pr(head="a")
        self.gh[f"{P}/pulls/13"] = live_pr(head="a")
        fork = {"event": "pull_request", "status": "completed", "head_sha": sha("a"), "conclusion": "action_required",
                "head_repository": {"full_name": "outsider/widgets"}}
        self.gh[f"{P}/actions/runs?head_sha={sha('a')}"] = {"workflow_runs": [{**fork, "id": 21, "name": "CI"}]}
        card = {"key": f"{REPO}#ci", "repo": REPO, "kind": "ci", "num": "0", "state": "open", "updatedAt": "t1",
                "items": [{"num": n, "head": sha("a"), "head7": sha("a")[:7]} for n in (12, 13)]}
        self.click(card, action="ci_approve", picks=["12"])
        self.run_cmd("review.decision.take", key=card["key"])
        out = self.run_cmd("review.runs.approve", key=card["key"], picks=["12", "13"])
        self.assertIn("did not tick #13", out["error"])
        self.assertTrue(self.run_cmd("review.runs.approve", key=card["key"], dry=True)["ok"])
        self.assertEqual(self.gh.writes, [])
        out = self.run_cmd("review.runs.approve", key=card["key"])
        self.assertTrue(out["ok"], out)
        self.assertEqual(self.gh.writes, [("POST", f"{P}/actions/runs/21/approve", None)])
        self.assertEqual(self.w.store.items[card["key"]]["state"], "done")

    def test_an_issue_close_comments_then_closes(self):
        self.gh[f"{P}/issues/9"] = {"state": "open", "labels": []}
        self.gh[f"{P}/issues/9/comments"] = []
        card = {"key": f"{REPO}#i9", "repo": REPO, "kind": "issue", "num": "9", "state": "open", "updatedAt": "t1",
                "asOf": AS_OF, "rec": "issue_close", "body": "Not planned: out of scope.\n\n" + footer("comment")}
        self.click(card, action="issue_close")
        self.run_cmd("review.decision.take", key=card["key"])
        self.assertIn("first", self.run_cmd("review.post.close", key=card["key"])["error"])
        self.assertTrue(self.run_cmd("review.post.comment", key=card["key"])["ok"])
        self.assertEqual(self.w.store.items[card["key"]]["state"], "working")
        self.assertTrue(self.run_cmd("review.post.close", key=card["key"])["ok"])
        c = self.w.store.items[card["key"]]
        self.assertEqual(c["state"], "done")
        self.assertIn("Posted the closing reply on #9. Closed issue #9 as not planned", c["result"])

    def test_resume_after_a_restart_of_the_orchestrator(self):
        self.decided()
        self.run_cmd("review.decision.take", key=K7)
        self.assertIn("resume", self.run_cmd("review.decision.take", key=K7)["error"])
        out = self.run_cmd("review.decision.take", key=K7, resume=True)
        self.assertTrue(out["ok"])

    def test_fail_with_a_new_head(self):
        self.decided()
        self.run_cmd("review.decision.take", key=K7)
        self.run_cmd("review.decision.fail", key=K7, why="New commits since the review.", head=sha("c"))
        c = self.w.store.items[K7]
        self.assertEqual((c["state"], c["headMoved"]), ("failed", True))


if __name__ == "__main__":
    unittest.main()
