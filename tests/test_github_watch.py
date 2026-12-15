"""The GitHub watch on an item's PR: conditional reads (a 304 costs nothing), a baseline on the first
read, one github event per item for what is new, the maintainer's own posts left out, the quota
floor, and no more reads once the PR merged or closed."""
import hashlib
import json
from unittest import mock

from desk_core import watch
from desk_core.gh import Gh, GhError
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
        base = path.split("&since=")[0]
        body = self.routes.get(base, [] if not base.endswith(("/status", f"/pulls/12")) else {})
        tag = '"' + hashlib.sha1(json.dumps(body, sort_keys=True).encode()).hexdigest() + '"'
        if etag == tag:
            self.reads.append((base, 304))
            return 304, None, tag
        self.reads.append((base, 200))
        return 200, body, tag


def pr(state="open", head="h1", merged=False):
    return {"state": state, "merged_at": "2026-12-14T10:00:00Z" if merged else None, "head": {"sha": head},
            "html_url": f"https://github.com/{REPO}/pull/12", **({"merged_by": {"login": "bob"}} if merged else {})}


def review(i, by, state, body=""):
    return {"id": i, "user": {"login": by}, "state": state, "body": body, "html_url": f"https://github.com/{REPO}/pull/12#pullrequestreview-{i}"}


def comment(i, by, body, **kw):
    return {"id": i, "user": {"login": by}, "body": body, "html_url": f"https://github.com/{REPO}/pull/12#c{i}", **kw}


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
