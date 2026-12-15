#!/usr/bin/env python3
"""The fake GitHub the e2e rig starts from: acme/widgets with the Build desk's two open issues
and no pull requests of its own yet, and what the Review desk looks at: open PRs from
contributors (two of them from forks, each with a workflow run held for approval) and an issue
asking a question. scripts/e2e/fake_gh.py serves it from <state>/github.json and changes it as
GitHub would (a PR opened, approved by a reviewer, reviewed, merged; a comment; a run approved).

review-drafts.json holds each PR's scene and what its review session would write in its
result.json; the fake Review orchestrator writes it for the session (scripts/e2e/fake_review.py).

  python3 scripts/e2e/fixture.py <state dir>
"""
import json
import os
import sys

REPO = "acme/widgets"
ME = "alice"


def issue(num, title, by):
    return {"number": num, "title": title, "state": "open", "user": {"login": by, "type": "User"},
            "body": f"{title}.", "html_url": f"https://github.com/{REPO}/issues/{num}",
            "created_at": "2026-12-01T10:00:00Z", "updated_at": "2026-12-01T10:00:00Z", "labels": [], "comments": 0}


def head(num):
    """A fixture PR's head: fixed by its number, so a spec can name it."""
    return f"a00{num:02d}a0" + "0" * 33


def pull(num, title, by, fork=False):
    return {"number": num, "title": title, "state": "open", "draft": False, "merged": False, "merged_at": None,
            "closed_at": None, "body": f"{title}.", "html_url": f"https://github.com/{REPO}/pull/{num}",
            "user": {"login": by, "type": "User"},
            "head": {"ref": f"pr-{num}", "sha": head(num), "repo": {"full_name": f"{by}/widgets" if fork else REPO}},
            "base": {"ref": "main"}, "mergeable": True, "mergeable_state": "clean",
            "created_at": "2026-12-02T10:00:00Z", "updated_at": "2026-12-02T10:00:00Z", "reviews": []}


# The Review desk's PRs: what each one's scene does with it
#   review: a review session reads it and drafts the verdict the spec answers
#   merge:  approved and green; the orchestrator asks to merge it, with no review session
#   ci:     a fork PR whose only question is its held workflow run
PULLS = [
    (11, "Cache the widget registry", "dave", "review"),  # approve, double click
    (12, "Drop the legacy renderer", "erin", "review"),  # request changes, as recommended
    (13, "Rename the size option", "frank", "review"),  # Change it, then the redraft
    (14, "Add a benchmark for layout", "grace", "review"),  # Undo, then a reply
    (15, "Fix the tooltip offset", "heidi", "review"),  # answered across a reload
    (16, "Speed up the theme loader", "ivan", "review"),  # the other card, live meanwhile
    (17, "Tidy the build script", "judy", "review"),  # two answers at once
    (18, "Document the plugin hooks", "mallory", "review"),  # its session trashed
    (19, "Guard the resize observer", "niaj", "review"),  # phone
    (22, "Pin the font loader", "olivia", "review"),  # phone on WebKit
    (21, "Cap the widget cache", "rupert", "review"),  # review text and inline comments, edited and skipped
    (20, "Bump the test runner", "peggy", "merge"),
    (31, "Run the linter on forks", "trent", "ci"),
    (32, "Fix a typo in the docs", "victor", "ci"),
]
VERDICT = {12: "REQUEST_CHANGES", 18: "COMMENT", 21: "REQUEST_CHANGES"}
INLINE = {21: [{"path": "src/cache.ts", "line": 21, "text": "This grows without a bound."},
               {"path": "src/cache.ts", "line": 40, "text": "Nit: name the constant."}]}


def drafts():
    """Each PR's scene ("kind") and, for a review, what its session writes in its result.json."""
    out = {}
    for num, title, by, kind in PULLS:
        if kind != "review":
            out[str(num)] = {"kind": kind}
            continue
        v = VERDICT.get(num, "APPROVE")
        say = {"APPROVE": "Approve", "REQUEST_CHANGES": "Request changes", "COMMENT": "Comment"}[v]
        out[str(num)] = {"kind": kind, "verdict": v, "head": head(num), "summary": f"PR {num} ({title}) by @{by}: reviewed for the e2e rig.",
                         "findings": [] if v == "APPROVE" else [{"sev": "P2", "text": f"src/widget.ts:{num}, a failure case for PR {num}"}],
                         "draft": f"{say}. PR {num} drafted text: {title.lower()} reads well.", "inline": INLINE.get(num, [])}
    return out


def fixture():
    return {
        "me": ME,
        "reviewer": "bob",
        "repos": {
            REPO: {
                "info": {"full_name": REPO, "name": "widgets", "owner": {"login": "acme"}, "default_branch": "main",
                         "private": False, "html_url": f"https://github.com/{REPO}",
                         "permissions": {"admin": True, "maintain": True, "push": True, "triage": True, "pull": True},
                         "allow_squash_merge": True, "allow_merge_commit": False, "allow_rebase_merge": False},
                "issues": {"7": issue(7, "Widgets lose their color on resize", "bob"),
                           "8": issue(8, "Add a dark theme", "carol"),
                           "52": {**issue(52, "How do I size a widget to its parent", "walter"),
                                  "labels": [{"name": "question"}]}},
                "pulls": {str(n): pull(n, t, by, fork=kind == "ci") for n, t, by, kind in PULLS},
                # fork runs held for a maintainer's approval
                "runs": {"7001": {"id": 7001, "name": "ci", "status": "action_required", "event": "pull_request",
                                  "head_sha": head(31), "pull_requests": [{"number": 31}]},
                         "7002": {"id": 7002, "name": "ci", "status": "action_required", "event": "pull_request",
                                  "head_sha": head(32), "pull_requests": [{"number": 32}]}},
                "comments": {},
                "next": 101,
            }
        },
    }


def main():
    state = sys.argv[1]
    os.makedirs(state, exist_ok=True)
    with open(os.path.join(state, "github.json"), "w") as f:
        json.dump(fixture(), f, indent=1)
    with open(os.path.join(state, "review-drafts.json"), "w") as f:
        json.dump(drafts(), f, indent=1)


if __name__ == "__main__":
    main()
