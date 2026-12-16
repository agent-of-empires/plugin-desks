"""The Build desk: an idea or an issue to a merged pull request, declared on desk_core
(docs/framework.md "The Build desk")."""
from desk_core import convert
from desk_core.desk import Desk, File, Role

from . import prompts

ISSUES = "https://github.com/agent-of-empires/plugin-desks/issues"

# suggested stage labels, in the page's order; the orchestrator may set any other
STAGES = [("idea", "Idea"), ("start", "Start"), ("plan", "Plan"), ("build", "Build"), ("demo", "Demo"),
          ("pr", "Open PR"), ("review", "Review"), ("merge", "Merge"),
          ("waiting", "Waiting", "waiting"), ("queued", "Queued", "queued"), ("done", "Done"), ("dropped", "Dropped")]

WORK = Role("work", [File("plan"), File("question", urgent=True), File("demo"), File("pr"), File("done")],
            brief=prompts.WORK, branch="build/{key}-{slug}")
REVIEW = Role("review", [File("review"), File("question", urgent=True)])

DESK = Desk(
    id="build", title="Build desk", prefix="build", icon="hammer", orch_title="Build orchestrator", group="Build desk",
    issues_url=ISSUES, stages=STAGES, roles=[WORK, REVIEW], rules=prompts.RULES,
    setup=prompts.SETUP.replace("STARTER", prompts.STARTER),
    about="Ideas, issues and any other job to done, through the sessions its orchestrator runs or takes on.",
    convert=convert.store,
)
