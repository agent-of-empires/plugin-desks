"""GitHub access through the gh CLI: REST, GraphQL reads (`graphql`), `gh pr merge` and
`gh pr ready`.

Reads go through `get`; every write goes through `write`, `merge` or `ready`, which only a
desk's effect commands call, carrying out a decision from the page.

Reads are conditional: each answer's ETag is kept and sent back as If-None-Match, and a
304 Not Modified (which GitHub does not count against the rate limit) returns the kept
body. Every answer's X-RateLimit-* headers update `rate`. A rate-limit refusal (403 or 429,
primary or secondary) raises RateLimited and blocks every read until GitHub's reset; while
`floor` is set (the worker's periodic read), a read is refused before it is sent once fewer
than `floor` requests are left, so the desk never drains a quota the account's other tools share.
"""
import json
import os
import re
import contextlib
import subprocess
import threading
import time
from collections import OrderedDict

PAGE = 100
MAX_PAGES = 10
ETAGS = 1500  # conditional-read entries kept, least recently used dropped first
SECONDARY_WAIT = 60  # GitHub: wait at least a minute after a secondary limit with no Retry-After,
SECONDARY_MAX = 15 * 60  # doubling for each one in a row, up to this


class GhError(Exception):
    def __init__(self, msg, detail=None, status=None):
        super().__init__(msg)
        self.detail = detail or msg
        self.status = status  # the HTTP status of a read GitHub answered, else None


class RateLimited(GhError):
    """No read until `reset` (epoch seconds). kind: primary, secondary, or floor (the desk's
    own reserve, nothing refused by GitHub)."""

    def __init__(self, msg, reset, kind, detail=None):
        super().__init__(msg, detail, 429)
        self.reset, self.kind = reset, kind


def parse_http(out):
    """gh api -i output -> (status, headers with lower-case names, body); status None when
    the output does not start with a status line (gh failed before any HTTP answer)."""
    text = out.replace("\r\n", "\n")
    m = re.match(r"HTTP/[\d.]+ (\d{3})[^\n]*\n", text)
    if not m:
        return None, {}, out
    head, _, body = text[m.end():].partition("\n\n")
    headers = {}
    for line in head.split("\n"):
        k, sep, v = line.partition(":")
        if sep:
            headers[k.strip().lower()] = v.strip()
    return int(m.group(1)), headers, body


def short_reason(msg):
    """One line for the page: gh's message without the `gh: ` prefix, at most 120 chars."""
    line = next((x for x in str(msg).splitlines() if x.strip()), str(msg)).strip()
    return (line[4:] if line.startswith("gh: ") else line)[:120]


class Gh:
    def __init__(self, binary=None, runner=None, executor=None, clock=time.time):
        self.binary = binary or os.environ.get("DESK_GH", "gh")
        self.runner = runner or self._run
        self.executor = executor or self._exec
        self.clock = clock
        self.etags = OrderedDict()  # path -> (etag, parsed body)
        self.rate = {}  # remaining, limit, reset (epoch), resource: from the latest answer
        self.blocked = None  # RateLimited, until its reset
        self.secondary_hits = 0  # secondary limits in a row, for the growing wait
        self.local = threading.local()  # the floor is the reading thread's: a click's post never meets it
        self.stats = {"requests": 0, "not_modified": 0, "graphql": 0, "graphql_points": 0}
        self.progress = None  # called after each answered read: the worker's read progress
        # a context manager the worker sets: around each gh process it gives up the worker's lock,
        # so page actions run while a read waits on GitHub
        self.waiting = contextlib.nullcontext

    @property
    def floor(self):
        return getattr(self.local, "floor", 0)

    @floor.setter
    def floor(self, v):
        self.local.floor = v

    def _exec(self, args, stdin=None):
        try:
            r = subprocess.run([self.binary, *args], input=stdin, capture_output=True,
                               text=True, timeout=120)
        except FileNotFoundError as e:
            raise GhError(f"gh not found: {e}") from e
        except subprocess.TimeoutExpired as e:
            raise GhError("gh timed out") from e
        return r.returncode, r.stdout, r.stderr

    def _run(self, args, stdin=None):
        with self.waiting():
            code, out, err = self.executor(args, stdin)
        if code:
            raise GhError((err or out).strip()[:400] or f"gh exit {code}")
        return out

    # the budget -----------------------------------------------------------------------
    def note_rate(self, headers):
        if headers.get("x-ratelimit-resource", "core") != "core" or "x-ratelimit-remaining" not in headers:
            return
        try:
            self.rate = {"remaining": int(headers["x-ratelimit-remaining"]),
                         "limit": int(headers.get("x-ratelimit-limit") or 0),
                         "reset": int(headers.get("x-ratelimit-reset") or 0), "resource": "core"}
        except ValueError:
            pass

    def check_budget(self):
        """Raise RateLimited instead of sending a read GitHub would refuse, or one below the floor."""
        now = self.clock()
        if self.blocked and self.blocked.reset > now:
            raise self.blocked
        self.blocked = None
        r = self.rate
        if self.floor and r and r["remaining"] < self.floor and r["reset"] > now:
            raise RateLimited(f"GitHub quota low: {r['remaining']} of {r['limit']} requests left",
                              r["reset"], "floor",
                              f"{r['remaining']} of {r['limit']} core requests left; the desk stops "
                              f"reading below {self.floor} so other tools on the account keep some.")

    def refusal(self, status, headers, body, err):
        """A RateLimited for a 403/429 rate-limit answer, else None. Judged from the reply
        itself, never from GET /rate_limit: GitHub refuses with "API rate limit exceeded" for
        limits that endpoint does not show (an organization's, a secondary one), so a reply
        whose x-ratelimit-remaining is not 0 is a secondary limit."""
        text = f"{body} {err}".lower()
        if status not in (403, 429) or not ("rate limit" in text or headers.get("x-ratelimit-remaining") == "0"
                                            or "retry-after" in headers):
            return None
        now = int(self.clock())
        secondary = "secondary" in text or "retry-after" in headers or headers.get("x-ratelimit-remaining") != "0"
        if "retry-after" in headers:
            try:
                reset = now + max(int(headers["retry-after"]), 1)
            except ValueError:
                reset = now + SECONDARY_WAIT
        elif not secondary:
            reset = int(headers.get("x-ratelimit-reset") or 0) or now + SECONDARY_WAIT
        else:
            reset = now + min(SECONDARY_WAIT * 2 ** self.secondary_hits, SECONDARY_MAX)
        if secondary:
            self.secondary_hits += 1
        kind = "secondary" if secondary else "primary"
        rid = headers.get("x-github-request-id")
        left = headers.get("x-ratelimit-remaining")
        detail = (f"{'Secondary' if secondary else 'Primary'} rate limit"
                  f"{' (' + headers['x-ratelimit-resource'] + ')' if headers.get('x-ratelimit-resource') else ''}"
                  f"{', ' + left + ' left in that bucket' if left else ''}"
                  f"{', Retry-After ' + headers['retry-after'] + 's' if 'retry-after' in headers else ''}, "
                  f"HTTP {status}{', request id ' + rid if rid else ''}: {short_reason(err or body)}")
        return RateLimited("GitHub quota used up", max(reset, now + 1), kind, detail)

    # reads ----------------------------------------------------------------------------
    def get(self, path, etag=True, accept=None):
        """GET path. etag=False for answers that never change (a head's files), which are not kept."""
        self.check_budget()
        kept = self.etags.get(path) if etag else None
        args = ["api", "-i", *(["-H", f"If-None-Match: {kept[0]}"] if kept else []),
                *(["-H", f"Accept: {accept}"] if accept else []), path]
        with self.waiting():
            code, out, err = self.executor(args, None)
        self.stats["requests"] += 1
        if self.progress:
            self.progress()
        status, headers, body = parse_http(out)
        self.note_rate(headers)
        if status is not None and status < 400:
            self.secondary_hits = 0
        if status == 304 and kept:
            self.stats["not_modified"] += 1
            self.etags.move_to_end(path)
            return kept[1]
        if status is None or status >= 400 or code:
            limited = self.refusal(status, headers, body, err)
            if limited:
                self.blocked = limited
                raise limited
            msg = (err or body or "").strip()[:400] or f"gh exit {code}"
            rid = headers.get("x-github-request-id")
            raise GhError(msg, f"{msg}{' (request id ' + rid + ')' if rid else ''}", status)
        data = json.loads(body) if body.strip() else None
        if etag and headers.get("etag"):
            self.etags[path] = (headers["etag"], data)
            self.etags.move_to_end(path)
            while len(self.etags) > ETAGS:
                self.etags.popitem(last=False)
        return data

    def graphql(self, query, variables=None):
        """One GraphQL query; returns its data. Counted apart from REST: GitHub charges GraphQL
        in points from its own bucket (the query asks for rateLimit { cost })."""
        self.check_budget()
        args = ["api", "-i", "graphql", "--input", "-"]
        with self.waiting():
            code, out, err = self.executor(args, json.dumps({"query": query, "variables": variables or {}}))
        self.stats["graphql"] += 1
        if self.progress:
            self.progress()
        status, headers, body = parse_http(out)
        if status is None or status >= 400 or code:
            limited = self.refusal(status, headers, body, err)
            if limited:
                self.blocked = limited
                raise limited
            msg = (err or body or "").strip()[:400] or f"gh exit {code}"
            raise GhError(msg, msg, status)
        try:
            reply = json.loads(body) if body.strip() else {}
        except ValueError:
            reply = None
        if not isinstance(reply, dict):
            raise GhError("GraphQL: not a JSON object", f"GraphQL answered: {body[:200]}", status)
        if reply.get("errors") and not reply.get("data"):
            msg = "; ".join(str(e.get("message")) for e in reply["errors"][:3])[:400]
            raise GhError(f"GraphQL: {msg}", f"GraphQL: {msg}", status)
        data = reply.get("data") or {}
        cost = (data.get("rateLimit") or {}).get("cost")
        self.stats["graphql_points"] += cost if isinstance(cost, int) else 1
        return data

    # the kept answers, across restarts --------------------------------------------------
    def dump_etags(self):
        """[[path, etag, body], ...], least recently used first."""
        return [[p, e, b] for p, (e, b) in self.etags.items()]

    def load_etags(self, rows):
        for row in rows or []:
            if isinstance(row, list) and len(row) == 3 and isinstance(row[0], str) and isinstance(row[1], str):
                self.etags[row[0]] = (row[1], row[2])
        while len(self.etags) > ETAGS:
            self.etags.popitem(last=False)

    def get_all(self, path, key=None, etag=True):
        """Page through a list endpoint with per_page/page (no --paginate: its output shape
        varies across gh versions). key names the list inside an object response."""
        sep = "&" if "?" in path else "?"
        items = []
        for page in range(1, MAX_PAGES + 1):
            data = self.get(f"{path}{sep}per_page={PAGE}&page={page}", etag=etag)
            chunk = (data or {}).get(key, []) if key else (data or [])
            items.extend(chunk)
            if len(chunk) < PAGE:
                break
        return items

    def write(self, method, path, body=None):
        assert method in ("POST", "PUT", "PATCH", "DELETE"), method
        args = ["api", "-X", method, path]
        stdin = None
        if body is not None:
            args += ["--input", "-"]
            stdin = json.dumps(body)
        out = self.runner(args, stdin)
        return json.loads(out) if out.strip() else None

    def merge(self, repo, number, head, how=None, admin=False):
        """Merge a PR (how: squash, merge or rebase) or, with no strategy, add it to its
        branch's merge queue; pinned to the head the maintainer saw. admin: --admin, which
        bypasses branch protection (only desk.merge.admin passes it)."""
        return self.runner(["pr", "merge", str(number), "-R", repo, "--match-head-commit", head,
                            *([f"--{how}"] if how else []), *(["--admin"] if admin else [])]).strip()

    def ready(self, repo, number):
        """Mark a draft PR ready for review (REST has no endpoint for it)."""
        return self.runner(["pr", "ready", str(number), "-R", repo]).strip()
