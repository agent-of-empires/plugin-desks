"""The GitHub watch on an item's PR: conditional reads (a 304 costs nothing), a baseline on the first
read, one github event per item for what is new, the maintainer's own posts left out, the quota
floor, and no more reads once the PR merged or closed."""
import hashlib
import json
import re
import unittest
from pathlib import Path
from unittest import mock

from desk_core import look, picture, view, watch
from desk_core.gh import Gh, GhError
from desk_core.orchestrator import empty_state
from desk_core.state import build
from desk_core.times import ts
from tests.base import Case
from tests.helpers import REPO

P = f"repos/{REPO}"


class WatchGh:
    """GitHub as the watch reads it: routes by path, an etag per body, 304 when it matches."""

    def __init__(self):
        self.routes = {}
        self.reads = []  # (path, 200 | 304)
        self.rate = {}
        self.fail = set()
        self.queries = 0
        self.merge = {}  # PR number -> fields of its GraphQL answer
        self.mine = []  # the maintainer's open PRs, as a search gives them

    def get(self, path):
        return {"login": "alice"} if path == "user" else None

    def read_rate(self):
        return self.rate

    def get_cached(self, path, etag=None):
        if path in self.fail:
            raise GhError("HTTP 502", 502)
        body = self.routes.get(path, [] if not path.endswith("/pulls/12") else {})
        tag = '"' + hashlib.sha1(json.dumps(body, sort_keys=True).encode()).hexdigest() + '"'
        if etag == tag:
            self.reads.append((path, 304))
            return 304, None, tag
        self.reads.append((path, 200))
        return 200, body, tag


    def graphql(self, query):
        """The checks of the PR's head from its check-runs route, and what `merge` says of it."""
        self.queries += 1
        if "graphql" in self.fail:
            raise GhError("HTTP 504", 504)
        if "{search(" in query:
            return {"search": {"nodes": [{"number": n, "title": f"PR {n}", "repository": {"nameWithOwner": r}} for r, n in self.mine]}}
        out = {}
        for alias, owner, name, n in re.findall(r'(p\d+):repository\(owner:"(.*?)",name:"(.*?)"\)\{pullRequest\(number:(\d+)', query):
            head = self.routes.get(f"repos/{owner}/{name}/pulls/{n}", pr())["head"]["sha"]
            runs = self.routes.get(f"repos/{owner}/{name}/commits/{head}/check-runs?per_page=100") or {}
            commit = {"checkSuites": {"nodes": runs.get("suites") or []},
                      "statusCheckRollup": {"contexts": {"nodes": runs.get("check_runs") or []}}}
            out[alias] = {"pullRequest": {"headRefOid": head, "mergeable": "MERGEABLE", "mergeStateStatus": "CLEAN", "reviewThreads": {"totalCount": 0, "nodes": []},
                                          "commits": {"nodes": [{"commit": commit}]}, **self.merge.get(int(n), {})}}
        return out


def pr(state="open", head="h1", merged=False):
    return {"state": state, "merged_at": "2026-12-14T10:00:00Z" if merged else None, "head": {"sha": head},
            "html_url": f"https://github.com/{REPO}/pull/12", **({"merged_by": {"login": "bob"}} if merged else {})}


def review(i, by, state, body="", commit="", at="", bot=False):
    user = {"login": by}
    if bot or str(by).endswith("[bot]"):
        user["type"] = "Bot"
    out = {"id": i, "user": user, "state": state, "body": body,
           "html_url": f"https://github.com/{REPO}/pull/12#pullrequestreview-{i}"}
    if commit:
        out["commit_id"] = commit
    if at:
        out["submitted_at"] = at
    return out


def comment(i, by, body, bot=False, **kw):
    user = {"login": by}
    if bot or str(by).endswith("[bot]"):
        user["type"] = "Bot"
    return {"id": i, "user": user, "body": body, "html_url": f"https://github.com/{REPO}/pull/12#c{i}", **kw}


def check(name, status, conclusion=None, at="2026-12-15T17:01:00Z", required=False, workflow="CI", event="pull_request"):
    """One of statusCheckRollup's contexts, as GraphQL gives it."""
    return {"__typename": "CheckRun", "name": name, "status": status.upper(), "conclusion": conclusion and conclusion.upper(),
            "startedAt": at, "isRequired": required, "checkSuite": {"workflowRun": {"event": event, "workflow": {"name": workflow}}}}


def checks(*runs):
    return {"check_runs": [check(*r) for r in runs]}


def rules(*names):
    """The base branch's rules: these checks are required."""
    return {"rules": {"nodes": [{"parameters": {}}, {"parameters": {"requiredStatusChecks": [{"context": n} for n in names]}}]}}


class Watched(Case):
    """w1 follows PR 12, read when the test says."""

    def setUp(self):
        super().setUp()
        self.gh = self.w.host.gh = WatchGh()
        self.gh.routes = {f"{P}/pulls/12": pr(), f"{P}/pulls/12/reviews?per_page=100": [review(1, "carol", "COMMENTED")],
                          f"{P}/pulls/12/comments?per_page=100&sort=created&direction=desc": [comment(5, "carol", "old")],
                          f"{P}/issues/12/comments?per_page=100": [],
                          f"{P}/commits/h1/check-runs?per_page=100": checks(("test", "in_progress", None))}
        self.started()
        self.run_("item.put", key="w1", pr=12)
        self.w.orch.take()
        self.clock = 1000.0

    def poll(self, advance=watch.WATCH_EVERY):
        self.clock += advance
        with mock.patch("desk_core.watch.time.time", return_value=self.clock):
            watch.tick(self.w)
        evs = [e for e in self.w.orch.take()["events"] if e["type"] == "github"]
        return evs


class Watch(Watched):
    def test_the_first_read_is_a_baseline_and_a_quiet_pr_costs_only_304s(self):
        self.assertEqual(self.poll(), [])
        self.assertEqual(self.item()["watch"]["ci"], "pending")
        self.gh.reads.clear()
        self.assertEqual(self.poll(), [])
        self.assertEqual({s for _, s in self.gh.reads}, {304})
        self.assertEqual(len(self.gh.reads), 4)
        self.gh.reads.clear()
        self.assertEqual(self.poll(advance=10), [])  # not due yet
        self.assertEqual(self.gh.reads, [])

    def test_since_when_no_check_runs_whatever_the_word_says(self):
        runs, still = f"{P}/commits/h1/check-runs?per_page=100", []
        for rows in ((("test", "completed", "failure"), ("slow", "in_progress", None)), (("test", "completed", "failure"), ("slow", "completed", "success")),
                     (("test", "completed", "success"), ("slow", "completed", "success")), (("test", "in_progress", None),)):
            self.gh.routes[runs] = checks(*rows)
            self.poll()
            still.append(self.item()["watch"]["ciStill"])
        self.assertEqual(still, ["", (ended := still[1]), ended, ""])
        self.assertTrue(ended)

    def test_new_reviews_comments_and_a_ci_failure_are_one_event_that_wakes_at_once(self):
        self.poll()
        r = self.gh.routes
        r[f"{P}/pulls/12/reviews?per_page=100"] = [review(1, "carol", "COMMENTED"), review(2, "carol", "CHANGES_REQUESTED", "Please rename it."),
                                                   review(3, "alice", "COMMENTED")]
        r[f"{P}/pulls/12/comments?per_page=100&sort=created&direction=desc"] = [
            comment(7, "alice", "my own reply", in_reply_to_id=6), comment(6, "carol", "Rename this.", path="src/a.py", line=10),
            comment(5, "carol", "old")]
        r[f"{P}/issues/12/comments?per_page=100"] = [comment(9, "dave", "Any update?")]
        r[f"{P}/commits/h1/check-runs?per_page=100"] = checks(("test", "completed", "failure"), ("lint", "completed", "success"))
        (ev,) = self.poll()
        self.assertEqual((ev["key"], ev["repo"], ev["pr"], ev["session"]), ("w1", REPO, 12, "S1"))
        self.assertEqual([(x["what"], x.get("by"), x.get("state")) for x in ev["new"]], [
            ("ci", None, "failure"), ("review", "carol", "CHANGES_REQUESTED"), ("review_comment", "carol", None), ("comment", "dave", None)])
        self.assertEqual({k: ev["new"][2][k] for k in ("id", "path", "line", "untrusted")},
                         {"id": 6, "path": "src/a.py", "line": 10, "untrusted": {"text": "Rename this."}})
        self.assertEqual(ev["new"][0]["text"], "test")
        full = build(self.w.store.data, "w1")["focus"]["watch"]
        self.assertEqual({k: full[k] for k in ("pr", "state", "ci", "approved", "changes")},
                         {"pr": 12, "state": "open", "ci": "failure", "approved": 0, "changes": 1})
        self.assertEqual(self.poll(), [])  # nothing new the next time

    def test_urgency_follows_what_is_new(self):
        self.poll()
        self.gh.routes[f"{P}/issues/12/comments?per_page=100"] = [comment(9, "dave", "Nice.")]
        self.clock += watch.WATCH_EVERY
        with mock.patch("desk_core.watch.time.time", return_value=self.clock):
            watch.tick(self.w)
        (e,) = self.w.store.data["orch"]["events"]
        self.assertNotIn("now", e)  # a comment waits for the batch
        self.w.orch.take()
        self.gh.routes[f"{P}/commits/h1/check-runs?per_page=100"] = checks(("test", "completed", "success"))
        self.clock += watch.WATCH_EVERY
        with mock.patch("desk_core.watch.time.time", return_value=self.clock):
            watch.tick(self.w)
        (e,) = self.w.store.data["orch"]["events"]
        self.assertEqual((e["new"][0]["state"], "now" in e), ("success", False))
        self.w.orch.take()
        self.gh.routes[f"{P}/pulls/12"] = pr("closed", merged=True)
        self.clock += watch.WATCH_EVERY
        with mock.patch("desk_core.watch.time.time", return_value=self.clock):
            watch.tick(self.w)
        (e,) = self.w.store.data["orch"]["events"]
        self.assertEqual((e["new"], e.get("now")), ([{"what": "merged", "url": f"https://github.com/{REPO}/pull/12", "by": "bob"}], True))

    def test_a_merged_or_closed_pr_is_read_no_more(self):
        self.poll()
        self.gh.routes[f"{P}/pulls/12"] = pr("closed")
        (ev,) = self.poll()
        self.assertEqual(ev["new"][0]["what"], "closed")
        self.gh.reads.clear()
        self.assertEqual(self.poll(), [])
        self.assertEqual(self.gh.reads, [])

    def test_a_new_head_reads_its_own_checks(self):
        self.poll()
        self.gh.routes[f"{P}/pulls/12"] = pr(head="h2")
        self.gh.routes[f"{P}/commits/h2/check-runs?per_page=100"] = checks(("test", "completed", "success"))
        (ev,) = self.poll()
        self.assertEqual(ev["new"], [{"what": "pushed", "head": "h2"}, {"what": "ci", "state": "success", "head": "h2"}])
        self.assertEqual(self.item()["watch"]["head"], "h2")

    def test_the_same_result_on_a_new_head_is_news(self):
        for head, word in (("h1", "failure"), ("h2", "failure"), ("h3", "success"), ("h4", "success")):
            self.gh.routes[f"{P}/pulls/12"] = pr(head=head)
            self.gh.routes[f"{P}/commits/{head}/check-runs?per_page=100"] = checks(("test", "completed", word))
            got = [x for ev in self.poll() for x in ev["new"] if x["what"] == "ci"]
            self.assertEqual([(x["state"], x["head"]) for x in got], [] if head == "h1" else [(word, head)])

    def card(self, **kw):
        out = self.run_("card.put", key="w1", body="Merge #12?", buttons=["Merge"], **kw)
        self.assertTrue(out["ok"], out)
        return self.item()["card"]

    def test_a_card_is_outdated_once_the_pr_moves_on_and_still_takes_an_answer(self):
        self.poll()
        self.at_head("a" * 40)  # pushed before the card, which the desk has not read yet
        self.card()
        (ev,) = self.poll()
        self.assertEqual(ev["new"], [{"what": "pushed", "head": "a" * 40}])
        self.assertFalse(self.item()["card"].get("outdated"))
        before = self.item()["updatedAt"]
        self.at_head("b" * 40)
        (ev,) = self.poll()
        self.assertEqual(ev["new"], [{"what": "pushed", "head": "b" * 40, "card": 1}])
        self.assertGreater(self.item()["updatedAt"], before)
        self.assertTrue(build(self.w.store.data, "w1")["focus"]["card"]["outdated"])
        self.assertTrue(self.run_("state")["items"][0]["card"]["outdated"])
        self.assertEqual(self.answer(button="Merge"), "")
        (a,) = self.read()["answers"]
        self.assertEqual((a["button"], a["head"], a["outdated"]), ("Merge", "a" * 40, True))

    def test_a_card_says_which_head_it_is_about(self):
        self.at_head("b" * 40)
        self.poll()
        self.assertIn("head: the commit sha", self.run_("card.put", key="w1", body="x", head="main")["error"])
        self.card(head="A" * 8)  # the session reviewed an older head
        self.poll()
        self.assertTrue(self.item()["card"]["outdated"])
        self.card(head="b" * 8)
        self.poll()
        self.assertFalse(self.item()["card"].get("outdated"))

    def test_the_quota_floor_and_pause_stop_the_reads_and_a_low_quota_reads_less_often(self):
        self.gh.rate = {"remaining": 100, "reset": 4e9}
        self.poll()
        self.assertEqual(self.gh.reads, [])
        self.gh.rate = {"remaining": 2000, "reset": 4e9}  # under twice the floor: every 10 minutes
        self.poll()
        self.gh.reads.clear()
        self.poll()
        self.assertEqual(self.gh.reads, [])
        self.poll()
        self.assertTrue(self.gh.reads)
        self.gh.rate = {}
        self.w.store.data["paused"] = "2026-12-14T00:00:00Z"
        self.gh.reads.clear()
        self.poll(advance=3600)
        self.assertEqual(self.gh.reads, [])

    def test_a_failed_read_keeps_what_came_before_it_and_tries_again_next_time(self):
        self.poll()
        self.gh.routes[f"{P}/pulls/12"] = pr("closed")
        self.gh.fail = {f"{P}/pulls/12/reviews?per_page=100"}
        (ev,) = self.poll()
        self.assertEqual(ev["new"][0]["what"], "closed")
        self.gh.fail = {f"{P}/pulls/12"}
        self.run_("item.put", key="w1", pr=13)  # a new PR on the item: a new baseline, and its read fails
        self.gh.fail = {f"{P}/pulls/13"}
        self.assertEqual(self.poll(), [])
        self.assertIn("HTTP 502", self.item()["watch"]["error"])
        self.assertEqual(self.item()["watch"]["pr"], f"{REPO}#13")

    def test_items_without_a_pr_or_ended_are_not_read(self):
        self.run_("item.end", key="w1", **{"as": "dropped", "why": "not needed"})
        self.poll()
        self.assertEqual(self.gh.reads, [])

    def test_the_watch_line_is_on_the_full_item_only(self):
        self.poll()
        p = build(self.w.store.data, "w1")
        self.assertEqual(p["focus"]["watch"]["state"], "open")
        self.assertNotIn("watch", p["items"][0])

    def at_head(self, sha):
        self.gh.routes[f"{P}/pulls/12"] = pr(head=sha)
        self.gh.routes[f"{P}/commits/{sha}/check-runs?per_page=100"] = checks(("test", "in_progress", None))

    def test_a_changes_request_records_the_commit_and_says_nothing_was_pushed(self):
        self.gh.routes[f"{P}/pulls/12/reviews?per_page=100"] = [
            review(2, "robin", "CHANGES_REQUESTED", commit="h1", at="2026-12-14T09:00:00Z")]
        self.assertEqual(self.poll(), [])
        line = watch.line(self.item())
        self.assertEqual(line["next"], "changes requested by robin, nothing pushed since")
        self.assertEqual(line["moves"], [{"by": "robin", "state": "CHANGES_REQUESTED", "at": "2026-12-14T09:00:00Z",
                                          "commit": "h1", "headMoved": False, "youPosted": False}])
        self.gh.reads.clear()
        self.assertEqual(self.poll(), [])
        self.assertEqual({s for _, s in self.gh.reads}, {304})
        self.assertEqual(len(self.gh.reads), 4)
        row = next(i for i in self.run_("state")["items"] if i["key"] == "w1")
        self.assertEqual(row["next"], line["next"])
        self.assertNotIn("moves", row)
        full = self.run_("state", key="w1")["item"]
        self.assertEqual(full["next"], line["next"])
        self.assertEqual(full["watch"]["moves"][0]["commit"], "h1")
        page = build(self.w.store.data, "w1")
        self.assertEqual(page["focus"]["watch"]["next"], line["next"])
        self.assertNotIn("next", page["items"][0])

    def test_a_new_head_says_pushed_since_the_review(self):
        self.gh.routes[f"{P}/pulls/12/reviews?per_page=100"] = [
            review(2, "robin", "CHANGES_REQUESTED", commit="h1", at="2026-12-14T09:00:00Z")]
        self.poll()
        self.at_head("h2")
        self.poll()
        self.assertEqual(watch.line(self.item())["next"], "pushed since robin's review")

    def test_one_reviewer_behind_and_one_caught_up(self):
        self.at_head("h2")
        self.gh.routes[f"{P}/pulls/12/reviews?per_page=100"] = [
            review(2, "robin", "CHANGES_REQUESTED", commit="h1", at="2026-12-14T09:00:00Z"),
            review(3, "sam", "CHANGES_REQUESTED", commit="h2", at="2026-12-14T10:00:00Z")]
        self.assertEqual(self.poll(), [])
        self.assertEqual(watch.line(self.item())["next"],
                         "changes requested by sam, nothing pushed since · pushed since robin's review")

    def test_a_post_by_you_counts_and_a_bots_comment_does_not(self):
        self.gh.routes[f"{P}/pulls/12/reviews?per_page=100"] = [
            review(2, "robin", "CHANGES_REQUESTED", commit="h1", at="2026-12-14T09:00:00Z"),
            review(3, "coderabbit[bot]", "COMMENTED", at="2026-12-14T11:00:00Z", body="nit")]
        self.gh.routes[f"{P}/issues/12/comments?per_page=100"] = [
            comment(9, "coderabbit[bot]", "nit", created_at="2026-12-14T11:00:00Z")]
        self.assertEqual(self.poll(), [])
        self.assertEqual(watch.line(self.item())["next"], "changes requested by robin, nothing pushed since")
        self.gh.routes[f"{P}/issues/12/comments?per_page=100"] = [
            comment(9, "coderabbit[bot]", "nit", created_at="2026-12-14T11:00:00Z"),
            comment(10, "alice", "Pushed the rename.", created_at="2026-12-14T12:00:00Z")]
        self.assertEqual(self.poll(), [])
        self.assertEqual(watch.line(self.item())["next"],
                         "changes requested by robin, nothing pushed since; you posted since")

    def test_a_post_between_two_reviews_is_one_clause_each(self):
        self.gh.routes[f"{P}/pulls/12/reviews?per_page=100"] = [
            review(2, "robin", "CHANGES_REQUESTED", commit="h1", at="2026-12-14T09:00:00Z"),
            review(3, "sam", "CHANGES_REQUESTED", commit="h1", at="2026-12-14T11:00:00Z")]
        self.gh.routes[f"{P}/issues/12/comments?per_page=100"] = [
            comment(9, "alice", "On robin's.", created_at="2026-12-14T10:00:00Z")]
        self.assertEqual(self.poll(), [])
        self.assertEqual(watch.line(self.item())["next"],
                         "changes requested by robin, nothing pushed since; you posted since · "
                         "changes requested by sam, nothing pushed since")

    def test_your_review_after_the_request_counts_and_a_pending_one_does_not(self):
        self.gh.routes[f"{P}/pulls/12/reviews?per_page=100"] = [
            review(2, "robin", "CHANGES_REQUESTED", commit="h1", at="2026-12-14T09:00:00Z"),
            review(3, "alice", "PENDING", at="2026-12-14T10:00:00Z")]
        self.poll()
        self.assertNotIn("you posted since", watch.line(self.item())["next"])
        self.gh.routes[f"{P}/pulls/12/reviews?per_page=100"] = [
            review(2, "robin", "CHANGES_REQUESTED", commit="h1", at="2026-12-14T09:00:00Z"),
            review(4, "alice", "COMMENTED", at="2026-12-14T10:00:00Z", body="Seen.")]
        self.poll()
        self.assertEqual(watch.line(self.item())["next"],
                         "changes requested by robin, nothing pushed since; you posted since")

    def test_a_bots_deciding_review_is_named(self):
        self.gh.routes[f"{P}/pulls/12/reviews?per_page=100"] = [
            review(3, "dependabot", "CHANGES_REQUESTED", commit="h1", at="2026-12-14T09:00:00Z", bot=True)]
        self.assertEqual(self.poll(), [])
        self.assertEqual(watch.line(self.item())["next"], "changes requested by dependabot, nothing pushed since")

    def test_a_dismissal_replaces_a_changes_request_and_a_comment_does_not(self):
        self.gh.routes[f"{P}/pulls/12/reviews?per_page=100"] = [
            review(2, "robin", "CHANGES_REQUESTED", commit="h1", at="2026-12-14T09:00:00Z"),
            review(3, "robin", "COMMENTED", at="2026-12-14T10:00:00Z", body="and also")]
        self.poll()
        self.assertEqual(watch.line(self.item())["next"], "changes requested by robin, nothing pushed since")
        self.gh.routes[f"{P}/pulls/12/reviews?per_page=100"] = [
            review(2, "robin", "CHANGES_REQUESTED", commit="h1", at="2026-12-14T09:00:00Z"),
            review(4, "robin", "DISMISSED", commit="h1", at="2026-12-14T11:00:00Z")]
        self.poll()
        self.assertNotIn("next", watch.line(self.item()))

    def test_a_review_with_no_commit_makes_no_push_claim(self):
        self.gh.routes[f"{P}/pulls/12/reviews?per_page=100"] = [
            review(2, "robin", "CHANGES_REQUESTED", at="2026-12-14T09:00:00Z")]
        self.poll()
        line = watch.line(self.item())
        self.assertEqual(line["next"], "changes requested by robin")
        self.assertNotIn("nothing pushed", line["next"])
        self.assertNotIn("headMoved", line["moves"][0])

    def test_your_own_changes_request_is_followed_like_anyone_elses(self):
        self.gh.routes[f"{P}/pulls/12/reviews?per_page=100"] = [
            review(2, "alice", "CHANGES_REQUESTED", commit="h1", at="2026-12-14T08:00:00Z")]
        self.assertEqual(self.poll(), [])
        line = watch.line(self.item())
        self.assertEqual((line["next"], line["moves"][0]["you"]), ("changes requested by you, nothing pushed since", True))
        self.at_head("h2")
        self.poll()
        self.assertEqual(watch.line(self.item())["next"], "pushed since your review")

    def test_a_comment_past_the_first_hundred_is_told_and_costs_no_quota_after(self):
        path = f"{P}/issues/12/comments?per_page=100"
        old = [comment(100 + i, "bob", f"c{i}", created_at="2026-12-02T00:00:00Z") for i in range(130)]
        self.gh.routes[path], self.gh.routes[path + "&page=2"] = old[:100], old[100:]
        self.assertEqual(self.poll(), [])
        self.gh.routes[path + "&page=2"] = [*old[100:], comment(900, "carol", "The 131st.")]
        (ev,) = self.poll()
        self.assertEqual([(x["by"], x["untrusted"]["text"]) for x in ev["new"]], [("carol", "The 131st.")])
        self.gh.reads.clear()
        self.assertEqual(self.poll(), [])
        self.assertEqual({s for _, s in self.gh.reads}, {304})

    def test_a_dismissal_on_a_full_page_reaches_the_moves(self):
        path = f"{P}/pulls/12/reviews?per_page=100"
        rows = [review(2, "robin", "CHANGES_REQUESTED", commit="h1", at="2026-12-01T00:00:00Z"),
                *(review(3 + i, "dan", "COMMENTED", at="2026-12-02T00:00:00Z") for i in range(99))]
        self.gh.routes[path] = rows
        self.gh.routes[path + "&page=2"] = [review(200, "sam", "CHANGES_REQUESTED", commit="h1", at="2026-12-03T00:00:00Z")]
        self.poll()
        self.assertEqual(watch.line(self.item())["next"], "changes requested by robin and sam, nothing pushed since")
        self.gh.routes[path] = [{**rows[0], "state": "DISMISSED"}, *rows[1:]]
        self.poll()
        self.assertEqual(watch.line(self.item())["next"], "changes requested by sam, nothing pushed since")

    def test_a_review_read_before_a_failing_read_is_not_lost(self):
        self.poll()
        self.gh.routes[f"{P}/pulls/12/reviews?per_page=100"] = [review(2, "carol", "CHANGES_REQUESTED")]
        self.gh.fail = {f"{P}/pulls/12/comments?per_page=100&sort=created&direction=desc"}
        (ev,) = self.poll()
        self.assertEqual(ev["new"][0]["state"], "CHANGES_REQUESTED")

    def test_a_first_read_that_fails_half_way_leaves_the_rest_a_baseline(self):
        self.gh.fail = {f"{P}/issues/12/comments?per_page=100"}
        self.gh.routes[f"{P}/issues/12/comments?per_page=100"] = [comment(9, "dave", "From last week.")]
        self.assertEqual(self.poll(), [])
        self.gh.fail = set()
        self.assertEqual(self.poll(), [])

    def test_the_phrase_names_up_to_three_and_splits_a_mixed_post(self):
        def row(by, moved, posted=False):
            return {"by": by, "state": "CHANGES_REQUESTED", "commit": "c", "headMoved": moved, "youPosted": posted}

        self.assertEqual(watch.phrase([row("robin", False, True), row("sam", False, True)]),
                         "changes requested by robin and sam, nothing pushed since; you posted since")
        self.assertEqual(watch.phrase([row(n, False) for n in ("a", "b", "c", "d")]),
                         "changes requested by a, b, c and 1 more, nothing pushed since")
        self.assertEqual(watch.phrase([row("robin", True), row("sam", True)]),
                         "pushed since robin and sam's reviews")
        self.assertEqual(watch.phrase([row("robin", True, True), row("sam", True, False)]),
                         "pushed since robin's review; you posted since · pushed since sam's review")
        self.assertEqual(watch.phrase([{"by": "robin", "state": "CHANGES_REQUESTED", "youPosted": True}]),
                         "changes requested by robin; you posted since")
        self.assertEqual(watch.phrase([{"by": "robin", "state": "APPROVED"}]), "")


def thread(i, *said, resolved=False):
    """A review thread: (login, when) of each comment."""
    return {"isResolved": resolved, "path": "a.py", "line": 3, "comments": {"nodes": [
        {"databaseId": i + k, "createdAt": at, "author": {"login": by, "__typename": "Bot" if by == "robot" else "User"}}
        for k, (by, at) in enumerate(said)]}}


class Findings(Watched):
    """What reviewers said on the maintainer's own PR, open until it is answered."""

    def setUp(self):
        super().setUp()
        self.gh.routes[f"{P}/pulls/12"] = {**pr(), "user": {"login": "alice"}}

    def said(self, reviews=(), threads=(), asked=(), posts=()):
        self.gh.routes[f"{P}/pulls/12/reviews?per_page=100"] = list(reviews)
        self.gh.routes[f"{P}/issues/12/comments?per_page=100"] = [comment(50 + i, "alice", "Done.", created_at=at) for i, at in enumerate(posts)]
        self.gh.merge = {12: {"reviewThreads": {"totalCount": len(threads), "nodes": list(threads)},
                              "reviewRequests": {"nodes": [None, *({"requestedReviewer": {"login": a}} for a in asked)]}}}
        return [x for ev in self.poll() for x in ev["new"]]

    def open(self):
        return [f["id"] for f in self.run_("state", key="w1")["item"].get("findings", [])]

    def test_a_thread_is_settled_also_when_no_review_was_ever_read(self):
        self.gh.fail = {f"{P}/pulls/12/reviews?per_page=100"}
        self.said(threads=[thread(60, ("carol", "2026-12-14T09:00:00Z"))])
        self.assertTrue(self.run_("item.put", key="w1", settled=["c60"])["ok"])
        self.assertEqual(self.open(), [])

    def test_a_thread_is_open_until_the_maintainer_answers_or_it_is_resolved(self):
        a, b, c = ("carol", "2026-12-14T09:00:00Z"), ("alice", "2026-12-14T10:00:00Z"), ("carol", "2026-12-14T11:00:00Z")
        bot = ("robot", "2026-12-14T11:00:00Z")
        for said, resolved, waits in (((a,), False, True), ((a, b), False, False), ((a, b, c), False, True), ((a, b, bot), False, False),
                                      ((bot,), False, True), ((a,), True, False), ((b,), False, False)):
            self.said(threads=[thread(60, *said, resolved=resolved)])
            self.assertEqual(self.open(), ["c60"] if waits else [], (said, resolved))
        self.said(threads=[thread(60, a)])
        self.assertIn("1 thread to answer (carol)", watch.line(self.item())["next"])
        self.assertTrue(self.run_("item.put", key="w1", settled=["c60"])["ok"])
        self.said(threads=[thread(60, a)])
        self.assertEqual(self.open(), [])
        self.said(threads=[thread(60, a, c)])
        self.assertEqual(self.open(), ["c60"], "a later comment opens it again")

    def test_a_reviews_text_is_open_until_settled_or_approved_whatever_is_posted(self):
        old = review(2, "dan", "COMMENTED", "Looks odd.", commit="h1", at="2026-12-13T09:00:00Z")
        self.said([old], posts=["2026-12-13T10:00:00Z"])
        self.assertEqual(self.open(), [], "answered before the desk followed it")
        bot = review(3, "robot[bot]", "COMMENTED", "<!-- v1 --><b>Two points</b> outside the diff.", commit="h1", at="2026-12-14T09:00:00Z")
        carol = review(4, "carol", "CHANGES_REQUESTED", "1. Name it. 2. Test it.", commit="h1", at="2026-12-14T09:30:00Z")
        self.said([old, bot, carol], posts=["2026-12-13T10:00:00Z", "2026-12-14T10:00:00Z"])
        self.assertEqual(self.open(), ["r3", "r4"])
        self.assertIn("2 reviews to answer (robot and carol)", watch.line(self.item())["next"])
        self.assertEqual(self.run_("state", key="w1")["item"]["findings"][0]["untrusted"], {"text": "Two points outside the diff."})
        self.assertIn("no open finding r9; open: r3, r4", self.run_("item.put", key="w1", note="x", settled=["r3", "r9"])["error"])
        self.assertTrue(self.run_("item.put", key="w1", settled=["r3"])["ok"])
        self.said([old, bot, carol, review(5, "carol", "APPROVED", commit="h1", at="2026-12-14T11:00:00Z")])
        self.assertEqual(self.open(), [])

    def test_a_reviewer_with_every_point_answered_and_not_asked_again_is_named_once(self):
        carol = review(4, "carol", "CHANGES_REQUESTED", "Name it.", commit="h1", at="2026-12-14T09:30:00Z")
        post = ["2026-12-14T10:00:00Z"]
        self.said()
        self.said([carol], posts=post)
        self.assertNotIn("not asked to", watch.line(self.item())["next"], "her point is still open")
        self.run_("item.put", key="w1", settled=["r4"])
        self.assertEqual(self.said([carol], posts=post), [{"what": "not_asked_again", "by": "carol"}])
        self.assertEqual(self.said([carol], posts=post), [])
        self.assertIn("answered, not asked to look again: carol", watch.line(self.item())["next"])
        self.said([carol], posts=post, asked=["carol"])
        self.assertNotIn("not asked to", watch.line(self.item())["next"])

    def test_someone_elses_pr_keeps_no_findings(self):
        self.gh.routes[f"{P}/pulls/12"] = {**pr(), "user": {"login": "bob"}}
        self.said([review(4, "carol", "CHANGES_REQUESTED", "Name it.", at="2026-12-14T09:30:00Z")], [thread(60, ("carol", "2026-12-14T09:00:00Z"))])
        self.assertEqual(self.open(), [])


class OtherPrs(Watched):
    def setUp(self):
        super().setUp()
        self.gh.routes[f"{P}/pulls/13"] = {**pr(head="k1"), "user": {"login": "alice"}}
        self.run_("item.put", key="w1", otherPrs=[12, "#13"])

    def test_every_pr_of_an_item_is_read_and_tells_its_own_news(self):
        self.assertEqual(self.poll(), [])
        self.assertEqual(watch.line(self.item())["next"], "also PR #13: open")
        self.gh.routes[f"{P}/commits/k1/check-runs?per_page=100"] = checks(("test", "completed", "failure"))
        self.gh.routes[f"{P}/pulls/12"] = pr("closed", merged=True)
        self.assertEqual([(e["pr"], e["new"][0]["what"]) for e in self.poll()], [(12, "merged"), (13, "ci")])
        self.gh.routes[f"{P}/pulls/13"] = pr("closed", head="k1")
        self.assertEqual([(e["pr"], e["new"][0]["what"]) for e in self.poll()], [(13, "closed")], "the others are read after its own merged")
        self.assertEqual(self.item()["watch"]["pr"], f"{REPO}#12")  # where a version with one PR an item finds it
        self.run_("item.put", key="w1", otherPrs=[])
        self.assertEqual(watch.line(self.item())["state"], "merged")
        self.assertNotIn("next", watch.line(self.item()))

    def test_a_card_about_another_pr_follows_that_prs_head(self):
        self.gh.routes[f"{P}/pulls/13"] = pr(head="c" * 40)
        self.run_("card.put", key="w1", body="Merge #13?", buttons=["Merge"], head="c" * 40)
        self.poll()
        self.assertFalse(self.item()["card"].get("outdated"))
        self.gh.routes[f"{P}/pulls/13"] = pr(head="d" * 40)
        self.poll()
        self.assertTrue(self.item()["card"]["outdated"])

    def test_a_card_waits_for_the_pr_it_may_be_about_and_moves_with_that_one_only(self):
        self.poll()
        now = ts(self.w.iso_now()).timestamp()
        self.gh.routes[f"{P}/pulls/13"] = pr(head="c" * 40)  # not read yet
        self.run_("card.put", key="w1", body="Merge #13?", buttons=["Merge"], head="c" * 40)
        self.item()["watch"]["t"] = 0
        self.item()["watches"][f"{REPO}#13"]["t"] = self.clock = now - 100
        self.poll(advance=0)
        self.assertEqual(self.item()["watch"]["t"], self.clock)
        self.assertFalse(self.item()["card"].get("outdated"))
        self.poll()
        self.run_("card.put", key="w1", body="Merge #13?", buttons=["Merge"], head="c" * 40)
        self.assertEqual(self.item()["card"]["headOf"], f"{REPO}#13")

    def test_another_pr_made_the_items_own_keeps_what_is_known_of_it(self):
        self.poll()
        self.item()["watches"][f"{REPO}#13"]["t"] += 1  # so that #12 is read first
        self.run_("item.put", key="w1", pr=13, otherPrs=[12])
        self.gh.routes[f"{P}/commits/k1/check-runs?per_page=100"] = checks(("test", "completed", "failure"))
        self.assertEqual([(e["pr"], e["new"][0]["what"]) for e in self.poll(advance=watch.WATCH_EVERY + 1)], [(13, "ci")])
        self.assertEqual((self.item()["watch"]["pr"], list(self.item()["watches"])), (f"{REPO}#13", [f"{REPO}#12"]))

    def test_prs_take_numbers_references_and_links(self):
        self.run_("item.put", key="w1", otherPrs=["#14", "acme/other#2", f"https://github.com/{REPO}/pull/15"])
        self.assertEqual(watch.follows(self.item()), [(REPO, 12), (REPO, 14), ("acme/other", 2), (REPO, 15)])
        self.assertIn("is not a number", self.run_("item.put", key="w1", otherPrs=["main"])["error"])

    def test_a_pr_that_cannot_be_read_is_shown_and_told_once(self):
        self.poll()
        path = f"{P}/pulls/13"
        self.gh.fail = {path}
        self.assertEqual(self.poll(), [], "a read may fail once")
        self.assertIn("last read failed: HTTP 502", watch.line(self.item())["next"])
        self.assertEqual([e["new"] for e in self.poll()], [[{"what": "unread", "text": "HTTP 502"}]])
        self.assertEqual(self.poll(), [])
        self.gh.fail = set()
        self.poll()
        self.assertNotIn("failed", watch.line(self.item())["next"])
        with mock.patch.object(self.gh, "get_cached", side_effect=GhError("gh: Not Found (HTTP 404)", 404)):
            self.run_("item.put", key="w1", pr=99, otherPrs=[])
            self.assertEqual([e["new"][0]["what"] for e in self.poll()], ["unread"], "nothing is there: told at once")
        self.assertEqual(watch.line(self.item())["state"], "not read yet")


A, B = "a" * 40, "b" * 40


class Approvals(Watched):
    """An approval belongs to a PR, a head and a method; the desk says when it can merge, and merges nothing."""

    def setUp(self):
        super().setUp()
        self.head(A, "success")
        self.poll()
        self.run_("card.put", key="w1", body="Merge #12?", buttons=["Merge"])
        self.answer(button="Merge")
        self.read()

    def head(self, sha, ci=None, by="alice"):
        self.gh.routes[f"{P}/pulls/12"] = {**pr(head=sha), "user": {"login": by}}
        self.gh.routes[f"{P}/commits/{sha}/check-runs?per_page=100"] = checks(("test", "completed" if ci else "in_progress", ci))

    def told(self):
        self.clock += watch.WATCH_EVERY
        with mock.patch("desk_core.watch.time.time", return_value=self.clock):
            watch.tick(self.w)
        return [e for e in self.w.orch.take()["events"] if e["type"] in ("ready_to_merge", "approval_outdated")]

    def approve(self, **kw):
        return self.run_("approval.put", key="w1", **{"head": A, "method": "squash", "card": 1, **kw})

    def test_it_tells_once_that_an_approved_pr_can_merge_and_why_it_cannot(self):
        self.gh.merge = {12: {"mergeStateStatus": "BLOCKED"}}
        self.assertTrue(self.approve()["ok"])
        self.assertEqual(self.told(), [])
        self.assertIn("approved (squash) at aaaaaaa, waits for a review or a branch rule", watch.line(self.item())["next"])
        self.gh.merge = {}
        (ev,) = self.told()
        self.assertEqual((ev["type"], ev["run"]), ("ready_to_merge", f"gh pr merge 12 -R {REPO} --squash --match-head-commit {A}"))
        self.assertEqual(self.told(), [])
        self.assertIn("ready to merge", watch.line(self.item())["next"])
        self.gh.routes[f"{P}/pulls/12"] = {**pr("closed", merged=True, head=A), "user": {"login": "alice"}}
        self.told()
        self.assertFalse(self.item()["approvals"])

    def test_an_admin_merge_passes_a_missing_review_but_no_check_conflict_or_finding(self):
        self.approve(admin=True)
        blocked = {"mergeStateStatus": "BLOCKED"}
        carol = thread(60, ("carol", "2026-12-14T09:00:00Z"))
        for ci, merge, ready in ((None, {}, False), ("failure", {}, False), ("success", {"mergeable": "CONFLICTING"}, False),
                                 ("success", {"reviewThreads": {"totalCount": 1, "nodes": [carol]}}, False), ("success", {}, True)):
            self.head(A, ci)
            self.gh.merge = {12: {"reviewThreads": {"nodes": []}, **blocked, **merge}}
            self.assertEqual([e["run"].endswith(f"--squash --admin --match-head-commit {A}") for e in self.told()], [True] * ready, (ci, merge))

    def test_a_new_commit_needs_a_decision_and_a_kept_approval_says_so(self):
        self.approve()
        self.told()
        self.head(B, "success")
        (ev,) = self.told()
        self.assertEqual((ev["type"], ev["head"], ev["newHead"], ev["own"]), ("approval_outdated", A, B, True))
        self.assertEqual(self.told(), [])
        self.assertIn("bbbbbbb is new and needs a decision", watch.line(self.item())["next"])
        self.assertTrue(self.run_("approval.put", key="w1", head=B, keep="a typo in a comment")["ok"])
        self.assertIn("kept over 1 later change: a typo in a comment", watch.line(self.item())["next"])
        self.assertIn("Approval of #12 kept for bbbbbbb (was aaaaaaa): a typo in a comment", self.item()["feed"][-1]["text"])
        self.assertEqual([e["head"] for e in self.told()], [B])

    def waits_for(self):
        return self.run_("state", key="w1")["item"]["approvals"][0].get("waitsFor")

    def test_one_kept_or_given_for_a_commit_not_read_yet_waits_for_the_read_and_is_told(self):
        self.approve()
        self.assertEqual(len(self.told()), 1)
        self.head(B, "success")
        kept = self.run_("approval.put", key="w1", head=B, keep="rebased")["approval"]
        self.assertEqual((kept["ready"], kept.get("newHead"), kept["waitsFor"]), (False, None, ["the desk to read that commit"]))
        self.assertNotIn("needs a decision", watch.line(self.item())["next"])
        self.assertEqual([(e["type"], e["head"]) for e in self.told()], [("ready_to_merge", B)])

    def test_nothing_unread_or_undecided_is_ready(self):
        self.approve(admin=True)
        mine = thread(60, ("carol", "2026-12-14T09:00:00Z"), ("alice", "2026-12-14T10:00:00Z"))
        mine["comments"]["nodes"][1]["state"] = "PENDING"
        for merge, why in (({"reviewThreads": {"totalCount": 130, "nodes": [thread(60, ("alice", "2026-12-14T09:00:00Z"))]}}, "review threads the desk could not read"),
                           ({"mergeStateStatus": "DIRTY", "mergeable": "UNKNOWN"}, "a conflict with its base branch"),
                           ({"isDraft": True, "mergeStateStatus": "BLOCKED"}, "its draft mark to go"),
                           ({"reviewThreads": {"totalCount": 1, "nodes": [mine]}}, "review findings to answer")):
            self.gh.merge = {12: merge}
            self.assertEqual((self.told(), self.waits_for()), ([], [why]))
        self.gh.merge = {}
        self.assertEqual(len(self.told()), 1)

    def test_no_checks_count_once_none_began_for_ten_minutes(self):
        self.head(B)
        self.gh.routes[f"{P}/commits/{B}/check-runs?per_page=100"] = {}
        self.approve(head=B)
        self.assertEqual((self.told(), self.waits_for()), ([], ["checks, if any begin"]))
        self.assertEqual([len(self.told()) for _ in range(3)], [0, 1, 0])

    def test_a_pr_read_before_the_login_was_known_is_read_again_as_theirs(self):
        self.w.cfg["maintainer"] = ""
        self.item().pop("watch")
        self.gh.merge = {12: {"reviewThreads": {"totalCount": 1, "nodes": [thread(60, ("carol", "2026-12-14T09:00:00Z"))]}}}
        self.gh.routes[f"{P}/pulls/12/reviews?per_page=100"] = [review(4, "carol", "COMMENTED", "Name it.", at="2026-12-14T09:30:00Z")]
        self.approve()
        self.assertEqual((self.told(), self.waits_for()), ([], ["the desk to learn the maintainer's GitHub login"]))
        self.w.cfg["maintainer"] = "alice"
        self.assertEqual((self.told(), self.waits_for()), ([], ["review findings to answer"]))
        self.assertEqual([f["id"] for f in watch.findings(self.item()["watch"])], ["c60", "r4"])

    def test_a_pr_closed_and_opened_again_keeps_its_approval(self):
        self.approve()
        self.told()
        self.gh.routes[f"{P}/pulls/12"] = {**pr("closed", head=A), "user": {"login": "alice"}}
        self.assertEqual(self.told(), [])
        self.head(A, "success")
        self.assertEqual([e["type"] for _ in range(4) for e in self.told()], ["ready_to_merge"])

    def test_an_item_that_ended_during_the_read_is_told_nothing(self):
        self.approve()
        graphql = self.gh.graphql

        def ends(query):  # the lock is free while GitHub answers
            self.run_("item.end", key="w1", why="Not wanted.", **{"as": "dropped"})
            return graphql(query)
        self.gh.graphql = ends
        self.assertEqual(self.told(), [])

    def test_github_working_it_out_again_is_no_news(self):
        self.approve()
        out = []
        for unknown in (False, True, False, True, False):
            self.gh.merge = {12: {"mergeStateStatus": "UNKNOWN", "mergeable": "UNKNOWN"}} if unknown else {}
            out.append(len(self.told()))
        self.assertEqual(out, [1, 0, 0, 0, 0])

    def test_what_is_told_once_is_never_dropped_to_make_room(self):
        once = ["ready_to_merge", "approval_outdated", "due", "wait_old", "line_ask", "line_turn", "line_idle", "line_over_time"]
        for kind in [*once, *["session_file"] * 60]:
            self.w.event({"type": kind})
        self.assertEqual([e["type"] for e in self.w.store.data["orch"]["events"]][:len(once)], once)
        for _ in range(60):
            for kind in once:
                self.w.event({"type": kind, "key": "w1", "pr": f"{REPO}#12", "session": "S1"})
        self.assertEqual(sum(e["type"] in once for e in self.w.orch.take()["events"]), 2 * len(once), "one for each thing they are about")

    def test_a_pr_opened_again_with_another_head_has_its_ten_minutes(self):
        self.gh.routes[f"{P}/commits/{A}/check-runs?per_page=100"] = {}
        self.told(), self.told()
        for state, head in (("closed", A), ("closed", B)):
            self.gh.routes[f"{P}/pulls/12"] = {**pr(state, head=head), "user": {"login": "alice"}}
            self.clock += watch.CLOSED_EVERY
            self.told()
        self.head(B)
        self.gh.routes[f"{P}/commits/{B}/check-runs?per_page=100"] = {}
        self.clock += watch.CLOSED_EVERY
        self.told()
        self.approve(head=B)
        self.assertEqual((self.told(), self.waits_for()), ([], ["checks, if any begin"]))

    def test_an_approval_given_while_the_pictures_are_read_waits_too(self):
        self.approve()
        self.told()
        graphql = self.gh.graphql

        def slow(query):  # the PR's head is read after this
            self.gh.graphql = graphql
            self.run_("approval.put", key="w1", head=B, keep="rebased")
            return graphql(query)
        self.gh.graphql = slow
        self.assertEqual((self.told(), self.waits_for()), ([], ["the desk to read that commit"]))

    def test_an_approval_given_during_a_read_waits_for_the_next(self):
        self.approve()
        self.told()
        cached = self.gh.get_cached

        def slow(path, etag=None):  # the lock is free while GitHub answers
            if "/comments" in path:
                self.gh.get_cached = cached
                self.head(B, "success")
                self.run_("approval.put", key="w1", head=B, keep="rebased")
            return cached(path, etag)
        self.gh.get_cached = slow
        self.assertEqual((self.told(), self.waits_for()), ([], ["the desk to read that commit"]))
        self.assertEqual([(e["type"], e["head"]) for e in self.told()], [("ready_to_merge", B)])

    def test_what_is_no_approval_is_refused(self):
        self.head(A, "success", by="bob")
        self.told()
        for kw, why in (({"card": 2}, "answered no card 2"), ({"card": None}, 'send "card"'), ({"head": "aaaaaaa"}, "all 40"),
                        ({"method": "admin"}, "method: squash"), ({"pr": 13}, "is not on w1"), ({"drop": True}, "has no approval")):
            self.assertIn(why, self.approve(**kw)["error"])
        self.approve()
        self.assertIn("only on the maintainer's own PR", self.run_("approval.put", key="w1", head=B, keep="x")["error"])
        self.assertTrue(self.run_("approval.put", key="w1", drop=True)["ok"])
        self.assertNotIn("approvals", self.run_("state")["items"][0])


class LoosePrs(Watched):
    def test_an_open_pr_no_live_item_names_is_told_once_and_listed(self):
        def told():
            look.read_loose(self.w)
            return [x["num"] for e in self.w.orch.take()["events"] if e["type"] == "loose_prs" for x in e["items"]]
        self.gh.mine = [(REPO, 12), (REPO, 13), ("someone/else", 4)]
        self.poll()
        self.assertEqual(told() + told(), [], "a desk that follows none of the maintainer's PRs does not look")
        self.gh.routes[f"{P}/pulls/12"] = {**pr(), "user": {"login": "alice"}}
        self.poll()
        self.assertEqual([told(), told(), told()], [[], [13], []])
        self.assertEqual([x["num"] for x in self.run_("state")["loosePrs"]], [13])
        self.assertEqual([x["num"] for x in self.w.payload(60_000)["ctx"]["loose"]["rows"]], [13])
        self.assertEqual([r["open"]["url"] for r in view.loose([self.w])[0]["rows"]], [f"https://github.com/{REPO}/pull/13"])
        self.run_("item.put", key="w1", otherPrs=[13])
        self.assertNotIn("loosePrs", self.run_("state"))
        self.assertNotIn("loose", self.w.payload(60_000)["ctx"])
        self.run_("item.end", key="w1", **{"as": "done", "why": "merged"})
        self.assertEqual([x["num"] for x in self.run_("state")["loosePrs"]], [12, 13], "its item ended before it did")


class Quotes(Watched):
    def test_a_drafted_reply_quotes_the_comment_it_answers_until_the_page_needs_the_room(self):
        self.poll()  # the baseline reads comment 5: old, no news, but it can be answered
        self.gh.routes[f"{P}/pulls/12/comments?per_page=100&sort=created&direction=desc"] = [
            comment(7, "alice", "my own reply", in_reply_to_id=5), comment(6, "carol", "Why a cache? " * 40, path="a.py", line=3),
            comment(5, "carol", "old")]
        self.poll()
        self.poll()  # all 304s now: what was read stays
        self.write_file("replies", [{"pr": 12, "in_reply_to": 5, "body": "Fixed."}, {"pr": 12, "comment": 6, "body": "It saves reads."},
                                    {"pr": 12, "comment": 7, "body": "Mine."}])
        self.assertTrue(self.run_("card.put", key="w1", body="Post these?", buttons=["Post all"], replies=True, session="S1").get("ok"))
        rs = build(self.w.store.data, "w1")["focus"]["card"]["replies"]
        self.assertEqual(rs[0]["quote"], {"by": "carol", "text": "old"})
        self.assertEqual((rs[1]["quote"]["by"], len(rs[1]["quote"]["text"])), ("carol", watch.SAID_TEXT))
        self.assertNotIn("quote", rs[2], "nobody quotes the maintainer to themselves")
        small = build(self.w.store.data, "w1", limit=len(json.dumps(build(self.w.store.data, "w1"))) - 100)
        self.assertFalse(any("quote" in r for r in small["focus"]["card"]["replies"]))
        self.assertNotIn("cut", small["focus"]["card"])


class Upgrade(Case):
    """A store 4d2ae318 wrote (its own worker over two watched PRs, last read at 12:15 on 2026-12-15): #12
    has 160 comments in its window, of which it read 100, and the maintainer's own changes request."""

    def setUp(self):
        super().setUp()
        self.gh = self.w.host.gh = WatchGh()
        self.w.store.data.update(json.loads((Path(__file__).parent / "fixtures/build-store-4d2ae31.json").read_text()))
        self.w.store.data["orch"] = {**empty_state(), **self.w.store.data["orch"]}
        self.w.orch = self.w.make_orch()
        self.clock = self.item()["watch"]["t"]
        old = [comment(100 + i, "bob", f"old comment {i}", created_at=f"2026-12-{2 + i // 20:02d}T{i % 20:02d}:00:00Z")
               for i in range(200)]
        self.ic = f"{P}/issues/12/comments?per_page=100"
        self.gh.routes = {
            f"{P}/pulls/12": pr(), f"{P}/pulls/13": pr(head="k1"),
            f"{P}/pulls/12/reviews?per_page=100": [
                review(1, "alice", "CHANGES_REQUESTED", commit="h1", at="2026-12-01T00:00:00Z"),
                review(2, "carol", "CHANGES_REQUESTED", commit="h1", at="2026-12-04T00:00:00Z")],
            self.ic: old[:100], self.ic + "&page=2": old[100:], self.ic + "&page=3": [],
            # on #13 these are from before its watch began, so 4d2ae318 never saw them
            f"{P}/issues/13/comments?per_page=100": old[:30],
            f"{P}/commits/h1/check-runs?per_page=100": checks(("guard", "completed", "success")),
            f"{P}/commits/k1/check-runs?per_page=100": checks(("test", "completed", "success"))}

    poll = Watched.poll

    def news(self, evs):
        return [(ev["key"], x["what"], x.get("by")) for ev in evs for x in ev["new"] if x["what"] in ("comment", "review", "review_comment")]

    def test_an_update_replays_no_old_comment_or_review(self):
        self.assertEqual(self.news(self.poll()), [])
        self.assertEqual(self.news(self.poll()), [])
        self.assertIn("changes requested by you, nothing pushed since", watch.line(self.item())["next"])

    def test_what_came_while_it_was_updated_is_told(self):
        at = "2026-12-15T12:16:00Z"
        self.gh.routes[self.ic + "&page=3"] = [comment(900, "carol", "New.", created_at=at)]
        self.gh.routes[f"{P}/pulls/13/reviews?per_page=100"] = [review(7, "dan", "CHANGES_REQUESTED", commit="k1", at=at)]
        self.assertEqual(sorted(self.news(self.poll())), [("w1", "comment", "carol"), ("w2", "review", "dan")])


    def test_a_push_during_the_update_marks_the_open_card(self):
        self.gh.routes[f"{P}/pulls/12"] = pr(head="h2")
        self.gh.routes[f"{P}/commits/h2/check-runs?per_page=100"] = checks(("test", "completed", "success"))
        (ev,) = self.poll()
        self.assertEqual([x["what"] for x in ev["new"]], ["pushed", "ci"])
        self.assertEqual((self.item()["card"]["head"], self.item()["card"]["outdated"]), ("h1", True))

    def test_only_what_went_wrong_is_news_to_a_desk_that_was_updated(self):
        # #12's word was "failure" for a superseded run; now it passes, which is no news. Its conflict is
        self.gh.merge = {12: {"mergeable": "CONFLICTING"}}
        self.gh.routes[f"{P}/commits/k1/check-runs?per_page=100"] = checks(("test", "completed", "failure"))
        evs = self.poll()
        self.assertEqual([(e["key"], x["what"], x.get("state")) for e in evs for x in e["new"]],
                         [("w1", "conflict", None), ("w2", "ci", "failure")])
        self.assertEqual(self.item()["watch"]["ci"], "success")
        self.assertFalse({"runs", "statuses", "since"} & set(self.item()["watch"]))


class Merge(Watched):
    """What keeps a PR from merging besides its checks and reviews."""

    def what(self, evs):
        return [{k: v for k, v in x.items() if k != "head"} for e in evs for x in e["new"]]

    def test_a_conflict_is_its_own_news_beside_passing_checks(self):
        self.gh.routes[f"{P}/commits/h1/check-runs?per_page=100"] = checks(("test", "completed", "success"))
        self.poll()
        self.gh.merge = {12: {"mergeable": "CONFLICTING", "mergeStateStatus": "DIRTY"}}
        self.assertEqual(self.what(self.poll()), [{"what": "conflict"}])
        line = watch.line(self.item())
        self.assertEqual((line["ci"], line["conflict"], line["next"]), ("success", True, "conflicts with its base branch"))
        self.gh.merge = {12: {"mergeable": "UNKNOWN", "mergeStateStatus": "UNKNOWN"}}  # while GitHub works it out
        self.assertEqual(self.poll(), [])
        self.assertTrue(watch.line(self.item())["conflict"])
        self.gh.merge = {12: {"mergeable": "CONFLICTING"}}
        self.assertEqual(self.poll(), [])
        self.gh.merge = {}
        self.assertEqual(self.poll(), [])
        self.assertNotIn("next", watch.line(self.item()))

    def queue(self, *events, now=False):
        rows = [{"__typename": "RemovedFromMergeQueueEvent", "createdAt": at, "reason": why, "actor": {"login": by}} if at
                else {"__typename": "AddedToMergeQueueEvent"} for at, why, by in events]
        self.gh.merge = {12: {"isInMergeQueue": now, "timelineItems": {"nodes": rows}}}

    def test_leaving_the_merge_queue_is_told_once(self):
        bot, added = "github-merge-queue", (None, None, None)
        self.queue(("2026-12-15T10:00:00Z", "failed_checks", bot))  # before the watch began
        self.assertEqual(self.poll(), [])
        self.queue(added, now=True)
        self.assertEqual(self.poll(), [])
        self.queue(added, ("2026-12-15T15:06:09Z", "merge_conflict", bot))
        self.assertEqual(self.what(self.poll()), [{"what": "left_queue", "text": "merge conflict"}])
        self.assertEqual(watch.line(self.item())["next"], "left the merge queue (merge conflict)")
        self.assertEqual(self.poll(), [])
        self.queue(added, ("2026-12-15T16:06:09Z", "manual", "alice"))  # the maintainer took it out
        self.assertEqual(self.poll(), [])

    def test_auto_merge_that_nothing_explains_is_told_once_on_the_second_read(self):
        self.gh.routes[f"{P}/commits/h1/check-runs?per_page=100"] = checks(("test", "completed", "success"))
        self.poll()
        on = {"autoMergeRequest": {"enabledAt": "2026-12-15T10:00:00Z"}, "mergeStateStatus": "BLOCKED"}
        self.gh.merge = {12: {**on, "reviewDecision": "REVIEW_REQUIRED"}}  # it waits for its review
        self.assertEqual([self.poll(), self.poll()], [[], []])
        self.gh.merge = {12: {**on, "reviewDecision": "APPROVED"}}
        self.assertEqual(self.poll(), [])
        self.assertEqual(self.what(self.poll()), [{"what": "auto_merge_waiting", "merge": "blocked"}])
        self.assertEqual(watch.line(self.item())["next"], "auto-merge is on but not moving")
        self.assertEqual(self.poll(), [])

    def test_one_query_reads_every_pr_of_a_tick_and_its_failure_keeps_the_rest(self):
        for n in (13, 14):
            self.run_("item.put", title=f"#{n}", repo=REPO, pr=n)
            self.gh.routes[f"{P}/pulls/{n}"] = pr()
        self.poll()
        self.assertEqual(self.gh.queries, 1)
        self.gh.fail = {"graphql"}
        self.gh.routes[f"{P}/issues/12/comments?per_page=100"] = [comment(9, "dave", "Any update?")]
        self.assertEqual(self.what(self.poll())[0]["by"], "dave")
        self.assertEqual((self.item()["watch"]["ci"], self.item()["watch"]["error"]), ("pending", "HTTP 504"))


class CiWord(unittest.TestCase):
    """The shapes are agent-of-empires PRs' on 2026-12-15."""

    def word(self, rows, suites=(), required=()):
        got = picture.ci(rows, [{"conclusion": c, "createdAt": at, "workflowRun": {"event": e, "workflow": {"name": w}}}
                                for w, e, c, at in suites], set(required))
        return got["ci"], got["failed"], got["optional"]

    def test_a_cancelled_run_that_a_newer_one_replaced_is_no_failure(self):  # #6956
        guard = [check("Self-merge guard", "completed", c, f"2026-12-15T{at}Z", True, "Self-merge guard", "pull_request_target")
                 for c, at in (("success", "17:15:16"), ("cancelled", "17:01:09"), ("success", "17:01:49"))]
        self.assertEqual(self.word(guard, required=["Self-merge guard"]), ("success", [], []))

    def test_a_rerun_that_has_not_started_replaces_the_old_failure(self):
        rows = [check("test", "queued", None, None), check("test", "completed", "failure")]
        self.assertEqual(self.word(rows), ("pending", [], []))

    def test_required_checks_make_the_word_and_the_others_are_named(self):
        rows = [check("Clippy", "completed", "success", required=True), check("Tessl Verify", "completed", "cancelled"),
                check("codecov", "completed", "failure"), check("slow", "in_progress")]
        self.assertEqual(self.word(rows, required=["Clippy"]), ("success", [], ["codecov"]))
        self.assertEqual(self.word(rows[1:]), ("failure", ["codecov"], []))  # nothing is required: every check counts
        self.assertEqual(self.word([check("Clippy", "completed", "cancelled", required=True)], required=["Clippy"]),
                         ("cancelled", ["Clippy"], []))

    def test_held_workflows_have_no_runs_only_suites(self):  # head d6aef80c of #7032
        guard = check("Self-merge guard", "completed", "success", required=True)
        held = [("CI", "pull_request", "ACTION_REQUIRED", "1"), ("Tests", "pull_request", "ACTION_REQUIRED", "1")]
        need = ["Self-merge guard", "Clippy"]
        self.assertEqual(self.word([guard], held, need), ("approval", ["CI", "Tests"], []))
        self.assertEqual(self.word([], held), ("approval", ["CI", "Tests"], []))
        self.assertEqual(self.word([guard], [*held, *((w, e, None, "2") for w, e, _, _ in held)], need), ("pending", [], []))

    def test_a_held_workflow_that_nothing_requires_does_not_hold_the_word(self):  # #7032, in the merge queue
        rows = [check("Clippy", "completed", "success", required=True)]
        relay = [("Self-merge guard relay", "pull_request_review", "ACTION_REQUIRED", "1")]
        self.assertEqual(self.word(rows, relay, ["Clippy"]), ("success", [], []))
        # #7043: the macOS job reports only once the others of its workflow are done
        tests = [{"status": "IN_PROGRESS", "conclusion": None, "createdAt": "1", "workflowRun": {"event": "pull_request", "workflow": {"name": "Tests"}}}]
        held = [{"status": "COMPLETED", "conclusion": "ACTION_REQUIRED", "createdAt": "1", "workflowRun": {"event": "pull_request_review", "workflow": {"name": "relay"}}}]
        self.assertEqual(picture.ci(rows, [*tests, *held], {"Clippy", "Cargo Test (macos)"})["ci"], "pending")

    def test_a_required_check_that_has_not_reported_is_pending(self):
        self.assertEqual(self.word([check("Docs", "completed", "success", required=True)], required=["Docs", "Clippy"]), ("pending", [], []))
        self.assertEqual(self.word([]), ("none", [], []))

    def test_a_failure_wins_over_approval_and_a_commit_status_counts(self):
        rows = [check("a", "completed", "action_required"), {"__typename": "StatusContext", "context": "buildkite", "state": "ERROR"}]
        self.assertEqual(self.word(rows), ("failure", ["buildkite"], []))
        self.assertEqual(self.word(rows[:1]), ("approval", ["a"], []))

    def test_checks_past_the_first_hundred_are_read(self):
        def page(rows, cursor):
            contexts = {"nodes": rows, "pageInfo": {"hasNextPage": bool(cursor), "endCursor": cursor}}
            return {"p0": {"pullRequest": {"headRefOid": "h", "commits": {"nodes": [{"commit": {"statusCheckRollup": {"contexts": contexts}}}]}}}}
        queries = []
        answers = [page([check(f"c{i}", "completed", "success") for i in range(100)], "abc"), page([check("last", "completed", "failure")], None)]
        gh = Gh(executor=lambda args: (queries.append(args[-1]), (0, "HTTP/2.0 200 OK\r\nX-Ratelimit-Resource: graphql\r\n\r\n" + json.dumps({"data": answers.pop(0)}), ""))[1])
        pics, why = picture.read(gh, [(REPO, 12)])
        self.assertEqual((pics[(REPO, 12)]["ci"], pics[(REPO, 12)]["failed"], why), ("failure", ["last"], None))
        self.assertNotIn("after:", queries[0])
        self.assertIn('after:"abc"', queries[1])

    def test_a_pr_one_page_of_which_fails_is_left_out(self):
        more = {"reviewThreads": {"pageInfo": {"hasPreviousPage": True, "startCursor": "t"}, "nodes": []},
                "commits": {"nodes": [{"commit": {"statusCheckRollup": {"contexts": {"pageInfo": {"hasNextPage": True, "endCursor": "c"}, "nodes": []}}}}]}}
        for second in ((None, more), (more, None)):
            answers = [{"p0": {"pullRequest": more}}, {f"p{i}": {"pullRequest": x} for i, x in enumerate(second)}]
            gh = mock.Mock(graphql=lambda q: answers.pop(0) if answers else {"p0": {"pullRequest": more}, "p1": {"pullRequest": more}})
            self.assertEqual(picture.read(gh, [(REPO, 12)], {(REPO, 12)}), ({}, None))

    def test_review_threads_past_the_first_hundred_are_read(self):
        def page(rows, cursor):
            threads = {"totalCount": 101, "nodes": rows, "pageInfo": {"hasPreviousPage": bool(cursor), "startCursor": cursor}}
            return {"p0": {"pullRequest": {"headRefOid": "h", "reviewThreads": threads}}}
        answers, queries = [page([thread(i, ("carol", "")) for i in range(100)], "abc"), page([thread(900, ("dana", ""))], None)], []
        gh = mock.Mock(graphql=lambda q: (queries.append(q), answers.pop(0))[1])
        pics, _ = picture.read(gh, [(REPO, 12)], {(REPO, 12)})
        pic = pics[(REPO, 12)]
        self.assertEqual((len(pic["threads"]), pic["threads"][-1]["by"], pic["threadsMore"]), (101, "dana", False))
        self.assertIn('before:"abc"', queries[1])
        self.assertNotIn("statusCheckRollup", queries[1])


class CachedRead(Case):
    def test_a_304_from_gh_is_no_error_and_keeps_the_rate(self):
        out = ('HTTP/2.0 304 Not Modified\r\nEtag: "abc"\r\nX-Ratelimit-Remaining: 4832\r\nX-Ratelimit-Limit: 5000\r\n'
               'X-Ratelimit-Reset: 99\r\n\r\n')
        calls = []
        gh = Gh(executor=lambda args: (calls.append(args), (1, out, "gh: HTTP 304"))[1])
        self.assertEqual(gh.get_cached("repos/a/b", 'W/"abc"'), (304, None, '"abc"'))
        self.assertEqual(calls, [["api", "-i", "-H", 'If-None-Match: W/"abc"', "repos/a/b"]])
        self.assertEqual(gh.rate["remaining"], 4832)
        ok = 'HTTP/2.0 200 OK\r\nEtag: "d"\r\n\r\n{"x": 1}'
        gh.executor = lambda args: (0, ok, "")
        self.assertEqual(gh.get_cached("p"), (200, {"x": 1}, '"d"'))
        self.assertEqual(gh.get("p"), {"x": 1})
        gh.executor = lambda args: (1, 'HTTP/2.0 404 Not Found\r\n\r\n{"message": "Not Found"}', "gh: HTTP 404")
        with self.assertRaises(GhError):
            gh.get_cached("p")
