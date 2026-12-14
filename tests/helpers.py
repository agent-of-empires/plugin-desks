"""Shared test fixtures: a fake GitHub (no network, no gh) and object builders."""
from datetime import datetime, timedelta, timezone

from desk_core.config import Config

REPO = "acme/widgets"
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)


def t(days=0, hours=0, base=NOW):
    return (base - timedelta(days=days, hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")


class FakeGh:
    """The desk's own reads: who is signed in and the quota left."""

    def __init__(self, user="alice", rate=None):
        self.user = user
        self.rate = rate or {}
        self.reads = []

    def get(self, path):
        self.reads.append(path)
        return {"login": self.user} if path == "user" else None

    def read_rate(self):
        self.reads.append("rate_limit")
        return self.rate

    def get_cached(self, path, etag=None):  # the GitHub watch's reads: nothing there
        return 200, self.get(path), None


def cfg(**kw):
    return Config({"maintainer": "alice", **kw})


def empty_data():
    from desk_core.store import empty
    return empty()
