"""The Build desk: an idea or an issue to a merged pull request, declared on desk_core
(docs/framework.md "The Build desk")."""
from desk_core.desk import NEEDS, QUEUED, WORKS, Desk, File, Role

from . import prompts

ISSUES = "https://github.com/agent-of-empires/plugin-desks/issues"

# suggested stage labels, in the page's order; the orchestrator may set any other. Needs you (an open card)
# and Parked (the item's flag) are no stages
STAGES = [("working", "Working"), ("waiting", "Waiting", "waiting"), ("queued", "Queued", "queued")]

WORK = Role("work", [File("plan"), File("question", urgent=True), File("demo"), File("pr"), File("done")],
            brief=prompts.WORK, branch="build/{key}-{slug}")
REVIEW = Role("review", [File("review"), File("question", urgent=True)])

DESK = Desk(
    id="build", title="Build desk", prefix="build", icon="hammer", orch_title="Build orchestrator", group="Build desk",
    issues_url=ISSUES, stages=STAGES, roles=[WORK, REVIEW], rules=prompts.RULES,
    setup=prompts.SETUP.replace("STARTER", prompts.STARTER),
    about="Ideas, issues and other jobs, done through the sessions its orchestrator runs or takes on.",
    examples=(("Dark mode for settings", WORKS), ("Plan for CSV export", NEEDS), ("Fix the login redirect", QUEUED)),
)
