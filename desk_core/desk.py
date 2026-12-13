"""What a desk declares (docs/framework.md): its card kinds and their buttons, its effects, the
plans that map a decision action to effects, its session roles, its GitHub facts and its part of
the orchestrator's brief. The core runs everything else."""
from dataclasses import dataclass, field
from typing import Callable, Optional


class Refused(Exception):
    """A guard refused: nothing was written. The decision fails with these words, verbatim."""


class Retry(Exception):
    """GitHub or the host did not answer: nothing was written, the command may run again."""


@dataclass
class Pending:
    """An effect a later command completes (a session start completes at its attach). `answer`
    goes back to the orchestrator with the line."""
    line: str
    answer: dict = field(default_factory=dict)


@dataclass
class Done:
    """An effect's result: its line, the text it posted (shown in the result when the note
    changed it) and anything to answer the orchestrator with."""
    line: str
    text: Optional[str] = None
    changed: bool = False
    answer: dict = field(default_factory=dict)


@dataclass
class Button:
    action: str
    label: str
    tone: str = "say"  # go | stop | say: the filled colour
    note: str = "optional"  # optional | required | none
    group: str = "decide"  # decide | send | aside: its heading under More
    when: Optional[Callable] = None  # when(item) -> offered now; None: always
    label_of: Optional[Callable] = None  # label_of(item) -> its label now
    switch: object = ""  # a switch (text, or switch(item) -> text) turned on before the button acts
    choice: bool = False  # one button per card choice
    aside: bool = False  # parks the item at the click: no decision to carry out

    def offered(self, item):
        return self.when is None or bool(self.when(item))

    def page(self, item):
        out = {"action": self.action, "label": self.label_of(item) if self.label_of else self.label,
               "tone": self.tone, "note": self.note, "group": self.group}
        if self.aside:
            out["aside"] = True
        if self.switch:
            out["switch"] = self.switch(item) if callable(self.switch) else self.switch
        return out


@dataclass
class Shown:
    """A text a decision posts, shown verbatim on the card: plain or markdown."""
    field: str
    label: str
    format: str = "markdown"


@dataclass
class Kind:
    id: str
    label: str
    buttons: list
    shown: list = field(default_factory=list)
    stage: Optional[str] = None  # the stage a card of this kind puts its item in; None keeps it
    choices: bool = False  # the card carries 2 to 4 choices, one button each
    media: bool = False  # the card shows the session's media pick
    ticks: bool = False  # the card carries a checklist; the decision records the ticked ids


@dataclass
class Effect:
    id: str
    command: str
    run: Callable  # run(ctx, item, decision, params, dry) -> str | Done | Pending
    timeout_ms: int = 60000


@dataclass
class File:
    name: str  # the session writes <name>.json (and may write <name>.md) next to its brief
    urgent: bool = False  # its write wakes the orchestrator at once


@dataclass
class Role:
    name: str
    files: list


@dataclass
class Intake:
    label: str
    placeholder: str
    stage: str


@dataclass
class Facts:
    read: Callable  # read(ctx, repo) -> facts of one watched repository
    apply: Callable  # apply(ctx, {repo: facts}) after a read


@dataclass
class Desk:
    id: str
    title: str
    prefix: str
    icon: str
    orch_title: str
    group: str
    issues_url: str
    stages: list
    kinds: list
    effects: list
    plans: dict
    roles: list
    facts: Facts
    check_card: Callable  # check_card(ctx, item, card, params) -> card
    new_item: Callable  # new_item(ctx, params) -> item fields
    finished: Callable  # finished(ctx, item, decision): where the item goes next
    rules: str  # the desk's rules for its orchestrator ({p}: the aoe -p flag, {cmd}: the call prefix)
    commands_help: str
    setup: str  # the onboarding interview's questions and what the instructions hold
    about: str = ""  # one line for the Desks page's chooser
    imports: tuple = ()  # plugin ids whose data folder this desk takes over on its first start here
    intake: Optional[Intake] = None
    attached: Optional[Callable] = None  # attached(ctx, item, session id): after a session attach
    extra: dict = field(default_factory=dict)  # name -> (handler(ctx, params), timeout_ms)
    facts_of: Optional[Callable] = None  # facts_of(ctx, item) -> what build.state says of an item

    def kind(self, kid):
        return next((k for k in self.kinds if k.id == kid), None)

    def effect(self, eid):
        return next((e for e in self.effects if e.id == eid), None)

    def role(self, name):
        return next((r for r in self.roles if r.name == name), None)

    def commands(self):
        """Every command the manifest declares: the core's, the effects, the extras."""
        from .commands import CORE
        out = {f"{self.prefix}.{n}": t for n, (_, t) in CORE.items()}
        out.update({e.command: e.timeout_ms for e in self.effects})
        out.update({n: t for n, (_, t) in self.extra.items()})
        return out

    def schema(self):
        """The page's view of the desk (docs/framework.md "The page schema")."""
        return {"id": self.id, "title": self.title, "prefix": self.prefix,
                "stages": [{"id": s, "label": label} for s, label in self.stages],
                "kinds": {k.id: {"label": k.label} for k in self.kinds},
                "intake": {"label": self.intake.label, "placeholder": self.intake.placeholder} if self.intake else None}
