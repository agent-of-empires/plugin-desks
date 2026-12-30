"""What the terminal program shows of the desks themselves (view.py has the shape of it): a desk with its warnings and what can be done
with it, its instructions with their history, Manage desks, and a desk being designed. The page has the same in its DeskPage, Warnings,
Instructions, Manage and Designs; the words are theirs."""
from datetime import datetime, timezone

from . import rules, space
from .config import AGENT, ORCH_VALUE_MAX, orch_overrides, orch_settings
from .designer import ICONS, NAME_MAX, WORDS_MAX
from .desk import NEEDS, QUEUED, WORKS, setup_parts
from .plain import raw
from .plain import rows as text_rows
from .roster import removed
from .times import EVERY, ts

INSTRUCTIONS = "instructions"  # the page's own name for the view, never an item's key; "instructions.<id>" is one version
DESK = "desk"  # the desk itself
MANAGE = "manage"  # in place of a desk's id, as on the page
STATES = {"off": "Off", "held": "Not started", "setup": "Needs setup", "paused": "Paused", "stopped": "Stopped",
          "waits": "Its session shows a prompt"}
STEPS = {"starting": "Starting", "ready": "Ready", "failed": "Failed"}  # of the setup, in place of the state
SLOW = 30  # seconds a start takes at most as a rule
DESIGNS = {"starting": "Starting the designer", "working": "The designer is at work", "asks": "The designer's session shows a prompt",
           "fixing": "The designer corrects its draft", "ready": "Ready for you", "failed": "Stopped"}
UNDER = {"style": "dim", "indent": 2, "more": True}  # a line that goes with the row over it
OWN = "Or design your own desk"  # App.chosen in desk_terminal/ looks whether it is open
EMPTY = "It starts empty. Bring the removed one back to keep its cards."
DOTS = {WORKS: "code", NEEDS: "warn", QUEUED: "dim"}  # an example's colour
ROLES = {"work": "Work session", "review": "Review session"}
LONG = 8  # choices from which on they can be searched


def when(iso):
    try:
        at = ts(iso).astimezone()
    except (ValueError, TypeError, AttributeError):
        return ""
    return at.strftime("%H:%M" if at.date() == datetime.now().astimezone().date() else "%b %d %H:%M")


def age(iso):
    try:
        m = max(0, round((datetime.now(timezone.utc) - ts(iso)).total_seconds() / 60))
    except (ValueError, TypeError, AttributeError):
        return ""
    return f"{m}m" if m < 60 else f"{round(m / 60)}h" if m < 48 * 60 else f"{round(m / 1440)}d"


def day(iso):
    """"23 Nov", or the time of today."""
    try:
        at = ts(iso).astimezone()
    except (ValueError, TypeError, AttributeError):
        return ""
    return at.strftime("%H:%M") if at.date() == datetime.now().astimezone().date() else f"{at.day} {at:%b}"


def need_text(n):
    return f"{n} need{'s' * (n == 1)} you" if n else "Nothing needs you"


def state_word(row):
    return STEPS.get(row.get("step")) or STATES.get(row.get("state"))


def took(iso):
    """The seconds since then."""
    try:
        return max(0, int((datetime.now(timezone.utc) - ts(iso)).total_seconds()))
    except (ValueError, TypeError, AttributeError):
        return None


def word(row):
    """What a desk does, in words (deskWord in model.ts)."""
    if row.get("state") == "busy":
        return f"Working on {row['way']}" if row.get("way") else "Working"
    return state_word(row) or (f"Waiting on {some(row['live'], 'Session')}" if row.get("live") else "Idle")


def status(row):
    """A desk's one status: how many of its cards need the maintainer, else its state."""
    return need_text(row["need"]) if row.get("need") else word(row)


def session(w, sid):
    profile = w.profile_of(sid)
    return {"session": sid, **({"profile": profile} if profile else {})}


def some(n, one):
    return f"{n} {one}{'s' * (n != 1)}"


def do(did, key, text, method, title, *say, **more):
    """A row that sends something once it is confirmed: {params?, fields?: {what goes: the field with its words}}."""
    return {"text": f"[ {text} ]", "open": {"act": "do", "desk": did, "key": key, "method": method, "title": title, "say": [x for x in say if x], **more}}


def field(did, key, name, label, most, hint):
    return {"text": label, "open": {"act": "field", "desk": did, "key": key, "name": name, "title": label, "max": most, "hint": hint}}


def to(did, text, key):
    return {"text": text, "open": {"desk": did, "key": key}}


# a desk ------------------------------------------------------------------------------------------
def warnings(w):
    """[(the line, its details, its session is where to look)], the worst first (warnings.ts)."""
    o, out = w.orch.public(), []
    step = w.setup_step()
    if step and step["state"] == "failed":  # the setup says the rest
        out.append((f"Its orchestrator didn't start: {sentence(step['reason'])}", "", False))
        o = {**o, "status": "", "failure": None}
    f = o["failure"]
    fix = f" Fix: {f['hint'].rstrip('.')}." if f and f["hint"] else ""
    code = f": {f['code']}" if f and f["code"] else ""
    why = (f or {}).get("reason") or o.get("reason") or ""
    if o["status"] == "blocked":
        out.append((f"Orchestrator stopped{code}", f"{why or 'The orchestrator failed twice.'}{fix} The orchestrator failed twice in a row, so no new one "
                    "starts until you retry. The next orchestrator session removes the failed ones.", False))
    elif f:
        out.append((f"Orchestrator session failed{code} · started a new one", f"{why or 'No reason given.'}{fix} If the new session fails the same way, "
                    "the desk stops and waits for Retry. The new session removes the failed one.", False))
    if o["status"] == "unavailable":
        out.append(("Orchestrator unavailable" + ("" if w.paused() else " · retrying"), f"{(o['reason'] or 'No reason given').rstrip('.')}.", False))
    stall = w.orch_stall() if o["session"] else None
    if stall and not (step and step["state"] == "failed"):
        quota = stall["kind"] == "quota"
        out.append(("Orchestrator stalled on " + ("a usage or billing limit" if quota else "an error"),
                    f"Its pane shows: “{stall['line']}”. It reads no events until it works again; " + (
                        "check the harness's subscription or usage, or wait for the limit to reset, then send it a line." if quota else
                        "open its session and retry the turn."), True))
    elif o["status"] == "waiting" and not stall:
        out.append(("The orchestrator shows a prompt and waits for your answer.", "", True))
    if o["status"] == "unsent":
        out.append((o["reason"] or "Your unsent text in the orchestrator is holding the desk's messages.", "", True))
    disk, inner = w.disk(), w.host.sandbox_disk.state()
    if disk and disk["low"]:
        out.append((f"Disk low: {disk['freeGB']} GB free, no new work sessions", f"No work session starts with under {disk['floorGB']} GB free. The orchestrator purges "
                    "finished ones, and work sessions start again by themselves once there is room.", False))
    if inner and inner["low"]:
        out.append((f"Sandbox disk low: {inner['freeGB']} GB free, no new sandboxed work sessions",
                    f"Sandboxes write to the disk of {inner.get('runtime')}'s virtual machine, and none starts with under {inner['floorGB']} GB free there. "
                    "The orchestrator purges finished sessions, and sandboxed ones start again by themselves once there is room.", False))
    if w.no_projects and not step:
        out.append((w.no_projects, "The desk reads the registered projects of the profile the aoe daemon serves, and watches those whose GitHub repository "
                    "your gh login can read. Register one with aoe project add, or serve the profile that has them.", False))
    return out


def warned(w):
    """The same in the list: a line each, which opens the desk."""
    return [{"text": text, "style": "warn", "open": {"desk": w.desk.id, "key": DESK}} for text, _, _ in warnings(w)]


NONE_LISTED = "aoe shows none of your sessions right now, so Desks started no new orchestrators. Your cards are safe."


def none_listed(host, did):
    """That aoe lists no session of the desks (listing.py, NoneListed.tsx)."""
    if not (x := host.listing.public()):
        return []
    said = [{"text": x["said"], "style": "warn", "whole": True}] if x.get("said") else []
    return [{"rows": [{"text": NONE_LISTED, "style": "warn", "whole": True}, *said, do(did, DESK, "Look again", "desks.look", "Look again?"),
                      *([do(did, DESK, "Start new ones", "desks.start", "Start a new orchestrator for each desk?")] if x.get("none") else [])]}]


def reads_wait(host):
    """What no desk does right now (ReadsWait.tsx): take answers, with the disk almost full, and read PRs."""
    x, left = host.reads_wait(), space.short(host.root)
    full = [] if left is None else [{"rows": [
        {"text": f"The disk is almost full ({left} MB free),", "style": "warn"}, {"text": "so Desks takes no answers right now.", "style": "warn"},
        {"text": "Your cards are safe, and what you type stays in its box. Free some space on the computer aoe runs on, and Desks goes on by itself.", "style": "dim"}]}]
    return full + ([{"rows": [{"text": f"Not reading pull requests until {when(x['until'])}."},
                      {"text": f"GitHub's {'request limit is reached' if x.get('used') else 'hourly request limit is running low'}. No new work session starts until then either.",
                       "style": "dim"}]}] if x else [])


def sentence(text):
    text = text.strip().rstrip(".")
    return f"{text[:1].upper()}{text[1:]}."


def setup(w):
    """The setup of a desk, a line for each step, and under them what the one it is at waits for (SetUp.tsx)."""
    did, step, sid = w.desk.id, w.setup_step(), w.store.data["orch"]["session"]
    at, s = step["state"], took(step.get("since"))
    clock = lambda n: "" if n is None else f" {n // 60}:{n % 60:02}"
    second = {"starting": f"▸ Starting the orchestrator{clock(s)}", "ready": f"✓ Orchestrator started{clock(step.get('took'))}", "failed": "✗ The orchestrator didn't start",
              "paused": "○ Start the orchestrator"}[at]
    rows = [{"text": "✓ Desk added", "style": "dim"}, {"text": second, **({"style": "warn"} if at == "failed" else {"style": "dim"} if at == "ready" else {})},
            {"text": ("▸" if at == "ready" else "○") + " Answer a few questions", **({} if at == "ready" else {"style": "dim"})},
            {"text": "○ Agree to the desk's instructions", "style": "dim"}]
    look = [{"text": "Answer questions" if at == "ready" else "Open its session", "open": session(w, sid)}] if sid else []
    if at == "ready":
        now = [{"text": "Its orchestrator asks you, one question at a time, in its session. No work starts until you agree to its instructions."}, *look]
    elif at == "paused":
        now = [{"text": "The desk is paused: its orchestrator starts when you resume it."}, *look]
    elif at == "starting":
        now = [{"text": "Taking longer than usual.", "style": "warn"}, *look] if s is not None and s >= SLOW else [{"text": "Usually under 30 seconds.", "style": "dim"}]
    elif step.get("project"):
        then = "" if w.paused() else "The desk's orchestrator starts then."
        now = [{"text": f"{step['reason']} Choose one; aoe adds it to its projects."},
               *(do(did, DESK, f"Use {p}", "project.add", "Add this folder to aoe's projects?", p, then, params={"path": p})
                 for p in step["folders"]),
               field(did, DESK, "path", "Another folder", 1000, "The whole path, on the machine aoe runs on, such as /home/you/project."),
               do(did, DESK, "Use that folder", "project.add", "Add that folder to aoe's projects?", then, fields={"path": "path"}),
               *([{"text": "The desk is paused: its orchestrator starts when you resume it.", "style": "dim"}] if w.paused() else [])]
    else:
        now = [{"text": ""}, {"text": sentence(step["reason"]), "style": "warn"}, *([{"text": sentence(step["hint"])}] if step.get("hint") else []),
               *([{"text": "The desk tries once more by itself soon.", "style": "dim"}] if step.get("again") else
                 [{"text": "The desk is paused: it tries once more when you resume it.", "style": "dim"}] if step.get("paused") else []), *look]
    wake = [resume(w)] if w.paused() else []
    if at == "failed":
        lines = step.get("log") or []
        now += [*([{"text": ""}, {"text": "Last lines of the desk's log", "style": "dim"}, *({"text": x, "style": "code", "indent": 2} for x in lines)] if lines else []),
                {"text": ""}, *([retry(did)] if w.orch.public()["status"] == "blocked" else []), *wake,
                *([{"text": "[ Copy the log ]", "open": {"copy": "\n".join(lines)}}] if lines else []), remove(w.host, did)]
    else:
        now += wake
    note = [{"text": step["note"], "style": "dim"}] if step.get("note") else []
    return [{"title": "Set up", "rows": [*rows, *now, *note]}]


def retry(did):
    return do(did, DESK, "Retry", "orch.retry", "Start a new orchestrator session?", "It removes the failed ones.")


def resume(w):
    return do(w.desk.id, DESK, "Resume", "desk.pause", f"Resume the {w.desk.name}?", "It catches up with what happened meanwhile.", params={"paused": False})


def intervals(did, key, own, shared):
    """The interval of the notifications, folded under the one in use; own: a desk's, None as all desks."""
    names = {n: x[0].upper() + x[1:] for n, x in EVERY.items()}
    if key == DESK:
        names = {None: f"As all desks: {EVERY[shared]}", **names}
    about = "New cards, answers and late promises come together, on the clock. Cards are on the page at once."
    return {"title": "When notifications come", "note": names.get(own, names.get(None, "")), "fold": True, "rows": [
        {"text": about, "style": "dim"},
        *(do(did, key, text, "notify.every", f"Notifications of {'this desk' if key == DESK else 'all desks without a time of their own'}: {text[0].lower()}{text[1:]}?",
             params={"every": n}) for n, text in names.items() if n != own)]}


def renaming(d):
    return [field(d.id, DESK, "name", f"Another name (now {d.name})", NAME_MAX, "Only the name you read: its cards, its orchestrator and its folder stay."),
            do(d.id, DESK, "Rename", "desk.rename", f"Rename the {d.name}?", fields={"name": "name"})]


def choosing(did, name, title, blank, listed, saved, base, warn=(), key=DESK, **also):
    """What can be chosen for one of the orchestrator's settings, folded under what is chosen (Choose.tsx has the same words).
    blank: the default, by name; listed: [(value, its name, a mark)] or why there is none; saved: the value to go back to, listed or not;
    also: what a choice does to another field; of: the agent whose models these are."""
    kind, plural = title.lower(), f"{title.lower()}s"
    say = f"aoe has no list of {plural} for this agent." if listed == [] else "" if isinstance(listed, list) else {
        "failed": f"The list of {plural} could not be read. It is tried again.",
        "later": "aoe has no models for this agent yet: it learns them when the agent first runs in the structured view.",
        "unasked": "aoe could not ask this agent for its models. It is asked again in a few minutes."}.get(listed, f"Reading the {plural}…")
    rows = [("", blank, ""), *(listed if isinstance(listed, list) else [])]
    if saved and saved not in [x[0] for x in rows]:
        rows.insert(1, (saved, saved, "" if say else "Not in the list"))
    to = {"desk": did, "key": key, "name": name, "saved": saved, "base": base, **also}
    return {"title": title, "note": blank, "fold": True, "rows": [
        *warn, *([{"text": say, "style": "dim"}] if say else []),
        *([{"text": f"Search {plural}", "open": {"act": "find", **to, "title": f"Search {plural}", "max": ORCH_VALUE_MAX, "hint": "A part of the name."}}]
          if len(rows) > LONG else []),
        *({"text": f"{label} ({mark})" if mark else label, "indent": 2, "open": {"act": "set", **to, "value": value}} for value, label, mark in rows),
        {"text": "Other…", "indent": 2, "open": {"act": "field", **to, "title": f"Other {kind}", "max": ORCH_VALUE_MAX,
                                                 "hint": "The model's name as the agent takes it." if kind == "model" else "The agent's name in aoe."}}]}


def agent_and_model(did, got, default, shared, own, picked, key=DESK, about=()):
    """The two lists, the words for their defaults, and the model that goes with `picked`. got: what there is (choices.py); default,
    shared: the agent and model of aoe's settings; own: the saved ones."""
    marks = {"custom": "Custom", "deprecated": "Deprecated"}
    agents, models, gone = got["agents"], got["models"], got["gone"]
    if isinstance(agents, list):
        agents = [(x["id"], x["id"], ", ".join(m for k, m in marks.items() if x.get(k))) for x in agents]
        agents[:0] = [(x, x, gone[x]["mark"]) for x in dict.fromkeys([own.get("agent"), picked]) if x in gone]
    if isinstance(models, list):
        models = [(m["id"], m["name"], "") for m in models]
    names = {m[0]: m[1] for m in models} if isinstance(models, list) else {}
    shared = "" if picked else shared
    mark = f" ({gone[default]['mark']})" if default in gone else ""
    blank = {"agent": f"Default: {default}{mark}",
             "model": f"Default: {names.get(shared, shared)}" if shared else "Default: the agent's own"}
    picked_model = own.get("model", "") if picked == own.get("agent", "") else ""  # another agent never gets the saved one's model
    unlisted = [{"text": f"{picked_model} is not in aoe's list for {picked or default}. Choose another model if the orchestrator doesn't start.",
                 "style": "warn"}] if picked_model and names and picked_model not in names else []
    warn = [*about, *({"text": gone[x]["why"], "style": "warn"} for x in [picked or default] if x in gone)]
    return [choosing(did, "agent", "Agent", blank["agent"], agents, own.get("agent", ""), own, warn, key, **{"with": {"model": own.get("model", "")}}),
            choosing(did, "model", "Model", blank["model"], models, picked_model, own, unlisted, key, of=picked)], blank, picked_model


def orchestrator(w, agent, probe):
    """The orchestrator's agent and model. agent: the one picked and not saved yet, whose models are listed."""
    did, glob, active, eff = w.desk.id, orch_settings(w.settings), w.active_orch_settings(), w.effective_orch_settings()
    own = orch_overrides(w.store.data.get("orchestrator"))
    picked = agent if isinstance(agent, str) else own.get("agent", "")
    default = glob.get("agent") or AGENT
    lists, blank, picked_model = agent_and_model(did, w.choices(picked or default, probe), default, glob.get("model") or "", own, picked)

    def named(s):
        return " / ".join(x for x in (s.get("agent") or AGENT, s.get("model")) if x)
    now = "No orchestrator session is running." if active is None else f"Now: {named(active)}."
    if active is not None and named(eff) != named(active):
        now += f" Changes to {named(eff)} at its next idle moment."
    saved = "The orchestrator's next session starts with this." if active is None else "The orchestrator restarts at its next idle moment."
    return [
        *lists,
        {"rows": [{"text": now, "style": "dim"},
                  do(did, DESK, "Save orchestrator session", "orch.set", f"Change the {w.desk.name}'s orchestrator session?",
                     f"{saved} Running sessions are untouched.", fields={"agent": "agent", "model": "model"},
                     defaults={"agent": own.get("agent", ""), "model": picked_model}, blank=blank, params={"base": own})]}]


def desk(host, did, asks, agent=None, probe=False):
    """One desk: how it is, what is wrong, and what can be done with it. asks: the rows of its cards, and to ask its orchestrator.
    agent, probe: what is picked for the orchestrator there, and whether the list of models is open."""
    d, w = host.registry[did], host.workers.get(did)
    step = (w and w.setup_step()) or {}
    failed = step.get("state") == "failed"
    out = [{"rows": [{"text": d.name, "style": "title"}, {"text": "Didn't start" if failed else word(host.desk_row(did)), "style": "dim"}, {"text": d.about}]},
           *none_listed(host, did), *reads_wait(host)]
    if not w:
        held = host.held.get(did)
        out.append({"rows": [{"text": held if held else "The desk is off. Its orchestrator gets no messages and can start no sessions.", "style": "warn"},
                             *([do(did, DESK, "Turn on", "desk.set", f"Turn the {d.name} on?", "Its orchestrator goes on where it was.",
                                   params={"enabled": True})] if not held else [])]})
        return [*out, {"rows": [*renaming(d), remove(host, did)]}]
    sid = w.store.data["orch"]["session"]
    for text, more, look in warnings(w)[failed:]:  # the first is the failed start, which the setup has whole
        out.append({"rows": [{"text": text, "style": "warn"}, *([{"text": more, "style": "dim"}] if more else []),
                             *([{"text": "Open its session", "open": session(w, sid)}] if look and sid else [])]})
    out += [*(setup(w) if w.setting_up() else []), *([] if w.is_new() else asks)]
    # the words and the order of the desk's page (DeskPage.tsx)
    if w.orch.public()["status"] == "blocked":
        rows = [] if failed else [retry(did)]  # that is under the reason
    else:
        rows = [{"text": "Orchestrator", "open": session(w, sid)}] if sid else []
        manual_paused = bool(w.store.data.get("paused"))
        hold = w.store.data.get("scheduleHoldUntil")
        if manual_paused:
            rows += [{"text": f"Paused since {when(w.paused())}: no orchestrator turns or new sessions. Your answers wait for it.", "style": "dim"},
                     *([] if step else [resume(w)])]  # the setup has it
        elif w.paused():
            rows += [{"text": f"Paused by schedule until {when(w.schedule_paused_until())}.", "style": "dim"},
                     *([] if step else [resume(w)]),  # the setup has Resume itself
                     do(did, DESK, "Pause", "desk.pause", f"Pause the {w.desk.name}?", "No orchestrator turns and no new sessions; your answers wait.",
                        params={"paused": True})]
        else:
            if hold:
                rows += [{"text": f"Running until {when(hold)}.", "style": "dim"}]
            rows.append(do(did, DESK, "Pause", "desk.pause", f"Pause the {d.name}?", "No orchestrator turns and no new sessions; your answers wait.",
                           params={"paused": True}))
    # working hours (available even while the orchestrator is stopped)
    DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
    sched = w.store.data.get("schedule")
    if isinstance(sched, dict):
        names = ", ".join(DAYS[d] for d in sched.get("days", []) if isinstance(d, int) and 0 <= d <= 6)
        rows.append({"text": f"Working hours: {names} {sched.get('start')}-{sched.get('end')}", "style": "dim"})
        rows.append(do(did, DESK, "Working hours off", "desk.schedule", f"Turn the {d.name}'s working hours off?", params={"enabled": False}))
        rows.append(field(did, DESK, "days", "Days (0=Mon..6, or Mon..Sun)", 40, "Weekdays, such as Mon,Wed,Fri or 0,2,4."))
        rows.append(field(did, DESK, "start", "Start time", 5, "HH:MM, such as 09:00."))
        rows.append(field(did, DESK, "end", "End time", 5, "HH:MM, such as 17:00."))
        rows.append(do(did, DESK, "Working hours edit", "desk.schedule", f"Change the {d.name}'s working hours?",
                       f"Current: {names} {sched.get('start')}-{sched.get('end')}.",
                       fields={"days": "days", "start": "start", "end": "end"},
                       defaults={"days": ",".join(DAYS[dd] for dd in sched.get("days", []) if isinstance(dd, int) and 0 <= dd <= 6),
                                 "start": sched.get("start"), "end": sched.get("end")}))
    else:
        rows.append(do(did, DESK, "Working hours on", "desk.schedule", f"Turn the {d.name}'s working hours on?",
                       "Mon-Fri 09:00-17:00.", params={"enabled": True, "days": [0, 1, 2, 3, 4], "start": "09:00", "end": "17:00"}))
    on = w.store.data["notify"]
    about = ("This aoe shows them on the dashboard only. Update aoe to get them on your phone." if host.phone.unable else
             "On the phone, turn on push notifications in aoe's settings first.")
    rows += [*renaming(d),
             do(did, DESK, f"Notifications: {'on' if on else 'off'}", "notify.set", "No more notifications?" if on else
                "Notify your phone about each new card?", "" if on else about, params={"on": not on})]
    rows.append(to(did, "Instructions", INSTRUCTIONS))
    off = do(did, DESK, "Turn off", "desk.set", f"Turn the {d.name} off?", "The orchestrator gets no messages and can start no sessions. Its session and "
             "the desk's data stay, and you can turn it on again here.", params={"enabled": False})
    out.append({"title": "This desk", "rows": [*rows, off], "fold": True} if failed else {"title": "This desk", "rows": rows})
    if on:
        out.append(intervals(did, DESK, w.store.data["every"], host.phone.all))
    if not w.setting_up():  # a change of session retires the idle setup orchestrator and its conversation
        out += orchestrator(w, agent, probe)
    if d.own:
        out.append({"title": "Change this desk", "rows": [
            field(did, DESK, "note", "What should change", WORDS_MAX, "Its name, what it does, its stages, how its sessions work."),
            do(did, DESK, "Draft the change", "design.start", "Have the designer draft this change?", "You read and approve it under Manage desks. Cards, "
               "instructions and history stay as they are.", fields={"note": "note"})]})
    return out if failed else [*out, {"rows": [off, remove(host, did)]}]


def remove(host, did):
    n, title = host.counts(did), host.registry[did].name
    return do(did, DESK, "Remove the desk", "desk.remove", f"Remove the {title}?",
              "Its orchestrator session is archived. Its cards, instructions and history are kept, and you can bring it back under Manage desks.",
              n["cards"] and f"Its {some(n['cards'], 'open card')} {'waits' if n['cards'] == 1 else 'wait'} with it.",
              n["sessions"] and f"Its {some(n['sessions'], 'work session')} keep{'s' * (n['sessions'] == 1)} running with no desk to follow "
                                f"{'it' if n['sessions'] == 1 else 'them'}: stop {'it' if n['sessions'] == 1 else 'them'} in aoe if you don't want that.")


# the instructions ---------------------------------------------------------------------------------
def diff_rows(d):
    def row(line):
        if line.startswith("@@"):
            return {"text": "⋯", "style": "dim"}
        style = {"+": "add", "-": "del"}.get(line[:1])
        return {"text": line, **({"style": style} if style else {})}
    return [row(x) for x in rules.clip_diff(d).split("\n")] if d.strip() else [{"text": "No change to the text.", "style": "dim"}]


def by(v):
    return {"orchestrator": "A desk command", "terminal": "The terminal"}.get(v["by"], "The page")


def instructions(w):
    """The text in use, a change that waits, and every change before it."""
    did, hist = w.desk.id, w.store.data["rulesHistory"]
    last = f"Changed {when(hist[-1]['at'])}. {by(hist[-1])}: {hist[-1]['why'] or 'no reason given'}" if hist else "No changes yet."
    out = [{"rows": [{"text": f"{w.desk.name}: instructions", "style": "title"}, {"text": last, "style": "dim"}]}]
    sid = w.store.data["orch"]["session"]
    if sid:
        out.append({"rows": [{"text": "Change them with the orchestrator: ask it in its session", "open": session(w, sid)}]})
    out.append({"title": "In use", "rows": text_rows(w.instructions()) or [{"text": "No instructions yet."}]})
    out.append({"title": "History", "note": str(len(hist)), "fold": True, "rows": [
        {"text": f"{when(v['at'])} {by(v)}: {v['why'] or 'Changed'}{' (in use)' if v is hist[-1] else ''}", "open": {"desk": did, "key": f"{INSTRUCTIONS}.{v['id']}"}}
        for v in reversed(hist)]})
    return out


def version(w, vid):
    """One change of the history: what it changed, the text before it, and Restore."""
    hist = w.store.data["rulesHistory"]
    v = next((v for v in hist if str(v["id"]) == vid), None)
    if not v:
        return [{"rows": [{"text": "That version is no longer in the history."}]}]
    old = rules.before(hist, v)
    return [{"rows": [{"text": f"{w.desk.name}: instructions, version {v['id']}", "style": "title"},
                      {"text": f"{when(v['at'])} · {by(v)}" + (" · in use" if v is hist[-1] else ""), "style": "dim"}, {"text": v["why"] or "No reason given."}]},
            {"title": "Change", "rows": diff_rows(v["diff"])},
            {"rows": [] if v is hist[-1] else [do(w.desk.id, f"{INSTRUCTIONS}.{vid}", "Restore this version", "instructions.restore", f"Restore version {v['id']}?",
                                                  "Its text takes the place of the one in use. The orchestrator hears of it now.", params={"id": v["id"]})]},
            *([{"title": "The text before", "fold": True, "rows": text_rows(old)}] if old else [])]


# which desks there are ----------------------------------------------------------------------------
def first(host):
    """Whether the maintainer still chooses the first desks: none is there or being designed."""
    return not host.registry and not host.designer.designs


def added(host):
    """The list while every desk is still to be set up and has no item."""
    rows = {did: host.desk_row(did) for did in host.registry}
    starting = any(r.get("step") == "starting" for r in rows.values())
    out = [{"rows": [{"text": f"{len(rows)} desks added", "style": "title"}, *({"text": x, "style": "dim"} for x in (
        *["Their orchestrators are starting now."] * starting, "Each orchestrator asks you a few questions first.", "No work starts until you agree to a desk's instructions."))]}]
    for did, r in rows.items():
        n = r["questions"]
        at = "waits" if r["state"] == "waits" else "paused" if r.get("paused") else "setup"
        out.append({"title": r["title"], "note": "Didn't start" if r.get("step") == "failed" else STATES[at], "open": {"desk": did, "key": DESK}, "rows": [
            *warned(host.workers[did]), *([{"text": r["about"], **UNDER}] if r["about"] else []), to(did, f"[ Set up {r['title']} ]", DESK),
            {"text": "1 question. You can skip it." if n == 1 else f"{n or 'A few'} questions, one at a time. You can skip any.", **UNDER}]})
    return [*out, {"rows": [to(MANAGE, "Add or manage desks", MANAGE)]}]


def choose(host, gone, runs):
    """The desks to start with, all ticked, and one button for the ticked ones."""
    rows = []
    for did, d in host.templates.items():
        rows += [{"text": d.title, "open": {"act": "tick", "desk": MANAGE, "key": MANAGE, "id": did}}, {"text": d.about, **UNDER, "indent": 4},
                 *({"text": f"● {title}: {word.lower()}", **UNDER, "indent": 4, "style": DOTS[word]} for title, word in d.examples),
                 *([{"text": EMPTY, "style": "warn", "indent": 4}] if did in gone else []), {"text": ""}]
    return [*rows, {"text": "Start", "open": {"act": "do", "desk": MANAGE, "key": MANAGE, "method": "desk.add", "title": "Start what you ticked?",
                                              "ticks": {did: d.title for did, d in host.templates.items()}, **runs}}]


def manage(host, agent=None, probe=False, form=False):
    """agent, probe: what is picked for a new desk, and whether the list of models is open; form: whether the one for a desk of your own is."""
    told, new = host.said.get("msg"), first(host)
    out = [{"rows": [{"text": "Choose your desks" if new else "Manage desks", "style": "title"},
                     {"text": "A desk handles one kind of job for you. It runs its own Sessions and brings you a card when it needs a decision."
                              + " Add or remove desks any time." * new, "style": "dim"},
                     *([{"text": told, "style": "warn"}] if told else [])]}]
    out.append({"title": "Being designed", "rows": designs(host)})
    out.append({"title": "Your desks", "rows": [r for did, d in host.registry.items() for r in (
        {**to(did, d.name, DESK), "note": status(host.desk_row(did))}, *([{"text": d.about, **UNDER}] if d.about else []))]})
    if len(host.workers) > 1:
        some_run = any(not w.paused() for w in host.workers.values())
        out[-1]["rows"].append(do("*", MANAGE, "Pause all desks" if some_run else "Resume all desks", "desk.pause", "Pause all desks?" if some_run else "Resume all desks?",
                                  "No orchestrator turns and no new sessions; your answers wait." if some_run else "They catch up with what happened meanwhile.",
                                  params={"paused": some_run}))
    if host.registry:
        out.append(intervals(MANAGE, MANAGE, host.phone.all, host.phone.all))
    away = removed(host.root, host.templates)
    gone = {r["id"] for r in away}
    got = host.offer(agent, probe)
    form = form or not new
    about = "Drafts the desk with you, then runs its orchestrator." if form else "Runs the orchestrators. Which agents do the work, a desk asks you in its setup."
    lists, blank, _ = agent_and_model(MANAGE, got, got["base"]["agent"], got["base"]["model"], {}, picked=agent if isinstance(agent, str) else "", key=MANAGE,
                                      about=[{"text": about, "style": "dim"}])
    runs = {"fields": {"agent": "agent", "model": "model"}, "blank": blank}
    rows = []
    for did, d in host.templates.items():
        if did not in host.registry:
            rows += [do(MANAGE, MANAGE, f"Add the {d.title}", "desk.add", f"Add the {d.title}?", d.about, EMPTY if did in gone else "", params={"starters": [did]}, **runs),
                     {"text": d.about, **UNDER}]
    if new:
        *desks, start = choose(host, gone, runs)
        out += [{"rows": desks}, *([] if form else lists), {"rows": [start]}]
    else:
        out.append({"title": "Add a desk", "rows": rows})
    icon = [{"text": x.replace("-", " "), "indent": 2, "open": {"act": "set", "desk": MANAGE, "key": MANAGE, "name": "icon", "value": x}} for x in ICONS]
    out.append({**({"title": OWN, "fold": True} if new else {"title": "Build your own"}), "rows": [
        {"text": "Say what it's for, and a designer drafts the desk with you. You read the draft here and approve it before the desk starts.", "style": "dim"},
        field(MANAGE, MANAGE, "name", "Name", NAME_MAX, "Such as: Release desk."),
        field(MANAGE, MANAGE, "purpose", "What it does for you", WORDS_MAX, "What it watches and where, what it does, and what it asks you first.")]})
    if form:
        out += [*lists, {"rows": [do(MANAGE, MANAGE, "Design the desk", "desk.add", "Have a designer draft this desk?",
                                     fields={"name": "name", "purpose": "purpose", "icon": "icon", **runs["fields"]}, blank=blank)]},
                {"title": "An icon for it, if you want to choose", "fold": True, "rows": icon}]
    back = []
    for r in away:
        line = f"{r['title']}, removed {r['at'][:4]}-{r['at'][4:6]}-{r['at'][6:8]}"
        back.append({"text": f"{line}: remove the one that is there first to bring it back", "style": "dim"} if r["id"] in host.registry else
                    do(MANAGE, MANAGE, f"Bring back the {line}", "desk.restore", f"Bring the {r['title']} back?", "It comes back as it was, with a new orchestrator session.",
                       params={"folder": r["folder"]}))
    return [s for s in [*out, {"title": "Removed", "rows": back}] if s["rows"]]


def designs(host):
    return [to(MANAGE, f"{x['title']}{', a change' if x.get('desk') else ''}: {DESIGNS.get(x['state'], '')}", f"design.{x['n']}") for x in host.designer.designs]


def design(host, n):
    """A desk being designed, its draft whole."""
    x = next((x for x in host.designer.designs if str(x["n"]) == n), None)
    if not x:
        return [{"rows": [{"text": "That design is gone: it was started or dropped."}]}]
    key, title, seen = f"design.{n}", x["title"], {"n": x["n"], "rev": x.get("rev")}  # each button is for the draft it stands under
    told, draft = host.said.get("msg"), x.get("draft") if x["state"] == "ready" else None
    out = [{"rows": [{"text": title, "style": "title"}, {"text": ("A change · " if x.get("desk") else "") + DESIGNS.get(x["state"], ""), "style": "dim"},
                     *([{"text": told, "style": "warn"}] if told else []), *([{"text": x["why"]}] if x.get("why") else []),
                     *([{"text": "Open the designer's session", "open": {"session": x["session"]}}] if x.get("session") else [])]}]
    if draft:
        first, rest = setup_parts(draft["setup"])
        out += [{"rows": [{"text": draft["about"]}, {"text": f"Stages: {', '.join(s['label'] for s in draft['stages'])}"}]},
                *({"title": f"{ROLES.get(r['name'], r['name'])}: what it is told", "rows": [
                    *raw(r["brief"] or "The orchestrator writes its brief each time."),
                    {"text": f"Hands back {', '.join(f['name'] for f in r['files'])}." + (f" Works on {r['branch']}." if r["branch"] else ""), "style": "dim"}]}
                  for r in draft["roles"]),
                {"title": "The orchestrator's rules", "rows": raw(draft["rules"])}, {"title": "What it asks you first", "rows": raw(first)},
                {"title": "What its instructions hold after that", "rows": raw(rest)},
                {"title": "Your word", "rows": [
                    do(MANAGE, key, "Change the desk" if x.get("desk") else "Start the desk", "design.approve",
                       f"Change the {title} by this draft?" if x.get("desk") else f"Start the {title}?", "", params=seen),
                    field(MANAGE, key, "text", "Something to change first", WORDS_MAX, "The designer drafts it again."),
                    do(MANAGE, key, "Ask for the change", "design.change", "Ask the designer for this change?", params=seen, fields={"text": "text"})]}]
    return [*out, {"rows": [
        *([do(MANAGE, key, "Start over", "design.redo", "Start over?", "This draft goes, its session is archived, and a new designer starts from what you wrote.",
              params=seen)] if x["state"] != "starting" else []),
        do(MANAGE, key, "Drop", "design.drop", "Drop it?", "The draft goes and its session is archived." + (" The desk stays as it is." if x.get("desk") else ""),
           params=seen)]}]
