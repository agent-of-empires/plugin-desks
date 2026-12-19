#!/usr/bin/env python3
"""A fake `gh` for the end-to-end rig. Nothing reaches GitHub.

State lives in the rig directory given by $E2E_STATE (the wrapper the rig writes bakes it in):
  github.json      the repository, its issues and pull requests (scripts/e2e/fixture.py writes it)
  gh-calls.jsonl   every invocation (argv, time)
  gh-reads.jsonl   every GET answered: path, status (200, or 304 for an If-None-Match that
                   still matches), time
  gh-writes.jsonl  every write: a PR opened (with its title and body), a PR closed, a review, a
                   comment, a fork run approved, a merge

It answers as GitHub would: any build/ branch exists, at a head derived from its name (the
work session's push); a PR opened from one is listed open, and the reviewer approves it at its
head at once; a merge closes it with merged_at. The Review desk's PRs are in the fixture from the
start, at fixed heads; a review or a comment is kept on its PR or issue, and an approved fork run
leaves action_required. The desk itself only reads user and rate_limit; the fake orchestrators
make the writes.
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
from urllib.parse import parse_qs

STATE = os.environ["E2E_STATE"]
INCLUDE = "-i" in sys.argv or "--include" in sys.argv  # gh api -i: the status line and headers too


def path(name):
    return os.path.join(STATE, name)


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def append(name, obj):
    with open(path(name), "a") as f:
        f.write(json.dumps(obj) + "\n")


@contextmanager
def github():
    """The fake GitHub, locked for one call; saved when the call changed it."""
    with open(path("gh.lock"), "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        with open(path("github.json")) as f:
            data = json.load(f)
        before = json.dumps(data, sort_keys=True)
        yield data
        if json.dumps(data, sort_keys=True) != before:
            with open(path("github.json.tmp"), "w") as f:
                json.dump(data, f, indent=1)
            os.replace(path("github.json.tmp"), path("github.json"))


def fail(msg, code=1):
    print(msg, file=sys.stderr)
    sys.exit(code)


def not_found(p):
    if INCLUDE:
        print('HTTP/2.0 404 Not Found\r\n\r\n{"message": "Not Found"}')
    fail(f"gh: Not Found (HTTP 404) [fake gh: no route for {p}]")


def head_of(repo, branch):
    """A pushed branch's head: fixed by its name, so the work session's pr.json can name it."""
    return hashlib.sha1(f"{repo}:{branch}".encode()).hexdigest()


def read(data, p):
    base, _, q = p.partition("?")
    query = {k: v[-1] for k, v in parse_qs(q).items()}
    if int(query.get("page") or 1) > 1:
        return []
    if base == "user":
        return {"login": data["me"], "type": "User"}
    if base == "rate_limit":
        return {"resources": {"core": {"limit": 5000, "remaining": 4900, "reset": int(time.time()) + 3600}}}
    m = re.fullmatch(r"repos/([^/]+/[^/]+)(?:/(.*))?", base)
    if not m or m.group(1) not in data["repos"]:
        not_found(p)
    repo, rest, r = m.group(1), m.group(2) or "", data["repos"][m.group(1)]
    if not rest:
        return r["info"]
    if re.fullmatch(r"issues/\d+", rest):
        return r["issues"].get(rest.split("/")[1]) or not_found(p)
    if rest == "issues":
        want = {x for x in (query.get("labels") or "").split(",") if x}
        return [x for x in r["issues"].values() if query.get("state", "open") in ("all", x["state"])
                and want <= {lb["name"] for lb in x.get("labels") or []}]
    if re.fullmatch(r"issues/\d+/comments", rest):
        return (r.get("comments") or {}).get(rest.split("/")[1]) or []
    if rest == "actions/runs":
        runs = [x for x in (r.get("runs") or {}).values() if not query.get("status") or x["status"] == query["status"]]
        return {"total_count": len(runs), "workflow_runs": runs}
    if rest.startswith("branches/"):
        branch = rest[len("branches/"):]
        if branch != "main" and not branch.startswith("build/"):
            not_found(p)
        return {"name": branch, "commit": {"sha": head_of(repo, branch)}, "protected": branch == "main"}
    if rest == "pulls":
        prs = [x for x in r["pulls"].values() if query.get("state", "open") in ("all", x["state"])]
        if query.get("head"):
            prs = [x for x in prs if f"{repo.split('/')[0]}:{x['head']['ref']}" == query["head"]]
        return [{k: v for k, v in x.items() if k != "reviews"} for x in prs]
    if re.fullmatch(r"pulls/\d+/comments", rest):  # review comments: none in the rig
        return []
    m = re.fullmatch(r"pulls/(\d+)(/reviews)?", rest)
    if m:
        pr = r["pulls"].get(m.group(1)) or not_found(p)
        return pr["reviews"] if m.group(2) else {k: v for k, v in pr.items() if k != "reviews"}
    if rest.startswith("rules/branches/"):
        return []
    if re.fullmatch(r"commits/\w+/check-runs", rest):
        return {"total_count": 1, "check_runs": [{"name": "ci", "status": "completed", "conclusion": "success"}]}
    if re.fullmatch(r"commits/\w+/status", rest):
        return {"state": "success", "statuses": []}
    not_found(p)


def pictures(data, q):
    """The desk's GraphQL read of its PRs' checks and merge state: one passing check, no conflict."""
    out = {}
    for alias, owner, name, n in re.findall(r'(p\d+):repository\(owner:"(.*?)",name:"(.*?)"\)\{pullRequest\(number:(\d+)', q):
        pr = ((data["repos"].get(f"{owner}/{name}") or {}).get("pulls") or {}).get(n)
        ok = {"__typename": "CheckRun", "name": "ci", "status": "COMPLETED", "conclusion": "SUCCESS", "startedAt": now()}
        out[alias] = {"pullRequest": pr and {
            "headRefOid": pr["head"]["sha"], "mergeable": "MERGEABLE", "mergeStateStatus": "CLEAN",
            "commits": {"nodes": [{"commit": {"statusCheckRollup": {"contexts": {"nodes": [ok]}}}}]}}}
    return out


def my_prs(data):
    """The desk's search for the maintainer's open PRs."""
    return {"search": {"nodes": [{"number": int(n), "title": pr["title"], "repository": {"nameWithOwner": repo}}
                                 for repo, r in data["repos"].items() for n, pr in (r.get("pulls") or {}).items()
                                 if pr["state"] == "open" and pr["user"]["login"] == data["me"]]}}


def open_pr(data, repo, body):
    r = data["repos"][repo]
    branch = (body or {}).get("head") or ""
    if not branch.startswith("build/"):
        fail(f"gh: Validation Failed: head {branch!r} does not exist (HTTP 422)")
    if any(x["head"]["ref"] == branch and x["state"] == "open" for x in r["pulls"].values()):
        fail(f"gh: Validation Failed: A pull request already exists for acme:{branch}. (HTTP 422)")
    num = r["next"]
    r["next"] += 1
    head = head_of(repo, branch)
    pr = {"number": num, "title": body.get("title") or "", "body": body.get("body") or "", "state": "open",
          "draft": bool(body.get("draft")), "merged": False, "merged_at": None, "closed_at": None,
          "html_url": f"https://github.com/{repo}/pull/{num}", "user": {"login": data["me"], "type": "User"},
          "head": {"ref": branch, "sha": head, "repo": {"full_name": repo}},
          "base": {"ref": body.get("base") or "main"}, "mergeable": True, "mergeable_state": "clean",
          "created_at": now(), "updated_at": now(),
          # the reviewer approves at once, so the merge card has its approval at the head
          "reviews": [{"id": num * 10, "user": {"login": data["reviewer"], "type": "User"}, "state": "APPROVED",
                       "commit_id": head, "submitted_at": now(), "body": ""}]}
    r["pulls"][str(num)] = pr
    return {k: v for k, v in pr.items() if k != "reviews"}


def write(method, p, body):
    with github() as data:
        m = re.fullmatch(r"repos/([^/]+/[^/]+)/(.*)", p)
        if not m or m.group(1) not in data["repos"]:
            not_found(p)
        repo, rest = m.group(1), m.group(2)
        if method == "POST" and rest == "pulls":
            out = open_pr(data, repo, body)
        elif method == "PATCH" and re.fullmatch(r"pulls/\d+", rest):
            pr = data["repos"][repo]["pulls"].get(rest.split("/")[1]) or not_found(p)
            pr.update({k: v for k, v in (body or {}).items() if k in ("state", "title", "body")})
            if pr["state"] == "closed":
                pr["closed_at"] = now()
            out = {k: v for k, v in pr.items() if k != "reviews"}
        elif method == "POST" and re.fullmatch(r"pulls/\d+/reviews", rest):
            pr = data["repos"][repo]["pulls"].get(rest.split("/")[1]) or not_found(p)
            if pr["state"] != "open":
                fail(f"gh: Unprocessable Entity: pull request #{pr['number']} is closed (HTTP 422)")
            rid = len(pr["reviews"]) + 900 + pr["number"] * 10
            out = {"id": rid, "user": {"login": data["me"], "type": "User"},
                   "html_url": f"https://github.com/{repo}/pull/{pr['number']}#pullrequestreview-{rid}",
                   "state": {"APPROVE": "APPROVED", "REQUEST_CHANGES": "CHANGES_REQUESTED"}.get((body or {}).get("event"), "COMMENTED"),
                   "body": (body or {}).get("body") or "", "commit_id": (body or {}).get("commit_id") or pr["head"]["sha"],
                   "submitted_at": now()}
            pr["reviews"].append(out)
        elif method == "POST" and re.fullmatch(r"issues/\d+/comments", rest):
            n = rest.split("/")[1]
            r = data["repos"][repo]
            if n not in r["issues"] and n not in r["pulls"]:
                not_found(p)
            cid = 5000 + sum(len(v) for v in r["comments"].values())
            out = {"id": cid, "user": {"login": data["me"], "type": "User"}, "body": (body or {}).get("body") or "",
                   "html_url": f"https://github.com/{repo}/issues/{n}#issuecomment-{cid}", "created_at": now()}
            r["comments"].setdefault(n, []).append(out)
        elif method == "PATCH" and re.fullmatch(r"issues/\d+", rest):
            iss = data["repos"][repo]["issues"].get(rest.split("/")[1]) or not_found(p)
            iss.update({k: v for k, v in (body or {}).items() if k in ("state", "state_reason", "title", "body")})
            out = iss
        elif method == "POST" and re.fullmatch(r"actions/runs/\d+/approve", rest):
            run = (data["repos"][repo].get("runs") or {}).get(rest.split("/")[2]) or not_found(p)
            if run["status"] != "action_required":
                fail(f"gh: run {run['id']} is not waiting for approval (HTTP 403)")
            run["status"] = "queued"
            out = {}
        else:
            fail(f"fake gh: no write {method} {p}")
        append("gh-writes.jsonl", {"t": time.time(), "at": now(), "method": method, "path": p, "body": body})
        return out


def merge(args):
    n = args[2]
    repo = args[args.index("-R") + 1]
    head = args[args.index("--match-head-commit") + 1]
    how = next((a[2:] for a in args if a in ("--squash", "--merge", "--rebase")), None)
    with github() as data:
        pr = data["repos"].get(repo, {}).get("pulls", {}).get(n)
        if not pr or pr["state"] != "open":
            fail(f"gh: pull request #{n} is not open")
        if pr["head"]["sha"] != head:
            fail(f"gh: head moved; expected {head[:7]} (HTTP 409)")
        pr.update({"state": "closed", "merged": True, "merged_at": now(), "closed_at": now()})
        append("gh-writes.jsonl", {"t": time.time(), "at": now(), "method": "MERGE", "path": f"repos/{repo}/pulls/{n}/merge",
                                   "body": {"head": head, "how": how, **({"admin": True} if "--admin" in args else {})}})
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
    head = (f"Etag: {etag}\r\nX-Ratelimit-Limit: 5000\r\nX-Ratelimit-Remaining: 4999\r\n"
            f"X-Ratelimit-Reset: {int(time.time()) + 3600}\r\nX-Ratelimit-Resource: core\r\n")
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
        print("github.com\n  Logged in to github.com account alice (fake e2e rig)")
        return
    if args[:2] == ["pr", "merge"]:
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
        with github() as data:
            q = next(a for a in args if a.startswith("query="))
            out = my_prs(data) if "{search(" in q else pictures(data, q)
        print("HTTP/2.0 200 OK\r\nX-Ratelimit-Resource: graphql\r\n\r\n" + json.dumps({"data": out}))
        return
    if method == "GET":
        with github() as data:
            out = read(data, p)
        answer(p, out, INCLUDE, tag)
        return
    print(json.dumps(write(method, p, body or {})))


if __name__ == "__main__":
    main()
