"""The Build desk: an idea or an issue to a merged pull request, declared
on desk_core (docs/framework.md "The Build desk on the core")."""
from desk_core import merge, question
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
    return bool(it.get("pr"))


DROP = [Button("drop", "Drop", "stop", group="aside"),
        Button("drop_close", "Drop and close the PR", "stop", group="aside", when=has_pr)]

KINDS = [
    # Start earns its place: its click runs work.start, which holds the session cap, the disk floor
    # and the quota floor, and checks the issue is open and the repository has a project here
    Kind("start", "Start", [Button("start", "Start", "go"), Button("not_now", "Not now", group="aside", aside=True),
                            *DROP]),
    # a plan to approve, a choice, a demo to look at, or a one-off job to go ahead with
    question.kind(DROP),
    Kind("pr", "Open PR", [Button("open_pr", "Open PR", "go", when=lambda it: not has_pr(it)),
                           Button("open_draft", "Open as draft", when=lambda it: not has_pr(it)),
                           Button("pr_ready", "Mark ready for review", "go",
                                  when=lambda it: has_pr(it) and bool(it.get("prDraft"))),
                           Button("edit_pr", "Edit with note", note="required", group="send"), *DROP],
         shown=[Shown("title", "Title", "plain"), Shown("body", "Description")]),
    Kind("reply", "Reply", [Button("post_reply", "Post reply", "go"),
                            Button("change_reply", "Change it", note="required", group="send"),
                            Button("leave_reply", "Leave it", group="aside"), *DROP],
         shown=[Shown("reply", "Reply")]),
    merge.kind(),
]


def pr_of(it):
    return it.get("repo"), it.get("pr")


EFFECTS = [
    Effect("work_start", "build.work.start", effects.work_start),
    question.effect("build", effects.answer),
    Effect("post_pr", "build.post.pr", effects.post_pr),
    Effect("post_reply", "build.post.reply", effects.post_reply),
    Effect("pr_ready", "build.pr.ready", effects.pr_ready),
    *merge.effects("build", pr_of),
    Effect("drop", "build.work.drop", effects.work_drop),
]

PLANS = {
    "start": ["work_start"],
    "pick": question.plan,
    **{a: ["answer"] for a in ("edit_pr", "change_reply", "leave_reply")},
    "open_pr": ["post_pr", "answer"], "open_draft": ["post_pr", "answer"],
    "post_reply": ["post_reply", "answer"],
    "pr_ready": ["pr_ready"],
    "merge": ["merge"], "merge_admin": ["merge_admin"],
    "drop": ["drop"], "drop_close": ["drop"],
}

FROM = {"pr": "pr", "reply": "reply"}  # the session file each of these cards shows


def upgrade(data):
    """Plan, Decision and Demo cards from older stores read as question cards, and so do the
    decisions on them and the ones in history; stage ids stay (they are labels now)."""
    for it in (data.get("items") or {}).values():
        question.upgrade_card(it.get("card"), it.get("decision"), it.get("session"))
        d = it.get("decision") or {}
        if not it.get("card") and d.get("card"):  # a decision taken on an old card
            question.upgrade_card(d["card"], d, it.get("session"))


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
        if not it.get("branch"):
            raise CommandError(f"{it['key']} has no branch yet")
        try:
            br = w.gh.get(f"repos/{it['repo']}/branches/{it['branch']}", etag=False) or {}
        except GhError as e:
            if e.status == 404:
                raise CommandError(f"the session has not pushed {it['branch']} yet; no card") from None
            raise Retry(f"GitHub did not answer: {short_reason(e)}") from None
        card["head"] = (br.get("commit") or {}).get("sha") or ""
        want = str(p.get("head") or "")
        if want and not card["head"].startswith(want):
            raise CommandError(f"head: the branch is at {card['head'][:7]}, not {want[:7]}: the session has pushed "
                               "since it wrote pr.json; read it again")
    elif k == "reply":
        target = p.get("comment")
        if not it.get("pr"):
            raise CommandError(f"{it['key']} has no PR to reply on")
        if target == "conversation":
            card.update({"comment": "conversation", "last": effects.last_conversation(w, it["repo"], it["pr"])})
        else:
            try:
                target = int(target)
            except (TypeError, ValueError):
                raise CommandError('comment: the review comment id, or "conversation"') from None
            t = effects.thread_of(w, it["repo"], it["pr"], target)
            if not t:
                raise CommandError(f"no review thread on #{it['pr']} holds comment {target}")
            if t["resolved"]:
                raise CommandError("that thread is resolved; no card")
            card.update({"comment": target, "last": t["last"]})
    elif k == "merge":
        if not it.get("pr"):
            raise CommandError(f"{it['key']} has no PR to merge")
        merge.card(w, it["repo"], it["pr"], card, p)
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
    attached=effects.attached, extra={"build.merge.ready": merge.ready_command(pr_of)}, facts_of=facts.facts_of,
)
