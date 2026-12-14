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
    ticks: str = ""  # "": the click carries no ticks; "carry": the ticked rows; "required": at least one
    offer: bool = False  # offered only while the card's "offer" (the orchestrator's) lists the action
    variants: Optional[Callable] = None  # variants(item) -> [(id, label)]: one more button each, no note needed
    states: tuple = ("open", "failed")  # the item states it is offered in
    on_note: bool = False  # the filled button while a note is typed (Send back), over the recommended one
    # the card is a form: form(card, answers) -> (the answers as the decision keeps them, None) or
    # (None, why not); the click carries "answers" and records nothing until they are whole
    form: Optional[Callable] = None
    # its label as the ticks stand: {"some": "Approve and dismiss {names}'s review", "none": "Tick a
    # review first", "hide": True to leave it out with none ticked}; {names}, {n} and {s} are filled
    ticked: Optional[dict] = None

    def offered(self, item):
        if (item.get("state") or "open") not in self.states:
            return False
        if self.offer and self.action not in ((item.get("card") or {}).get("offer") or []):
            return False
        return self.when is None or bool(self.when(item))

    def page(self, item):
        out = {"action": self.action, "label": self.label_of(item) if self.label_of else self.label,
               "tone": self.tone, "note": self.note, "group": self.group}
        for flag in ("aside", "on_note"):
            if getattr(self, flag):
                out[flag] = True
        if self.form:
            out["form"] = True
        if self.ticks:
            out["ticks"] = self.ticks
        if self.ticked:
            out["ticked"] = self.ticked
        if self.switch:
            out["switch"] = self.switch(item) if callable(self.switch) else self.switch
        return out


@dataclass
class Shown:
    """A text a decision posts, shown verbatim on the card: plain, markdown, or inline review
    comments (a list of {path, line, text})."""
    field: str
    label: str
    format: str = "markdown"
    optional: bool = False  # a card may leave it out (an empty list of inline comments)


@dataclass
class Kind:
    id: str
    label: str
    buttons: list
    shown: list = field(default_factory=list)
    choices: bool = False  # the card carries 2 to 4 choices, one button each
    media: bool = False  # the card shows the session's media pick
    ticks: bool = False  # the card carries a checklist; the decision records the ticked ids
    fact: bool = False  # the desk's facts write these cards; factCards turns them off per repository
    shown_of: Optional[Callable] = None  # shown_of(card) -> [Shown]: texts that depend on the card (a stack's)

    def shown_for(self, card):
        return self.shown_of(card or {}) if self.shown_of else self.shown


@dataclass
class Effect:
    id: str
    command: str
    run: Callable  # run(ctx, item, decision, params, dry) -> str | Done | Pending
    timeout_ms: int = 60000
    each: str = ""  # once per ticked row, named by this param (a dismissal per "login")
    soft: bool = False  # a refusal records it as not done and the decision goes on (a moved head still fails it)


@dataclass
class File:
    name: str  # the session writes <name>.json (and may write <name>.md) next to its brief
    urgent: bool = False  # its write wakes the orchestrator at once


@dataclass
class Role:
    name: str
    files: list


# a session the orchestrator puts on any job (adopted, or started for one-off work): a question
# for the maintainer, and its result when it is done
JOB = Role("job", [File("question", urgent=True), File("result")])


@dataclass
class Intake:
    label: str
    placeholder: str
    stage: str  # the label a new item from the box starts with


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
    stages: list  # suggested stage labels, (id, label): the page's order for them; any other label shows as written
    kinds: list
    effects: list
    plans: dict
    roles: list
    facts: Facts
    check_card: Callable  # check_card(ctx, item, card, params) -> card (not called for a question card)
    new_item: Optional[Callable]  # new_item(ctx, params) -> more item fields; None: the core's fields only
    finished: Callable  # finished(ctx, item, decision): where the item goes next
    rules: str  # the desk's rules for its orchestrator ({p}: the aoe -p flag, {cmd}: the call prefix)
    commands_help: str
    setup: str  # the onboarding interview's questions and what the instructions hold
    about: str = ""  # one line on what it does: its on setting's description
    item_prefix: str = "w"  # an item key the core makes: "w12"
    imports: tuple = ()  # plugin ids whose data folder this desk takes over on its first start here
    intake: Optional[Intake] = None
    attached: Optional[Callable] = None  # attached(ctx, item, session id): after a session attach
    extra: dict = field(default_factory=dict)  # name -> (handler(ctx, params), timeout_ms)
    facts_of: Optional[Callable] = None  # facts_of(ctx, item) -> what build.state says of an item
    # a core command's handler the desk replaces ({"card.put": handler(ctx, params)}): its
    # params stay the desk's own, its checks are the desk's plus the core helpers it calls
    overrides: dict = field(default_factory=dict)
    own_rules: bool = False  # the desk's rules replace the core's in the orchestrator's brief
    hidden: tuple = ()  # states <prefix>.state only counts, beside the ended ones
    # item kinds the orchestrator may skip (view.set "skip"), listed under Done: a tuple of kind
    # ids, or {kind: the word for one ("Pull request")}
    skip_kinds: object = ()
    # hooks, each optional:
    finish: Optional[Callable] = None  # finish(ctx, item, decision, result) -> True: the desk closed it its way
    why_not: Optional[Callable] = None  # why_not(ctx, item, params) -> the desk's refusal of a click, or None
    record: Optional[Callable] = None  # record(ctx, item, decision, params): more on a decision at the click
    taken: Optional[Callable] = None  # taken(ctx, item, decision) -> more fields for decision.take's answer
    failed: Optional[Callable] = None  # failed(ctx, item, decision, why, exc): after a refusal failed it
    convert: Optional[Callable] = None  # convert(old store, old plugin id) -> this desk's store, at an import
    upgrade: Optional[Callable] = None  # upgrade(store data): old items and cards in today's shape, at each load
    # the desk's own Worker subclass, for what it does that a declaration does not say (its reads,
    # its page projection, its session records); None: the core Worker
    worker: Optional[type] = None

    def kind(self, kid):
        return next((k for k in self.kinds if k.id == kid), None)

    def effect(self, eid):
        return next((e for e in self.effects if e.id == eid), None)

    def role(self, name):
        return next((r for r in [*self.roles, JOB] if r.name == name), None)

    def commands(self):
        """Every command the manifest declares: the core's, the effects, the extras."""
        from .commands import CORE
        out = {f"{self.prefix}.{n}": t for n, (_, t) in CORE.items()}
        out.update({f"{self.prefix}.{n}": h[1] for n, h in self.overrides.items() if isinstance(h, tuple)})
        out.update({e.command: e.timeout_ms for e in self.effects})
        out.update({n: t for n, (_, t) in self.extra.items()})
        return out

    def schema(self):
        """The page's view of the desk (docs/framework.md "The page schema")."""
        return {"id": self.id, "title": self.title, "prefix": self.prefix,
                "stages": [{"id": s, "label": label} for s, label in self.stages],
                "kinds": {k.id: {"label": k.label} for k in self.kinds},
                **({"skips": {k: (self.skip_kinds[k] if isinstance(self.skip_kinds, dict) else
                                  (self.kind(k).label if self.kind(k) else k)) for k in self.skip_kinds}}
                   if self.skip_kinds else {}),
                "intake": {"label": self.intake.label, "placeholder": self.intake.placeholder} if self.intake else None}
