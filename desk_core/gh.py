"""The desk's own GitHub reads, through the gh CLI: who is signed in, how much of the hourly
quota is left (`rate`), which the session floor reads, and the watch on each item's PR, whose
conditional reads (`get_cached`) cost no quota while nothing changed. The desk writes nothing to
GitHub; the orchestrator and its sessions use gh themselves."""
import json
import os
import re
import contextlib
import subprocess


class GhError(Exception):
    def __init__(self, msg, status=None):
        super().__init__(msg)
        self.status = status  # the HTTP status GitHub answered, else None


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


class Gh:
    def __init__(self, binary=None, executor=None):
        self.binary = binary or os.environ.get("DESK_GH", "gh")
        self.executor = executor or self._exec
        self.rate = {}  # remaining, limit, reset (epoch): the core quota, from the latest answer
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

    def get_cached(self, path, etag=None):
        """A conditional read: (status, body, etag). With the etag of an earlier answer, GitHub answers
        304 and no body when nothing changed, and a 304 does not count against the quota."""
        with self.waiting():
            code, out, err = self.executor(["api", "-i", *(["-H", f"If-None-Match: {etag}"] if etag else []), path])
        status, headers, body = parse_http(out)
        self.note_rate(headers)
        if status == 304:
            return 304, None, headers.get("etag") or etag
        if status is None or status >= 400 or code:
            raise GhError((err or body or "").strip()[:400] or f"gh exit {code}", status)
        return status, json.loads(body) if body.strip() else None, headers.get("etag")

    def graphql(self, query):
        """A GraphQL read's data. Its points are a quota of their own, not the core one. One part that
        failed (a PR that is gone) leaves the others; no data at all is an error."""
        with self.waiting():
            code, out, err = self.executor(["api", "-i", "graphql", "-f", f"query={query}"])
        _, headers, body = parse_http(out)
        self.note_rate(headers)
        try:
            data = (json.loads(body) or {}).get("data")
        except (ValueError, AttributeError):
            data = None
        if not data:
            raise GhError((err or body or "").strip()[:400] or f"gh exit {code}")
        return data

    def note_rate(self, headers):
        if headers.get("x-ratelimit-resource", "core") == "core" and "x-ratelimit-remaining" in headers:
            try:
                self.rate = {"remaining": int(headers["x-ratelimit-remaining"]),
                             "limit": int(headers.get("x-ratelimit-limit") or 0),
                             "reset": int(headers.get("x-ratelimit-reset") or 0)}
            except ValueError:
                pass

    def read_rate(self):
        """The core quota now (rate_limit itself is not counted against it)."""
        core = ((self.get("rate_limit") or {}).get("resources") or {}).get("core") or {}
        if "remaining" in core:
            self.rate = {"remaining": int(core["remaining"]), "limit": int(core.get("limit") or 0),
                         "reset": int(core.get("reset") or 0)}
        return self.rate
