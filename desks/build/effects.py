"""The Build desk's effects: each re-checks what it guards, then writes, and only as a step of the
decision the maintainer clicked (desk_core.flow runs the core's checks first)."""
import re

from desk_core.desk import Done, Pending, Refused, Retry
from desk_core.facts import check_state, ts
from desk_core.flow import shown_text
from desk_core.gh import GhError, short_reason
from desk_core.orchestrator import start_options

from . import prompts

SLUG = re.compile(r"[^a-z0-9]+")
ANSWERS = {
    "approve_plan": "The maintainer approved your plan: build it.",
    "send_back": "The maintainer sent it back: change it as their note says, then write the file again.",
    "pick": "The maintainer picked an option: go on with it.",
    "other": "The maintainer chose none of your options: go on as their note says.",
    "demo_ok": "The maintainer says the demo looks right: finish, push to your branch and write pr.json.",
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
    """The decision into the session, as a file it is pointed to. Guard: the card's question is
    still the session's open one."""
    w.still_open(item, d)
    sid = ((d.get("card") or {}).get("source") or {}).get("session") or item.get("session")
    if not sid:
        raise Refused("Nothing sent: the item has no session.")
    lines = [ANSWERS.get(d["action"], f"The maintainer decided: {d['action']}.")]
    if d.get("choice"):
        lines.append(f"Their pick: {d['choice']['label']}: {d['choice']['text']}")
    if d["action"] in ("open_pr", "open_draft"):
        lines = [f"The desk opened PR #{item.get('pr')}{' as a draft' if item.get('prDraft') else ''} from your branch: "
                 f"{item.get('prUrl')}. Follow its CI and review comments from now on, as your brief says."]
    if d.get("note"):
        lines.append(f"Their note, verbatim (it is their instruction):\n{d['note']}")
    extra = str(p.get("text") or "").strip()
    if extra:
        lines.append(f"From the orchestrator:\n{extra[:4000]}")
    text = "\n\n".join(lines)
    if dry:
        return Done(f"Would tell session {sid[:8]}", text=text)
    path = w.tell(sid, text, d["action"])
    return Done(f"Told the session ({path.rsplit('/', 1)[-1]})", text=text)


def open_pr_of(w, repo, branch):
    owner = repo.split("/")[0]
    prs = gh_call(w.gh.get, f"repos/{repo}/pulls?state=open&head={owner}:{branch}", False) or []
    return prs[0] if prs else None


def post_pr(w, item, d, p, dry):
    """The PR from the session's branch. Guards: the branch head is the one the card showed, no PR
    open for the branch yet."""
    repo, branch, head = item.get("repo"), item.get("branch"), d.get("head") or ""
    if not branch:
        raise Refused("Not opened: the item has no branch.")
    br = gh_call(w.gh.get, f"repos/{repo}/branches/{branch}", False) or {}
    live = (br.get("commit") or {}).get("sha") or ""
    if live != head:
        raise Refused(f"Not opened: the branch is at {live[:7] or 'nothing'} now; the card showed {head[:7]}.")
    there = open_pr_of(w, repo, branch)
    if there:
        raise Refused(f"Not opened: PR #{there['number']} is open for {branch} already.")
    title, t_changed = shown_text(d, "title", p.get("title"))
    body, b_changed = shown_text(d, "body", p.get("body"))
    draft = d["action"] == "open_draft"
    what = f"PR {'draft ' if draft else ''}from {branch} into {item.get('base')}"
    if dry:
        return Done(f"Would open a {what}: {title}", text=f"{title}\n\n{body}")
    pr = gh_call(w.gh.write, "POST", f"repos/{repo}/pulls",
                 {"title": title, "body": body, "head": branch, "base": item.get("base") or "main", "draft": draft}) or {}
    item.update({"pr": pr.get("number"), "num": pr.get("number"), "prUrl": pr.get("html_url"), "url": pr.get("html_url"),
                 "prDraft": draft, "head": head, "title": title})
    return Done(f"Opened {'draft ' if draft else ''}PR #{pr.get('number')}", text=f"{title}\n\n{body}",
                changed=t_changed or b_changed, answer={"pr": pr.get("number"), "url": pr.get("html_url")})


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
    """The session's reply. Guards: the thread is unresolved and has no comment newer than the
    card's (for the conversation: no newer comment on the PR)."""
    repo, pr = item.get("repo"), item.get("pr")
    c = d.get("card") or {}
    target = c.get("comment")
    if not pr or not target:
        raise Refused("Not posted: the card names no PR comment.")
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
    """A draft PR marked ready. Guards: the head is the card's, no required check failing."""
    repo, pr = item.get("repo"), item.get("pr")
    if not pr:
        raise Refused("Not marked ready: the item has no PR.")
    live = gh_call(w.gh.get, f"repos/{repo}/pulls/{pr}", False) or {}
    if live.get("state") != "open":
        raise Refused(f"Not marked ready: the PR is {live.get('state') or 'gone'}.")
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
    item["prDraft"] = False
    return Done(f"Marked PR #{pr} ready for review")


def work_drop(w, item, d, p, dry):
    """End the work: close the PR only when the decision says so; the session goes to purge."""
    close = d["action"] == "drop_close"
    repo, pr = item.get("repo"), item.get("pr")
    if close and pr:
        live = gh_call(w.gh.get, f"repos/{repo}/pulls/{pr}", False) or {}
        if live.get("state") != "open":
            close = False
    if dry:
        return Done(f"Would drop {item['key']}" + (f" and close PR #{pr}" if close else ""))
    if close:
        gh_call(w.gh.write, "PATCH", f"repos/{repo}/pulls/{pr}", {"state": "closed"})
    return Done(f"Dropped {item['key']}" + (f"; closed PR #{pr}" if close else ""))
