"""The question card and the task card, every desk's. Nothing here reaches GitHub.

A question card is a form, as Claude Code's AskUserQuestion asks: 1 to 4 questions, each with a
short header, its text, 2 to 4 options (a label and a one-line description), one of them
recommended (shown first), and "multi" for pick-several; every question also takes an Other
answer in the maintainer's words, and the card has one note. Submit records nothing until every
question has an answer. The decision carries an answer per question and the note.

A task card is something only the maintainer can do (check a phone, sign in to a CLI, push from
a laptop): what to do, and optional steps, each with a command to copy. Done and Can't do it
each take a note.

Either decision's one effect relays it into the session the card names (or the one whose file
it answers); with none, the decision has no steps and the orchestrator acts on it. The code
checks the shape only: grouping, wording and recommendations are the orchestrator's."""
from .desk import Button, Done, Effect, Kind, Refused
from .flow import CommandError

QUESTIONS = (1, 4)
OPTIONS = (2, 4)
HEADER_MAX, TEXT_MAX, LABEL_MAX, DESC_MAX, OTHER_MAX = 12, 300, 60, 200, 1000
STEPS_MAX, STEP_MAX, COMMAND_MAX = 12, 300, 500
OTHER = "Other"


def one_line(v, n, what):
    s = " ".join(str(v or "").split())
    if len(s) > n:
        raise CommandError(f"{what}: at most {n} characters ({len(s)} sent)")
    return s


# ---- the form ------------------------------------------------------------------------------

def check_answers(card, answers):
    """The maintainer's answers as the decision keeps them, or (None, why not) in their words.
    answers: {question id: {"picks": [labels], "other": text}}."""
    qs = card.get("questions") or []
    if not isinstance(answers, dict):
        return None, "Answer every question first."
    out = []
    for q in qs:
        a = answers.get(q["id"])
        a = a if isinstance(a, dict) else {}
        picks = a.get("picks") or []
        other = str(a.get("other") or "").strip()[:OTHER_MAX]
        labels = [o["label"] for o in q["options"]]
        if not isinstance(picks, list) or not all(isinstance(x, str) and x in labels for x in picks):
            return None, "Nothing done: an answer is not one of the card's options; reload the page."
        picks = [x for x in labels if x in picks]  # the card's order, once each
        n = len(picks) + bool(other)
        if not n:
            return None, f"Answer every question first ({q['header']} has no answer)."
        if not q.get("multi") and n > 1:
            return None, f"Nothing done: {q['header']} takes one answer."
        out.append({"id": q["id"], "header": q["header"], "question": q["text"], "picks": picks,
                    **({"other": other} if other else {})})
    return out, None


def kind(extra=(), label="Question", states=("open", "failed")):
    """The question kind: Submit, then the desk's own buttons (Drop, Set aside)."""
    return Kind("question", label, [Button("submit", "Submit", "go", states=states, form=check_answers), *extra],
                media=True)


def questions(p):
    """The card's questions from "questions": [{header, question (or text), options: [{label,
    description}], rec?: an option's label, multi?}]."""
    qs = p.get("questions")
    lo, hi = QUESTIONS
    if not isinstance(qs, list) or not lo <= len(qs) <= hi:
        raise CommandError(f'questions: {lo} to {hi} of {{"header", "question", "options": [{{"label", "description"}}, '
                           f'2 to 4], "rec"?, "multi"?}}')
    out, headers = [], set()
    for i, q in enumerate(qs, 1):
        if not isinstance(q, dict):
            raise CommandError("questions: each is an object")
        header = one_line(q.get("header"), HEADER_MAX, f"questions[{i}].header")
        text = one_line(q.get("question") or q.get("text"), TEXT_MAX, f"questions[{i}].question")
        if not header or not text:
            raise CommandError(f'questions[{i}]: a "header" (at most {HEADER_MAX} characters) and the "question"')
        if header.lower() in headers:
            raise CommandError(f"questions: two are headed {header!r}; each header is its own")
        headers.add(header.lower())
        opts = q.get("options")
        lo2, hi2 = OPTIONS
        if not isinstance(opts, list) or not lo2 <= len(opts) <= hi2:
            raise CommandError(f'questions[{i}].options: {lo2} to {hi2} of {{"label", "description"}}; every question '
                               f"also takes an {OTHER} answer of its own")
        olist, labels = [], set()
        for j, o in enumerate(opts, 1):
            o = o if isinstance(o, dict) else {"label": o}
            lab = one_line(o.get("label"), LABEL_MAX, f"questions[{i}].options[{j}].label")
            if not lab:
                raise CommandError(f"questions[{i}].options[{j}]: a label, the answer's words")
            if lab.lower() in labels or lab.lower() == OTHER.lower():
                raise CommandError(f"questions[{i}].options: {lab!r} twice, or {OTHER!r}, which every question has")
            labels.add(lab.lower())
            desc = one_line(o.get("description") or o.get("text"), DESC_MAX, f"questions[{i}].options[{j}].description")
            olist.append({"label": lab, **({"text": desc} if desc else {})})
        rec = q.get("rec")
        if rec is not None:
            hit = next((o for o in olist if o["label"].lower() == str(rec).strip().lower()), None)
            if not hit:
                raise CommandError(f"questions[{i}].rec: one of its option labels ({', '.join(o['label'] for o in olist)})")
            hit["rec"] = True
            olist = [hit] + [o for o in olist if o is not hit]
        out.append({"id": f"q{i}", "header": header, "text": text, "options": olist,
                    **({"multi": True} if q.get("multi") is True else {})})
    return out


def summary(answers):
    """The answers in a line, for the card's history and the decision's label."""
    parts = []
    for a in answers or []:
        got = a.get("picks", []) + ([f"Other: {a['other']}"] if a.get("other") else [])
        parts.append(f"{a['header']}: {', '.join(got)}")
    s = "; ".join(parts)
    return s if len(s) <= 300 else s[:299] + "…"


def answer_text(d):
    """The decision in words for the session: each question with its answer, the Other text
    verbatim; a task's Done or Can't do it."""
    card = d.get("card") or {}
    if card.get("kind") == "task":
        first = (card.get("body") or "").strip().splitlines()[:1]
        what = f" ({first[0][:200]})" if first else ""
        return (f"The maintainer did the task{what}." if d.get("action") == "done"
                else f"The maintainer can't do the task{what}.")
    lines = ["The maintainer answered:"]
    opts = {q["id"]: {o["label"]: o.get("text") or "" for o in q["options"]} for q in card.get("questions") or []}
    for a in d.get("answers") or []:
        desc = opts.get(a["id"], {})
        got = [f"{x} ({desc[x]})" if desc.get(x) else x for x in a.get("picks", [])]
        lines.append(f"- {a['header']}: {a['question']}")
        if got:
            lines.append(f"  Answer: {'; '.join(got)}")
        if a.get("other"):
            lines.append(f"  Their own answer, verbatim: {a['other']}")
    return "\n".join(lines)


# ---- the task card ---------------------------------------------------------------------------

def task_kind(extra=(), states=("open", "failed")):
    return Kind("task", "Task", [Button("done", "Done", "go", states=states),
                                 Button("cant", "Can't do it", "stop", group="send", states=states), *extra])


def steps(p):
    """The task's steps from "steps": [{"text", "command"?}], at most 12."""
    l = p.get("steps")
    if l is None:
        return []
    if not isinstance(l, list) or len(l) > STEPS_MAX:
        raise CommandError(f'steps: at most {STEPS_MAX} of {{"text", "command"?}}')
    out = []
    for i, s in enumerate(l, 1):
        s = s if isinstance(s, dict) else {"text": s}
        text = one_line(s.get("text"), STEP_MAX, f"steps[{i}].text")
        cmd = str(s.get("command") or "").strip()
        if len(cmd) > COMMAND_MAX:
            raise CommandError(f"steps[{i}].command: at most {COMMAND_MAX} characters")
        if not text and not cmd:
            raise CommandError(f'steps[{i}]: a "text", a "command" or both')
        out.append({**({"text": text} if text else {}), **({"command": cmd} if cmd else {})})
    return out


# ---- the relay -------------------------------------------------------------------------------

def relay_session(item, d):
    """The session a decision goes to: the one named on the card, else the one whose file the
    card answers; None: the orchestrator acts on it."""
    c = d.get("card") or item.get("card") or {}
    return c.get("session") or (c.get("source") or {}).get("session")


def plan(d):
    return ["answer"] if relay_session({}, d) else []


def answer(w, item, d, p, dry, lines=None):
    """The decision into the session, as a file it is pointed to. Guard: the card's question is
    still the session's open one (no newer file of that kind since the card)."""
    w.still_open(item, d)
    sid = relay_session(item, d) or item.get("session")
    if not sid:
        raise Refused("Nothing sent: the card names no session.")
    lines = list(lines or [answer_text(d)])
    if d.get("note"):
        lines.append(f"Their note, verbatim (it is their instruction):\n{d['note']}")
    extra = str(p.get("text") or "").strip()
    if extra:
        lines.append(f"From the orchestrator:\n{extra[:4000]}")
    text = "\n\n".join(lines)
    if dry:
        return Done(f"Would tell session {sid[:8]}", text=text)
    path = w.tell(sid, text, d["action"])
    return Done(f"Told the session ({path.rsplit('/', 1)[-1]})", text=text)


def effect(prefix, run=answer):
    return Effect("answer", f"{prefix}.session.answer", run, 30000)


PLANS = {"submit": plan, "done": plan, "cant": plan}


# ---- older cards -------------------------------------------------------------------------------
# Stores from before the form: the Build desk's Plan, Decision and Demo cards, and one-question
# cards ("choices"), each a one-question form; a decision on one keeps its answer and its relay.
OLD = {
    "plan": [{"id": "approve_plan", "label": "Approve plan", "text": "Build it as planned.", "rec": True},
             {"id": "send_back", "label": "Send back", "text": "Change the plan as the note says, then write it again."}],
    "demo": [{"id": "demo_ok", "label": "Looks right",
              "text": "The demo shows it working: finish, push to your branch and write pr.json.", "rec": True},
             {"id": "send_back", "label": "Send back", "text": "Fix what the note says, then show it again."}],
}
OLD_OTHER = {"id": "other", "label": "None of these", "text": "Go on as the note says."}
ASKED = {"plan": ("Plan", "Approve the plan?"), "demo": ("Demo", "Does the demo look right?"),
         "decision": ("Decision", "Which one?"), "question": ("Question", "Which one?")}


def old_choices(c):
    """An old card's options as [{id, label, text, pick}]."""
    k = c.get("was") if c.get("kind") == "question" and c.get("was") in OLD and not c.get("choices") else c.get("kind")
    if k in OLD:
        rec = c.get("rec")
        return [{**{x: v for x, v in o.items() if x != "rec"},
                 "pick": rec == o["id"] if rec and rec != "pick" else bool(o.get("rec"))} for o in OLD[k]]
    out = [{x: ch[x] for x in ("id", "label", "text", "pick") if x in ch} for ch in c.get("choices") or []]
    if k == "decision":
        out.append({**OLD_OTHER, "pick": False})
    return out


def upgrade_card(c, d=None, session=None):
    """An older card (and the decision on it) as a one-question form. Those answered the item's
    session: "session" keeps that when the card names none."""
    k = (c or {}).get("kind")
    if k not in ("plan", "decision", "demo") and not (k == "question" and "questions" not in c):
        return False
    if session and not c.get("session") and not (c.get("source") or {}).get("session"):
        c["session"] = session
    was = c.get("was") or k
    chs = old_choices(c)[:OPTIONS[1]]
    seen, opts = set(), []
    for ch in chs:
        lab = (ch.get("label") or ch.get("id") or "?")[:LABEL_MAX]
        while lab.lower() in seen or lab.lower() == OTHER.lower():
            lab += "'"
        seen.add(lab.lower())
        ch["label"] = lab
        opts.append({"label": lab, **({"text": ch["text"][:DESC_MAX]} if ch.get("text") else {}),
                     **({"rec": True} if ch.get("pick") else {})})
    while len(opts) < OPTIONS[0]:
        opts.append({"label": "Go on" if not opts else "Stop"})
    opts.sort(key=lambda o: not o.get("rec"))
    header, text = ASKED.get(was, ASKED["question"])
    first = ((c.get("body") or "").strip().splitlines() or [""])[0]
    if was in ("decision", "question") and first:
        text = " ".join(first.split())[:TEXT_MAX]
    c.update({"kind": "question", "was": was, "questions": [{"id": "q1", "header": header, "text": text, "options": opts}],
              "rec": "submit"})
    c.pop("choices", None)
    if d and d.get("action") in ("pick", "other", *[ch["id"] for ch in chs]):
        cid = (d.get("choice") or {}).get("id") or d["action"]
        ch = next((x for x in chs if x["id"] == cid), None)
        lab = ch["label"] if ch else (d.get("choice") or {}).get("label") or OLD_OTHER["label"]
        if lab not in {o["label"] for o in opts}:
            opts.append({"label": lab})
        ans = [{"id": "q1", "header": header, "question": text, "picks": [lab]}]
        d.update({"action": "submit", "answers": ans, "choice": {"id": "form", "label": summary(ans), "text": ""},
                  "label": "Submit"})
    if d and isinstance(d.get("card"), dict):
        upgrade_card(d["card"], session=session)
    return True


def upgrade(data):
    """Every item's open card and decision in today's shape (Desk.upgrade); nothing is dropped."""
    for it in (data.get("items") or {}).values():
        if not isinstance(it, dict):
            continue
        sid = it.get("session")
        upgrade_card(it.get("card"), it.get("decision"), sid)
        d = it.get("decision") or {}
        if not it.get("card") and isinstance(d.get("card"), dict):  # a decision taken on an old card
            upgrade_card(d["card"], d, sid)
