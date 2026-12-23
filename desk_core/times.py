"""Times as the store keeps them: ISO 8601 in UTC, to the second."""
from datetime import datetime, timezone

EVERY = {0: "right away", 30: "every 30 minutes", 60: "every hour", 120: "every 2 hours"}  # minutes between two batches of notifications


def ts(s):
    if not s:
        return None
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
