"""GitHub's request limit: a refusal is waited out whatever the count says, the page and the terminal say until
when, and an unusually fast fall of the requests left is told to the orchestrator once."""
import json
import time
from unittest import mock

from desk_core import view, watch
from desk_core.config import QUOTA_FLOOR, QUOTA_LAST
from desk_core.gh import Gh, LimitError
from tests.base import Case
from tests.helpers import by_terminal
from tests.test_designer import Designs

NOW = 1_800_000_000


class Fake:
    """gh's executor: `answers` one after the other, (status, headers, body), the last one again and again."""

    def __init__(self, *answers):
        self.answers, self.calls = list(answers), 0

    def __call__(self, args):
        self.calls += 1
        status, headers, body = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        head = "".join(f"{k}: {v}\n" for k, v in headers.items())
        return int(status >= 400), f"HTTP/2.0 {status} X\n{head}\n{json.dumps(body)}", body.get("message", "")


def left(n, reset=NOW + 3000):
    return {"X-RateLimit-Resource": "core", "X-RateLimit-Limit": 5000, "X-RateLimit-Remaining": n, "X-RateLimit-Reset": reset}


class Quota(Case):
    def setUp(self):
        super().setUp()
        self.now = NOW
        clock = mock.patch("time.time", lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)

    def refused(self, *answers):
        gh = Gh(executor=Fake(*answers))
        with self.assertRaises(LimitError):
            gh.get("user")
        return gh

    def test_graphql_points_are_a_count_of_their_own(self):
        gh = Gh(executor=Fake((200, {**left(900), "X-RateLimit-Resource": "graphql"}, {"data": {"x": 1}}), (200, left(4000), {"login": "alice"})))
        gh.graphql("{x}")
        gh.get("user")
        self.assertEqual((gh.points["remaining"], gh.rate["remaining"]), (900, 4000))

    def test_a_refusal_is_waited_out_whatever_the_count_says(self):
        said, slow = {"message": "API rate limit exceeded for user ID 1."}, {"message": "You have exceeded a secondary rate limit."}
        for name, answer, wait in (("its reset, with requests left", (403, left(1200), said), 3000),
                                   ("Retry-After", (429, {**left(4000), "Retry-After": 90}, slow), 90),
                                   ("Retry-After, longer than an hour", (429, {"Retry-After": 7200}, slow), 7200),
                                   ("no time", (403, left(4000), slow), 60)):
            with self.subTest(name):
                self.now = NOW
                gh = self.refused(answer, (200, left(1200), {"login": "alice"}))
                self.now += wait - 1
                self.assertRaises(LimitError, gh.get, "rate_limit")
                self.assertEqual(gh.executor.calls, 1)
                self.now += 1
                self.assertEqual(gh.get("user"), {"login": "alice"})
        gh = self.refused((403, {}, slow))
        for wait in (60, 120, 240):  # no time given: longer each time
            self.now += wait
            self.assertRaises(LimitError, gh.get, "user")
        self.assertEqual(gh.refused["core"]["until"] - self.now, 480)

    def test_a_refused_read_that_is_no_limit_does_not_wait(self):
        gh = Gh(executor=Fake((403, left(4000), {"message": "Resource not accessible by integration"})))
        with self.assertRaises(Exception) as e:
            gh.get("user")
        self.assertNotIsInstance(e.exception, LimitError)
        self.assertEqual(gh.refused, {})

    def test_a_prs_own_text_is_no_refusal(self):
        body = json.dumps({"data": {"p0": {"title": "Wait out the secondary rate limit"}, "p1": None}, "errors": [{"message": "Not found"}]})
        gh = Gh(executor=lambda args: (1, f"HTTP/2.0 200 OK\nX-A: b\n\n{body}", "gh: Not found"))  # gh fails for one part
        self.assertIn("p0", gh.graphql("{}"))
        self.assertEqual(gh.refused, {})

    def test_a_shorter_refusal_leaves_a_longer_wait(self):
        gh = self.refused((403, left(1200), {"message": "API rate limit exceeded"}), (403, {}, {"message": "secondary rate limit"}))
        self.assertRaises(LimitError, gh.graphql, "{}")  # GraphQL was not refused before; this holds all requests
        self.assertEqual({k: x["until"] - NOW for k, x in gh.refused.items()}, {"core": 3000, "graphql": 120})

    def test_the_count_with_the_least_left_stands_until_it_starts_again(self):
        gh = Gh(executor=Fake((200, left(1000, NOW + 600), {}), (200, left(3800), {})))
        gh.get("a"), gh.get("b")
        self.assertEqual(gh.rate["remaining"], 1000)
        self.now += 601
        gh.get("b")
        self.assertEqual(gh.rate["remaining"], 3800)

    def test_no_session_starts_while_the_desk_waits(self):
        key, gh = self.work_item(), self.w.gh
        for rate, refused, why in (({"remaining": QUOTA_FLOOR - 1, "reset": NOW + 600}, {}, "GitHub quota low, 1499 requests left"),
                                   ({"remaining": 1600, "reset": NOW + 600}, {"core": {"at": NOW, "until": NOW + 600}}, "GitHub quota used up")):
            gh.rate, gh.refused, self.now = rate, refused, NOW
            self.assertIn(why, self.run_("session.plan", key=key)["error"])
            self.now += 600
            self.assertTrue(self.run_("session.plan", key=key)["ok"])

    def test_a_fast_fall_is_told_once_and_the_desks_own_reads_do_not_count(self):
        def told(gh, falls):
            self.w.gh.fast, self.w.store.data["look"] = None, {}
            out = []
            for n in falls:
                gh.executor.answers = [(200, left(n), {})]
                gh.get("x")
                self.w.gh.fast = gh.fast
                watch.warn(self.w)
                out += [e for e in self.w.orch.take()["events"] if e["type"] == "github_fast"]
                self.now += 300
            return out
        start = self.now
        (ev,) = told(Gh(executor=Fake((200, {}, {}))), (5000, 4600, 4200))  # 80 a minute
        self.assertEqual((ev["perMinute"], ev["left"], ev["resetAt"]), (80, 4600, watch.iso_at(NOW + 3000)))
        self.now, look = start, {}
        with mock.patch.dict(self.w.store.data, {"look": look}):
            for self.now, n in ((NOW, 1), (NOW + 59, 0), (NOW + 61, 0), (NOW + 91, 0)):  # seen a minute before the reset
                self.w.gh.fast = {"perMinute": 80, "left": 9, "reset": NOW + 60, "at": NOW}
                watch.warn(self.w)
                self.assertEqual(len([e for e in self.w.orch.take()["events"] if e["type"] == "github_fast"]), n)
        self.now = start
        self.assertEqual(told(Gh(executor=Fake((200, {}, {}))), (5000, 4800, 4600)), [])  # 40 a minute: agents at work
        self.now, own = start, Gh(executor=Fake((200, left(5000), {})))
        own.get("x")
        own.used += 400  # its own first read of many PRs
        self.now += 300
        own.executor.answers = [(200, left(4599), {})]
        own.get("x")
        self.assertIsNone(own.fast)


class Shown(Designs):
    def test_the_page_and_the_terminal_say_until_when_and_it_goes_by_itself(self):
        self.host.start()
        now, gh = time.time(), self.gh
        at = lambda s: watch.iso_at(now + s)
        shown = lambda: (self.host.front()["desks"].get("readsWait"), *("Not reading pull requests until" in json.dumps(view.view(self.host, p)["sections"])
                                                                       for p in ({}, {"desk": "build", "key": "desk"})))
        gone = (None, False, False)
        self.assertEqual(shown(), gone)
        gh.rate = {"remaining": QUOTA_LAST - 1, "reset": now + 600}
        self.assertEqual(shown(), ({"until": at(600)}, True, True))
        self.assertIn("Not reading pull requests until", json.dumps(view.view(self.host, {"tab": "notes"})["sections"]))
        gh.rate, gh.refused = {}, {"core": {"at": now, "until": now + 3000}}
        self.assertEqual(shown(), ({"until": at(3000), "used": True}, True, True))
        with mock.patch("time.time", lambda: now + 3000):
            self.assertEqual(shown(), gone)
        gh.refused = {"core": {"at": now, "until": now + 60}}  # no read is late for it
        self.assertEqual(shown(), gone)

    def test_the_terminal_says_so_too_while_all_desks_are_set_up_and_on_one_that_is_off_or_held(self):
        self.gh.rate = {"remaining": QUOTA_LAST - 1, "reset": time.time() + 600}
        rows = lambda **p: [r for s in view.view(self.host, p)["sections"] for r in s["rows"]]
        said = lambda rows: [r for r in rows if "Not reading pull requests until" in r["text"]]
        for w in self.host.workers.values():
            w.store.data["instructions"] = None
        setup = rows()
        self.assertIn("2 desks added", [r["text"] for r in setup])
        self.assertEqual([r["open"] for r in said(setup)], [{"desk": "build", "key": "desk"}])
        self.assertTrue(by_terminal(self.host, {"method": "desk.set", "desk": "notes", "enabled": False})["ok"])
        for why in ("The desk is off.", "Its folder can't be read."):
            off = rows(desk="notes", key="desk")
            self.assertIn(why, "".join(r["text"] for r in off))
            self.assertEqual(len(said(off)), 1)
            self.host.held["notes"] = "Its folder can't be read."
        self.host.workers["build"].store.data["paused"] = watch.iso_at(time.time())  # no desk reads any
        self.assertEqual(said(rows(desk="notes", key="desk")), [])
