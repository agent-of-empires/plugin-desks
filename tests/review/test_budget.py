"""GitHub budget: a second unchanged read skips per-item detail, reads are conditional (ETag,
304 kept body), the quota floor and rate-limit refusals stop reads until the reset."""
import io
import json
import tempfile
import unittest

from desk_core.config import Config
from desks.review.facts import Facts
from desk_core.gh import Gh, GhError, RateLimited, parse_http
from desk_core.store import Store
from tests.review.compat import Worker
from desk_core.config import QUOTA_FLOOR
from tests.review.helpers import REPO, FakeGh, GqlGh, cfg, comment, issue, norm, pr, review, sha, t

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


class SkipUnchanged(unittest.TestCase):
    def gh(self, over=None):
        over = over or {}
        gh = FakeGh()
        prs = [pr(1, head="a"), pr(2, head="b", fork=False, assoc="MEMBER"), pr(3, head="c")]
        for p_ in prs:
            p_.update(over.get(p_["number"], {}))
        gh[f"{P}/pulls?state=open"] = prs
        gh[f"{P}/issues?state=open"] = [issue(9, comments=2)]
        gh[f"{P}/commits/{sha('a')}/check-runs"] = {"check_runs": [{"name": "CI", "status": "completed", "conclusion": "success"}]}
        gh[f"{P}/commits/{sha('b')}/check-runs"] = {"check_runs": [{"name": "CI", "status": "in_progress"}]}
        gh[f"{P}/commits/{sha('c')}/check-runs"] = {"check_runs": [{"name": "CI", "status": "completed", "conclusion": "failure"}]}
        return gh

    def test_a_second_unchanged_read_lists_and_rereads_only_unsettled_ci(self):
        # green CI is kept for its head; pending (#2) and failing (#3, where a re-run of a failed
        # job shows without a push) are read again, a 304 each when nothing changed
        cache, gh = {}, self.gh()
        Facts(gh, cfg(), cache=cache).run()
        cold = len(gh.reads)
        gh.reads.clear()
        Facts(gh, cfg(), cache=cache).run()
        self.assertEqual(sorted(map(norm, gh.reads)), sorted(map(norm, [
            f"{P}/pulls?state=open&sort=updated&direction=desc", f"{P}/issues?state=open&sort=updated&direction=desc",
            f"{P}/commits/{sha('b')}/check-runs", f"{P}/commits/{sha('b')}/status",
            f"{P}/commits/{sha('c')}/check-runs", f"{P}/commits/{sha('c')}/status",
            f"{P}/actions/runs?head_sha={sha('c')}"])))
        self.assertGreater(cold, 10)

    def test_a_changed_pr_or_issue_is_read_again(self):
        cache = {}
        Facts(self.gh(), cfg(), cache=cache).run()
        gh = self.gh({1: {"updated_at": t(hours=1)}, 3: {"head": {"sha": sha("d"), "repo": {"full_name": "outsider/widgets"}}}})
        gh[f"{P}/issues?state=open"] = [issue(9, comments=3, updated=t(hours=0))]
        Facts(gh, cfg(), cache=cache).run()
        detail = {norm(r) for r in gh.reads if "/reviews" in r or "/comments" in r or "/check-runs" in r or "/files" in r}
        self.assertEqual(detail, {f"{P}/pulls/1/reviews", f"{P}/pulls/3/reviews",
                                  f"{P}/commits/{sha('d')}/check-runs", f"{P}/commits/{sha('b')}/check-runs"})

    def test_a_head_with_no_checks_yet_is_read_again_for_an_hour(self):
        from datetime import timedelta
        from tests.review.helpers import NOW as T
        cache, gh = {}, FakeGh()
        gh[f"{P}/pulls?state=open"] = [pr(1, head="e")]
        Facts(gh, cfg(), cache=cache, now=T).run()
        for minutes, reads in ((30, True), (61, False)):
            gh.reads.clear()
            Facts(gh, cfg(), cache=cache, now=T + timedelta(minutes=minutes)).run()
            self.assertEqual(any("/check-runs" in r for r in gh.reads), reads, minutes)


class WorkerQuota(unittest.TestCase):
    """A rate limit stops the pass: repos not read keep their cards, one quiet line, no turn."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.gh = FakeGh()
        self.w = Worker(io.StringIO(), io.StringIO(), gh=self.gh, store=Store(self.tmp.name + "/d.json"))
        self.w.cfg = Config({"repo": "", "maintainer": "alice"})
        self.calls = []
        self.w.call = lambda m, p=None, **kw: self.calls.append(m) or {}
        self.w.orch = self.w.make_orch()
        self.w.store.data["watch"] = ["acme/widgets", "grace/gizmo"]
        self.w.store.items["grace/gizmo#4"] = {"key": "grace/gizmo#4", "repo": "grace/gizmo", "kind": "pr",
                                               "num": "4", "state": "open", "head": sha("a")}
        real = self.gh.get

        def get(path, etag=True):
            if path.startswith("repos/acme/widgets/"):
                raise RateLimited("GitHub quota used up", NOW, "primary", "Primary rate limit (core), HTTP 403, request id AB:CD")
            return real(path)
        self.gh.get = get

    def test_rate_limit_stops_the_pass_and_keeps_the_cards(self):
        self.w.refresh(force=True)
        st = self.w.store.data["status"]
        self.assertEqual(st["github"]["state"], "used_up")
        self.assertEqual(st["github"]["resetAt"], "2027-01-15T08:00:00Z")
        self.assertIn("request id AB:CD", st["github"]["detail"])
        self.assertEqual(st["readErrors"], [])
        self.assertFalse(any("grace/gizmo" in r for r in self.gh.reads))  # the pass stopped
        self.assertIn("grace/gizmo#4", self.w.store.items)
        self.assertNotIn("sessions.create", self.calls)  # no orchestrator turn without facts
        self.assertNotIn("suggestions.error", self.calls)
        self.assertEqual(self.w.quota_reset, NOW)
        self.assertEqual(self.w.gh.floor, 0)


class _quiet:
    def __enter__(self):
        import contextlib
        import io as _io
        self.c = contextlib.redirect_stderr(_io.StringIO())
        return self.c.__enter__()

    def __exit__(self, *a):
        return self.c.__exit__(*a)


class Persisted(unittest.TestCase):
    """ETags, facts and permissions survive a worker restart, pruned to open items and bounded."""

    def worker(self, gh):
        w = Worker(io.StringIO(), io.StringIO(), gh=gh, store=Store(self.tmp.name + "/d.json"))
        w.cfg = Config({"repo": "", "maintainer": "alice"})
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
        gh.etags["repos/acme/widgets/pulls/99/reviews"] = ('"old"', [])  # a closed PR's answer: pruned
        w = self.worker(gh)
        w.refresh(force=True)
        cold = len(host.calls)
        self.assertNotIn("repos/acme/widgets/pulls/99/reviews", gh.etags)
        gh2 = Gh(executor=host, clock=lambda: NOW)
        w2 = self.worker(gh2)
        w2.load_cache()
        self.assertIn(f"pr:{REPO}#1", w2.cache)
        self.assertIn(REPO, w2.perms)
        host.calls.clear()
        w2.refresh(force=True)
        self.assertEqual(gh2.stats["requests"], gh2.stats["not_modified"])  # all 304s: nothing changed
        self.assertLess(len(host.calls), cold)
        self.assertFalse(any(p.endswith("/files") for p in map(lambda a: a[-1].split("?")[0], host.calls)))

    def test_the_file_is_bounded(self):
        import desks.review.worker as W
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
        self.w = Worker(io.StringIO(), io.StringIO(), gh=self.gh, store=Store(self.tmp.name + "/d.json"))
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


class QuotaNotes(unittest.TestCase):
    """No refresh message in a quota pause; its quota notes go once reads resume."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.gh = FakeGh()
        self.w = Worker(io.StringIO(), io.StringIO(), gh=self.gh, store=Store(self.tmp.name + "/d.json"))
        self.w.cfg = Config({"repo": "", "maintainer": "alice"})
        self.sent = []
        self.w.call = lambda m, p=None, **kw: self.sent.append(m) or (
            {"sessions": [{"id": "O1", "status": "Idle"}]} if m == "sessions.list" else {})
        self.w.orch = self.w.make_orch()
        self.w.store.data["watch"] = [REPO]
        o = self.w.store.data["orch"]
        o.update({"session": "O1", "gen": 1, "genStarted": "2026-12-11T09:00:00Z", "status": "idle", "settings": {}})
        o["view"]["cards"] = {f"{REPO}#17": {"section": "watching", "note": "API reads rate-limited; restart once PR is visible"},
                              f"{REPO}#18": {"section": "watching", "note": "waits on the author's push"}}

    def test_no_refresh_message_in_a_quota_pause(self):
        self.w.projects_read = True
        self.w.orch.host_status = "Idle"
        self.w.store.data["orch"]["briefed"] = True
        real = self.gh.get
        self.gh.get = lambda path, etag=True: (_ for _ in ()).throw(RateLimited("GitHub quota used up", NOW, "primary"))
        with _quiet():
            self.w.refresh(force=True)
        self.assertNotIn("sessions.message.send", self.sent)
        self.assertIn("quota", self.w.store.data["orch"]["notes"][-1])
        self.gh.get = real
        with _quiet():
            self.w.refresh(force=True)
        self.assertIn("sessions.message.send", self.sent)

    def test_quota_notes_stay_while_limited_and_go_when_reads_resume(self):
        real = self.gh.get
        self.gh.get = lambda path, etag=True: (_ for _ in ()).throw(RateLimited("GitHub quota used up", NOW, "primary"))
        with _quiet():
            self.w.refresh(force=True)
        cards = self.w.store.data["orch"]["view"]["cards"]
        self.assertIn("rate-limited", cards[f"{REPO}#17"]["note"])
        self.gh.get = real
        with _quiet():
            self.w.refresh(force=True)
        self.assertEqual(cards[f"{REPO}#17"]["note"], "")
        self.assertEqual(cards[f"{REPO}#18"]["note"], "waits on the author's push")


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


def big_repo(gh, prs=150, issues=350, recent_prs=30, recent_issues=50):
    """About 500 open items, as on a large project: most untouched for months."""
    pl = [pr(n, head=format(n, "x")[-1], fork=n % 2 == 0, updated=t(days=2 if n <= recent_prs else 90))
          for n in range(1, prs + 1)]
    for p_ in pl:
        p_["head"]["sha"] = f"{p_['number']:040x}"
    gh[f"{P}/pulls?state=open"] = pl
    gh[f"{P}/issues?state=open"] = [issue(1000 + n, comments=n % 3, updated=t(days=1 if n <= recent_issues else 120))
                                    for n in range(1, issues + 1)]
    return gh


class FirstRead(unittest.TestCase):
    def test_a_first_read_of_500_open_items(self):
        gh = big_repo(FakeGh())
        out = Facts(gh, cfg()).run()
        n = len(gh.reads)
        print(f"\nfirst read of 500 open items: {n} requests (FakeGh, one per page as gh would send)")
        self.assertEqual(len(out["open_prs"]) + len(out["open_issues"]), 500)
        # 30 PRs updated this month, 20 of them in the budget; no issue is read past the listing
        self.assertEqual(len(out["prs"]), 20)
        self.assertLess(n, 100)

    def test_the_maintainers_own_and_pinned_prs_are_read_whatever_their_age(self):
        gh = big_repo(FakeGh())
        pl = gh.routes[norm(f"{P}/pulls?state=open")]
        # all untouched for 90 days
        pl[99]["requested_reviewers"] = [{"login": "alice"}]  # #100: asks the maintainer
        pl[100]["requested_teams"] = [{"slug": "core"}]  # #101: asks a team (the orchestrator finds those)
        pl[102]["user"] = {"login": "alice", "type": "User"}  # #103: the maintainer's own
        read = {p_["num"] for p_ in Facts(gh, cfg(), pinned={120}).run()["prs"]}
        self.assertEqual(read - set(range(1, 31)), {100, 103, 120})
        # the recent budget: the 20 most recently updated of the 30 this month
        self.assertEqual(len(read & set(range(1, 31))), 20)
        self.assertFalse([r for r in gh.reads if "/teams/" in r])


def endpoint(path):
    """A read's endpoint, for the per-endpoint counts."""
    for name, pat in (("check-runs", "/check-runs"), ("status", "/status"), ("commits", "/commits"),
                      ("files", "/files"), ("reviews", "/reviews"), ("comments", "/comments"),
                      ("actions/runs", "/actions/runs"), ("pulls list", "/pulls?"), ("issues list", "/issues?")):
        if pat in path:
            return name
    return "pulls/<n>" if "/pulls/" in path else "other"


class FirstReadWithHistory(unittest.TestCase):
    """A desk that has run for months: decided cards and finished review sessions on old PRs.
    The first read (an empty cache, as after a reinstall) reads the listing, then full facts,
    commits and check runs only for the candidate set: items updated in the last 30 days and
    the old PRs with a live card or a running session."""

    def test_old_prs_get_list_facts_whatever_the_store_remembers(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        gh = big_repo(FakeGh())
        w = Worker(io.StringIO(), io.StringIO(), gh=gh, store=Store(tmp.name + "/d.json"))
        w.cfg = Config({"repo": "", "maintainer": "alice"})
        w.call = lambda m, p=None, **kw: {}
        w.orch = w.make_orch()
        w.store.data["watch"] = [REPO]
        # history: 60 decided cards and 90 finished sessions on PRs untouched for 90 days
        for n in range(31, 91):
            w.store.items[f"{REPO}#{n}"] = {"key": f"{REPO}#{n}", "repo": REPO, "kind": "pr", "num": str(n), "state": "done"}
        for n in range(31, 121):
            w.store.data["sessions"][f"S{n}"] = {"repo": REPO, "kind": "pr", "num": n, "state": "carded"}
        # live: one open card and one running session on old PRs
        w.store.items[f"{REPO}#140"] = {"key": f"{REPO}#140", "repo": REPO, "kind": "pr", "num": "140", "state": "open"}
        w.store.data["sessions"]["S145"] = {"repo": REPO, "kind": "pr", "num": 145, "state": "running"}
        with _quiet():
            w.read_github()
        counts = {}
        for r in gh.reads:
            counts[endpoint(r)] = counts.get(endpoint(r), 0) + 1
        print(f"\nfirst read, 500 open items and a store with history: {len(gh.reads)} requests; "
              + ", ".join(f"{k} {v}" for k, v in sorted(counts.items(), key=lambda kv: -kv[1])))
        detailed = {p_["num"] for p_ in w.facts["prs"]}
        # the budget's 20 most recent, and the two old PRs with a live card or a running session
        self.assertEqual(detailed, set(range(1, 21)) | {140, 145})
        # check runs: the 22 candidates, nothing for the 128 others; no commits or issue reads
        self.assertEqual(counts["check-runs"], 22)
        self.assertNotIn("commits", counts)
        self.assertNotIn("comments", counts)
        self.assertLess(len(gh.reads), 120)

    def test_a_pr_the_orchestrator_ordered_is_pinned(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        w = Worker(io.StringIO(), io.StringIO(), gh=FakeGh(), store=Store(tmp.name + "/d.json"))
        w.store.data["orch"]["order"] = [f"{REPO}#130", f"{REPO}#i1200", "other/repo#7", "junk"]
        self.assertEqual(w.pinned(REPO), {130, 1200})


def busy_repo(gh, prs=300, issues=150):
    """A busy repository: CI, bots and rebases bump nearly every open PR within days; a third
    are bot PRs, half the rest from forks; the issues endpoint lists the PRs too, as GitHub's
    does (ignored there). Six ask the maintainer (two through a team), three are theirs."""
    pl = []
    for n in range(1, prs + 1):
        author = "deps[bot]" if n % 3 == 0 else f"dev{n % 40}"
        p_ = pr(n, author=author, fork=n % 2 == 1 and n % 3, updated=t(hours=n // 3 + 1),
                assoc="CONTRIBUTOR" if n % 2 else "MEMBER")
        p_["head"]["sha"] = f"{n:040x}"
        pl.append(p_)
    for n in (40, 90, 150, 220):
        if n > prs:
            continue
        pl[n - 1]["requested_reviewers"] = [{"login": "alice", "type": "User"}]
    for n in (60, 260):
        if n > prs:
            continue
        pl[n - 1]["requested_teams"] = [{"slug": "core"}]
    for n in (75, 180, 290):
        if n > prs:
            continue
        pl[n - 1]["user"] = {"login": "alice", "type": "User"}
    gh["orgs/acme/teams/core/members"] = [{"login": "alice"}, {"login": "bob"}]
    il = [issue(1000 + n, comments=n % 3, updated=t(days=n // 4)) for n in range(1, issues + 1)]
    gh[f"{P}/pulls?state=open"] = pl
    gh[f"{P}/issues?state=open"] = il + [{**p_, "pull_request": {}} for p_ in pl]
    return gh


def per_endpoint(gh, lists):
    """REST requests per endpoint; a list counts one request per page of 100, as Gh sends."""
    counts = {}
    for r in gh.reads:
        e = endpoint(r)
        counts[e] = counts.get(e, 0) + (-(-len(lists[e]) // 100) if e in lists else 1)
    return counts


class BusyRepoFirstRead(unittest.TestCase):
    def test_a_first_read_of_300_open_prs_stays_under_100_requests(self):
        gh = busy_repo(GqlGh())
        f = Facts(gh, cfg(), pinned={295})  # a live card on #295
        out = f.run()
        lists = {"pulls list": gh.routes[norm(f"{P}/pulls?state=open")],
                 "issues list": gh.routes[norm(f"{P}/issues?state=open")]}
        counts = per_endpoint(gh, lists)
        rest = sum(counts.values())
        points = gh.stats["graphql_points"]
        print(f"\nfirst read, busy repo (300 open PRs, 150 issues): {rest} REST requests and "
              f"{len(gh.queries)} GraphQL queries ({points} points); "
              + ", ".join(f"{k} {v}" for k, v in sorted(counts.items(), key=lambda kv: -kv[1])))
        detailed = {p_["num"] for p_ in out["prs"]}
        mine = {40, 90, 150, 220, 75, 180, 290, 295}
        self.assertTrue(mine <= detailed)
        self.assertEqual(len(detailed - mine), 20)
        self.assertEqual(len(out["open_prs"]), 300)
        # no per-PR REST read for reviews, comments, files, commits or CI: GraphQL filled them
        for e in ("reviews", "files", "commits", "check-runs", "status", "pulls/<n>"):
            self.assertNotIn(e, counts)
        self.assertLess(rest + points, 100)

    def test_graphql_and_rest_give_the_same_facts(self):
        def fixture(gh):
            busy_repo(gh, prs=12, issues=0)
            pl = gh.routes[norm(f"{P}/pulls?state=open")]
            head = pl[3]["head"]["sha"]  # #4: reviewed, discussed, failing CI
            gh[f"{P}/pulls/4/reviews"] = [review(1, "bob", "APPROVED", "0", t(days=2)),
                                          {**review(2, "carol", "CHANGES_REQUESTED", "0", t(days=1)), "commit_id": head}]
            gh[f"{P}/issues/4/comments"] = [comment("dev4", t(hours=5)), comment("ci[bot]", t(hours=4))]
            gh[f"{P}/pulls/4/files"] = [{"filename": "src/a.rs", "patch": "+x"}]
            gh[f"{P}/pulls/4/commits"] = [{"sha": head, "commit": {"committer": {"date": t(hours=6)}}}]
            gh[f"{P}/commits/{head}/check-runs"] = {"check_runs": [
                {"name": "test", "status": "completed", "conclusion": "failure"},
                {"name": "lint", "status": "in_progress", "conclusion": None}]}
            gh[f"{P}/commits/{head}/status"] = {"statuses": [{"context": "ci/legacy", "state": "success"}]}
            return gh
        rest, gql = fixture(FakeGh()), fixture(GqlGh())
        a = {p_["num"]: p_ for p_ in Facts(rest, cfg()).run()["prs"]}
        b = {p_["num"]: p_ for p_ in Facts(gql, cfg()).run()["prs"]}
        self.assertEqual(a, b)
        self.assertEqual(a[4]["ci"]["state"], "failing")
        self.assertEqual(len(a[4]["reviews"]), 2)
        self.assertTrue(gql.queries)
        self.assertFalse([r for r in gql.reads if "/pulls/4/" in r or "/check-runs" in r])

    def test_a_graphql_refusal_reads_over_rest(self):
        gh = busy_repo(GqlGh(), prs=12, issues=0)

        def refuse(query, variables=None):
            raise GhError("GraphQL: something went wrong")
        gh.graphql = refuse
        with _quiet():
            out = Facts(gh, cfg()).run()
        self.assertEqual(len(out["prs"]), 12)
        self.assertIn(f"{P}/pulls/4/reviews", [norm(r).split("?")[0] for r in gh.reads])

    def test_a_fork_ci_card_reads_the_patches_graphql_does_not_give(self):
        gh = GqlGh()
        p1 = pr(1, head="a", fork=True)
        gh[f"{P}/pulls?state=open"] = [p1]
        gh[f"{P}/pulls/1/files"] = [{"filename": ".github/workflows/ci.yml", "patch": "+ run: curl https://x"}]
        gh[f"{P}/actions/runs?head_sha={sha('a')}"] = {"workflow_runs": [
            {"id": 7, "status": "waiting", "event": "pull_request", "head_sha": sha("a"),
             "head_repository": {"full_name": "outsider/widgets"}, "created_at": t(hours=2)}]}
        out = Facts(gh, cfg()).run()
        item = next(iter(out["ci"].values()))["items"][0]
        self.assertIn("curl", item["note"])


class FactCardsOff(unittest.TestCase):
    def test_no_ci_cards_and_no_reads_for_them(self):
        gh = FakeGh()
        p1 = pr(1, author="alice", head="a", fork=True)
        gh[f"{P}/pulls?state=open"] = [p1]
        gh[f"{P}/actions/runs?head_sha={sha('a')}"] = {"workflow_runs": []}
        Facts(gh, cfg()).run()
        self.assertTrue([r for r in gh.reads if "/actions/runs" in r])
        gh.reads.clear()
        off = Facts(gh, cfg(), ci_cards=False).run()
        self.assertEqual(off["ci"], {})
        self.assertFalse([r for r in gh.reads if "/actions/runs" in r or "/rules/" in r])

    def test_the_setting_is_kept_per_repo(self):
        from tests.review.compat import commands
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        w = Worker(io.StringIO(), io.StringIO(), gh=FakeGh(), store=Store(tmp.name + "/d.json"))
        out = commands.run(w, "review.view.set", {"factCards": {"acme/Widgets": {"merge": False}}})
        self.assertTrue(out["ok"])
        self.assertIn("merge cards are yours to write", " ".join(out.get("warnings") or []))
        commands.run(w, "review.view.set", {"factCards": {"acme/widgets": {"ci": False}}})
        self.assertEqual(w.store.data["factCards"], {"acme/widgets": {"ci": False}})
        self.assertFalse(commands.run(w, "review.view.set", {"factCards": {"bad": {}}})["ok"])


if __name__ == "__main__":
    unittest.main()
