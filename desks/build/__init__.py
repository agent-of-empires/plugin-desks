"""The Build desk: an idea or an issue to a merged pull request, declared
on desk_core (docs/framework.md "The Build desk on the core")."""
from desk_core import merge, posts, prs, question
from desk_core.desk import Button, Desk, Effect, Facts, File, Intake, Kind, Refused, Retry, Role, Shown
from desk_core.config import REPO_RE
from desk_core.flow import CommandError
from desk_core.gh import GhError, short_reason

from . import effects, facts, prompts

ISSUES = "https://github.com/agent-of-empires/plugin-desks/issues"

# suggested stage labels, in the page's order; the orchestrator may set any other ("releasing",
# "waiting on CI"), and nothing checks the order. The ids are the labels older stores hold.
STAGES = [("idea", "Idea"), ("start", "Start"), ("plan", "Plan"), ("build", "Build"), ("demo", "Demo"),
          ("pr", "Open PR"), ("review", "Review"), ("merge", "Merge"), ("done", "Done"), ("dropped", "Dropped")]


def has_pr(it):
    """Any of the item's PRs is open (or not known to have ended)."""
    return any(e.get("pr") and e.get("state") not in prs.ENDED for e in prs.entries(it))


def card_pr(it):
    """The card's PR is open: Mark ready rather than Open PR."""
    e = prs.of_card(it)
    return bool(e and e.get("pr"))


def card_draft(it):
    e = prs.of_card(it)
    return bool(e and e.get("pr") and e.get("draft"))


DROP = [Button("drop", "Drop", "stop", group="aside"),
        Button("drop_close", "Drop and close the PR", "stop", group="aside", when=has_pr,
               label_of=lambda it: "Drop and close its PRs" if sum(bool(e.get("pr")) for e in prs.entries(it)) > 1
               else "Drop and close the PR")]
NOT_NOW = Button("not_now", "Not now", group="aside", aside=True)


def stack_shown(card):
    """A stack card's texts, each PR's title and description, bottom first."""
    out = []
    for i, r in enumerate(card.get("stack") or [], 1):
        out += [Shown(f"title.{i}", f"{i}. {r.get('branch')}: title", "plain"),
                Shown(f"body.{i}", f"{i}. {r.get('branch')}: description")]
    return out

KINDS = [
    # Start earns its place: its click runs work.start, which holds the session cap, the disk floor
    # and the quota floor, and checks the issue is open and the repository has a project here
    Kind("start", "Start", [Button("start", "Start", "go"), Button("not_now", "Not now", group="aside", aside=True),
                            *DROP]),
    # a form of 1 to 4 questions: a plan to approve, choices, a demo to look at, a one-off job to go
    # ahead with; and a task only the maintainer can do
    question.kind(DROP),
    question.task_kind(DROP),
    Kind("pr", "Open PR", [Button("open_pr", "Open PR", "go", when=lambda it: not card_pr(it)),
                           Button("open_draft", "Open as draft", when=lambda it: not card_pr(it)),
                           Button("pr_ready", "Mark ready for review", "go", when=card_draft),
                           Button("edit_pr", "Edit with note", note="required", group="send"), *DROP],
         shown=[Shown("title", "Title", "plain"), Shown("body", "Description"),
                Shown("labels", "Labels", "plain", optional=True)]),
    # a stack opened bottom-up, one PR per branch, each based on the branch below
    Kind("stack", "Open stack", [Button("open_stack", "Open the stack", "go"),
                                 Button("edit_pr", "Edit with note", note="required", group="send"), *DROP],
         shown_of=stack_shown),
    Kind("reply", "Reply", [Button("post_reply", "Post reply", "go"),
                            Button("change_reply", "Change it", note="required", group="send"),
                            Button("leave_reply", "Leave it", group="aside"), *DROP],
         shown=[Shown("reply", "Reply")]),
    merge.kind(),
    # a stack merged bottom-up, one PR at a time, each under the merge checks
    Kind("merge_stack", "Merge stack", [Button("merge_stack", "Merge the stack", "go"), NOT_NOW],
         shown=[Shown("order", "Merge order", optional=True)]),
    *posts.kinds([NOT_NOW, *DROP]),
]


EFFECTS = [
    Effect("work_start", "build.work.start", effects.work_start),
    question.effect("build", effects.answer),
    Effect("post_pr", "build.post.pr", effects.post_pr),
    Effect("post_reply", "build.post.reply", effects.post_reply),
    Effect("pr_ready", "build.pr.ready", effects.pr_ready),
    Effect("merge", "build.merge", effects.merge_one),
    Effect("merge_admin", "build.merge.admin", effects.merge_admin),
    Effect("post_stack", "build.post.stack", effects.post_stack, each="branch"),
    Effect("merge_stack", "build.merge.stack", effects.merge_stack, 60000, each="pr"),
    *posts.effects("build"),
    Effect("drop", "build.work.drop", effects.work_drop),
]


def open_stack(d):
    rows = (d.get("card") or {}).get("stack") or []
    return [("post_stack", r["branch"]) for r in rows] + question.plan(d)


def merge_all(d):
    return [("merge_stack", str(r["pr"])) for r in (d.get("card") or {}).get("stack") or []]


PLANS = {
    "start": ["work_start"],
    **question.PLANS,
    **{a: ["answer"] for a in ("edit_pr", "change_reply", "leave_reply")},
    "open_pr": ["post_pr", "answer"], "open_draft": ["post_pr", "answer"],
    "post_reply": ["post_reply", "answer"],
    "pr_ready": ["pr_ready"],
    "merge": ["merge"], "merge_admin": ["merge_admin"],
    "open_stack": open_stack, "merge_stack": merge_all,
    **posts.PLANS,
    "drop": ["drop"], "drop_close": ["drop"],
}

FROM = {"pr": "pr", "reply": "reply"}  # the session file each of these cards shows


# Plan, Decision and Demo cards and one-question cards from older stores read as one-question
# forms, and so do the decisions on them; stage ids stay (they are labels now)
upgrade = question.upgrade


def read_issue(w, repo, num):
    try:
        i = w.gh.get(f"repos/{repo}/issues/{num}", etag=False) or {}
    except GhError as e:
        if e.status == 404:
            raise Refused(f"{repo} has no issue #{num}; no card") from None
        raise Retry(f"GitHub did not answer: {short_reason(e)}") from None
    if i.get("pull_request"):
        raise Refused(f"{repo}#{num} is a pull request, not an issue; no card")
    if i.get("state") != "open":
        raise Refused(f"issue {repo}#{num} is {i.get('state')}; no card")
    return i


def refuse(msg):
    raise CommandError(msg)


def default_branch(w, repo):
    try:
        return (w.gh.get(f"repos/{repo}") or {}).get("default_branch") or "main"
    except GhError as e:
        raise Retry(f"GitHub did not answer: {short_reason(e)}") from None


def branch_head(w, e):
    try:
        br = w.gh.get(f"repos/{e['repo']}/branches/{e['branch']}", etag=False) or {}
    except GhError as x:
        if x.status == 404:
            raise CommandError(f"{e['branch']} is not pushed yet; no card") from None
        raise Retry(f"GitHub did not answer: {short_reason(x)}") from None
    return (br.get("commit") or {}).get("sha") or ""


def stack_rows(it, p, what):
    rows = p.get("stack")
    if not isinstance(rows, list) or not 2 <= len(rows) <= prs.MAX:
        raise CommandError(f"stack: 2 to {prs.MAX} of the item's PRs, bottom first ({what})")
    out = []
    for x in rows:
        ref = x.get("pr") if isinstance(x, dict) else x
        e = prs.find(it, ref) if ref not in (None, "") else None
        if not e:
            raise CommandError(f"stack: {ref!r} is not one of {it['key']}'s pull requests ({prs.refs(it)}); list them "
                               "with item.put \"prs\" first")
        if any(o is e for o, _ in out):
            raise CommandError(f"stack: {prs.ref_of(e)} is listed twice")
        out.append((e, x if isinstance(x, dict) else {}))
    return out


def stack_card(w, it, card, p):
    """Open a stack: each branch's head now, its title and description shown, and its base the
    branch below (the bottom's: its own base, else the repository's default branch)."""
    rows = stack_rows(it, p, '{"pr": its branch, "title", "body"}')
    shown, stack = {}, []
    for i, (e, x) in enumerate(rows, 1):
        if e.get("pr"):
            raise CommandError(f"stack: {prs.name_of(e)} is open already; a stack card opens branches with no PR")
        if (e.get("repo") or "").lower() != (rows[0][0].get("repo") or "").lower():
            raise CommandError("stack: every branch of a stack is in one repository")
        title = " ".join(str(x.get("title") or "").split())[:200]
        body = str(x.get("body") or "").strip()[:16000]
        if not title or not body:
            raise CommandError(f"stack: {e['branch']} needs its \"title\" and \"body\", as the PR shows them")
        base = (e.get("base") or it.get("base") or default_branch(w, e["repo"])) if i == 1 else stack[-1]["branch"]
        stack.append({"repo": e["repo"], "branch": e["branch"], "base": base, "head": branch_head(w, e)})
        shown.update({f"title.{i}": title, f"body.{i}": body})
    card.update({"stack": stack, "shown": shown, "head": stack[0]["head"]})


def merge_stack_card(w, it, card, p):
    """Merge a stack: each PR's merge facts now. The bottom one must merge now; each above merges
    after the one below it, into the bottom's base, at the head the card shows."""
    rows = stack_rows(it, p, "numbers or branches")
    stack, lines = [], []
    for i, (e, _) in enumerate(rows):
        if not e.get("pr"):
            raise CommandError(f"stack: {prs.ref_of(e)} has no PR yet")
        try:
            f = merge.merge_ready(w.gh, e["repo"], e["pr"], w.maintainer)
        except GhError as x:
            raise Retry(f"GitHub did not answer: {short_reason(x)}") from None
        if f.get("state") != "open":
            raise CommandError(f"stack: #{e['pr']} is not an open pull request; no card")
        if i == 0 and not f["ready"]:
            raise CommandError(f"stack: #{e['pr']}, the bottom, cannot merge now: {'; '.join(f['missing'])}; no card")
        if i and f["base"] not in (stack[-1]["branch"], stack[0]["base"]):
            raise CommandError(f"stack: #{e['pr']} is based on {f['base']}, not {stack[-1]['branch']} below it; no card")
        stack.append({"repo": e["repo"], "pr": e["pr"], "branch": e.get("branch") or "", "head": f["head"],
                      "base": f["base"], "missing": f["missing"]})
        lines.append(f"{i + 1}. #{e['pr']} ({e.get('branch') or '?'})" + (f" into {f['base']}" if i == 0 else "") + ": "
                     + ("ready" if not f["missing"] else "; ".join(f["missing"])))
    card.update({"stack": stack, "head": stack[0]["head"], "into": stack[0]["base"],
                 "shown": {**card.get("shown", {}), "order": "\n".join(lines)}})


def check_card(w, it, card, p):
    k = card["kind"]
    if k == "start":
        repo = str(p.get("repo") or it.get("repo") or "").strip()
        if not REPO_RE.match(repo):
            raise CommandError("repo: the owner/repo to build in")
        if it.get("session"):
            raise CommandError(f"{it['key']} has started already")
        issue = p.get("issue", it.get("issue"))
        it["repo"] = repo
        if issue not in (None, ""):
            try:
                issue = int(str(issue).lstrip("#"))
            except ValueError:
                raise CommandError("issue: the issue number") from None
            i = read_issue(w, repo, issue)
            if any(o.get("issue") == issue and (o.get("repo") or "").lower() == repo.lower() and o["key"] != it.get("key")
                   and o.get("state") not in ("done", "dropped") for o in w.store.items.values()):
                raise CommandError(f"issue #{issue} has an item already")
            it.update({"issue": issue, "num": issue, "url": i.get("html_url"), "author": (i.get("user") or {}).get("login"),
                       "title": i.get("title")})
        if p.get("title"):
            it["title"] = " ".join(str(p["title"]).split())[:200]
        if not it.get("title"):
            raise CommandError("title: what the work is, in a line (an issue gives its own)")
        if p.get("slug"):
            it["slug"] = str(p["slug"])[:40]
        return card
    if not it.get("repo"):
        raise CommandError(f"repo: {it['key']} names no repository; a {k} card needs one")
    if k in FROM and not it.get("session"):
        raise CommandError(f"{it['key']} has no session: a {k} card shows a session's {FROM[k]} file")
    if k in FROM:
        if p.get("from") is None:
            card["source"] = w.source(it, FROM[k], str(p.get("session") or "") or None)
        elif card["source"]["file"] != FROM[k]:
            raise CommandError(f"from: a {k} card answers the session's {FROM[k]} file")
    if k == "pr":
        e = prs.choose(it, p.get("pr"), refuse)
        if not e.get("branch"):
            raise CommandError(f"{it['key']} has no branch yet")
        br = branch_head(w, e)
        card["head"] = br
        want = str(p.get("head") or "")
        if want and not card["head"].startswith(want):
            raise CommandError(f"head: the branch is at {card['head'][:7]}, not {want[:7]}: the session has pushed "
                               "since it wrote pr.json; read it again")
        card.update({"pr": prs.target(e), "base": e.get("base") or it.get("base") or default_branch(w, e["repo"])})
        labels = posts.names_of(p.get("labels"), "labels")
        if labels:
            if e.get("pr"):
                raise CommandError(f"labels: #{e['pr']} is open already; change its labels with a labels card")
            posts.check_labels(w, e["repo"], labels)
            card["labels"] = labels
            card["shown"] = {**card["shown"], "labels": ", ".join(labels)}
    elif k == "reply":
        target = p.get("comment")
        e = prs.choose(it, p.get("pr"), refuse)
        if not e.get("pr"):
            raise CommandError(f"{it['key']} has no PR to reply on")
        repo, num = e["repo"], e["pr"]
        card["pr"] = prs.target(e)
        if target == "conversation":
            card.update({"comment": "conversation", "last": effects.last_conversation(w, repo, num)})
        else:
            try:
                target = int(target)
            except (TypeError, ValueError):
                raise CommandError('comment: the review comment id, or "conversation"') from None
            t = effects.thread_of(w, repo, num, target)
            if not t:
                raise CommandError(f"no review thread on #{num} holds comment {target}")
            if t["resolved"]:
                raise CommandError("that thread is resolved; no card")
            card.update({"comment": target, "last": t["last"]})
    elif k == "merge":
        e = prs.choose(it, p.get("pr"), refuse)
        if not e.get("pr"):
            raise CommandError(f"{it['key']} has no PR to merge")
        card["pr"] = prs.target(e)
        merge.card(w, e["repo"], e["pr"], card, p)
    elif k == "stack":
        stack_card(w, it, card, p)
    elif k == "merge_stack":
        merge_stack_card(w, it, card, p)
    return card


def finished(w, it, d):
    """Drop ends the work; any other decision leaves the stage to the orchestrator."""
    if d["action"] in ("drop", "drop_close"):
        w.end(it, "dropped", it.get("result") or "Dropped.")


DESK = Desk(
    id="build", title="Build desk", prefix="build", icon="hammer", orch_title="Build orchestrator",
    about="Ideas, issues and any other job to done, through the sessions its orchestrator runs or takes on.",
    imports=("dev.njbrake.build-desk",),
    group="Build desk", issues_url=ISSUES, stages=STAGES, kinds=KINDS, effects=EFFECTS, plans=PLANS,
    roles=[Role("work", [File("plan"), File("question", urgent=True), File("demo"), File("pr"), File("reply"),
                         File("done")]),
           Role("review", [File("review"), File("question", urgent=True)])],
    facts=Facts(facts.read, facts.apply), check_card=check_card, new_item=None, finished=finished, upgrade=upgrade,
    rules=prompts.RULES, commands_help=prompts.COMMANDS, setup=prompts.SETUP.replace("STARTER", prompts.STARTER),
    intake=Intake("New work", "An idea, an issue number or an issue URL", "idea"),
    attached=effects.attached, extra={"build.merge.ready": (effects.merge_ready, 30000)}, facts_of=facts.facts_of,
)
