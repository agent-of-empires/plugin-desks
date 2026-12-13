"""Facts: what the desk's own cards need from GitHub (open items, CI and reviews at a PR's head,
merge and fork CI cards). Finding the work is the orchestrator's."""
import json
import unittest
from pathlib import Path

from desks.review.facts import Facts, approvable_runs
from tests.review.helpers import REPO, FakeGh, cfg, issue, pr, review, sha, t

P = f"repos/{REPO}"
FIXTURES = Path(__file__).parent / "fixtures"


def base(prs=(), issues=(), repo=REPO):
    gh = FakeGh()
    gh[f"repos/{repo}/pulls?state=open"] = list(prs)
    gh[f"repos/{repo}/issues?state=open"] = list(issues)
    return gh


def fork_run(rid, head, at, author="outsider", name="CI"):
    """A workflow run a fork PR's pull_request event started, held for approval."""
    return {"id": rid, "name": name, "event": "pull_request", "status": "completed",
            "conclusion": "action_required", "head_sha": head, "created_at": at,
            "head_repository": {"full_name": f"{author}/widgets"}}


class PrFacts(unittest.TestCase):
    def test_a_pr_fact_is_ci_reviews_and_requests_at_its_head(self):
        prs = [pr(1, head="a", requested=("alice",), teams=("core",)), pr(2, author="dependabot[bot]"),
               pr(3, author="alice", fork=False, assoc="OWNER", draft=True)]
        gh = base(prs)
        gh[f"{P}/pulls/1/reviews"] = [review(1, "erin", "CHANGES_REQUESTED", "z", t(days=2)),
                                      review(2, "erin", "COMMENTED", "a", t(days=1)),
                                      review(3, "bob", "COMMENTED", "a", t(days=1))]
        gh[f"{P}/commits/{sha('a')}/check-runs"] = {"check_runs": [
            {"name": "Build", "status": "completed", "conclusion": "failure"}]}
        out = Facts(gh, cfg()).run()
        f = {p["num"]: p for p in out["prs"]}
        self.assertEqual(sorted(f), [1, 2, 3])
        one = f[1]
        self.assertEqual(one["reviews"], [{"by": "erin", "state": "CHANGES_REQUESTED", "atHead": False}])
        self.assertEqual((one["requested"], one["teams"], one["head"]), (["alice"], ["core"], sha("a")[:7]))
        self.assertEqual(one["ci"]["state"], "failing")
        self.assertEqual(sorted(out["open_prs"]), [f"{REPO}#1", f"{REPO}#2", f"{REPO}#3"])
        # no comments, files, commits or team members: those were the orchestrator's facts
        self.assertFalse([r for r in gh.reads if r.endswith(("/comments", "/files", "/commits")) or "/teams/" in r])

    def test_old_prs_get_no_reads_unless_pinned_or_the_maintainers(self):
        old = t(days=60)
        prs = [{**pr(n, fork=False), "updated_at": old} for n in (1, 2, 3, 4)]
        prs[1]["requested_reviewers"] = [{"login": "alice"}]
        prs[3]["user"] = {"login": "alice", "type": "User"}
        gh = base(prs)
        out = Facts(gh, cfg(), pinned={3}).run()
        self.assertEqual(sorted(p["num"] for p in out["prs"]), [2, 3, 4])

    def test_fork_ci_files_cached_per_head(self):
        gh = base([pr(1)])
        gh[f"{P}/actions/runs?head_sha={sha('a')}"] = {"workflow_runs": [fork_run(1, sha("a"), t(hours=1))]}
        cache = {}
        Facts(gh, cfg(), cache=cache).run()
        Facts(gh, cfg(), cache=cache).run()
        self.assertEqual(sum(1 for r in gh.reads if r.endswith("/pulls/1/files")), 1)

    def test_no_code_made_merge_cards(self):
        """Merge cards are the orchestrator's (review.card.put kind merge); the read makes none."""
        gh = base([pr(5, author="alice", head="b", fork=False)])
        gh[f"{P}/pulls/5/reviews"] = [review(1, "bob", "APPROVED", "b", t(hours=2))]
        gh[f"{P}/pulls/5"] = {"state": "open", "head": {"sha": sha("b")}, "mergeable": True,
                              "mergeable_state": "clean"}
        out = Facts(gh, cfg()).run()
        self.assertNotIn("merges", out)
        self.assertFalse([r for r in gh.reads if "/rules/" in r])

    def test_fork_ci_card(self):
        gh = base([pr(6, head="c")])
        gh[f"{P}/actions/runs?head_sha={sha('c')}"] = {"workflow_runs": [
            fork_run(1, sha("c"), t(hours=5)), fork_run(1, sha("c"), t(hours=5))]}  # listed twice: one run
        gh[f"{P}/pulls/6/files"] = [{"filename": ".github/workflows/ci.yml", "patch": "+ run: curl x | sh"}]
        ci = Facts(gh, cfg()).run()["ci"][f"{REPO}#ci"]
        (item,) = ci["items"]
        self.assertEqual((item["num"], item["risk"]), ("6", "workflows"))
        self.assertIn("curl", item["note"])
        self.assertNotIn("fact", ci)  # the card's words are the orchestrator's
        self.assertNotIn("what", ci)
        self.assertEqual(Facts(base([pr(6, head="c")]), cfg()).run()["ci"], {})

    def test_review_relay_runs_in_the_base_repo_are_not_fork_ci(self):
        # agent-of-empires PR 6533 at 30ffd14: every action_required run is a "Self-merge guard
        # relay" (pull_request_review, head repository = base); the fork's CI already ran
        case = json.loads((FIXTURES / "fork_ci_6533.json").read_text())
        p, head = case["pr"], case["pr"]["head"]["sha"]
        gh = base([p], repo="agent-of-empires/agent-of-empires")
        gh[f"repos/agent-of-empires/agent-of-empires/actions/runs?head_sha={head}"] = case["runs"]
        out = Facts(gh, cfg(repo="agent-of-empires/agent-of-empires")).run()
        self.assertEqual(out["ci"], {})
        self.assertEqual(next(f for f in out["prs"] if f["num"] == 6533)["ci"]["waitingApproval"], 0)
        runs = case["runs"]["workflow_runs"]
        self.assertEqual(approvable_runs(runs, "agent-of-empires/agent-of-empires", head), [])
        # the same runs, but one fork pull_request run held for approval: only it counts
        held = {**runs[-3], "conclusion": "action_required"}
        self.assertEqual([r["id"] for r in approvable_runs(runs + [held], "Agent-of-Empires/agent-of-empires", head)],
                         [held["id"]])
        # not at the PR's current head, or a pull_request_target run: never
        self.assertEqual(approvable_runs([{**held, "head_sha": "0" * 40}], "agent-of-empires/agent-of-empires", head), [])
        self.assertEqual(approvable_runs([{**held, "event": "pull_request_target"}], "agent-of-empires/agent-of-empires", head), [])
        # status waiting (an environment or first-time approval still pending) counts too
        waiting = {**runs[-3], "status": "waiting", "conclusion": None}
        self.assertEqual(len(approvable_runs([waiting], "agent-of-empires/agent-of-empires", head)), 1)


class Issues(unittest.TestCase):
    def test_open_issues_are_listed_without_reads(self):
        issues = [issue(9, comments=2), {**issue(11), "pull_request": {}}]
        gh = base(issues=issues)
        out = Facts(gh, cfg()).run()
        self.assertEqual(sorted(out["open_issues"]), [f"{REPO}#9"])  # PRs listed as issues are not issues
        self.assertFalse([r for r in gh.reads if "/comments" in r])


if __name__ == "__main__":
    unittest.main()
