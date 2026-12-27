"""What a desk declares (docs/framework.md): its words, its suggested stages, its session roles
with their briefs, its part of the orchestrator's brief and its onboarding interview. The core
runs everything else; no desk has effects or card kinds of its own."""
import re
from dataclasses import dataclass, field


WORKS, NEEDS, QUEUED = "Working", "Needs you", "Queued"  # an example's status


def setup_parts(setup):
    """(the interview's questions, what the instructions must hold): the brief and the page's draft split it here."""
    q, _, holds = setup.partition("\n---\n")
    return q.strip(), holds.strip()


@dataclass
class File:
    name: str  # the session writes <name>.json (and may write <name>.md) next to its brief
    urgent: bool = False  # its write wakes the orchestrator at once


@dataclass
class Role:
    name: str
    files: list
    # the session's brief, filled by session.plan: {title} {maintainer} {key} {item} {repo}
    # {branch} {base} {folder} {files} {extra}; "" for a session the orchestrator briefs itself
    brief: str = ""
    branch: str = ""  # a new branch's name when the plan names none: {key} and {slug}

    @property
    def watched(self):
        """Its own files, then the ones every session may write (POSTING)."""
        mine = {f.name for f in self.files}
        return [*self.files, *(f for f in POSTING if f.name not in mine)]


# files any session may write, whatever its role: a reply it drafted (reply.json), a review round's
# replies (replies.json, one card for them all), each waking the orchestrator at once
POSTING = [File("reply", urgent=True), File("replies", urgent=True)]


# a session the orchestrator puts on any job (taken on, or started for one-off work): a question
# for the maintainer, and its result when it is done
JOB = Role("job", [File("question", urgent=True), File("result")])


STAGE_GROUPS = ("waiting", "queued")


def stage_fields(s):
    """A declared stage as a definition and the page hold it."""
    return dict(zip(("id", "label", "group"), s))


SHARED = "desk"  # the command prefix of every desk that is no starter: desk.state {"desk": "<id>"}


@dataclass
class Desk:
    id: str
    title: str
    prefix: str
    icon: str
    orch_title: str
    group: str
    issues_url: str
    # suggested stage labels, (id, label) or (id, label, group): the page's order for them. `group`, one of
    # STAGE_GROUPS, lists a stage's items there and not under In progress
    stages: list
    roles: list
    rules: str  # the desk's part of the orchestrator brief ({P}: the call prefix)
    setup: str  # the interview's questions, then "---" and what the instructions hold
    about: str = ""  # one line on what it does
    # a starter's (title, WORKS, NEEDS or QUEUED): items it could have, for the choice of the first desks; no part of a definition
    examples: tuple = field(default=(), compare=False)
    item_prefix: str = "w"  # an item key the core makes: "w12"
    renamed: str = ""  # what the maintainer calls it (definition.rename)

    @property
    def name(self):
        """What the maintainer reads. The orchestrator, its session, folder and group keep the title."""
        return self.renamed or self.title

    @property
    def own(self):
        """The maintainer's own desk, not a starter: its commands take its id."""
        return self.prefix == SHARED

    @property
    def questions(self):
        """How many the interview numbers."""
        return len(re.findall(r"^\d+[.)] ", setup_parts(self.setup)[0], re.M))

    def stage_group(self, stage):
        """The group of the page an item's stage is listed in; None is In progress, as for a stage it did not declare."""
        return next((s[2] for s in self.stages if len(s) > 2 and s[0] == str(stage or "").lower()), None)

    def role(self, name):
        return next((r for r in [*self.roles, JOB] if r.name == name), None)

    def commands(self):
        """Every command the manifest declares, with its timeout."""
        from .commands import CORE
        return {f"{self.prefix}.{n}": t for n, (_, t) in CORE.items()}

    def schema(self):
        """The page's view of the desk (docs/framework.md "The page schema")."""
        return {"id": self.id, "title": self.name, "icon": self.icon, "prefix": self.prefix,
                "stages": [stage_fields(s) for s in self.stages]}
