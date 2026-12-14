"""The Review desk: the PRs and issues that need the maintainer, a review session's draft for
each, and only what they click posted, declared on desk_core (docs/framework.md "The Review desk
on the core"). Its cards are keyed by the item they are about (owner/repo#17, #s17 stale, #i17
issue, #m17 merge, #ci the fork CI card); its own worker (worker.py) reads GitHub for them, keeps
its review sessions and works out how each card reads on the shared page (page.py)."""
from desk_core import merge, posts, question
from desk_core.desk import Button, Desk, Effect, Facts, File, Kind, Role, Shown

from . import brief, commands, legacy, page
from .guard import COMMENT_ACTIONS, plan_of
from .decisions import EVENTS

ISSUES = "https://github.com/agent-of-empires/plugin-desks/issues"
# every state a review card can be in: its buttons say for themselves when they show (page.offers)
STATES = ("open", "failed", "set_aside", "closed", "with_reviewer")


def offered(action):
    return lambda it: action in page.offers(it)


def btn(action, group="decide", **kw):
    kw.setdefault("tone", page.TONE.get(action, "say"))
    return Button(action, page.LABEL[action], group=group, when=offered(action), states=STATES, **kw)


DISMISS = {"some": "{label} and dismiss {names}'s review"}

AROUND = [
    btn("send_back", "send", note="required", on_note=True,
        variants=lambda it: [(r, f"Rewrite as {page.AS[r]}") for r in page.rewrites_of(it)]),
    btn("review_again", "send"),
    btn("set_aside", "aside", note="none"),
    btn("bring_back", "aside", note="none"),
]

PR = Kind("pr", "Review", [
    *[btn(a, ticks="carry", ticked=DISMISS) for a in ("approve", "approve_over")],
    btn("approve_queue", ticks="carry", ticked=DISMISS,
        label_of=lambda it: "Approve and queue" if it.get("queue") else "Approve and merge"),
    *[btn(a, ticks="carry", ticked=DISMISS) for a in ("request_changes", "comment")],
    btn("post_decline"),
    btn("dismiss_stale", ticks="required", ticked={"some": "Dismiss {names}'s review", "none": "Tick a review to dismiss"}),
    *AROUND,
], shown=[Shown("draft", "Review", optional=True), Shown("inline", "Inline comments", "inline", optional=True),
          Shown("decline", "Decline comment", optional=True)], ticks=True, media=True)

STALE = Kind("stale", "Stale", [btn("stale_nudge"), btn("stale_close"), *AROUND],
             shown=[Shown("draft", "Nudge", optional=True)], media=True)

ISSUE = Kind("issue", "Issue", [btn("issue_reply"), btn("issue_ready"), btn("issue_close"), *AROUND],
             shown=[Shown("draft", "Reply", optional=True)], media=True)

MERGE = merge.kind(when=lambda it: not page.parked(it), extra=[btn("set_aside", "aside", note="none"),
                                                               btn("bring_back", "aside", note="none")],
                   states=STATES)

CI = Kind("ci", "Fork CI", [
    btn("ci_approve", ticks="required",
        ticked={"some": "Approve CI runs for {n} PR{s}", "none": "Tick a pull request first"}),
    btn("set_aside", "aside", note="none"), btn("bring_back", "aside", note="none"),
], ticks=True, fact=True)

# a job item's card (key "j12"): any one-off work the orchestrator takes on, answered by a pick
ASIDE = Button("set_aside", "Set aside", group="aside", note="none", aside=True)
QUESTION = question.kind([ASIDE])
TASK = question.task_kind([ASIDE])
# a job item's cards that write: a new issue, a comment, labels on the item's PR
POSTS = [k for k in posts.kinds([ASIDE]) if k.id in ("new_issue", "comment", "labels")]
JOB_KINDS = ("question", "task", *(k.id for k in POSTS))

EFFECTS = [
    question.effect("review"),
    *[e for e in posts.effects("review") if e.id in ("post_issue", "post_comment", "labels")],
    Effect("dismiss", "review.post.dismiss", commands.post_dismiss, each="login", soft=True),
    Effect("review", "review.post.review", commands.post_review),
    Effect("comment", "review.post.comment", commands.post_comment),
    Effect("close", "review.post.close", commands.post_close),
    Effect("merge", "review.merge", commands.merge),
    Effect("merge_admin", "review.merge.admin", commands.merge_admin),
    Effect("runs", "review.runs.approve", commands.runs_approve),
]

ACTIONS = [*EVENTS, "merge_admin", "dismiss_stale", *COMMENT_ACTIONS, "merge", "ci_approve"]
PLANS = {**{a: plan_of({"action": a}) for a in ACTIONS}, **question.PLANS,
         **{a: v for a, v in posts.PLANS.items() if a in ("post_issue", "post_comment", "set_labels", "change_it")}}


def job_card(w, it, card, p):
    """A job item holds question, task, new issue, comment and labels cards; review cards are keyed
    by their PR or issue."""
    raise commands.CommandError(f"{it.get('key')} is a job item: it takes a {', '.join(JOB_KINDS)} card; a {card['kind']} card "
                                "goes on its PR or issue (key owner/repo#N)")


def finished(w, it, d):
    """Unused: a review card stays as the record of what was decided (worker.finish)."""


def _w(name):
    """A hook the review worker answers: the core calls it with the worker first."""
    return lambda w, *a: getattr(w, name)(*a)


DESK = Desk(
    id="review", title="Review desk", prefix="review", icon="git-pull-request", orch_title="Review orchestrator",
    about="The PRs and issues that need you, each with a review session's draft; only what you click posts.",
    imports=("dev.njbrake.review-desk",), group="Review desk", issues_url=ISSUES,
    stages=[("review", "Review")], kinds=[PR, STALE, ISSUE, MERGE, CI, QUESTION, TASK, *POSTS], effects=EFFECTS, plans=PLANS,
    roles=[Role("review", [File("results")])], facts=Facts(lambda w, repo: None, lambda w, f: None),
    check_card=job_card, new_item=None, finished=finished, item_prefix="j", upgrade=question.upgrade,
    rules=brief.RULES, commands_help="", setup=brief.SETUP, own_rules=True, hidden=("closed",), skip_kinds={"pr": "Pull request", "issue": "Issue"},
    overrides={"state": commands.state, "card.put": (commands.put_card, 60000), "card.drop": commands.drop,
               "session.attach": commands.attach, "session.forget": commands.forget,
               "github.read": (commands.github_read, 60000)},
    extra={"review.review.start": (commands.review_start, 60000), "review.card.fail": (commands.fail, 10000),
           "review.card.revive": (commands.revive, 30000), "review.merge.ready": (commands.merge_ready_cmd, 30000)},
    why_not=_w("why_not"), record=_w("record_decision"), taken=_w("taken"), failed=_w("decision_failed"),
    finish=_w("finish"), convert=legacy.convert,
)

from .worker import ReviewWorker  # noqa: E402  (it imports this package's modules)

DESK.worker = ReviewWorker
