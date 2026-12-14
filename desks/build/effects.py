"""The Build desk's effects: each re-checks what it guards, then writes, and only as a step of the
decision the maintainer clicked (desk_core.flow runs the core's checks first)."""
import re

from desk_core import merge, prs, question
from desk_core.desk import Done, Pending, Refused, Retry
from desk_core.facts import check_state, ts
from desk_core.flow import shown_text
from desk_core.gh import GhError, short_reason
from desk_core.orchestrator import start_options

from . import prompts

SLUG = re.compile(r"[^a-z0-9]+")
ANSWERS = {
    "edit_pr": "The maintainer wants the PR text changed as their note says: write pr.json again.",
    "change_reply": "The maintainer wants the reply changed as their note says: write reply.json again.",
    "leave_reply": "The maintainer chose not to answer that comment: post nothing and go on.",
    "post_reply": "The desk posted your reply.",
}


def gh_call(fn, *a):
    try:
        return fn(*a)
    except GhError as e:
        if e.status in (403, 404, 409, 422):
            raise Refused(f"GitHub refused it: {short_reason(e)}") from None
        raise Retry(f"GitHub did not answer: {short_reason(e)}") from None


def slug_of(item, p):
    raw = str(p.get("slug") or item.get("slug") or item.get("title") or "work").lower()
    return SLUG.sub("-", raw).strip("-")[:40].strip("-") or "work"


def work_start(w, item, d, p, dry):
    """A worktree on a new build/ branch from the default branch, a session the orchestrator
    starts its own way, its brief. Guards: the session cap, the disk floor, the quota floor, the issue still open, a registered
    project for the repository."""
    w.session_guard()
    repo = item.get("repo")
    if not repo:
        raise Refused("Not started: the card names no repository.")
    if item.get("session"):
        raise Refused(f"Not started: {item['key']} has a session already ({item['session']}).")
    project = w.project_for(repo)
    if not project:
        raise Refused(f"Not started: no registered aoe project has {repo} as its repository.")
    if item.get("issue"):
        iss = gh_call(w.gh.get, f"repos/{repo}/issues/{item['issue']}", False) or {}
        if iss.get("state") != "open":
            raise Refused(f"Not started: issue #{item['issue']} is {iss.get('state') or 'gone'}.")
    info = gh_call(w.gh.get, f"repos/{repo}") or {}
    base = info.get("default_branch") or "main"
    branch = item.get("branch") or f"build/{item['key']}-{slug_of(item, d.get('card') or {})}"
    opts, bad = start_options(p)
    if bad:
        raise Refused(f"Not started: {'; '.join(bad)}.")
    if dry:
        return Done(f"Would start a work session in {repo} on {branch} from {base}")
    item.update({"branch": branch, "base": base})
    work = item.get("idea") or ""
    if item.get("issue"):
        work = f"Issue #{item['issue']}: {item.get('title') or ''}\n{item.get('url') or ''}\nRead it with `gh issue view {item['issue']} -R {repo} --comments`." + (f"\n\n{work}" if work else "")
    folder = "the folder this brief is in (/aoe/artifacts in a sandbox)"
    note = d.get("note")
    brief = prompts.WORK.format(
        title=w.desk.title, maintainer=w.maintainer or "the maintainer", key=item["key"], repo=repo, branch=branch,
        base=base, work=work.strip() or item.get("title") or "", folder=folder,
        note=f"\nThe maintainer's note on the Start card, verbatim:\n{note}\n" if note else "",
        extra=f"\nFrom the orchestrator:\n{str(p['brief']).strip()[:8000]}\n" if str(p.get("brief") or "").strip() else "")
    plan = w.start_plan(item, "work", f"{item['key']}: {item.get('title') or branch}"[:80], project, brief,
                        f"work-{item['key']}", branch=branch, base=base, opts=opts)
    return Pending(f"Planned a work session on {branch}", {"plan": plan,
                   "note": ("start the session as the desk instructions say (the plan's suggestion is an example), "
                            "then session.attach with its attach, the session id, the profile you started it in, "
                            "whether it is sandboxed and its tool")})


def attached(w, item, sid):
    return w.complete(item, "work_start", f"Started work session {sid[:8]} on {item.get('branch')}") or {}


def answer(w, item, d, p, dry):
    """The decision into the session, as a file it is pointed to (desk_core.question.answer): a
    question card's pick, or what an Open PR or Reply click means for the session."""
    lines = None
    if d["action"] in ANSWERS:
        lines = [ANSWERS[d["action"]]]
    if d["action"] in ("open_pr", "open_draft"):
        e = prs.of_card(item, d.get("card") or {}) or {}
        lines = [f"The desk opened PR #{e.get('pr')}{' as a draft' if e.get('draft') else ''} from your branch: "
                 f"{e.get('url')}. Follow its CI and review comments from now on, as your brief says."]
    if d["action"] == "open_stack":
        opened = [prs.find(item, r["branch"]) or {} for r in (d.get("card") or {}).get("stack") or []]
        lines = ["The desk opened your stack, bottom first: " + "; ".join(
            f"#{e.get('pr')} from {e.get('branch')} into {e.get('base')} ({e.get('url')})" for e in opened)
            + ". Follow their CI and review comments from now on, as your brief says."]
    return question.answer(w, item, d, p, dry, lines)


def open_pr_of(w, repo, branch):
    owner = repo.split("/")[0]
    prs = gh_call(w.gh.get, f"repos/{repo}/pulls?state=open&head={owner}:{branch}", False) or []
    return prs[0] if prs else None


def entry(item, d):
    """The PR or branch the decided card acts on; a card from before acts on the item's own."""
    return prs.of_card(item, d.get("card") or {})


def post_pr(w, item, d, p, dry):
    """The PR from the card's branch, into its base, with its labels. Guards: the branch head is the
    one the card showed, no PR open for the branch yet, the labels exist."""
    e = entry(item, d)
    if not e or not e.get("branch"):
        raise Refused("Not opened: the item has no branch.")
    repo, branch, head = e["repo"], e["branch"], d.get("head") or ""
    c = d.get("card") or {}
    base = c.get("base") or e.get("base") or item.get("base") or "main"
    labels = c.get("labels") or []
    br = gh_call(w.gh.get, f"repos/{repo}/branches/{branch}", False) or {}
    live = (br.get("commit") or {}).get("sha") or ""
    if live != head:
        raise Refused(f"Not opened: the branch is at {live[:7] or 'nothing'} now; the card showed {head[:7]}.")
    there = open_pr_of(w, repo, branch)
    if there:
        raise Refused(f"Not opened: PR #{there['number']} is open for {branch} already.")
    prs.labels_exist(w, repo, labels, "Not opened")
    title, t_changed = shown_text(d, "title", p.get("title"))
    body, b_changed = shown_text(d, "body", p.get("body"))
    draft = d["action"] == "open_draft"
    what = f"PR {'draft ' if draft else ''}from {branch} into {base}"
    if dry:
        return Done(f"Would open a {what}: {title}" + (f", labelled {', '.join(labels)}" if labels else ""),
                    text=f"{title}\n\n{body}")
    pr = gh_call(w.gh.write, "POST", f"repos/{repo}/pulls",
                 {"title": title, "body": body, "head": branch, "base": base, "draft": draft}) or {}
    n = pr.get("number")
    opened(item, e, n, pr.get("html_url"), draft, head, base, title)
    line = f"Opened {'draft ' if draft else ''}PR #{n}"
    if labels:
        try:
            w.gh.write("POST", f"repos/{repo}/issues/{n}/labels", {"labels": labels})
            line += f", labelled {', '.join(labels)}"
        except GhError as x:
            line += f"; the labels were not added ({short_reason(x)})"
    return Done(line, text=f"{title}\n\n{body}", changed=t_changed or b_changed,
                answer={"pr": n, "url": pr.get("html_url")})


def opened(item, e, n, url, draft, head, base, title):
    """A PR the desk opened: its entry, and the item's own fields when it is the item's first."""
    e.update({"pr": n, "url": url, "draft": draft, "head": head, "base": base, "state": "open"})
    prs.save(item, e)
    first = not prs.listed(item) or item["prs"][0] is e
    if first:
        item.update({"pr": n, "num": n, "prUrl": url, "url": url, "prDraft": draft, "head": head, "title": title})


def post_stack(w, item, d, p, dry):
    """One branch of a stack, bottom first: its PR into the branch below. Guards: the branch head
    is the card's, no PR open for it yet, the one below was opened by the step before."""
    c = d.get("card") or {}
    rows = c.get("stack") or []
    i = next((n for n, r in enumerate(rows) if r["branch"] == p.get("_who")), None)
    if i is None:
        raise Refused("Not opened: the card lists no such branch.")
    r = rows[i]
    e = prs.find(item, r["branch"])
    if not e:
        raise Refused(f"Not opened: {r['branch']} is no longer one of the item's.")
    br = gh_call(w.gh.get, f"repos/{r['repo']}/branches/{r['branch']}", False) or {}
    live = (br.get("commit") or {}).get("sha") or ""
    if live != r["head"]:
        raise Refused(f"Not opened: {r['branch']} is at {live[:7] or 'nothing'} now; the card showed {r['head'][:7]}.")
    there = open_pr_of(w, r["repo"], r["branch"])
    if there:
        raise Refused(f"Not opened: PR #{there['number']} is open for {r['branch']} already.")
    if i and not (prs.find(item, rows[i - 1]["branch"]) or {}).get("pr"):
        raise Refused(f"Not opened: {rows[i - 1]['branch']} below it has no PR.")
    title, tc = shown_text(d, f"title.{i + 1}", p.get("title"))
    body, bc = shown_text(d, f"body.{i + 1}", p.get("body"))
    if dry:
        return Done(f"Would open a PR from {r['branch']} into {r['base']}: {title}", text=f"{title}\n\n{body}")
    pr = gh_call(w.gh.write, "POST", f"repos/{r['repo']}/pulls",
                 {"title": title, "body": body, "head": r["branch"], "base": r["base"], "draft": False}) or {}
    opened(item, e, pr.get("number"), pr.get("html_url"), False, r["head"], r["base"], title)
    return Done(f"Opened PR #{pr.get('number')} from {r['branch']} into {r['base']}", text=f"{title}\n\n{body}",
                changed=tc or bc, answer={"pr": pr.get("number"), "url": pr.get("html_url")})


THREADS = """query($o:String!,$n:String!,$pr:Int!){repository(owner:$o,name:$n){pullRequest(number:$pr){
reviewThreads(first:100){nodes{id isResolved comments(first:100){nodes{databaseId createdAt}}}}}}}"""


def thread_of(w, repo, pr, comment):
    o, n = repo.split("/")
    data = gh_call(w.gh.graphql, THREADS, {"o": o, "n": n, "pr": int(pr)}) or {}
    nodes = (((data.get("repository") or {}).get("pullRequest") or {}).get("reviewThreads") or {}).get("nodes") or []
    for t in nodes:
        cs = (t.get("comments") or {}).get("nodes") or []
        if any(c.get("databaseId") == int(comment) for c in cs):
            return {"id": t["id"], "resolved": bool(t.get("isResolved")),
                    "last": max((c.get("createdAt") or "" for c in cs), default="")}
    return None


def last_conversation(w, repo, pr):
    cs = gh_call(w.gh.get_all, f"repos/{repo}/issues/{pr}/comments", None, False) or []
    return max((c.get("created_at") or "" for c in cs), default="")


def post_reply(w, item, d, p, dry):
    """The session's reply. Guards: the PR is open and the item's, the thread is unresolved and
    has no comment newer than the card's (for the conversation: no newer comment on the PR)."""
    e = entry(item, d) or {}
    repo, pr = e.get("repo"), e.get("pr")
    c = d.get("card") or {}
    target = c.get("comment")
    if not pr or not target:
        raise Refused("Not posted: the card names no PR comment.")
    prs.owned(w, item, e, "Not posted")
    if target == "conversation":
        last = last_conversation(w, repo, pr)
        path, payload = f"repos/{repo}/issues/{pr}/comments", "body"
    else:
        t = thread_of(w, repo, pr, target)
        if not t:
            raise Refused("Not posted: the review thread is gone.")
        if t["resolved"]:
            raise Refused("Not posted: the thread was resolved since the card.")
        last = t["last"]
        path, payload = f"repos/{repo}/pulls/{pr}/comments/{target}/replies", "body"
    if last and c.get("last") is not None and ts(last) > ts(c["last"] or "1970-01-01T00:00:00Z"):
        raise Refused("Not posted: someone commented since the card; read it first.")
    text, changed = shown_text(d, "reply", p.get("reply"))
    if dry:
        return Done(f"Would reply on #{pr}", text=text)
    gh_call(w.gh.write, "POST", path, {payload: text})
    return Done(f"Replied on #{pr}", text=text, changed=changed)


def pr_ready(w, item, d, p, dry):
    """A draft PR marked ready. Guards: the PR is open and the item's, the head is the card's, no
    required check failing."""
    e = entry(item, d) or {}
    repo, pr = e.get("repo"), e.get("pr")
    if not pr:
        raise Refused("Not marked ready: the item has no PR.")
    live = prs.owned(w, item, e, "Not marked ready")
    head = (live.get("head") or {}).get("sha") or ""
    if head != d.get("head"):
        raise Refused(f"Not marked ready: the PR is at {head[:7]} now; the card showed {(d.get('head') or '')[:7]}.")
    if not live.get("draft"):
        raise Refused("Not marked ready: it is not a draft.")
    ci = gh_call(check_state, w.gh, repo, head)
    rules_ = gh_call(w.gh.get, f"repos/{repo}/rules/branches/{(live.get('base') or {}).get('ref') or 'main'}", False) or []
    required = {c.get("context") for r in rules_ if isinstance(r, dict) and r.get("type") == "required_status_checks"
                for c in (r.get("parameters") or {}).get("required_status_checks") or []}
    failing = [f for f in ci["failing"] if not required or f.split(":")[0] in required]
    if failing:
        raise Refused(f"Not marked ready: {'required ' if required else ''}checks failing: {', '.join(failing)}.")
    if dry:
        return Done(f"Would mark PR #{pr} ready for review")
    gh_call(w.gh.ready, repo, pr)
    e["draft"] = False
    prs.save(item, e)
    return Done(f"Marked PR #{pr} ready for review")


def merge_one(w, item, d, p, dry):
    """The card's PR merged (into the merge queue when its base has one). Guards: the PR is the
    item's own, then the merge checks (desk_core.merge)."""
    e = entry(item, d)
    prs.owned(w, item, e, "Not merged")
    return Done(merge.merge(w.gh, e["repo"], e["pr"], d["head"], d.get("asOf"), dry))


def merge_admin(w, item, d, p, dry):
    a = (d.get("card") or {}).get("admin") or {}
    if not a.get("why") or not a.get("bypasses"):
        raise Refused("the card gave no reason for an admin merge, or no rule it bypasses; nothing merged")
    e = entry(item, d)
    prs.owned(w, item, e, "Not merged")
    return Done(merge.merge_admin(w.gh, e["repo"], e["pr"], d["head"], d.get("asOf"), a["why"], a["bypasses"], dry))


def merge_stack(w, item, d, p, dry):
    """One PR of a stack, bottom first. Guards: every PR below it has merged, it is the item's
    own and now based on the stack's base (GitHub moves it there once the one below merged and
    its branch went), then the merge checks at the card's head. The first refusal stops the
    stack: the PRs above wait for a new card."""
    c = d.get("card") or {}
    rows = c.get("stack") or []
    i = next((n for n, r in enumerate(rows) if str(r["pr"]) == str(p.get("_who"))), None)
    if i is None:
        raise Refused("Not merged: the card lists no such PR.")
    r = rows[i]
    for below in rows[:i]:
        b = gh_call(w.gh.get, f"repos/{below['repo']}/pulls/{below['pr']}", False) or {}
        if not (b.get("merged") or b.get("merged_at")):
            raise Refused(f"Not merged: #{below['pr']} below it has not merged yet"
                          + (" (it may be in the merge queue)" if b.get("state") == "open" else "") + ".")
    e = prs.find(item, str(r["pr"]))
    live = prs.owned(w, item, e, "Not merged")
    base = (live.get("base") or {}).get("ref") or ""
    if i and base != c.get("into"):
        raise Refused(f"Not merged: #{r['pr']} is still based on {base}, not {c.get('into')}; retarget it (GitHub "
                      "does once the branch below is deleted), then write a new card.")
    out = merge.merge(w.gh, r["repo"], r["pr"], r["head"], d.get("asOf"), dry)
    return Done(f"#{r['pr']}: {out}")


def merge_ready(w, p):
    """build.merge.ready {"key", "pr"?}: what a merge of one of the item's PRs needs, read now."""
    item = w.item(p)
    e = prs.choose(item, p.get("pr"), refuse)
    if not e.get("pr"):
        raise Refused(f"{prs.ref_of(e)} has no pull request yet")
    try:
        return {"ok": True, **merge.merge_ready(w.gh, e["repo"], e["pr"], w.maintainer)}
    except GhError as x:
        raise Retry(f"GitHub did not answer: {short_reason(x)}") from None


def refuse(msg):
    raise Refused(msg)


def work_drop(w, item, d, p, dry):
    """End the work: close its open PRs only when the decision says so (top of a stack first);
    the session goes to purge."""
    shut = []
    if d["action"] == "drop_close":
        for e in reversed(prs.entries(item)):
            if not e.get("pr") or e.get("state") in prs.ENDED:
                continue
            live = gh_call(w.gh.get, f"repos/{e['repo']}/pulls/{e['pr']}", False) or {}
            if live.get("state") == "open":
                shut.append(e)
    what = ", ".join(f"#{e['pr']}" for e in shut)
    if dry:
        return Done(f"Would drop {item['key']}" + (f" and close PR {what}" if shut else ""))
    for e in shut:
        gh_call(w.gh.write, "PATCH", f"repos/{e['repo']}/pulls/{e['pr']}", {"state": "closed"})
    return Done(f"Dropped {item['key']}" + (f"; closed PR {what}" if shut else ""))
