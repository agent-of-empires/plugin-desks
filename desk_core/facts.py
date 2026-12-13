"""GitHub helpers every desk's facts use: times, logins, the latest review per person, and
CI at a head. Everything here reads; nothing writes to GitHub."""
from datetime import datetime, timezone

BOT_SUFFIXES = ("[bot]", "-bot")  # machine accounts that are plain GitHub users show it in their login


def ts(s):
    if not s:
        return None
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def login(obj):
    return ((obj or {}).get("user") or {}).get("login") or ""


def is_bot(obj):
    u = (obj or {}).get("user") or {}
    name = u.get("login") or ""
    return u.get("type") == "Bot" or name.lower().endswith(BOT_SUFFIXES)


def latest_reviews(reviews):
    """Latest state-bearing review per person, as GitHub's latestReviews: a COMMENTED
    review does not replace an approval or a change request."""
    out = {}
    for r in sorted(reviews, key=lambda r: r.get("submitted_at") or ""):
        if is_bot(r) or r.get("state") not in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
            continue
        out[login(r)] = r
    return out


def check_state(gh, repo, sha):
    """{'state': green|failing|pending|none, 'failing': [...], 'pending': [...]} at sha."""
    runs = gh.get(f"repos/{repo}/commits/{sha}/check-runs?per_page=100") or {}
    st = gh.get(f"repos/{repo}/commits/{sha}/status") or {}
    return ci_summary(runs.get("check_runs", []), st.get("statuses", []))


def ci_summary(runs, statuses):
    """CI from check runs ({name, status, conclusion}) and commit statuses ({context, state}),
    as REST names them."""
    failing, pending, seen = [], [], 0
    for c in runs:
        seen += 1
        res = c.get("conclusion")
        if c.get("status") != "completed":
            pending.append(c.get("name"))
        elif res not in ("success", "skipped", "neutral"):
            failing.append(f"{c.get('name')}: {res}")
    for s in statuses:
        seen += 1
        if s.get("state") == "pending":
            pending.append(s.get("context"))
        elif s.get("state") != "success":
            failing.append(f"{s.get('context')}: {s.get('state')}")
    state = "failing" if failing else "pending" if pending else "green" if seen else "none"
    return {"state": state, "failing": failing[:8], "pending": pending[:8]}


