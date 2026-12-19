"""What the maintainer approved to merge: a PR, at a head commit, by a method (docs/framework.md "Approvals"). The
orchestrator records it with approval.put; the desk compares it with each read of the PR and tells once when it can
merge, or when a new commit needs a decision. It merges nothing, and while something on the PR is unread it is not ready.
Kept on the item as "approvals", by "owner/repo#12"; an approval goes when its PR merges."""
import re

from .errors import CommandError
from .times import ts
from .watch import findings, follows, watch_of

METHODS = ("squash", "merge", "rebase", "queue")
WHY_MAX = 200
NO_CHECKS = 600  # seconds a head may have no check at all before it counts as having none: they begin a while after a push
SAYS = "GitHub to say it can merge"
# GitHub's word for a PR that checks and conflicts do not explain -> what it waits for; an admin merge passes the first two
HELD = {"blocked": "a review or a branch rule", "behind": "an update from its base branch", "draft": "its draft mark to go"}
CI_WAIT = {"pending": "checks", "failure": "failing checks", "approval": "CI to be approved", "cancelled": "cancelled checks"}


def why_of(v, what):
    v = " ".join(str(v or "").split())
    if not v or len(v) > WHY_MAX:
        raise CommandError(f"{what}, at most {WHY_MAX} characters")
    return v


def put(w, it, p, repo, n):
    """Record an approval, keep one over a new commit, or drop it. Returns (the feed's line, the approval or None)."""
    pr_id, rows = f"{repo}#{n}", it.get("approvals") or {}
    old, st = rows.get(pr_id), watch_of(it, repo, n)
    if (repo, n) not in follows(it):
        raise CommandError(f'pr: {pr_id} is not on {it["key"]}; put it there first (item.put "pr" or "otherPrs")')
    if (p.get("drop") or p.get("keep")) and not old:
        raise CommandError(f"{pr_id} has no approval")
    if p.get("drop"):
        it["approvals"] = {k: v for k, v in rows.items() if k != pr_id}
        return f"Approval of #{n} withdrawn", None
    head = str(p.get("head") or "").strip().lower()
    if not re.fullmatch(r"[0-9a-f]{40}", head):
        raise CommandError("head: the PR's head commit, all 40 characters")
    if st.get("state") in ("merged", "closed"):
        raise CommandError(f"{pr_id} is {st['state']}")
    if p.get("keep"):
        if p.get("method") or "admin" in p:
            raise CommandError("keep: the method stays too; send it without method and admin")
        if not st.get("mine"):
            raise CommandError("keep: only on the maintainer's own PR; on another one a new commit needs their answer")
        why = why_of(p["keep"], "keep: what changed since, in a few words")
        row = {**{k: v for k, v in old.items() if k not in ("told", "toldHead")}, "head": head, "kept": [*(old.get("kept") or []), {"from": old["head"], "to": head, "why": why, "at": w.iso_now()}]}
        said = f"Approval of #{n} kept for {head[:7]} (was {old['head'][:7]}): {why}"
    else:
        if p.get("method") not in METHODS:
            raise CommandError(f"method: {', '.join(METHODS)}")
        row = {"head": head, "method": p["method"], "admin": bool(p.get("admin")), "at": w.iso_now(), **source(it, p)}
        said = f"Approved: {words(row)} #{n} at {head[:7]} ({where(row)})"
    row["unread"] = st.get("head") != head  # the desk has not seen that commit yet, until its next read
    it["approvals"] = {**{k: v for k, v in rows.items() if k in {f'{r}#{i}' for r, i in follows(it)}}, pr_id: row}
    return said, row


def source(it, p):
    """Where the maintainer approved it: an answered card of the item, or their words elsewhere."""
    if p.get("card") is None:
        return {"said": why_of(p.get("said"), 'send "card", the number of the card they answered, or "said", where and what they said')}
    try:
        n = int(str(p["card"]).lstrip("#"))
    except ValueError:
        n = None
    if not any(h.get("n") == n and h.get("answer") for h in it.get("history") or []):
        raise CommandError(f"card: the maintainer answered no card {p['card']} of {it['key']}")
    return {"card": n}


def where(row):
    return f"card {row['card']}" if row.get("card") else row.get("said", "")


def words(row):
    return f"{'admin ' if row.get('admin') else ''}{'merge queue' if row['method'] == 'queue' else row['method']}"


def waits(row, st):
    """What the PR still waits for, [] when it can merge as approved. None while the desk has no whole read of it."""
    if st.get("state") != "open" or st.get("error") or "merge" not in st:
        return None
    if row.get("unread"):
        return ["the desk to read that commit"]
    out = ["the merge queue"] if st.get("queued") else []
    if st.get("me") == "":  # what reviewers left open is followed on the maintainer's own PRs
        out.append("the desk to learn the maintainer's GitHub login")
    if st.get("ci") == "none" and (not st.get("ciStill") or st["t"] - ts(st["ciStill"]).timestamp() < NO_CHECKS):
        out.append("checks, if any begin")
    if st.get("ci") not in ("success", "none"):  # a new head has no word yet
        out.append(CI_WAIT.get(st.get("ci"), "checks"))
    if st.get("conflict") or st["merge"] == "dirty":
        out.append("a conflict with its base branch")
    elif st["merge"] in HELD and not (row.get("admin") and st["merge"] != "draft"):
        out.append(HELD[st["merge"]])
    elif st["merge"] in ("", "unknown"):
        out.append(SAYS)
    if findings(st):
        out.append("review findings to answer")
    if st.get("mine") and (st.get("threadsMore") or "threads" not in st):
        out.append("review threads the desk could not read")
    return out


def moved(row, st):
    """Whether another head than the approved one is on the PR, as far as the desk read it since."""
    return bool(st.get("head")) and st["head"] != row["head"] and not row.get("unread")


def phrase(row, st):
    """The approval in the PR's line."""
    if st.get("state") in ("merged", "closed"):
        return ""
    kept = f", kept over {len(row['kept'])} later change{'s' * (len(row['kept']) != 1)}: {row['kept'][-1]['why']}" if row.get("kept") else ""
    at = f"merge approved ({words(row)}) at {row['head'][:7]}{kept}"
    if moved(row, st):
        return f"{at}; {st['head'][:7]} is new and needs a decision"
    left = waits(row, st)
    return at if left is None else f"{at}, waits for {' and '.join(left)}" if left else f"{at}, ready to merge"


def line(row, repo, n, st):
    """One approval for the orchestrator."""
    left = waits(row, st)
    new = moved(row, st)
    out = {"pr": f"{repo}#{n}", **{k: row[k] for k in ("head", "method", "card", "said", "kept") if row.get(k)},
           **({"admin": True} if row.get("admin") else {}), "ready": left == [] and not new}
    if new:
        out["newHead"] = st["head"]
    elif left:
        out["waitsFor"] = left
    elif out["ready"]:
        flags = ([] if row["method"] == "queue" else [f"--{row['method']}"]) + (["--admin"] if row.get("admin") else [])
        out["run"] = " ".join(["gh pr merge", str(n), "-R", repo, *flags, "--match-head-commit", row["head"]])
    return out


def lines(it):
    return [line(row, repo, n, watch_of(it, repo, n)) for repo, n in follows(it)
            if (row := (it.get("approvals") or {}).get(f"{repo}#{n}"))]


def check(w, it, repo, n, st, whole, before):
    """After a read of the PR: tell once that it can merge, or that a head nobody approved is on it. `whole`: the
    read got all of it. `before`: the approval when the read began."""
    pr_id = f"{repo}#{n}"
    row = (it.get("approvals") or {}).get(pr_id)
    if not row or not whole:
        return
    if st.get("state") == "merged":
        del it["approvals"][pr_id]
        return
    if row is before:
        row.pop("unread", None)
    if st.get("state") == "closed":  # it may be opened again
        row["told"] = False
        return
    now = line(row, repo, n, st)
    about = {"key": it["key"], **{k: v for k, v in now.items() if k not in ("ready", "kept")}}
    if now["ready"] and not row.get("told"):
        w.event({"type": "ready_to_merge", **about}, urgent=True)
    if now.get("waitsFor") != [SAYS]:  # GitHub works it out again now and then: no news
        row["told"] = now["ready"]
    if now.get("newHead") and row.get("toldHead") != now["newHead"]:
        row["toldHead"] = now["newHead"]
        w.event({"type": "approval_outdated", **about, "own": bool(st.get("mine"))})
