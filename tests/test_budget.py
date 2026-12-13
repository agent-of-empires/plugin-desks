"""GitHub budget: reads are conditional (ETag, 304 kept body), the quota floor and rate-limit
refusals stop reads until the reset, and the kept answers survive a restart."""
import io
import json
import tempfile
import unittest

from desks.build import DESK
from desk_core.config import Config
from desk_core.gh import Gh, GhError, RateLimited, parse_http
from desk_core.store import Store
from desk_core.worker import QUOTA_FLOOR, Worker
from tests.helpers import REPO, FakeGh, pr

P = f"repos/{REPO}"
NOW = 1_800_000_000


def answer(status, body="", **headers):
    reason = {200: "OK", 304: "Not Modified", 403: "Forbidden", 404: "Not Found", 429: "Too Many Requests"}[status]
    head = "".join(f"{k.replace('_', '-')}: {v}\r\n" for k, v in headers.items())
    return f"HTTP/2.0 {status} {reason}\r\n{head}\r\n{body}"


class Host:
    """gh api -i as an executor: answers by path; honours If-None-Match like GitHub."""

    def __init__(self):
        self.bodies, self.calls, self.remaining = {}, [], 4000
        self.refuse = None  # (status, body, headers) for every request

    def __call__(self, args, stdin=None):
        self.calls.append(args)
        path = args[-1]
        if self.refuse:
            status, body, headers = self.refuse
            return 1, answer(status, body, **headers), f"gh: {body} (HTTP {status})"
        body = self.bodies.get(path.split("?")[0], "[]")
        etag = f'"{abs(hash(body))}"'
        fresh = not ("-H" in args and args[args.index("-H") + 1] == f"If-None-Match: {etag}")
        self.remaining -= fresh  # GitHub counts the request before it answers; a 304 is free
        rate = {"X-RateLimit-Remaining": self.remaining, "X-RateLimit-Limit": 5000, "X-RateLimit-Reset": NOW + 1800,
                "X-RateLimit-Resource": "core"}
        if not fresh:
            return 1, answer(304, "", ETag=etag, **rate), "gh: HTTP 304"
        return 0, answer(200, body, ETag=etag, **rate), ""


class Conditional(unittest.TestCase):
    def setUp(self):
        self.host = Host()
        self.gh = Gh(executor=self.host, clock=lambda: NOW)

    def test_parse(self):
        self.assertEqual(parse_http(answer(200, '{"a": 1}', ETag='W/"x"')), (200, {"etag": 'W/"x"'}, '{"a": 1}'))
        self.assertEqual(parse_http("gh: not found")[0], None)

    def test_a_304_returns_the_kept_body_and_costs_no_quota(self):
        self.host.bodies["user"] = '{"login": "alice"}'
        self.assertEqual(self.gh.get("user"), {"login": "alice"})
        self.assertEqual(self.gh.get("user"), {"login": "alice"})
        first, second = self.host.calls
        self.assertNotIn("-H", first)
        self.assertIn("If-None-Match", second[second.index("-H") + 1])
        self.assertEqual((self.gh.stats["requests"], self.gh.stats["not_modified"], self.host.remaining), (2, 1, 3999))
        self.assertEqual(self.gh.rate["remaining"], 3999)

    def test_answers_that_never_change_are_not_kept(self):
        self.gh.get("repos/a/b/pulls/1/files", etag=False)
        self.assertEqual(self.gh.etags, {})

    def test_a_primary_limit_blocks_every_read_until_the_reset(self):
        self.host.refuse = (403, '{"message": "API rate limit exceeded for user ID 1."}',
                            {"X-RateLimit-Remaining": 0, "X-RateLimit-Reset": NOW + 900, "X-GitHub-Request-Id": "AB:CD"})
        with self.assertRaises(RateLimited) as e:
            self.gh.get("user")
        self.assertEqual((e.exception.kind, e.exception.reset), ("primary", NOW + 900))
        self.assertIn("request id AB:CD", e.exception.detail)
        self.assertIn("Primary rate limit", e.exception.detail)
        with self.assertRaises(RateLimited):
            self.gh.get("user")
        self.assertEqual(len(self.host.calls), 1)  # no request until the reset
        self.gh.clock = lambda: NOW + 901
        self.host.refuse = None
        self.gh.get("user")
        self.assertEqual(len(self.host.calls), 2)

    def test_a_secondary_limit_waits_retry_after(self):
        self.host.refuse = (429, '{"message": "You have exceeded a secondary rate limit."}', {"Retry-After": 120})
        with self.assertRaises(RateLimited) as e:
            self.gh.get("user")
        self.assertEqual((e.exception.kind, e.exception.reset), ("secondary", NOW + 120))

    def test_other_refusals_are_plain_errors(self):
        self.host.refuse = (403, '{"message": "Resource not accessible by integration"}', {"X-RateLimit-Remaining": 4000})
        with self.assertRaises(GhError) as e:
            self.gh.get("user")
        self.assertNotIsInstance(e.exception, RateLimited)
        self.assertIsNone(self.gh.blocked)

    def test_the_floor_refuses_before_sending(self):
        self.host.remaining = QUOTA_FLOOR
        self.gh.get("user")  # learns QUOTA_FLOOR - 1 left (the floor is checked before sending)
        self.gh.floor = QUOTA_FLOOR
        with self.assertRaises(RateLimited) as e:
            self.gh.get("user")
        self.assertEqual((e.exception.kind, e.exception.reset), ("floor", NOW + 1800))
        self.assertEqual(len(self.host.calls), 1)
        self.gh.floor = 0  # a maintainer's click is not held back by the floor
        self.gh.get("user")
        self.assertEqual(len(self.host.calls), 2)


class WorkerQuota(unittest.TestCase):
    """A rate limit stops the pass: repos not read keep their items, one quiet line, no turn."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.gh = FakeGh()
        self.w = Worker(DESK, io.StringIO(), io.StringIO(), gh=self.gh, store=Store(self.tmp.name + "/d.json"))
        self.w.cfg = Config({"maintainer": "alice"})
        self.sent = []
        self.w.call = lambda m, p=None, **kw: self.sent.append(m) or (
            {"sessions": [{"id": "O1", "status": "Idle"}]} if m == "sessions.list" else {})
        self.w.orch = self.w.make_orch()
        self.w.store.data["watch"] = ["acme/widgets", "grace/gizmo"]
        self.w.store.items["w4"] = {"key": "w4", "repo": "grace/gizmo", "pr": 4, "branch": "build/w4-x",
                                    "stage": "review", "state": "active", "note": "GitHub rate limit hit; waiting"}
        self.real = self.gh.get

        def get(path, etag=True, accept=None):
            if path.startswith("repos/acme/widgets/"):
                raise RateLimited("GitHub quota used up", NOW, "primary", "Primary rate limit (core), HTTP 403, request id AB:CD")
            return self.real(path)
        self.gh.get = get

    def test_rate_limit_stops_the_pass_and_keeps_the_items(self):
        with _quiet():
            self.w.refresh(force=True)
        st = self.w.store.data["status"]
        self.assertEqual(st["github"]["state"], "used_up")
        self.assertEqual(st["github"]["resetAt"], "2027-01-15T08:00:00Z")
        self.assertIn("request id AB:CD", st["github"]["detail"])
        self.assertEqual(st["readErrors"], [])
        self.assertFalse(any("grace/gizmo" in r for r in self.gh.reads))  # the pass stopped
        self.assertEqual(self.w.store.items["w4"]["state"], "active")
        self.assertEqual(self.w.quota_reset, NOW)
        self.assertEqual(self.w.gh.floor, 0)
        self.assertNotIn("sessions.message.send", self.sent)  # no refresh message in a quota pause
        self.assertIn("quota", self.w.store.data["orch"]["notes"][-1])

    def test_quota_notes_go_when_reads_resume(self):
        with _quiet():
            self.w.refresh(force=True)
        self.assertIn("rate limit", self.w.store.items["w4"]["note"])
        self.gh.get = self.real
        self.gh["repos/grace/gizmo/pulls?state=open"] = [pr(4)]
        with _quiet():
            self.w.refresh(force=True)
        self.assertEqual(self.w.store.items["w4"]["note"], "")


class _quiet:
    def __enter__(self):
        import contextlib
        import io as _io
        self.c = contextlib.redirect_stderr(_io.StringIO())
        return self.c.__enter__()

    def __exit__(self, *a):
        return self.c.__exit__(*a)


class Persisted(unittest.TestCase):
    """ETags and permissions survive a worker restart; the file is bounded."""

    def worker(self, gh):
        w = Worker(DESK, io.StringIO(), io.StringIO(), gh=gh, store=Store(self.tmp.name + "/d.json"))
        w.cfg = Config({"maintainer": "alice"})
        w.call = lambda m, p=None, **kw: {"projects": [{"name": "widgets", "path": "/p"}]} if m == "projects.list" else {}
        w.git_remote = lambda path, name: "git@github.com:acme/widgets.git" if name == "origin" else ""
        w.orch = w.make_orch()
        w.store.data["watch"] = [REPO]
        return w

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_a_restart_reads_with_the_kept_answers(self):
        host = Host()
        host.bodies[f"{P}/pulls"] = json.dumps([pr(1, head="a")])
        gh = Gh(executor=host, clock=lambda: NOW)
        w = self.worker(gh)
        w.refresh(force=True)
        cold = len(host.calls)
        gh2 = Gh(executor=host, clock=lambda: NOW)
        w2 = self.worker(gh2)
        w2.load_cache()
        self.assertIn(REPO, w2.perms)
        host.calls.clear()
        w2.refresh(force=True)
        self.assertEqual(gh2.stats["requests"], gh2.stats["not_modified"])  # all 304s: nothing changed
        self.assertLess(len(host.calls), cold)

    def test_the_file_is_bounded(self):
        import desk_core.worker as W
        gh = Gh(executor=Host(), clock=lambda: NOW)
        for i in range(40):
            gh.etags[f"repos/acme/widgets/x{i}"] = ('"e"', "y" * 1000)
        w = self.worker(gh)
        old = W.CACHE_BYTES
        W.CACHE_BYTES = 20_000
        try:
            w.save_cache()
        finally:
            W.CACHE_BYTES = old
        with open(w.cache_path()) as f:
            text = f.read()
        self.assertLessEqual(len(text), 20_000)
        kept = [r[0] for r in json.loads(text)["etags"]]
        self.assertIn("repos/acme/widgets/x39", kept)  # the most recently used stay
        self.assertNotIn("repos/acme/widgets/x0", kept)


class AccessCheck(unittest.TestCase):
    """A failed repo access check is no answer: never "no readable projects"."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.gh = FakeGh()
        self.w = Worker(DESK, io.StringIO(), io.StringIO(), gh=self.gh, store=Store(self.tmp.name + "/d.json"))
        self.w.call = lambda m, p=None, **kw: {"projects": [{"name": "widgets", "path": "/p"}]} if m == "projects.list" else {}
        self.w.git_remote = lambda path, name: "git@github.com:acme/widgets.git" if name == "origin" else ""

    def refuse(self, e):
        def get(path, etag=True):
            raise e
        self.gh.get = get

    def test_rate_limited_or_failed_with_no_earlier_answer(self):
        for e in (RateLimited("GitHub quota used up", NOW, "primary"), GhError("gh: connection reset")):
            self.w.perms.clear()
            self.refuse(e)
            with _quiet():
                (p,) = self.w.list_projects()
            self.assertEqual(p["permission"], "unknown")
            self.assertIsNone(self.w.no_projects)

    def test_a_failed_check_keeps_the_last_answer(self):
        self.gh["repos/acme/widgets"] = {"permissions": {"admin": True}}
        self.w.list_projects()
        self.w.perms[REPO] = (1.0, "admin")  # an hour ago and more: read again
        self.refuse(RateLimited("GitHub quota used up", NOW, "primary"))
        with _quiet():
            (p,) = self.w.list_projects()
        self.assertEqual((p["permission"], self.w.no_projects), ("admin", None))


class SecondaryWithCoreLeft(unittest.TestCase):
    """GitHub refused with "API rate limit exceeded for user ID" while the core bucket still had
    requests: a rate limit from the reply itself, a growing wait, no request each poll."""

    def test_backs_off_and_grows(self):
        host = Host()
        host.refuse = (403, '{"message": "API rate limit exceeded for user ID 1."}',
                       {"X-RateLimit-Remaining": 3797, "X-RateLimit-Resource": "core"})
        t = [NOW]
        gh = Gh(executor=host, clock=lambda: t[0])
        waits = []
        for _ in range(3):
            with self.assertRaises(RateLimited) as e:
                gh.get("repos/acme/widgets")
            waits.append(e.exception.reset - t[0])
            self.assertEqual(e.exception.kind, "secondary")
            self.assertIn("core", e.exception.detail)
            self.assertIn("3797 left", e.exception.detail)
            for _ in range(5):  # polls before the wait ends send nothing
                with self.assertRaises(RateLimited):
                    gh.get("repos/acme/widgets")
            t[0] = e.exception.reset
        self.assertEqual(waits, [60, 120, 240])
        self.assertEqual(len(host.calls), 3)
        host.refuse = None
        gh.get("repos/acme/widgets")
        self.assertEqual(gh.secondary_hits, 0)


if __name__ == "__main__":
    unittest.main()
