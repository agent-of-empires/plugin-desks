"""The Review desk: the PRs and issues that need the maintainer, a review session's draft for
each, posted by the orchestrator only as the maintainer answers; declared on desk_core
(docs/framework.md "The Review desk")."""
from desk_core.desk import NEEDS, QUEUED, WORKS, Desk, File, Role

from . import prompts

ISSUES = "https://github.com/agent-of-empires/plugin-desks/issues"

REVIEW = Role("review", [File("result", urgent=True), File("question", urgent=True)], brief=prompts.REVIEW)

DESK = Desk(
    id="review", title="Review desk", prefix="review", icon="git-pull-request", orch_title="Review orchestrator",
    group="Review desk", issues_url=ISSUES, roles=[REVIEW],
    stages=[("working", "Working"), ("waiting", "Waiting", "waiting"), ("queued", "Queued", "queued")],
    rules=prompts.RULES, setup=prompts.SETUP.replace("STARTER", prompts.STARTER),
    about="The PRs and issues that need you, each with a review session's draft.",
    examples=(("#41 Faster search", WORKS), ("#38 Draft review to read", NEEDS), ("#44 Update the docs", QUEUED)),
    item_prefix="j",
)
