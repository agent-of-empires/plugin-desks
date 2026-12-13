"""What the Build desk reads from GitHub for each watched repository: the open PRs (one listing,
with its ETag), and for its own items whose PR left that list, whether it merged; for items not
started, whether their issue is still open. Applied after the read: a PR that merged or closed
ends its item, and a head that moved withdraws a card bound to the old one."""
from desk_core import flow

BOUND = ("pr", "merge")  # cards bound to the PR's head


def mine(w, repo):
    return [it for it in w.store.items.values() if (it.get("repo") or "").lower() == repo.lower()
            and it.get("state") not in flow.ENDED]


def read(w, repo):
    prs = w.gh.get_all(f"repos/{repo}/pulls?state=open&per_page=100") or []
    by_branch = {(p.get("head") or {}).get("ref"): {"num": p["number"], "head": (p.get("head") or {}).get("sha"),
                                                    "draft": bool(p.get("draft")), "url": p.get("html_url")}
                 for p in prs if (p.get("head") or {}).get("ref", "").startswith("build/")}
    open_nums = {p["number"] for p in prs}
    closed, issues = {}, {}
    for it in mine(w, repo):
        if it.get("pr") and it["pr"] not in open_nums:
            p = w.gh.get(f"repos/{repo}/pulls/{it['pr']}") or {}
            closed[it["pr"]] = {"merged": bool(p.get("merged_at")), "at": p.get("merged_at") or p.get("closed_at")}
        elif it.get("issue") and not it.get("session") and it.get("stage") in ("idea", "start"):
            i = w.gh.get(f"repos/{repo}/issues/{it['issue']}") or {}
            issues[it["issue"]] = i.get("state") or "gone"
    return {"prs": by_branch, "closed": closed, "issues": issues}


def apply(w, facts):
    for repo, f in facts.items():
        for it in mine(w, repo):
            if it.get("state") in flow.BUSY or it["key"] in w.deciding:
                continue  # a decision is being carried out: its own guards decide
            pr = it.get("pr")
            if pr and pr in f["closed"]:
                c = f["closed"][pr]
                if c["merged"]:
                    w.end(it, "done", f"PR #{pr} merged.")
                else:
                    w.end(it, "dropped", f"PR #{pr} closed without merging.")
                it["closedAt"] = c.get("at") or it["closedAt"]
                continue
            live = f["prs"].get(it.get("branch") or "")
            if live and not pr:
                it.update({"pr": live["num"], "num": live["num"], "prUrl": live["url"], "url": live["url"],
                           "prDraft": live["draft"], "updatedAt": w.stamp()})
                w.event({"type": "pr_found", "key": it["key"], "pr": live["num"],
                         "why": "a PR is open for the item's branch; the desk did not open it"}, wake=False)
            if live:
                if live["head"] != it.get("head") or live["draft"] != it.get("prDraft"):
                    it.update({"head": live["head"], "prDraft": live["draft"], "updatedAt": w.stamp()})
                c = it.get("card") or {}
                if c.get("kind") in BOUND and c.get("head") and c["head"] != live["head"]:
                    flow.close_card(w, it, None, f"Withdrawn: the PR moved to {live['head'][:7]}.")
                    it.update({"state": "active", "updatedAt": w.stamp()})
                    w.event({"type": "head_moved", "key": it["key"], "head": live["head"][:7], "card": c["kind"]})
            iss = f["issues"].get(it.get("issue"))
            if iss and iss != "open":
                w.end(it, "dropped", f"Issue #{it['issue']} is {iss}; nothing was started.")


def facts_of(w, it):
    return {k: it[k] for k in ("issue", "branch", "base", "pr", "prDraft") if it.get(k) not in (None, "")} or None
