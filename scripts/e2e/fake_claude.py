#!/usr/bin/env python3
"""A stand-in Claude for the Build desk's orchestrator session in the e2e rig.

It draws what aoe watches for (Claude's input box when idle, a spinner while working), reads
each line the desk types and does what the brief asks, through `aoe plugin call`, the fake gh
and the aoe CLI. On a fresh desk it saves the instructions at once. Each turn it reads the
events: new work typed here ("New work: ...") becomes an item and a card, "This one: ..." gets a
reply on the feed of the card open on the page, a question asked on the page is answered on the item's feed as its
"reply" says, an answer is carried out with its own tools after a re-check (a work session started with a
real `aoe add`, a PR opened and merged with gh) and reported on the item's feed, and a purge
event purges the session. It also stands in for the work session: it writes the result files
the session would (plan.json, pr.json).

  fake_claude.py <state dir> <checkout> [claude's own arguments]

Everything it reads goes to <state>/orch-events.jsonl and every command to <state>/orchestrator.log.
scripts/e2e/fake_review.py, the Review desk's stand-in, runs on this file's terminal and helpers.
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
PLUGIN = "agent-of-empires.desks"
REPO = "acme/widgets"
INSTRUCTIONS = """\
Build desk instructions for the e2e rig.

## Work
- Repositories: acme/widgets
- Pick up on my own: nothing; only what I bring.

## Asking first
- Post only what I approved on a card, as I approved it; with my reply, as my reply changes it.
- Open a PR or merge only after my answer on a card. Before acting, check the branch head and the PR's state.

## Plan
- A plan approved on a card before building anything.
"""
seen = []
busy = False
batch = 0  # of the last events reply
LOG, EVENTS = "orchestrator.log", "orch-events.jsonl"  # fake_review.py writes its own


def log(*a):
    with open(os.path.join(STATE, LOG), "a") as f:
        f.write(time.strftime("%H:%M:%S ") + " ".join(str(x) for x in a) + "\n")


def record(kind, obj):
    with open(os.path.join(STATE, EVENTS), "a") as f:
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


def trust():
    """Claude's folder-trust dialog: aoe reads the session as Waiting until it goes."""
    show()
    sys.stdout.write(" Do you trust the files in this folder?\n\n Is this a project you created or one you trust?\n\n"
                     " ❯ 1. Yes, I trust this folder\n   2. No, exit\n")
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


def read_events(name):
    """What is new, the last reply acknowledged, as the brief says."""
    global batch
    out = desk(name, {"ack": batch} if batch else {})
    batch = out.get("batch", batch)
    return out


def gh(*args, body=None):
    argv = ["gh", "api", *args] + (["--input", "-"] if body is not None else [])
    show(f"⏺ Bash(gh api {' '.join(args)[:60]})")
    try:
        out = subprocess.run(argv, capture_output=True, text=True, timeout=60,
                             input=json.dumps(body) if body is not None else None)
        res = out.returncode, out.stdout, out.stderr
    except (OSError, subprocess.TimeoutExpired) as e:
        res = -1, "", str(e)
    log("$", shlex.join(argv), "->", res[0], res[1].strip()[:400], res[2].strip()[:400])
    try:
        return json.loads(res[1]) if res[0] == 0 else None
    except ValueError:
        return None


def branch_head(branch):
    return ((gh(f"repos/{REPO}/branches/{branch}") or {}).get("commit") or {}).get("sha") or ""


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
    if text.startswith("New work:"):
        new_work(text[len("New work:"):].strip())
    if text.startswith("This one:"):
        this_one("build", text)
    if "build.brief" in text:
        desk("build.brief")
    st = desk("build.state")
    if st.get("setup"):
        desk("build.instructions.put", {"text": INSTRUCTIONS, "why": "Set up with the maintainer"})
        return
    for _ in range(3):  # what came in during the turn too, before going idle
        out = read_events("build.events")
        if not (out.get("events") or out.get("answers")):
            return
        handle(out)


def handle(out):
    done = []
    for ev in out.get("events") or []:
        record("event", ev)
        if ev.get("type") == "purge":
            purge(ev)
            done.append(ev)
        elif ev.get("type") == "question":
            answer_question(ev)
    for a in out.get("answers") or []:
        record("answer", a)
        carry(a)
    return done


def this_one(prefix, text):
    """A line typed here about the card open on the page: a reply on that item's feed."""
    key = desk(f"{prefix}.state").get("viewing")
    if key:
        desk(f"{prefix}.item.update", {"key": key, "text": f"Noted: {text[len('This one:'):].strip()[:200]}"})


def answer_question(ev):
    """A question asked on the page: about an item or its card, answered on the item's feed, and the card stays as it is;
    of the desk, answered on the card of the item it came with."""
    if "card.put" in ev["reply"]:
        n = desk("build.state")["sessionsCounted"]
        desk("build.card.put", {"key": ev["key"], "buttons": ["Got it"],
                                "body": f"**{n} work session{'' if n == 1 else 's'}** now. You asked: {ev['text'][:80]}"})
        return
    desk("build.item.update", {"key": ev["key"], **({"card": ev["card"]} if ev.get("card") else {}),
                               "text": f"About \"{ev['text'][:80]}\": nothing has started on it yet."})


def new_work(text):
    """New work the maintainer typed in this session: its item, a line on its feed and a Start card."""
    n = re.search(r"#(\d+)|/issues/(\d+)", text)
    issue = int(n.group(1) or n.group(2)) if n else None
    put = desk("build.item.put", {"title": text[:80], "repo": REPO, **({"issue": issue} if issue else {}),
                                  "about": f"The maintainer asked for: {text[:200]}", "origin": "Your message",
                                  "now": "Nothing started yet.", "stage": "new"})
    key = put.get("key")
    desk("build.item.update", {"key": key, "text": f"On it: {key}, {text[:80].rstrip('.')}."})
    desk("build.card.put", {"key": key, "buttons": ["Start", "Not now"], "rec": "Start",
                            "body": f"Issue #{issue} in {REPO}. Start a work session on it?" if issue else
                            f"{text[:200]}\n\nStart a work session on it?"})


def purge(ev):
    run(shlex.split(ev["run"]))
    desk("build.session.forget", {"session": ev["session"]})


# ---- answers: re-check, carry out with gh and aoe, report -----------------------------------
def carry(a):
    key, n = a["key"], a["card"]
    it = desk("build.state", {"key": key}).get("item") or {}
    picks = [p for x in a.get("answers") or [] for p in x.get("picks") or []]
    what = a.get("button") or (picks[0] if picks else "")
    note = (a.get("text") or "").strip()
    if what == "Start":
        start_session(key, n, note)
    elif what == "Not now":
        desk("build.item.update", {"key": key, "card": n, "text": "Parked; nothing started."
                                   + (f" Your note: {note}" if note else "")})
        desk("build.item.put", {"key": key, "parked": True, "now": "Parked until you bring it up."})
    elif what == "Got it":
        desk("build.item.end", {"key": key, "as": "done", "why": "Answered"})
    elif what == "Approve plan":
        built(key, n, it)
    elif what == "Open PR":
        open_pr(key, n, it, note)
    elif what == "Merge":
        merge(key, n, it)


def start_session(key, n, note):
    """The start plan for real: its own `aoe add` (the plan's suggestion with a harness chosen),
    then attach the session it printed with how it was started."""
    plan = desk("build.session.plan", {"key": key, "role": "work", "slug": "widget-color", "base": "main",
                                       **({"brief": note} if note else {})})
    if not plan.get("ok"):
        desk("build.item.update", {"key": key, "card": n, "text": f"Not started: {plan.get('error')}"})
        return
    add = shlex.split(plan["plan"]["suggestion"]["aoe add"]) + ["--tool", "claude"]
    code, out, err = run(add, 180)
    m = re.search(r"\bID:\s*([A-Za-z0-9_-]+)", out + err)
    if code or not m:
        desk("build.item.update", {"key": key, "card": n, "text": f"aoe add failed: {(err or out).strip()[:200]}"})
        return
    sid = m.group(1)
    at = desk("build.session.attach", {**plan["plan"]["attach"], "session": sid, "tool": "claude", "sandbox": "-s" in add})
    if not at.get("ok"):
        desk("build.item.update", {"key": key, "card": n, "text": f"attach failed: {at.get('error')}"})
        return
    desk("build.item.update", {"key": key, "card": n, "text": f"Started {sid} on {at.get('branch') or 'its branch'}."})
    results = load("results.json")
    results[key] = at["results"]
    write_json(os.path.join(STATE, "results.json"), results)
    # the session read its brief and wrote its plan
    write_json(at["results"]["plan"], {"summary": "Keep the widget's color through a resize.",
                                       "steps": ["Find where resize resets the style.", "Keep the color.", "Add a test."]})
    desk("build.item.put", {"key": key, "stage": "working", "now": f"{sid} wrote its plan."})
    desk("build.card.put", {"key": key, "session": sid,
                            "questions": [{"header": "Plan", "question": "Build it this way?", "rec": "Approve plan",
                                           "options": [{"label": "Approve plan", "description": "Build it as planned."},
                                                       {"label": "Send back", "description": "Say what to change in your reply."}]}],
                            "body": "1. Find where resize resets the style.\n2. Keep the color.\n3. Add a test."})


def built(key, n, it):
    """The session built it, pushed its branch and wrote pr.json: the PR text on a card."""
    branch, head = it.get("branch"), branch_head(it.get("branch"))
    title = f"Keep the widget color on resize (#{it.get('issue')})"
    body = f"Fixes #{it.get('issue')}.\n\nThe resize handler no longer resets the widget's style."
    write_json(load("results.json")[key]["pr"], {"title": title, "body": body, "head": head})
    desk("build.item.update", {"key": key, "card": n, "text": f"The session built it and pushed {branch} at {head[:7]}."})
    desk("build.card.put", {"key": key, "stage": "working", "buttons": ["Open PR", "Not yet"], "rec": "Open PR",
                            "body": f"The session pushed `{branch}` at `{head[:7]}`. Open this PR?\n\n"
                                    f"<details><summary>The PR, as it will post</summary>\n\n**{title}**\n\n{body}\n\n</details>"})


def open_pr(key, n, it, note):
    """Re-check the head the card showed, then post the PR as approved, with the reply."""
    pr = json.load(open(load("results.json")[key]["pr"]))
    if branch_head(it.get("branch")) != pr["head"]:
        desk("build.item.update", {"key": key, "card": n, "text": "The branch moved since the card; asking again."})
        return
    body = pr["body"] + (f"\n\n{note}" if note else "")
    made = gh("-X", "POST", f"repos/{REPO}/pulls", body={"title": pr["title"], "head": it["branch"], "base": "main",
                                                        "body": body})
    if not made:
        desk("build.item.update", {"key": key, "card": n, "text": "GitHub refused the PR."})
        return
    num = made["number"]
    desk("build.item.put", {"key": key, "pr": num, "stage": "waiting", "now": f"PR #{num} is open."})
    desk("build.item.update", {"key": key, "card": n, "text": f"Opened PR #{num}."})
    desk("build.card.put", {"key": key, "buttons": ["Merge", "Not yet"], "rec": "Merge",
                            "body": f"PR #{num} is approved at `{pr['head'][:7]}` and CI passed. Merge it?"})


def merge(key, n, it):
    """Re-check the PR's head and state, merge it, report, end the item and purge its session."""
    pr = gh(f"repos/{REPO}/pulls/{it.get('pr')}") or {}
    want = json.load(open(load("results.json")[key]["pr"]))["head"]
    if pr.get("state") != "open" or (pr.get("head") or {}).get("sha") != want:
        desk("build.item.update", {"key": key, "card": n, "text": "The PR moved since the card; asking again."})
        return
    code, out, err = run(["gh", "pr", "merge", str(it["pr"]), "-R", REPO, "--squash", "--match-head-commit", want], 60)
    if code:
        desk("build.item.update", {"key": key, "card": n, "text": f"The merge failed: {(err or out).strip()[:200]}"})
        return
    desk("build.item.update", {"key": key, "card": n, "text": f"Merged PR #{it['pr']}."})
    desk("build.item.end", {"key": key, "as": "done", "why": f"Merged PR #{it['pr']}."})
    handle(read_events("build.events"))  # its purge event


# ---- the terminal ------------------------------------------------------------------------
def main(turn=turn, control=None):
    """The terminal: each line typed is a turn. control: a state file whose "trust_prompt" shows
    Claude's folder-trust dialog until cleared."""
    global busy
    log("started", " ".join(sys.argv[3:]), os.getcwd())
    trusting = None
    box()
    while True:
        if control:
            want = bool(load(control).get("trust_prompt"))
            if want != trusting:
                trusting = want
                trust() if want else box()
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
        record("typed", {"text": text[:300]})
        busy = True
        show(f"> {text[:100]}")
        try:
            turn(text)
        except Exception as e:  # a broken script must still finish the turn
            log("error", type(e).__name__, e)
        box()


if __name__ == "__main__":
    main()
