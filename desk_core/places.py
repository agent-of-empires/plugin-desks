"""What the terminal program shows of the desks themselves (view.py has the shape of it): a desk with its warnings and its menu,
its instructions with their history, Manage desks, and a desk being designed. The page has the same in its Status, Warnings,
Instructions, Manage and Designs; the words are theirs."""
from datetime import datetime, timezone

from . import rules
from .config import AGENT, ORCH_VALUE_MAX, orch_overrides, orch_settings
from .designer import ICONS, NAME_MAX, WORDS_MAX
from .desk import setup_parts
from .plain import raw
from .plain import rows as text_rows
from .roster import removed
from .times import ts

INSTRUCTIONS = "instructions"  # the page's own name for the view, never an item's key; "instructions.<id>" is one version
DESK = "desk"  # the desk itself
MANAGE = "manage"  # in place of a desk's id, as on the page
PROPOSED = "A change to the desk instructions waits for your approval"
STATES = {"off": "Off", "held": "Not started", "setup": "Not set up", "paused": "Paused", "stopped": "Stopped",
          "waits": "Its session shows a prompt"}
DESIGNS = {"starting": "Starting the designer", "working": "The designer is at work", "asks": "The designer's session shows a prompt",
           "fixing": "The designer corrects its draft", "ready": "Ready for you", "failed": "Stopped"}
ROLES = {"work": "Work session", "review": "Review session"}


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


def session(w, sid):
    profile = w.profile_of(sid)
    return {"session": sid, **({"profile": profile} if profile else {})}


def some(n, one):
    return f"{n} {one}{'s' * (n != 1)}"


def do(did, key, text, method, title, *say, **more):
    """A row that sends something once it is confirmed: {params?, fields?: {what goes: the field with its words}}."""
    return {"text": f"[ {text} ]", "open": {"act": "do", "desk": did, "key": key, "method": method, "title": title, "say": [x for x in say if x], **more}}


def field(did, key, name, label, most, hint, value="", base=None):
    return {"text": label, "open": {"act": "field", "desk": did, "key": key, "name": name, "title": label, "max": most, "hint": hint,
                                    **({"value": value} if value else {}), **({"base": base} if base is not None else {})}}


def to(did, text, key):
    return {"text": text, "open": {"desk": did, "key": key}}


# a desk ------------------------------------------------------------------------------------------
def warnings(w):
    """[(the line, its details, its session is where to look)], the worst first (warnings.ts)."""
    o, st, out = w.orch.public(), w.store.data.get("status") or {}, []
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
    if stall:
        quota = stall["kind"] == "quota"
        out.append(("Orchestrator stalled on " + ("a usage or billing limit" if quota else "an error"),
                    f"Its pane shows: “{stall['line']}”. It reads no events until it works again; " + (
                        "check the harness's subscription or usage, or wait for the limit to reset, then send it a line." if quota else
                        "open its session and retry the turn."), True))
    elif o["status"] == "waiting":
        out.append(("The orchestrator shows a prompt and waits for your answer.", "", True))
    if o["status"] == "unsent":
        out.append((o["reason"] or "Your unsent text in the orchestrator is holding the desk's messages.", "", True))
    q = st.get("github")
    if q:
        out.append((f"GitHub quota {'low' if q['state'] == 'low' else 'used up'}, resets at {when(q['resetAt'])}", q.get("detail") or "", False))
    disk, inner = w.disk(), w.host.sandbox_disk.state()
    if disk and disk["low"]:
        out.append((f"Disk low: {disk['freeGB']} GB free, no new sessions", f"No session starts with under {disk['floorGB']} GB free. The orchestrator purges "
                    "finished ones, and sessions start again by themselves once there is room.", False))
    if inner and inner["low"]:
        out.append((f"Sandbox disk low: {inner['freeGB']} GB free, no new sandboxed sessions",
                    f"Sandboxes write to the disk of {inner.get('runtime')}'s virtual machine, and none starts with under {inner['floorGB']} GB free there. "
                    "The orchestrator purges finished sessions, and sandboxed ones start again by themselves once there is room.", False))
    if w.no_projects:
        out.append((w.no_projects, "The desk reads the registered projects of the profile the aoe daemon serves, and watches those whose GitHub repository "
                    "your gh login can read. Register one with aoe project add, or serve the profile that has them.", False))
    return out


def renaming(d):
    return [field(d.id, DESK, "name", f"Another name (now {d.name})", NAME_MAX, "Only the name you read: its cards, its orchestrator and its folder stay."),
            do(d.id, DESK, "Rename", "desk.rename", f"Rename the {d.name}?", fields={"name": "name"})]


def desk(host, did, asks):
    """One desk: how it is, what is wrong, and what can be done with it. asks: the rows of its cards and its orchestrator."""
    d, w, row = host.registry[did], host.workers.get(did), host.desk_row(did)
    word = STATES.get(row.get("state")) or ("At work" if row.get("state") == "busy" else "Idle")
    out = [{"rows": [{"text": d.name, "style": "title"}, {"text": word, "style": "dim"}, {"text": d.about}]}]
    if not w:
        held = host.held.get(did)
        out.append({"rows": [{"text": held[0] if held else "The desk is off. Its orchestrator gets no messages and can start no sessions.", "style": "warn"},
                             *([do(did, DESK, "Turn on", "desk.set", f"Turn the {d.name} on?", "Its orchestrator goes on where it was.",
                                   params={"enabled": True})] if not held or held[1] else [])]})
        return [*out, {"rows": [*renaming(d), remove(host, did)]}]
    sid = w.store.data["orch"]["session"]
    for text, more, look in warnings(w):
        out.append({"rows": [{"text": text, "style": "warn"}, *([{"text": more, "style": "dim"}] if more else []),
                             *([{"text": "Open its session", "open": session(w, sid)}] if look and sid else [])]})
    if w.setting_up():
        out.append({"rows": [{"text": "Not set up yet: its orchestrator asks you, one question at a time, in its session. Then it proposes the desk instructions."}]})
    out += asks
    rows = []
    if w.orch.public()["status"] == "blocked":
        rows.append(do(did, DESK, "Retry", "orch.retry", "Start a new orchestrator session?", "It removes the failed ones."))
    if w.paused():
        rows += [{"text": f"Paused since {when(w.paused())}: no orchestrator turns or new sessions. Your answers wait for it.", "style": "dim"},
                 do(did, DESK, "Resume", "desk.pause", f"Resume the {d.name}?", "It catches up with what happened meanwhile.", params={"paused": False})]
    else:
        rows.append(do(did, DESK, "Pause", "desk.pause", f"Pause the {d.name}?", "No orchestrator turns and no new sessions; your answers wait.",
                       params={"paused": True}))
    on = w.store.data["notify"]
    about = ("This aoe shows them on the dashboard only. Update aoe to get them on your phone." if host.phone.unable else
             "On the phone, turn on push notifications in aoe's settings first.")
    rows.append(do(did, DESK, "Stop the notifications about new cards" if on else "Notify my phone about new cards", "notify.set",
                   "No more notifications?" if on else "Notify your phone about each new card?", "" if on else about, params={"on": not on}))
    if not w.setting_up():  # a change of session retires the idle setup orchestrator and its conversation
        eff, active, glob = w.effective_orch_settings(), w.active_orch_settings(), orch_settings(w.settings)
        global_agent = glob.get("agent") or f"{AGENT} (default)"
        global_model = glob.get("model") or "agent default"
        target_agent, target_model = eff.get("agent") or AGENT, eff.get("model") or "agent default"
        if active is None:
            now_agent, now_model = "no session", "no session"
        else:
            now_agent, now_model = active.get("agent") or AGENT, active.get("model") or "agent default"
            if (target_agent, target_model) != (now_agent, now_model):
                rows.append({"text": f"Orchestrator session changes to {target_agent} / {target_model} at its next idle moment.", "style": "dim"})
        base = orch_overrides(w.store.data.get("orchestrator"))
        rows += [
            field(did, DESK, "agent", f"Orchestrator agent (now {now_agent}, global {global_agent})", ORCH_VALUE_MAX,
                  "Blank uses the global setting. A change restarts the orchestrator at its next idle moment.",
                  base.get("agent", ""), base),
            field(did, DESK, "model", f"Orchestrator model (now {now_model}, global {global_model})", ORCH_VALUE_MAX,
                  "Blank uses the global model, or the agent's default when the desk sets its own agent. A change restarts the orchestrator at its next idle moment.",
                  base.get("model", ""), base),
            do(did, DESK, "Save orchestrator session", "orch.set", f"Change the {d.name}'s orchestrator session?",
               "The orchestrator restarts at its next idle moment. Running sessions are untouched.",
               fields={"agent": "agent", "model": "model"}, defaults={"agent": base.get("agent", ""), "model": base.get("model", "")},
               params={"base": base}),
        ]
    rows += [*renaming(d), to(did, "Instructions", INSTRUCTIONS),
             do(did, DESK, "Turn off", "desk.set", f"Turn the {d.name} off?", "The orchestrator gets no messages and can start no sessions. Its session and "
                "the desk's data stay, and you can turn it on again here.", params={"enabled": False})]
    out.append({"title": "This desk", "rows": rows})
    if d.own:
        out.append({"title": "Change it", "rows": [
            field(did, DESK, "note", "What should change", WORDS_MAX, "Its name, what it does, its stages, how its sessions work."),
            do(did, DESK, "Draft the change", "design.start", "Have the designer draft this change?", "You read and approve it under Manage desks. Cards, "
               "instructions and history stay as they are.", fields={"note": "note"})]})
    return [*out, {"rows": [remove(host, did)]}]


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
    prop = w.store.data.get("proposed")
    if prop:
        d = rules.diff(w.instructions(), prop["text"])
        whole = rules.whole(d)
        out += [{"rows": [{"text": PROPOSED, "style": "warn"}, {"text": f"Proposed {when(prop['at'])}, not in use yet.", "style": "dim"},
                          {"text": f"{(prop.get('why') or 'No reason given').rstrip('.')}. A desk command sent it, which any agent on this machine can run: "
                                   "approve only a change you asked for."}]},
                {"title": "Change", "rows": diff_rows(d)},
                {"rows": [*([do(did, INSTRUCTIONS, "Approve", "instructions.approve", "Put this change in use?", prop.get("why"), "The orchestrator hears of it now.",
                                params={"id": prop["id"]})] if whole else
                            [{"text": "Too long to show here whole, so it can't be approved. Discard it and have the orchestrator send it in smaller steps."}]),
                          do(did, INSTRUCTIONS, "Discard", "instructions.discard", "Discard this change?", prop.get("why"), "The orchestrator hears of it now.",
                             params={"id": prop["id"]})]}]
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
def manage(host):
    told = host.said.get("msg")
    out = [{"rows": [{"text": "Manage desks" if host.registry else "Choose your desks", "style": "title"},
                     {"text": "A desk is one job with an orchestrator of its own: it starts sessions, follows them, and brings you a card when it needs you.", "style": "dim"},
                     *([{"text": told, "style": "warn"}] if told else [])]}]
    if not host.settled:
        return [*out, {"rows": [{"text": host.wait_text(), "style": "warn"}]}]
    out.append({"title": "Being designed", "rows": designs(host)})
    out.append({"title": "Your desks", "rows": [to(did, f"{d.name}: {STATES.get(host.desk_row(did).get('state')) or 'On'}", DESK) for did, d in host.registry.items()]})
    if len(host.workers) > 1:
        some_run = any(not w.paused() for w in host.workers.values())
        out[-1]["rows"].append(do("*", MANAGE, "Pause all desks" if some_run else "Resume all desks", "desk.pause", "Pause all desks?" if some_run else "Resume all desks?",
                                  "No orchestrator turns and no new sessions; your answers wait." if some_run else "They catch up with what happened meanwhile.",
                                  params={"paused": some_run}))
    away = removed(host.root, host.templates)
    gone = {r["id"] for r in away}
    rows = []
    for did, d in host.templates.items():
        if did not in host.registry:
            empty = "It starts empty. Bring the removed one back to keep its cards." if did in gone else ""
            rows += [do(MANAGE, MANAGE, f"Start the {d.title}", "desk.add", f"Start the {d.title}?", d.about, empty, params={"starters": [did]}),
                     {"text": d.about, "style": "dim", "indent": 2, "more": True}]
    out.append({"title": "Add a desk", "rows": rows})
    icon = [{"text": x.replace("-", " "), "indent": 2, "open": {"act": "set", "desk": MANAGE, "key": MANAGE, "name": "icon", "value": x}} for x in ICONS]
    out.append({"title": "Build your own", "rows": [
        {"text": "Say what it is for, and a designer session drafts the desk. You read the draft here and approve it before the desk starts.", "style": "dim"},
        field(MANAGE, MANAGE, "name", "Name", NAME_MAX, "Such as: Release desk."),
        field(MANAGE, MANAGE, "purpose", "What it does for you", WORDS_MAX, "What it watches and where, what it does, and what it asks you first."),
        do(MANAGE, MANAGE, "Design the desk", "desk.add", "Have a designer draft this desk?", fields={"name": "name", "purpose": "purpose", "icon": "icon"})]})
    out.append({"title": "An icon for it, if you want to choose", "fold": True, "rows": icon})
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
