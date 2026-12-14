"""What the Build desk reads from GitHub for each watched repository: the open PRs (one listing,
with its ETag), and for each PR of its items that left that list, whether it merged; for items not
started, whether their issue is still open. Applied after the read: an item ends once every one of
its PRs merged or closed, a PR opened for an item's branch is noted, and a head that moved
withdraws a card bound to the old one."""
from desk_core import flow, prs

BOUND = ("pr", "merge", "dismiss", "stack", "merge_stack")  # cards bound to a head


def mine(w, repo):
    """Items with a PR or branch in the repository, or about it."""
    r = repo.lower()
    return [it for it in w.store.items.values() if it.get("state") not in flow.ENDED
            and ((it.get("repo") or "").lower() == r or any((e.get("repo") or "").lower() == r for e in prs.entries(it)))]


def here(it, repo):
    return [e for e in prs.entries(it) if (e.get("repo") or "").lower() == repo.lower()]


def read(w, repo):
    listing = w.gh.get_all(f"repos/{repo}/pulls?state=open&per_page=100") or []
    by_num = {p["number"]: {"num": p["number"], "head": (p.get("head") or {}).get("sha"), "ref": (p.get("head") or {}).get("ref"),
                            "base": (p.get("base") or {}).get("ref"), "draft": bool(p.get("draft")), "url": p.get("html_url")}
              for p in listing}
    closed, issues = {}, {}
    for it in mine(w, repo):
        for e in here(it, repo):
            if e.get("pr") and e["pr"] not in by_num and e.get("state") not in prs.ENDED:
                p = w.gh.get(f"repos/{repo}/pulls/{e['pr']}") or {}
                closed[e["pr"]] = {"merged": bool(p.get("merged_at")), "at": p.get("merged_at") or p.get("closed_at")}
        if it.get("issue") and not it.get("session") and not prs.entries(it):  # not started
            i = w.gh.get(f"repos/{repo}/issues/{it['issue']}") or {}
            issues[it["issue"]] = i.get("state") or "gone"
    return {"open": by_num, "closed": closed, "issues": issues}


def bound(it, e):
    """The open card is bound to this entry's head: (card, the head it showed)."""
    c = it.get("card") or {}
    if c.get("kind") not in BOUND:
        return None, None
    for r in c.get("stack") or []:
        if (r.get("pr") and r["pr"] == e.get("pr")) or (not r.get("pr") and r.get("branch") == e.get("branch")):
            return c, r.get("head")
    if not c.get("stack") and prs.same(prs.of_card(it, c), e):
        return c, c.get("head")
    return None, None


def apply(w, facts):
    for repo, f in facts.items():
        if "open" not in f:  # a read from before this shape
            continue
        by_branch = {p["ref"]: p for p in f["open"].values() if p.get("ref")}
        for it in mine(w, repo):
            if it.get("state") in flow.BUSY or it["key"] in w.deciding:
                continue  # a decision is being carried out: its own guards decide
            for e in here(it, repo):
                if e.get("pr") in f["closed"]:
                    c = f["closed"][e["pr"]]
                    e.update({"state": "merged" if c["merged"] else "closed", **({"closedAt": c["at"]} if c.get("at") else {})})
                    prs.save(it, e)
                    continue
                live = f["open"].get(e["pr"]) if e.get("pr") else by_branch.get(e.get("branch") or "")
                if not live:
                    continue
                if not e.get("pr"):
                    first = not prs.listed(it) or it["prs"][0] is e
                    e.update({"pr": live["num"], "url": live["url"], "state": "open"})
                    if first:
                        it.update({"num": live["num"], "url": live["url"]})
                    w.event({"type": "pr_found", "key": it["key"], "pr": live["num"],
                             "why": "a PR is open for the item's branch; the desk did not open it"}, wake=False)
                    it["updatedAt"] = w.stamp()
                if (live["head"], live["draft"]) != (e.get("head"), e.get("draft")) or not e.get("branch"):
                    e.update({"head": live["head"], "draft": live["draft"], "branch": e.get("branch") or live["ref"],
                              **({"base": live["base"]} if live.get("base") else {})})
                    it["updatedAt"] = w.stamp()
                prs.save(it, e)
                c, head = bound(it, e)
                if c and head and head != live["head"]:
                    flow.close_card(w, it, None, f"Withdrawn: #{live['num']} moved to {live['head'][:7]}.")
                    it.update({"state": "active", "updatedAt": w.stamp()})
                    w.event({"type": "head_moved", "key": it["key"], "pr": live["num"], "head": live["head"][:7],
                             "card": c["kind"]})
            ended(w, it)
            iss = f["issues"].get(it.get("issue"))
            if iss and iss != "open" and it.get("state") not in flow.ENDED:
                w.end(it, "dropped", f"Issue #{it['issue']} is {iss}; nothing was started.")


def ended(w, it):
    """Every PR of the item merged or closed (none left to open): done if any merged."""
    es = prs.entries(it)
    if not es or it.get("state") in flow.ENDED or not all(e.get("pr") and e.get("state") in prs.ENDED for e in es):
        return
    merged = [f"#{e['pr']}" for e in es if e["state"] == "merged"]
    shut = [f"#{e['pr']}" for e in es if e["state"] == "closed"]
    if len(es) == 1:
        e = es[0]
        w.end(it, "done" if merged else "dropped", f"PR #{e['pr']} merged." if merged else f"PR #{e['pr']} closed without merging.")
    elif merged:
        w.end(it, "done", f"PRs {', '.join(merged)} merged" + (f"; {', '.join(shut)} closed." if shut else "."))
    else:
        w.end(it, "dropped", f"PRs {', '.join(shut)} closed without merging.")
    at = max((e.get("closedAt") or "" for e in es), default="")
    if at:
        it["closedAt"] = at


def facts_of(w, it):
    out = {k: it[k] for k in ("issue", "branch", "base", "pr", "prDraft") if it.get(k) not in (None, "")}
    if prs.listed(it):
        out["prs"] = [{k: e[k] for k in ("repo", "pr", "branch", "base", "head", "draft", "state") if e.get(k) not in (None, "")}
                      for e in it["prs"]]
    return out or None
