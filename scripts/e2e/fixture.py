#!/usr/bin/env python3
"""The fake GitHub the e2e rig starts from: acme/widgets with two open issues and no pull
requests yet. scripts/e2e/fake_gh.py serves it from <state>/github.json and changes it as
GitHub would (a PR opened, approved by a reviewer, merged).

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
                           "8": issue(8, "Add a dark theme", "carol")},
                "pulls": {},
                "next": 101,
            }
        },
    }


def main():
    state = sys.argv[1]
    os.makedirs(state, exist_ok=True)
    with open(os.path.join(state, "github.json"), "w") as f:
        json.dump(fixture(), f, indent=1)


if __name__ == "__main__":
    main()
