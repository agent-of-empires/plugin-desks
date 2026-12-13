#!/usr/bin/env python3
"""A fake `gh` for the end-to-end rig. Nothing reaches GitHub.

State lives in the rig directory given by $E2E_STATE (the wrapper the rig writes bakes it in):
  gh-routes.json   fixture JSON keyed by API path (query sorted, per_page/page dropped)
  gh-control.json  {"latency_ms": {"read": 0, "write": 0}, "slow_match": "",  (latency only for targets holding it)
                    "fail": [{"method": "POST", "match": "/reviews", "message": "...", "times": 1}]}
  gh-calls.jsonl   every invocation (argv, time)
  gh-reads.jsonl   every GET answered: path, status (200, or 304 for an If-None-Match that
                   still matches), time; the spec counts a read pass's requests here
  gh-writes.jsonl  every write: reviews, comments, dismissals, labels, closes, run approvals, merges

Writes change the routes the way GitHub would (a posted review is listed by the reviews
endpoint, a dismissal marks the review DISMISSED, a merge closes the PR), so the worker's
"already posted" checks and later reads see them. Approving a run that is not from a fork
pull request fails with GitHub's own 403 message.
"""
import fcntl
import hashlib
import json
import os
import re
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timezone

STATE = os.environ["E2E_STATE"]
ME = "alice"


def path(name):
    return os.path.join(STATE, name)


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def append(name, obj):
    with open(path(name), "a") as f:
        f.write(json.dumps(obj) + "\n")


@contextmanager
def locked():
    with open(path("gh.lock"), "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        yield


def load(name, default):
    try:
        with open(path(name)) as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return default


def save(name, obj):
    tmp = path(name + ".tmp")
    with open(tmp, "w") as f:
        json.dump(obj, f)
    os.replace(tmp, path(name))


def norm(p):
    base, _, q = p.partition("?")
    parts = sorted(x for x in q.split("&") if x and not re.match(r"(per_page|page|sort|direction)=", x))
    return base + ("?" + "&".join(parts) if parts else "")


def fail(msg, code=1):
    print(msg, file=sys.stderr)
    sys.exit(code)


def control(kind, method, target):
    """Apply the configured latency, and fail when a matching failure is armed."""
    with locked():
        ctl = load("gh-control.json", {})
        rules = ctl.get("fail") or []
        hit = None
        for r in rules:
            if (r.get("method", method) == method and r.get("match", "") in target
                    and r.get("times", 1) != 0):
                hit = r
                if r.get("times", 1) > 0:
                    r["times"] = r.get("times", 1) - 1
                break
        if hit:
            save("gh-control.json", ctl)
    delay = ((ctl.get("latency_ms") or {}).get(kind) or 0) / 1000
    if delay and ctl.get("slow_match", "") in target:
        time.sleep(delay)
    if hit:
        fail(hit.get("message") or "gh: injected failure (HTTP 500)")


def read(p):
    key = norm(p)
    page = int((re.search(r"(?:\?|&)page=(\d+)", p) or [0, 1])[1])
    routes = load("gh-routes.json", {})
    if key in routes:
        v = routes[key]
        return [] if page > 1 and isinstance(v, list) else v
    base = key.partition("?")[0]
    if base.endswith(("/check-runs", "/status")) or "/actions/runs" in base:
        return {}
    if re.search(r"/rules/branches/", base):
        return []
    if base.endswith(("/reviews", "/comments", "/files", "/commits", "/members", "/pulls", "/issues", "/labels")):
        return []
    fail(f"gh: Not Found (HTTP 404) [fake gh: no route for {key}]")


STATES = {"APPROVE": "APPROVED", "REQUEST_CHANGES": "CHANGES_REQUESTED", "COMMENT": "COMMENTED"}


def write(method, p, body):
    """Record the write and apply it to the routes."""
    with locked():
        routes = load("gh-routes.json", {})
        seq = load("gh-seq.json", {"id": 9000})
        seq["id"] += 1
        rid = seq["id"]
        save("gh-seq.json", seq)
        out = {}
        m = re.match(r"repos/([^/]+/[^/]+)/(.*)$", p)
        repo, rest = (m.group(1), m.group(2)) if m else ("", p)
        if method == "POST" and re.fullmatch(r"pulls/\d+/reviews", rest):
            r = {"id": rid, "user": {"login": ME, "type": "User"}, "state": STATES.get(body.get("event"), "COMMENTED"),
                 "body": body.get("body", ""), "commit_id": body.get("commit_id", ""), "submitted_at": now(),
                 "author_association": "OWNER"}
            routes.setdefault(f"repos/{repo}/{rest}", []).append(r)
            out = r
        elif method == "PUT" and re.fullmatch(r"pulls/\d+/reviews/\d+/dismissals", rest):
            n, review_id = re.findall(r"\d+", rest)
            for r in routes.get(f"repos/{repo}/pulls/{n}/reviews", []):
                if str(r.get("id")) == review_id:
                    r["state"] = "DISMISSED"
            one = routes.get(f"repos/{repo}/pulls/{n}/reviews/{review_id}")
            if isinstance(one, dict):
                one["state"] = "DISMISSED"
            out = {"id": int(review_id), "state": "DISMISSED"}
        elif method == "POST" and re.fullmatch(r"issues/\d+/comments", rest):
            c = {"id": rid, "user": {"login": ME, "type": "User"}, "body": body.get("body", ""),
                 "created_at": now(), "updated_at": now(), "author_association": "OWNER"}
            routes.setdefault(f"repos/{repo}/{rest}", []).append(c)
            out = c
        elif method == "POST" and re.fullmatch(r"actions/runs/\d+/approve", rest):
            run_id = int(re.findall(r"\d+", rest)[0])
            run = None
            for k, v in routes.items():
                if "/actions/runs" in k and isinstance(v, dict):
                    run = next((r for r in v.get("workflow_runs", []) if r.get("id") == run_id), run)
            src = ((run or {}).get("head_repository") or {}).get("full_name", "").lower()
            if not run or run.get("event") != "pull_request" or src == repo.lower() \
                    or run.get("conclusion") != "action_required":
                fail("gh: This run is not from a fork pull request or queued by the Actions bot (HTTP 403)")
            run.update({"status": "queued", "conclusion": None})
        elif method == "PATCH" and re.fullmatch(r"(pulls|issues)/\d+", rest):
            for k in (f"repos/{repo}/{rest}", f"repos/{repo}/{rest.replace('issues', 'pulls')}"):
                if isinstance(routes.get(k), dict):
                    routes[k].update(body or {})
            out = {"state": (body or {}).get("state")}
        save("gh-routes.json", routes)
        append("gh-writes.jsonl", {"t": time.time(), "at": now(), "method": method, "path": p, "body": body})
        return out


def merge(args):
    n = args[2]
    repo = args[args.index("-R") + 1]
    head = args[args.index("--match-head-commit") + 1]
    how = next((a[2:] for a in args if a in ("--squash", "--merge", "--rebase")), None)
    admin = "--admin" in args
    with locked():
        routes = load("gh-routes.json", {})
        p = routes.get(f"repos/{repo}/pulls/{n}") or {}
        if (p.get("head") or {}).get("sha") != head:
            fail(f"gh: head moved; expected {head[:7]} (HTTP 409)")
        p.update({"state": "closed", "merged": True})
        save("gh-routes.json", routes)
        append("gh-writes.jsonl", {"t": time.time(), "at": now(), "method": "MERGE",
                                   "path": f"repos/{repo}/pulls/{n}/merge", "body": {"head": head, "how": how, **({"admin": True} if admin else {})}})
    print(f"Merged pull request #{n}" if how else f"Pull request #{n} will be added to the merge queue")


def answer(p, data, include, tag):
    """Print a read's answer as gh api does: with -i, a status line, headers (an ETag from the
    body, a rate limit that never runs out) and the body; a matching If-None-Match gets a 304,
    which gh reports as exit 1."""
    body = json.dumps(data)
    etag = '"' + hashlib.sha1(body.encode()).hexdigest()[:20] + '"'
    status = 304 if include and tag == etag else 200
    append("gh-reads.jsonl", {"t": time.time(), "path": p, "status": status})
    if not include:
        print(body)
        return
    head = f"Etag: {etag}\r\nX-Ratelimit-Limit: 5000\r\nX-Ratelimit-Remaining: 4999\r\nX-Ratelimit-Reset: {int(time.time()) + 3600}\r\nX-Ratelimit-Resource: core\r\n"
    if status == 304:
        print(f"HTTP/2.0 304 Not Modified\r\n{head}\r\n")
        fail("gh: HTTP 304")
    print(f"HTTP/2.0 200 OK\r\n{head}\r\n{body}")


def main():
    args = sys.argv[1:]
    append("gh-calls.jsonl", {"t": time.time(), "argv": args})
    if args[:1] == ["--version"]:
        print("gh version 2.99.0 (fake, e2e rig)")
        return
    if args[:2] == ["auth", "status"]:
        print(f"github.com\n  Logged in to github.com account {ME} (fake e2e rig)")
        return
    if args[:2] == ["pr", "merge"]:
        control("write", "MERGE", f"pulls/{args[2]}/merge")
        merge(args)
        return
    if args[:1] != ["api"]:
        fail(f"fake gh: unsupported command {args!r}")
    method = "GET"
    if "-X" in args:
        method = args[args.index("-X") + 1]
    elif "--method" in args:
        method = args[args.index("--method") + 1]
    flags_with_value = ("-X", "--method", "-H", "--header", "--input")
    p = next(a for i, a in enumerate(args[1:], 1) if not a.startswith("-") and args[i - 1] not in flags_with_value)
    tag = next((args[i + 1].split(":", 1)[1].strip() for i, a in enumerate(args[:-1])
                if a in ("-H", "--header") and args[i + 1].lower().startswith("if-none-match:")), None)
    body = None
    if "--input" in args:
        raw = sys.stdin.read()
        body = json.loads(raw) if raw.strip() else None
    if p == "graphql":
        # a read (the desk's first-read batch of PRs); the rig serves REST only, so the desk
        # reads those PRs over REST, as it does when GitHub refuses a GraphQL batch
        control("read", "POST", p)
        print('HTTP/2.0 200 OK\r\n\r\n{"data": null, "errors": [{"message": "fake gh: no GraphQL in the rig"}]}')
        return
    if method == "GET":
        control("read", "GET", p)
        answer(p, read(p), "-i" in args or "--include" in args, tag)
        return
    control("write", method, p)
    print(json.dumps(write(method, p, body or {})))


if __name__ == "__main__":
    main()
