"""The Review desk: the PRs and issues that need the maintainer, a review session's draft for
each, posted by the orchestrator only as the maintainer answers; declared on desk_core
(docs/framework.md "The Review desk")."""
from desk_core.desk import Desk, File, Role

from . import convert, prompts

ISSUES = "https://github.com/agent-of-empires/plugin-desks/issues"

REVIEW = Role("review", [File("result"), File("question", urgent=True)], brief=prompts.REVIEW)

DESK = Desk(
    id="review", title="Review desk", prefix="review", icon="git-pull-request", orch_title="Review orchestrator",
    group="Review desk", issues_url=ISSUES, roles=[REVIEW],
    stages=[("working", "Working"), ("waiting", "Waiting", "waiting"), ("queued", "Queued", "queued")],
    rules=prompts.RULES, setup=prompts.SETUP.replace("STARTER", prompts.STARTER),
    about="The PRs and issues that need you, each with a review session's draft.",
    item_prefix="j", convert=convert.store,
)
