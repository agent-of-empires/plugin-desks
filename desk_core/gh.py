"""The desk's own GitHub reads, through the gh CLI: who is signed in, how much of the hourly
quota is left (`rate`), which the session floor reads, and the watch on each item's PR, whose
conditional reads (`get_cached`) cost no quota while nothing changed. After a refusal for GitHub's
limit it asks nothing until the time GitHub gave (`refused`), whatever the count says: one account may
have several counts. The desk writes nothing to GitHub; the orchestrator and its sessions use gh themselves."""
import json
import os
import re
import contextlib
import subprocess
import time

WAIT = 60  # after a refusal that says no time; doubled at each further one, up to WAIT_MOST
WAIT_MOST = 3600
SHARED_FOR = 300  # seconds the desks share one read of a list
FAST_OVER = 300  # seconds between two looks at how fast the requests left fall
FAST = 100  # the part of the hour's requests that others may use in a minute: 50 of 5,000


class GhError(Exception):
    def __init__(self, msg, status=None):
        super().__init__(msg)
        self.status = status  # the HTTP status GitHub answered, else None


class LimitError(GhError):
    """GitHub refused for its request limit, or the desk still waits after such a refusal."""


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
    """One line: gh's message without the `gh: ` prefix, at most 120 characters."""
    line = next((x for x in str(msg).splitlines() if x.strip()), str(msg)).strip()
    return (line[4:] if line.startswith("gh: ") else line)[:120]


def lowest(was, left, limit, reset):
    """The count to go by: the one with the least left, until it starts again."""
    if was.get("reset", 0) > time.time() and was["reset"] != reset and was["remaining"] < left:
        return was
    return {"remaining": left, "limit": limit, "reset": reset}


def logins():
    """gh's own file of logins as it is now: gh writes it when another one is chosen."""
    folder = os.environ.get("GH_CONFIG_DIR") or os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "gh")
    try:
        at = os.stat(os.path.join(folder, "hosts.yml"))
    except OSError:
        return None
    return at.st_ino, at.st_mtime_ns, at.st_size


class Login:
    """Which login gh reads as: its page, as the answer to the last question had it. None until then, and once gh's file of logins changed."""
    asked, said = 0, (None, 0, None)  # said: (its page, which question it was, the file then)

    def asking(self):
        self.asked += 1
        return self.asked, logins()

    def told(self, url, asking):
        if url and asking[0] >= self.said[1]:  # an answer may come after that to a later question
            self.said = (url, *asking)

    @property
    def viewer(self):
        return self.said[0] if self.said[2] == logins() else None


class Gh(Login):
    def __init__(self, binary=None, executor=None):
        self.binary = binary or os.environ.get("DESK_GH", "gh")
        self.executor = executor or self._exec
        self.rate = {}  # remaining, limit, reset (epoch): the core quota, of the count with the least left
        self.points = {}  # the same of GraphQL's points
        self.refused = {}  # "core" | "graphql" -> {at, until} (epoch): GitHub refused, and when to ask again
        self.refusals = 0  # in a row
        self.fast = None  # {perMinute, left, reset, at}: others use the quota unusually fast
        self.marks = {}  # a count's reset -> what was left of it when last looked at, for `fast`
        self.used = 0  # what the desk itself used
        self.lists = {}  # path -> (when, etag, body): what get_shared last read
        # around each gh process the worker gives up its lock, so page actions never wait on GitHub
        self.waiting = contextlib.nullcontext

    def _exec(self, args):
        try:
            r = subprocess.run([self.binary, *args], capture_output=True, text=True, timeout=60,
                               stdin=subprocess.DEVNULL)
        except FileNotFoundError as e:
            raise GhError(f"gh not found: {e}") from e
        except subprocess.TimeoutExpired as e:
            raise GhError("gh timed out") from e
        return r.returncode, r.stdout, r.stderr

    def get(self, path):
        return self.get_cached(path)[1]

    def get_shared(self, path):
        """A list that several desks read: one conditional read in SHARED_FOR, the same body to each. A desk tells what is
        new in it by what it saw itself."""
        now = time.time()
        at, etag, was = self.lists.get(path, (0, None, None))
        if 0 <= now - at < SHARED_FOR:
            return was
        status, body, etag = self.get_cached(path, etag)
        body = was if status == 304 else body
        if self.lists.get(path, (0,))[0] <= now:  # a read begun later may have ended while this one ran
            self.lists[path] = (now, etag, body)
        return body

    def get_cached(self, path, etag=None):
        """A conditional read: (status, body, etag). With the etag of an earlier answer, GitHub answers
        304 and no body when nothing changed, and a 304 does not count against the quota."""
        status, headers, body, code, err = self.ask("core", [*(["-H", f"If-None-Match: {etag}"] if etag else []), path])
        self.used += status != 304 and path != "rate_limit"
        self.note_rate(headers)
        if status == 304:
            return 304, None, headers.get("etag") or etag
        if status is None or status >= 400 or code:
            raise GhError((err or body or "").strip()[:400] or f"gh exit {code}", status)
        return status, json.loads(body) if body.strip() else None, headers.get("etag")

    def graphql(self, query):
        """A GraphQL read's data. Its points are a quota of their own, not the core one. One part that
        failed (a PR that is gone) leaves the others; no data at all is an error."""
        _, headers, body, code, err = self.ask("graphql", ["graphql", "-f", f"query={query}"])
        self.note_rate(headers)
        try:
            data = (json.loads(body) or {}).get("data")
        except (ValueError, AttributeError):
            data = None
        if not data:
            raise GhError((err or body or "").strip()[:400] or f"gh exit {code}")
        return data

    def ask(self, what, args):
        """One request: (status, headers, body, exit code, stderr). LimitError when GitHub refuses it for its
        limit, and with no request while an earlier refusal stands."""
        wait = self.refused.get(what) or {}
        if wait.get("until", 0) > time.time():
            raise LimitError("GitHub's request limit is used up; the desk waits")
        with self.waiting():
            code, out, err = self.executor(["api", "-i", *args])
        status, headers, body = parse_http(out)
        said = ""  # GitHub's error alone: a GraphQL answer that failed in part has the PRs' own texts in its body
        if code or (status or 0) >= 400:
            said = f"{err}\n{body if (status or 0) >= 400 else ''}".lower()
        if status == 429 or "rate limit" in said or (status == 403 and "retry-after" in headers):
            self.refuse(what, headers, "secondary" in said)
            raise LimitError((err or body).strip()[:400] or "GitHub's request limit", status)
        self.refusals = 0
        return status, headers, body, code, err

    def refuse(self, what, headers, secondary):
        """When to ask again: what GitHub says (Retry-After, or when its count starts again), else in a minute,
        longer each time. A secondary limit is on all requests. A longer wait that still runs stands."""
        at = time.time()
        self.refusals += 1
        after, reset = (int(v) if (v := headers.get(k, "")).isdigit() else 0 for k in ("retry-after", "x-ratelimit-reset"))
        if after:
            wait = after
        elif reset > at and not secondary:
            wait = reset - at
        else:
            wait = min(WAIT * 2 ** min(self.refusals - 1, 6), WAIT_MOST)
        for k in ("core", "graphql") if secondary else (what,):
            if at + wait > (self.refused.get(k) or {}).get("until", 0):
                self.refused[k] = {"at": at, "until": at + wait}

    def note_rate(self, headers):
        of = headers.get("x-ratelimit-resource", "core")
        if of in ("core", "graphql") and "x-ratelimit-remaining" in headers:
            try:
                got = int(headers["x-ratelimit-remaining"]), int(headers.get("x-ratelimit-limit") or 0), int(headers.get("x-ratelimit-reset") or 0)
            except ValueError:
                return
            if of == "core":
                self.count(*got)
            else:
                self.points = lowest(self.points, *got)

    def count(self, left, limit, reset):
        """What is left of one of the account's counts. The lowest one stands until it starts again."""
        now = time.time()
        self.rate = lowest(self.rate, left, limit, reset)
        self.marks = {k: m for k, m in self.marks.items() if k > now}
        m = self.marks.setdefault(reset, {"at": now, "left": left, "used": self.used})
        if now - m["at"] >= FAST_OVER:
            per = (m["left"] - left - (self.used - m["used"])) * 60 / (now - m["at"])
            if per >= max(limit, 5000) / FAST:
                self.fast = {"perMinute": round(per), "left": left, "reset": reset, "at": now}
            self.marks[reset] = {"at": now, "left": left, "used": self.used}

    def read_rate(self):
        """The core quota now (rate_limit itself is not counted against it)."""
        core = ((self.get("rate_limit") or {}).get("resources") or {}).get("core") or {}
        if "remaining" in core:
            self.count(int(core["remaining"]), int(core.get("limit") or 0), int(core.get("reset") or 0))
        return self.rate
