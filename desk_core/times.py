"""Times as the store keeps them: ISO 8601 in UTC, to the second."""
from datetime import datetime, timezone


def ts(s):
    if not s:
        return None
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
