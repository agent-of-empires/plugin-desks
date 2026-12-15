"""The GitHub watch on an item's PR: conditional reads (a 304 costs nothing), a baseline on the first
read, one github event per item for what is new, the maintainer's own posts left out, the quota
floor, and no more reads once the PR merged or closed."""
import hashlib
import json
from pathlib import Path
from unittest import mock

from desk_core import watch
from desk_core.gh import Gh, GhError
from desk_core.orchestrator import empty_state
from desk_core.state import build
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

    def get(self, path):
        return {"login": "alice"} if path == "user" else None

    def read_rate(self):
        return self.rate

    def get_cached(self, path, etag=None):
        if path in self.fail:
            raise GhError("HTTP 502", 502)
        body = self.routes.get(path, [] if not path.endswith(("/status", f"/pulls/12")) else {})
        tag = '"' + hashlib.sha1(json.dumps(body, sort_keys=True).encode()).hexdigest() + '"'
        if etag == tag:
            self.reads.append((path, 304))
            return 304, None, tag
        self.reads.append((path, 200))
        return 200, body, tag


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


def checks(*runs):
    return {"check_runs": [{"name": n, "status": s, "conclusion": c} for n, s, c in runs]}


class Watch(Case):
    def setUp(self):
        super().setUp()
        self.gh = self.w.host.gh = WatchGh()
        self.gh.routes = {f"{P}/pulls/12": pr(), f"{P}/pulls/12/reviews?per_page=100": [review(1, "carol", "COMMENTED")],
                          f"{P}/pulls/12/comments?per_page=100&sort=created&direction=desc": [comment(5, "carol", "old")],
                          f"{P}/issues/12/comments?per_page=100": [],
                          f"{P}/commits/h1/check-runs?per_page=100": checks(("test", "in_progress", None)),
                          f"{P}/commits/h1/status": {"statuses": []}}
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

    def test_the_first_read_is_a_baseline_and_a_quiet_pr_costs_only_304s(self):
        self.assertEqual(self.poll(), [])
        self.assertEqual(self.item()["watch"]["ci"], "pending")
        self.gh.reads.clear()
        self.assertEqual(self.poll(), [])
        self.assertEqual({s for _, s in self.gh.reads}, {304})
        self.assertEqual(len(self.gh.reads), 6)
        self.gh.reads.clear()
        self.assertEqual(self.poll(advance=10), [])  # not due yet
        self.assertEqual(self.gh.reads, [])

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
            ("review", "carol", "CHANGES_REQUESTED"), ("review_comment", "carol", None), ("comment", "dave", None), ("ci", None, "failure")])
        self.assertEqual({k: ev["new"][1][k] for k in ("id", "path", "line", "text")},
                         {"id": 6, "path": "src/a.py", "line": 10, "text": "Rename this."})
        self.assertEqual(ev["new"][3]["text"], "test")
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
        self.assertEqual(ev["new"], [{"what": "ci", "state": "success"}])
        self.assertEqual(self.item()["watch"]["head"], "h2")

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
        self.gh.routes[f"{P}/commits/{sha}/status"] = {"statuses": []}

    def test_a_changes_request_records_the_commit_and_says_nothing_was_pushed(self):
        self.gh.routes[f"{P}/pulls/12/reviews?per_page=100"] = [
            review(2, "jerome", "CHANGES_REQUESTED", commit="h1", at="2026-12-14T09:00:00Z")]
        self.assertEqual(self.poll(), [])
        line = watch.line(self.item())
        self.assertEqual(line["next"], "changes requested by jerome, nothing pushed since")
        self.assertEqual(line["moves"], [{"by": "jerome", "state": "CHANGES_REQUESTED", "at": "2026-12-14T09:00:00Z",
                                          "commit": "h1", "headMoved": False, "youPosted": False}])
        self.gh.reads.clear()
        self.assertEqual(self.poll(), [])
        self.assertEqual({s for _, s in self.gh.reads}, {304})
        self.assertEqual(len(self.gh.reads), 6)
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
            review(2, "jerome", "CHANGES_REQUESTED", commit="h1", at="2026-12-14T09:00:00Z")]
        self.poll()
        self.at_head("h2")
        self.assertEqual(self.poll(), [])
        self.assertEqual(watch.line(self.item())["next"], "pushed since jerome's review")

    def test_one_reviewer_behind_and_one_caught_up(self):
        self.at_head("h2")
        self.gh.routes[f"{P}/pulls/12/reviews?per_page=100"] = [
            review(2, "jerome", "CHANGES_REQUESTED", commit="h1", at="2026-12-14T09:00:00Z"),
            review(3, "sam", "CHANGES_REQUESTED", commit="h2", at="2026-12-14T10:00:00Z")]
        self.assertEqual(self.poll(), [])
        self.assertEqual(watch.line(self.item())["next"],
                         "changes requested by sam, nothing pushed since · pushed since jerome's review")

    def test_a_post_by_you_counts_and_a_bots_comment_does_not(self):
        self.gh.routes[f"{P}/pulls/12/reviews?per_page=100"] = [
            review(2, "jerome", "CHANGES_REQUESTED", commit="h1", at="2026-12-14T09:00:00Z"),
            review(3, "coderabbit[bot]", "COMMENTED", at="2026-12-14T11:00:00Z", body="nit")]
        self.gh.routes[f"{P}/issues/12/comments?per_page=100"] = [
            comment(9, "coderabbit[bot]", "nit", created_at="2026-12-14T11:00:00Z")]
        self.assertEqual(self.poll(), [])
        self.assertEqual(watch.line(self.item())["next"], "changes requested by jerome, nothing pushed since")
        self.gh.routes[f"{P}/issues/12/comments?per_page=100"] = [
            comment(9, "coderabbit[bot]", "nit", created_at="2026-12-14T11:00:00Z"),
            comment(10, "alice", "Pushed the rename.", created_at="2026-12-14T12:00:00Z")]
        self.assertEqual(self.poll(), [])
        self.assertEqual(watch.line(self.item())["next"],
                         "changes requested by jerome, nothing pushed since; you posted since")

    def test_a_post_between_two_reviews_is_one_clause_each(self):
        self.gh.routes[f"{P}/pulls/12/reviews?per_page=100"] = [
            review(2, "jerome", "CHANGES_REQUESTED", commit="h1", at="2026-12-14T09:00:00Z"),
            review(3, "sam", "CHANGES_REQUESTED", commit="h1", at="2026-12-14T11:00:00Z")]
        self.gh.routes[f"{P}/issues/12/comments?per_page=100"] = [
            comment(9, "alice", "On jerome's.", created_at="2026-12-14T10:00:00Z")]
        self.assertEqual(self.poll(), [])
        self.assertEqual(watch.line(self.item())["next"],
                         "changes requested by jerome, nothing pushed since; you posted since · "
                         "changes requested by sam, nothing pushed since")

    def test_your_review_after_the_request_counts_and_a_pending_one_does_not(self):
        self.gh.routes[f"{P}/pulls/12/reviews?per_page=100"] = [
            review(2, "jerome", "CHANGES_REQUESTED", commit="h1", at="2026-12-14T09:00:00Z"),
            review(3, "alice", "PENDING", at="2026-12-14T10:00:00Z")]
        self.poll()
        self.assertNotIn("you posted since", watch.line(self.item())["next"])
        self.gh.routes[f"{P}/pulls/12/reviews?per_page=100"] = [
            review(2, "jerome", "CHANGES_REQUESTED", commit="h1", at="2026-12-14T09:00:00Z"),
            review(4, "alice", "COMMENTED", at="2026-12-14T10:00:00Z", body="Seen.")]
        self.poll()
        self.assertEqual(watch.line(self.item())["next"],
                         "changes requested by jerome, nothing pushed since; you posted since")

    def test_a_bots_deciding_review_is_named(self):
        self.gh.routes[f"{P}/pulls/12/reviews?per_page=100"] = [
            review(3, "dependabot", "CHANGES_REQUESTED", commit="h1", at="2026-12-14T09:00:00Z", bot=True)]
        self.assertEqual(self.poll(), [])
        self.assertEqual(watch.line(self.item())["next"], "changes requested by dependabot, nothing pushed since")

    def test_a_dismissal_replaces_a_changes_request_and_a_comment_does_not(self):
        self.gh.routes[f"{P}/pulls/12/reviews?per_page=100"] = [
            review(2, "jerome", "CHANGES_REQUESTED", commit="h1", at="2026-12-14T09:00:00Z"),
            review(3, "jerome", "COMMENTED", at="2026-12-14T10:00:00Z", body="and also")]
        self.poll()
        self.assertEqual(watch.line(self.item())["next"], "changes requested by jerome, nothing pushed since")
        self.gh.routes[f"{P}/pulls/12/reviews?per_page=100"] = [
            review(2, "jerome", "CHANGES_REQUESTED", commit="h1", at="2026-12-14T09:00:00Z"),
            review(4, "jerome", "DISMISSED", commit="h1", at="2026-12-14T11:00:00Z")]
        self.poll()
        self.assertNotIn("next", watch.line(self.item()))

    def test_a_review_with_no_commit_makes_no_push_claim(self):
        self.gh.routes[f"{P}/pulls/12/reviews?per_page=100"] = [
            review(2, "jerome", "CHANGES_REQUESTED", at="2026-12-14T09:00:00Z")]
        self.poll()
        line = watch.line(self.item())
        self.assertEqual(line["next"], "changes requested by jerome")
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
        self.assertEqual([(x["by"], x["text"]) for x in ev["new"]], [("carol", "The 131st.")])
        self.gh.reads.clear()
        self.assertEqual(self.poll(), [])
        self.assertEqual({s for _, s in self.gh.reads}, {304})

    def test_a_dismissal_on_a_full_page_reaches_the_moves(self):
        path = f"{P}/pulls/12/reviews?per_page=100"
        rows = [review(2, "jerome", "CHANGES_REQUESTED", commit="h1", at="2026-12-01T00:00:00Z"),
                *(review(3 + i, "dan", "COMMENTED", at="2026-12-02T00:00:00Z") for i in range(99))]
        self.gh.routes[path] = rows
        self.gh.routes[path + "&page=2"] = [review(200, "sam", "CHANGES_REQUESTED", commit="h1", at="2026-12-03T00:00:00Z")]
        self.poll()
        self.assertEqual(watch.line(self.item())["next"], "changes requested by jerome and sam, nothing pushed since")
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

        self.assertEqual(watch.phrase([row("jerome", False, True), row("sam", False, True)]),
                         "changes requested by jerome and sam, nothing pushed since; you posted since")
        self.assertEqual(watch.phrase([row(n, False) for n in ("a", "b", "c", "d")]),
                         "changes requested by a, b, c and 1 more, nothing pushed since")
        self.assertEqual(watch.phrase([row("jerome", True), row("sam", True)]),
                         "pushed since jerome and sam's reviews")
        self.assertEqual(watch.phrase([row("jerome", True, True), row("sam", True, False)]),
                         "pushed since jerome's review; you posted since · pushed since sam's review")
        self.assertEqual(watch.phrase([{"by": "jerome", "state": "CHANGES_REQUESTED", "youPosted": True}]),
                         "changes requested by jerome; you posted since")
        self.assertEqual(watch.phrase([{"by": "jerome", "state": "APPROVED"}]), "")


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
            f"{P}/commits/h1/status": {"statuses": []},
            f"{P}/commits/k1/check-runs?per_page=100": checks(("test", "completed", "success")),
            f"{P}/commits/k1/status": {"statuses": []}}

    poll = Watch.poll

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


class CiWord(Case):
    def run_(self, *conclusions):
        return {"check_runs": [{"name": f"c{i}", "status": "completed", "conclusion": c} for i, c in enumerate(conclusions)]}

    def test_a_run_awaiting_approval_is_not_a_failure(self):
        self.assertEqual(watch.ci_of(self.run_("success", "action_required"), None), ("approval", ["c1"]))

    def test_a_real_failure_wins_over_approval(self):
        self.assertEqual(watch.ci_of(self.run_("action_required", "failure"), None), ("failure", ["c1"]))

    def test_approval_wins_over_pending(self):
        runs = self.run_("action_required")
        runs["check_runs"].append({"name": "slow", "status": "in_progress"})
        self.assertEqual(watch.ci_of(runs, None), ("approval", ["c0"]))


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
