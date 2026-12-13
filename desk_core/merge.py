"""The merge card both desks use: what a merge of a PR needs (merge_ready), the card a merge
kind writes from those facts, and the two guarded merges, the plain one (into the merge queue
when the base has one, else with the first method the repository allows) and the admin merge
behind its switch, naming what it bypasses. A desk adds `kind()`, `effects()` and `ready_command()`
to its declaration and says how an item names its PR (`pr_of`)."""
from .desk import Button, Done, Effect, Kind, Refused, Retry, Shown
from .facts import latest_reviews, login, ts
from .gh import GhError, short_reason


class HeadMoved(Refused):
    """The PR has new commits since the card. head: the PR's head now."""

    def __init__(self, msg, head=""):
        super().__init__(msg)
        self.head = head


def names(xs):
    xs = list(xs)
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


CHECK_OK = ("success", "neutral", "skipped")


def merge_ready(gh, repo, num, me=""):
    """What a merge of a PR needs, read now (no kept answers): approvals at the head, change
    requests, the required checks, draft, base, GitHub's mergeable state, a merge queue on the
    base, the methods the repository allows. "missing" lists what stops a merge now and "ready"
    says nothing does; "approvalLast" says the maintainer's approval at the head is the one thing
    missing (Approve and queue). Raises GhError; a PR GitHub does not have is {"state": None}."""
    p = gh.get(f"repos/{repo}/pulls/{num}", etag=False) or {}
    if not p.get("head"):
        return {"repo": repo, "num": str(num), "state": None, "missing": ["no such pull request"], "ready": False,
                "approvalLast": False}
    head, author, me = p["head"]["sha"], login(p), str(me or "")
    base = (p.get("base") or {}).get("ref") or "main"
    reviews = gh.get_all(f"repos/{repo}/pulls/{num}/reviews", etag=False)
    latest = latest_reviews([r for r in reviews if login(r) != author])
    approved = [{"by": u, "at": (r.get("commit_id") or "")[:7], "atHead": r.get("commit_id") == head}
                for u, r in latest.items() if r["state"] == "APPROVED"]
    cr = sorted(u for u, r in latest.items() if r["state"] == "CHANGES_REQUESTED")
    dismissed = sorted({login(r) for r in reviews if r.get("state") == "DISMISSED" and r.get("commit_id") == head})
    rules = gh.get(f"repos/{repo}/rules/branches/{base}", etag=False) or []
    rules = [x for x in rules if isinstance(x, dict)] if isinstance(rules, list) else []
    queue = any(x.get("type") == "merge_queue" for x in rules)
    need = max([int((x.get("parameters") or {}).get("required_approving_review_count") or 0)
                for x in rules if x.get("type") == "pull_request"] or [0])
    required = sorted({str(c.get("context")) for x in rules if x.get("type") == "required_status_checks"
                       for c in (x.get("parameters") or {}).get("required_status_checks") or [] if c.get("context")})
    runs = (gh.get(f"repos/{repo}/commits/{head}/check-runs?per_page=100", etag=False) or {}).get("check_runs") or []
    statuses = (gh.get(f"repos/{repo}/commits/{head}/status", etag=False) or {}).get("statuses") or []
    states = {}
    for r in runs:
        states[r.get("name")] = "pending" if r.get("status") != "completed" else \
            "passed" if r.get("conclusion") in CHECK_OK else "failed"
    for st in statuses:
        states[st.get("context")] = {"success": "passed", "pending": "pending"}.get(st.get("state"), "failed")
    failing = sorted(k for k, v in states.items() if v == "failed")
    pending = sorted(k for k, v in states.items() if v == "pending")
    req_states = {k: states.get(k, "missing") for k in required}
    req_bad = sorted(k for k, v in req_states.items() if v != "passed")
    info = gh.get(f"repos/{repo}") or {}
    methods = [m for m, k in (("squash", "allow_squash_merge"), ("merge", "allow_merge_commit"),
                              ("rebase", "allow_rebase_merge")) if info.get(k)]
    mstate, mergeable = p.get("mergeable_state"), p.get("mergeable")
    at_head = [a["by"] for a in approved if a["atHead"]]
    others = [u for u in at_head if u.lower() != me.lower()]
    blocking = []
    if p.get("state") != "open":
        blocking.append("it is not open")
    if p.get("draft"):
        blocking.append("it is a draft")
    if cr:
        blocking.append("changes requested by " + names(cr))
    if mergeable is False:
        blocking.append("a merge conflict")
    if req_bad:
        blocking.append("required checks not passed: " + ", ".join(f"{k} ({req_states[k]})" for k in req_bad))
    if not queue and not methods:
        blocking.append("the repository allows no merge method")
    approvals = []
    if not at_head:
        approvals.append("no approval at the head")
    elif need and len(at_head) < need:
        approvals.append(f"{need - len(at_head)} more approval{'s' if need - len(at_head) > 1 else ''} at the head")
    missing = blocking + approvals
    if not missing and mstate not in ("clean", "unstable"):
        missing.append(f"GitHub's merge state is {mstate or 'unknown'}")
    # the maintainer's approval is the one thing missing: nothing else blocks, the others at the
    # head fall one short of what is needed, the maintainer has not approved at the head nor
    # wrote it, and with no required checks named every check has passed
    approval_last = (not blocking and bool(me) and author.lower() != me.lower()
                     and me.lower() not in (u.lower() for u in at_head)
                     and len(others) + 1 >= (need or 1) and len(others) < (need or 1)
                     and (bool(required) or not failing and not pending)
                     and mstate in ("blocked", "clean", "unstable"))
    checks = {"state": "failure" if failing else "pending" if pending else "success" if states else None,
              "failing": failing, "pending": pending,
              "required": ("failed" if req_bad else "passed") if required else None}
    return {"repo": repo, "num": str(num), "state": p.get("state"), "title": p.get("title") or "",
            "author": author, "url": p.get("html_url") or "", "head": head, "head7": head[:7],
            "draft": bool(p.get("draft")), "base": base,
            "approved": approved, "approvalsNeeded": need or None, "changesRequested": cr, "dismissed": dismissed,
            "checks": checks, "requiredChecks": req_states, "mergeable": mergeable, "mergeableState": mstate,
            "queue": queue, "methods": methods, "missing": missing, "ready": not missing,
            "approvalLast": approval_last}




def open_pr(gh, repo, num, head):
    """The PR, open and at the card's head."""
    p = gh.get(f"repos/{repo}/pulls/{num}", etag=False) or {}
    if p.get("state") != "open":
        raise Refused(f"Not merged: the PR is {'merged' if p.get('merged') else p.get('state') or 'gone'}.")
    live = (p.get("head") or {}).get("sha", "")
    if live != head:
        raise HeadMoved(f"Not merged: the PR has new commits ({live[:7] or 'no head'}) since the card, which "
                        f"showed {head[:7]}.", live)
    return p


def change_requests(gh, repo, num, as_of):
    latest = latest_reviews(gh.get_all(f"repos/{repo}/pulls/{num}/reviews", etag=False))
    cr = sorted(u for u, r in latest.items() if r.get("state") == "CHANGES_REQUESTED")
    since = sorted({login(r) for r in gh.get_all(f"repos/{repo}/pulls/{num}/reviews", etag=False)
                    if r.get("state") == "CHANGES_REQUESTED" and as_of and r.get("submitted_at")
                    and ts(r["submitted_at"]) > ts(as_of)})
    return latest, cr, since


def merge(gh, repo, num, head, as_of, dry=False):
    """Merge at the card's head after re-checking it: open, not a draft, an approval and no change
    request standing or new since the card, no conflict, and GitHub's clean or unstable merge state.
    Into the merge queue (--match-head-commit) when the base branch has one, else with the first
    method the repository allows."""
    p = open_pr(gh, repo, num, head)
    if p.get("draft"):
        raise Refused("Not merged: the PR is a draft again.")
    latest, cr, since = change_requests(gh, repo, num, as_of)
    if cr:
        raise Refused(f"Not merged: {', '.join(cr)} requested changes.")
    if since:
        raise Refused(f"Not merged: {', '.join(since)} requested changes since the card; read it first.")
    if not any(r.get("state") == "APPROVED" for r in latest.values()):
        raise Refused("Not merged: no approval stands (dismissed or withdrawn).")
    if p.get("mergeable") is False:
        raise Refused("Not merged: the PR has a merge conflict.")
    ms = p.get("mergeable_state")
    if ms not in ("clean", "unstable"):
        raise Refused(f"Not merged: GitHub says its merge state is {ms or 'unknown'} (required checks or "
                      "reviews are not satisfied).")
    base = (p.get("base") or {}).get("ref") or "main"
    rules = gh.get(f"repos/{repo}/rules/branches/{base}", etag=False) or []
    if any(isinstance(x, dict) and x.get("type") == "merge_queue" for x in rules):
        if dry:
            return f"Would add #{num} to the merge queue at {head[:7]}"
        out = gh.merge(repo, num, head)
        return f"Added to the merge queue at {head[:7]}" + (f" ({out[:200]})" if out else "")
    info = gh.get(f"repos/{repo}") or {}
    how = next((s for s, k in (("squash", "allow_squash_merge"), ("merge", "allow_merge_commit"),
                               ("rebase", "allow_rebase_merge")) if info.get(k)), None)
    if not how:
        raise Refused("Not merged: the repository allows no merge method the desk can use.")
    if dry:
        return f"Would merge #{num} ({how}) at {head[:7]}"
    out = gh.merge(repo, num, head, how)
    return f"Merged ({how}) at {head[:7]}" + (f" ({out[:200]})" if out else "")


def merge_admin(gh, repo, num, head, as_of, why, bypasses, dry=False):
    """gh pr merge --admin --squash --match-head-commit <head>: past branch protection, for the
    reason the card gave. Refused when the head moved, a change request stands or came since the
    card, it is a draft or it conflicts."""
    p = open_pr(gh, repo, num, head)
    if p.get("draft"):
        raise Refused("Not merged: the PR is a draft again.")
    _, cr, since = change_requests(gh, repo, num, as_of)
    if cr:
        raise Refused(f"Not merged: {', '.join(cr)} requested changes; an admin merge does not go over that.")
    if since:
        raise Refused(f"Not merged: {', '.join(since)} requested changes since the card; read it first.")
    if p.get("mergeable") is False:
        raise Refused("Not merged: the PR has a merge conflict.")
    if dry:
        return f"Would admin merge #{num} (squash) at {head[:7]}, bypassing {bypasses}"
    out = gh.merge(repo, num, head, "squash", admin=True)
    return f"Admin merged (squash) at {head[:7]}, bypassing {bypasses}: {why}" + (f" ({out[:200]})" if out else "")


# ---- the declaration a desk adds ----------------------------------------------------------

HARD = ("it is a draft", "changes requested", "a merge conflict", "it is not open")


def kind(stage=None, extra=(), when=None, states=("open", "failed")):
    """The merge card: Merge (or Add to the merge queue) while GitHub would merge it, and the
    admin merge only when the orchestrator offers it with its reason, behind its switch; the
    reason and the rule it bypasses show verbatim. `when(item)`: a desk's own condition on both."""
    ok = when or (lambda it: True)
    return Kind("merge", "Merge", [
        Button("merge", "Merge", "go", when=lambda it: (it.get("card") or {}).get("ready") is not False and ok(it),
               label_of=lambda it: "Add to the merge queue" if (it.get("card") or {}).get("queue") else "Merge",
               states=states),
        Button("merge_admin", "Admin merge", "stop",
               when=lambda it: bool(((it.get("card") or {}).get("admin") or {}).get("why")) and ok(it),
               switch=lambda it: "Merge past branch protection: " + ((it.get("card") or {}).get("admin") or {}).get("bypasses", ""),
               states=states),
        *extra], shown=[Shown("adminWhy", "Why an admin merge", "plain", optional=True),
                        Shown("adminBypasses", "What it bypasses", "plain", optional=True)], stage=stage)


def admin_of(p):
    """The admin merge the orchestrator offers: why it is needed and which rule it bypasses, both
    said, or None. A malformed one is refused."""
    a = p.get("admin")
    if a is None:
        return None
    if not isinstance(a, dict):
        raise Refused('admin: {"why": why an admin merge is needed, "bypasses": the rule it goes past}')
    why, by = (" ".join(str(a.get(k) or "").split())[:300] for k in ("why", "bypasses"))
    if not why or not by:
        raise Refused('admin: say "why" an admin merge is needed and which rule it "bypasses"; no merge card')
    return {"why": why, "bypasses": by}


def card(ctx, repo, num, card_, params):
    """A merge card's facts, read now: refused when GitHub would not merge it and no admin merge
    is offered, or when an admin merge could not go past what stops it."""
    try:
        f = merge_ready(ctx.gh, repo, num, ctx.maintainer)
    except GhError as e:
        raise Retry(f"GitHub did not answer: {short_reason(e)}") from None
    if f.get("state") != "open":
        raise Refused(f"{repo}#{num} is not an open pull request; no merge card")
    adm = admin_of(params)
    if not f["ready"] and not adm:
        raise Refused(f"{repo}#{num} cannot merge now: {'; '.join(f['missing'])}; no merge card "
                      "(merge.ready shows the facts; an admin merge needs \"admin\": {\"why\", \"bypasses\"})")
    hard = [m for m in f["missing"] if m.startswith(HARD)] if adm else []
    if hard:
        raise Refused(f"{repo}#{num}: an admin merge does not go past {'; '.join(hard)}; no merge card")
    card_.update({"head": f["head"], "ready": f["ready"], "queue": f["queue"], "missing": f["missing"],
                  **({"admin": adm} if adm else {})})
    if adm:
        card_["shown"] = {**(card_.get("shown") or {}), "adminWhy": adm["why"], "adminBypasses": adm["bypasses"]}
    if not f["ready"]:
        card_["rec"] = "merge_admin"
    return card_


def effects(prefix, pr_of):
    """build.merge and build.merge.admin, or any prefix: pr_of(item) -> (repo, num)."""
    def go(ctx, item, d, p, dry):
        repo, num = pr_of(item)
        return Done(merge(ctx.gh, repo, num, d["head"], d.get("asOf"), dry))

    def admin(ctx, item, d, p, dry):
        a = (d.get("card") or {}).get("admin") or {}
        if not a.get("why") or not a.get("bypasses"):
            raise Refused("the card gave no reason for an admin merge, or no rule it bypasses; nothing merged")
        repo, num = pr_of(item)
        return Done(merge_admin(ctx.gh, repo, num, d["head"], d.get("asOf"), a["why"], a["bypasses"], dry))
    return [Effect("merge", f"{prefix}.merge", go), Effect("merge_admin", f"{prefix}.merge.admin", admin)]


def ready_command(pr_of):
    """<prefix>.merge.ready {"key"}: the merge facts of an item's PR, read now."""
    def run(ctx, p):
        item = ctx.item(p)
        repo, num = pr_of(item)
        if not num:
            raise Refused(f"{item['key']} has no pull request yet")
        try:
            return {"ok": True, **merge_ready(ctx.gh, repo, num, ctx.maintainer)}
        except GhError as e:
            raise Retry(f"GitHub did not answer: {short_reason(e)}") from None
    return run, 30000
