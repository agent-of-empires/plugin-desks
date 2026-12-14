#!/usr/bin/env python3
"""A stand-in Claude for the Build desk's orchestrator session in the e2e rig.

It draws what aoe watches for (Claude's input box when idle, a spinner while working), reads
each line the desk types and does what the brief asks, through `aoe plugin call` and the fake
gh. On a fresh desk it saves the instructions and the watch list at once. Each turn it reads
the events: new work becomes a Start card, a decision is taken, each step dry-run and then run,
a purge event purges the session. It also stands in for the work session: after starting one
for real (the start plan's `aoe add`, then session.attach) it writes the result files the
session would (plan.json, pr.json) and puts the card each answers.

  fake_claude.py <state dir> <checkout> [claude's own arguments]

Everything it reads goes to <state>/orch-events.jsonl and every command to <state>/orchestrator.log.
"""
import json
import os
import re
import select
import shlex
import subprocess
import sys
import time

STATE = sys.argv[1]
PLUGIN = "dev.njbrake.desks"
REPO = "acme/widgets"
INSTRUCTIONS = """\
Build desk instructions for the e2e rig.

## Work
- Repositories: acme/widgets
- Start cards on their own for: nothing; only what the maintainer brings.

## Sessions
- Keep at most 3 work sessions at a time.

## Plan
- A Plan card before building anything.
"""
seen = []
busy = False


def log(*a):
    with open(os.path.join(STATE, "orchestrator.log"), "a") as f:
        f.write(time.strftime("%H:%M:%S ") + " ".join(str(x) for x in a) + "\n")


def record(kind, obj):
    with open(os.path.join(STATE, "orch-events.jsonl"), "a") as f:
        f.write(json.dumps({"t": time.time(), "as": kind, **obj}) + "\n")


def show(*lines):
    seen.extend(lines)
    del seen[:-12]
    spin = ["✻ Working… (esc to interrupt)"] if busy else []
    sys.stdout.write("\033[2J\033[3J\033[H" + "".join(f"{x}\n" for x in seen + spin))
    sys.stdout.flush()


def box():
    global busy
    busy = False
    show()
    sys.stdout.write("────────\n\n────────\n  ? for shortcuts\n\033[3A❯ ")
    sys.stdout.flush()


def run(argv, timeout=120):
    try:
        out = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
        res = out.returncode, out.stdout, out.stderr
    except (OSError, subprocess.TimeoutExpired) as e:
        res = -1, "", str(e)
    log("$", shlex.join(argv), "->", res[0], res[1].strip()[:400], res[2].strip()[:400])
    return res


def desk(name, params=None):
    show(f"⏺ Bash(aoe plugin call {PLUGIN} {name})")
    code, out, err = run(["aoe", "plugin", "call", PLUGIN, name, "--params", json.dumps(params or {})])
    try:
        return json.loads(out)
    except ValueError:
        return {"ok": False, "error": err.strip() or out.strip()}


def branch_head(branch):
    code, out, _ = run(["gh", "api", f"repos/{REPO}/branches/{branch}"], 60)
    return json.loads(out)["commit"]["sha"] if code == 0 else ""


def load(name):
    try:
        with open(os.path.join(STATE, name)) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w") as f:
        json.dump(obj, f, indent=1)
    os.replace(path + ".tmp", path)


# ---- one turn ---------------------------------------------------------------------------
def turn(text):
    if "build.brief" in text:
        desk("build.brief")
    st = desk("build.state")
    if st.get("setup"):
        desk("build.instructions.put", {"text": INSTRUCTIONS, "why": "Set up with the maintainer"})
        desk("build.view.set", {"watch": [REPO]})
        return
    handle(desk("build.events"))
    # a decision that came in during the turn: carried out before going idle
    st = desk("build.state")
    for it in st.get("items") or []:
        if it.get("state") == "decided":
            carry(it["key"])


def handle(out):
    done = []
    for ev in out.get("events") or []:
        record("event", ev)
        t = ev.get("type")
        if t == "intake":
            intake(ev)
        elif t == "purge":
            purge(ev)
            done.append(ev)
    for d in out.get("decisions") or []:
        record("decision", d)
        carry(d["key"])
    return done


def intake(ev):
    """New work from the page: an issue number gets its Start card."""
    text = ev.get("text") or ""
    m = re.search(r"(?:^|#|/issues/)(\d+)\s*$", text.strip())
    # the context every card needs first; the origin is the page's New work text
    desk("build.item.put", {"key": ev["key"], "about": f"The maintainer asked for: {text[:200]}",
                            "now": "Nothing started yet."})
    if m:
        desk("build.card.put", {"key": ev["key"], "kind": "start", "stage": "start", "repo": REPO, "issue": int(m.group(1)),
                                "body": f"Issue #{m.group(1)} in {REPO}. Start a work session on it?"})
    else:
        desk("build.card.put", {"key": ev["key"], "kind": "start", "stage": "start", "repo": REPO, "title": text[:80],
                                "body": f"{text[:200]}\n\nStart a work session on it?"})


def purge(ev):
    run(shlex.split(ev["run"]))
    desk("build.session.forget", {"session": ev["session"]})


# ---- decisions: take, dry-run each step, carry it out -------------------------------------
def carry(key):
    took = desk("build.decision.take", {"key": key})
    if not took.get("ok") and "being carried out" in str(took.get("error")):
        took = desk("build.decision.take", {"key": key, "resume": True})
    if not took.get("ok"):
        return
    for step in took["steps"]:
        if step.get("done"):
            continue
        p = {**step["params"], **adjusted(took, step["command"])}
        if not desk(step["command"], {**p, "dry": True}).get("ok"):
            return
        out = {}
        for _ in range(5):  # a Retry (a busy session, GitHub not answering) asks to try again
            out = desk(step["command"], p)
            if out.get("ok") or "Try again" not in str(out.get("error")):
                break
            time.sleep(2)
        if not out.get("ok"):
            if "Try again" in str(out.get("error")):
                desk("build.decision.fail", {"key": key, "why": str(out.get("error"))[:300]})
            return
        if out.get("pending") and step["command"] == "build.work.start" and not start_session(key, out["plan"]):
            return
    after(key, took)


def adjusted(took, command):
    """With a note, the PR text changed to do what it says: here, one line added to the body."""
    note = (took.get("note") or "").strip()
    body = (took.get("shown") or {}).get("body")
    if not note or command != "build.post.pr" or not body:
        return {}
    return {"body": f"{body}\n\n{note}"}


def start_session(key, plan):
    """The start plan for real: its own `aoe add` (here the plan's suggestion with a harness
    chosen), then attach the session it printed with how it was started."""
    add = shlex.split(plan["suggestion"]["aoe add"])
    add += ["--tool", "claude"]
    code, out, err = run(add, 180)
    m = re.search(r"\bID:\s*([A-Za-z0-9_-]+)", out + err)
    if code or not m:
        desk("build.decision.fail", {"key": key, "why": f"aoe add failed: {(err or out).strip()[:200]}"})
        return False
    sid = m.group(1)
    at = desk("build.session.attach", {**plan["attach"], "session": sid, "tool": "claude", "sandbox": "-s" in add})
    if not at.get("ok"):
        desk("build.decision.fail", {"key": key, "why": f"attach failed: {at.get('error')}"})
        return False
    results = load("results.json")
    results[key] = at["results"]
    write_json(os.path.join(STATE, "results.json"), results)
    # the session read its brief and wrote its plan
    write_json(at["results"]["plan"], {"summary": "Keep the widget's color through a resize.",
                                       "steps": ["Find where resize resets the style.", "Keep the color.", "Add a test."]})
    desk("build.card.put", {"key": key, "kind": "question", "from": "plan", "stage": "plan",
                            "questions": [{"header": "Plan", "question": "Build it this way?", "rec": "Approve plan",
                                           "options": [{"label": "Approve plan", "description": "Build it as planned."},
                                                       {"label": "Send back", "description": "Say what to change in the note."}]}],
                            "body": "1. Find where resize resets the style.\n2. Keep the color.\n3. Add a test."})
    return True


def after(key, took):
    """What follows a decision carried out, as the work session and the brief have it."""
    action = took.get("action")
    if action == "submit":
        picks = (took.get("answers") or [{}])[0].get("picks") or []
        action = {"Approve plan": "approve_plan", "Send back": "send_back"}.get(picks[0] if picks else "")
    if action == "approve_plan":
        # the session built it, pushed its branch and wrote pr.json
        it = desk("build.state", {"key": key}).get("item") or {}
        branch = it.get("branch")
        head = branch_head(branch)
        title = f"Keep the widget color on resize (#{it.get('issue')})"
        body = f"Fixes #{it.get('issue')}.\n\nThe resize handler no longer resets the widget's style."
        write_json(load("results.json")[key]["pr"], {"title": title, "body": body, "head": head})
        desk("build.card.put", {"key": key, "kind": "pr", "head": head, "shown": {"title": title, "body": body},
                                "body": f"The session pushed {branch} at {head[:7]}; open the PR?"})
    elif action in ("open_pr", "open_draft"):
        ready = desk("build.merge.ready", {"key": key})
        if ready.get("ready"):
            desk("build.card.put", {"key": key, "kind": "merge",
                                    "body": f"PR #{ready.get('num')} is approved at {ready.get('head7')} and CI passed."})
    elif action in ("merge", "merge_admin"):
        # the next read sees it merged and ends the item; its purge event follows
        desk("build.github.read")
        until = time.time() + 60
        while time.time() < until:
            if any(e.get("key") == key for e in handle(desk("build.events"))):
                return
            time.sleep(1)


# ---- the terminal ------------------------------------------------------------------------
def main():
    global busy
    log("started", " ".join(sys.argv[3:]), os.getcwd())
    box()
    while True:
        if not select.select([sys.stdin], [], [], 0.5)[0]:
            continue
        line = sys.stdin.readline()
        if not line:
            return
        text = re.sub(r"\x1b\[[0-9;~]*[A-Za-z~]", "", line).strip()
        if not text:
            box()
            continue
        log("message", repr(text[:200]))
        record("message", {"text": text[:300]})
        busy = True
        show(f"> {text[:100]}")
        try:
            turn(text)
        except Exception as e:  # a broken script must still finish the turn
            log("error", type(e).__name__, e)
        box()


if __name__ == "__main__":
    main()
