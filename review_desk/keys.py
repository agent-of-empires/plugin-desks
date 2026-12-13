"""Card keys, item ids and page deep links, with the repository in each so several watched
repositories never collide.

A card key is `owner/repo#<N>` (PR review), `#s<N>` (stale nudge), `#i<N>` (issue), `#m<N>`
(merge) or `#ci` (the fork CI card) after the repository. A deep link value may only use
[A-Za-z0-9._~-] (the host's rule), and owner and repo names never hold "~", so a link is the
key with "/" and "#" written as "~", and reads back unambiguously.
"""
import re

PREFIX = {"pr": "", "stale": "s", "issue": "i", "merge": "m"}
LINK_OK = re.compile(r"^[A-Za-z0-9._~-]{1,128}$")
LEGACY_KEY = re.compile(r"^(ci|[msi]?\d+)$")


def card_key(repo, kind, num=None):
    if kind == "ci":
        return f"{repo}#ci"
    return f"{repo}#{PREFIX[kind]}{num}"


def kind_of(key):
    """A card key's kind: pr, stale, issue, merge or ci; None for no card key."""
    m = re.match(r"^[^#]+#(ci|[msi]?)(\d*)$", str(key or ""))
    if not m or (m.group(1) != "ci" and not m.group(2)):
        return None
    return {"ci": "ci", "": "pr", "s": "stale", "i": "issue", "m": "merge"}[m.group(1)]


def repo_of(key):
    key = str(key or "")
    return key.split("#", 1)[0] if "#" in key else ""


def link_of(key):
    """The deep link value for a card key, or None when the host would refuse it."""
    v = str(key or "").replace("/", "~").replace("#", "~")
    return v if LINK_OK.match(v) else None


def legacy_key(key, repo):
    """A card key from before keys named the repository (store version 2)."""
    return f"{repo}#{key}" if LEGACY_KEY.match(str(key)) else key
