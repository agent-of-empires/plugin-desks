#!/usr/bin/env python3
"""Write the e2e rig's GitHub fixture (gh-routes.json) and the fake agent's drafts
(agent-drafts.json) into the state directory given as argv[1].

One repository, acme/widgets, maintained by alice. Each PR exists for one scenario:
  17  approve over erin's change request, dismissing it (stale review 501)
  18  approve, double click and repeated taps
  19  approve with gh failing once, then retry
  20  approve with gh slow (5 s)
  21  request changes            22  comment
  23  send back, then rewrite    24  rewrite as decline
  25  card switching mid-post    26  reload mid-post
  27  approve on the phone       28  stale nudge
  29  the same decision sent twice at once, past the page
  30  merge (the maintainer's own, approved, clean): the orchestrator writes its merge card
  34  a decision queued and undone, then decided with a note: the orchestrator's adjusted text
  31  fork CI: one held pull_request run from the fork, and a review relay run in the base
      repository (agent-of-empires PR 6533's shape), which must never be approved
  32  fork CI with only relay runs: no item
  52  issue reply
"""
import json
import os
import sys
from datetime import datetime, timedelta, timezone

REPO = "acme/widgets"
P = f"repos/{REPO}"
ME = "alice"


def ago(**kw):
    return (datetime.now(timezone.utc) - timedelta(**kw)).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha(n, salt="a"):
    """A 40-hex-digit sha for PR n; salt (a hex digit) tells commits of one PR apart."""
    return (f"{salt}{n:04d}" * 8)[:40]


def user(login):
    return {"login": login, "type": "User"}


def pr(n, author, title, fork=True, head=None):
    head = head or sha(n)
    return {"number": n, "title": title, "user": user(author), "draft": False,
            "created_at": ago(days=3), "updated_at": ago(hours=n % 7 + 1),
            "html_url": f"https://github.com/{REPO}/pull/{n}",
            "head": {"sha": head, "ref": f"topic-{n}", "repo": {"full_name": f"{author}/widgets" if fork else REPO}},
            "base": {"ref": "main", "repo": {"full_name": REPO, "default_branch": "main"}},
            "requested_reviewers": [user(ME)], "requested_teams": [],
            "author_association": "CONTRIBUTOR" if fork else "MEMBER"}


def run(rid, n, head, event, src, conclusion="action_required", name="CI"):
    return {"id": rid, "name": name, "event": event, "status": "completed", "conclusion": conclusion,
            "head_sha": head, "created_at": ago(hours=3), "head_repository": {"full_name": src},
            "triggering_actor": user("grace")}


def build():
    titles = {17: "Keep the exit code on error", 18: "Trim the help text", 19: "Fix the retry loop",
              20: "Speed up the scan", 21: "Rework config loading", 22: "Add a debug flag",
              23: "Rename the cache dir", 24: "Add a telemetry ping", 25: "Fix a typo in docs",
              26: "Bump the parser", 27: "Tidy the mobile layout", 28: "Port the CLI to clap",
              29: "Log the config path", 33: "Cache the token lookup", 34: "Note the cache size"}
    authors = {17: "grace", 18: "hank", 19: "ivan", 20: "judy", 21: "kim", 22: "lee", 23: "mona",
               24: "ned", 25: "oscar", 26: "pat", 27: "quinn", 28: "rita", 29: "vic", 33: "wes", 34: "xena"}
    prs = [pr(n, authors[n], t) for n, t in titles.items()]
    prs.append(pr(30, ME, "[no-review] Ship the release notes", fork=False))
    prs.append(pr(31, "sam", "[no-review] Add a lint step"))
    prs.append(pr(32, "tess", "[no-review] Document the flags"))
    routes = {
        "user": user(ME),
        P: {"full_name": REPO, "default_branch": "main", "permissions": {"admin": True, "maintain": True, "push": True},
            "allow_squash_merge": True, "allow_merge_commit": True, "allow_rebase_merge": False},
        f"{P}/pulls?state=open": prs,
        f"{P}/issues?state=open": [{
            "number": 52, "title": "Crash when the config is empty", "user": user("uma"), "state": "open",
            "body": "It crashes.", "labels": [], "assignees": [], "comments": 0, "created_at": ago(days=1),
            "updated_at": ago(hours=2), "html_url": f"https://github.com/{REPO}/issues/52",
            "author_association": "NONE"}],
        f"{P}/issues/52": {"number": 52, "state": "open", "labels": []},
    }
    for p in prs:
        n = p["number"]
        routes[f"{P}/pulls/{n}"] = {**p, "state": "open", "mergeable": True,
                                    "mergeable_state": "clean" if n == 30 else "blocked"}
        routes[f"{P}/pulls/{n}/reviews"] = []
        routes[f"{P}/pulls/{n}/files"] = [{"filename": "src/main.rs", "patch": "+ fn main() {}"}]
        routes[f"{P}/commits/{p['head']['sha']}/check-runs"] = {"check_runs": [
            {"name": "CI", "status": "completed", "conclusion": "success"}]}
    # 17: erin's change request on an older commit, which the draft dismisses
    old = sha(17, "b")
    erin = {"id": 501, "user": user("erin"), "state": "CHANGES_REQUESTED", "body": "Keep the exit code.",
            "commit_id": old, "submitted_at": ago(days=2), "author_association": "MEMBER"}
    routes[f"{P}/pulls/17/reviews"] = [erin]
    routes[f"{P}/pulls/17/reviews/501"] = dict(erin)
    # 30: approved by bob at the head, green, clean: a merge card
    routes[f"{P}/pulls/30/reviews"] = [{"id": 601, "user": user("bob"), "state": "APPROVED", "body": "",
                                        "commit_id": sha(30), "submitted_at": ago(hours=5),
                                        "author_association": "MEMBER"}]
    # 31: a held fork run (approvable) and a review relay in the base repo (not approvable)
    routes[f"{P}/actions/runs?head_sha={sha(31)}"] = {"workflow_runs": [
        run(7001, 31, sha(31), "pull_request", "sam/widgets"),
        run(7002, 31, sha(31), "pull_request_review", REPO, name="Self-merge guard relay")]}
    routes[f"{P}/pulls/31/files"] = [{"filename": ".github/workflows/lint.yml", "patch": "+ run: cargo clippy"}]
    # 32: only relay runs, as on agent-of-empires PR 6533 at 30ffd14
    routes[f"{P}/actions/runs?head_sha={sha(32)}"] = {"workflow_runs": [
        run(7101, 32, sha(32), "pull_request_review", REPO, name="Self-merge guard relay"),
        run(7102, 32, sha(32), "pull_request", "tess/widgets", conclusion="success")]}
    drafts = {
        "pr:17": {"verdict": "APPROVE", "stale": [{
            "login": "erin", "reviewId": 501, "head7": old[:7], "why": "The exit code is kept now.",
            "allFixed": True, "message": "Fixed at the head: the exit code is kept."}]},
        "pr:21": {"verdict": "REQUEST_CHANGES",
                  "findings": [{"sev": "P2", "text": "src/main.rs:3, the error path drops the exit code"}]},
        "pr:22": {"verdict": "COMMENT"},
        "pr:28": {"stale_kind": "nudge"},
        "pr:30": {"merge": True},  # the maintainer's own: the default instructions give it a merge card
        "issue:52": {"decision": "REPLY"},
    }
    return routes, drafts


def main():
    state = sys.argv[1]
    os.makedirs(state, exist_ok=True)
    routes, drafts = build()
    for name, obj in (("gh-routes.json", routes), ("agent-drafts.json", drafts),
                      ("gh-control.json", {}), ("agent-control.json", {})):
        with open(os.path.join(state, name), "w") as f:
            json.dump(obj, f, indent=1)
    for name in ("gh-writes.jsonl", "gh-calls.jsonl", "gh-reads.jsonl"):
        open(os.path.join(state, name), "w").close()


if __name__ == "__main__":
    main()
