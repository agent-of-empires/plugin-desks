#!/usr/bin/env python3
"""The rig's `claude` for the orchestrator's terminal session. It draws Claude's input box (aoe's
ready marker), reads each line aoe types, shows a spinner while it works (aoe reads Running from
the pane) and does what a real orchestrator would with the desk's commands, through the rig's aoe
CLI and fake gh: set a fresh desk up at once (the maintainer's answers taken as given), watch
every project's repo, write a card for every PR and issue (titles holding
"[no-review]" excepted) from the draft the fixture names for it (agent-drafts.json), write a merge
card for a PR the fixture marks "merge" once desk.merge.ready calls it ready, answer follow-ups,
and carry out each decision: take it, dry-run each step, then run it (with a note, the text
adjusted to it).

argv[1] is the rig state directory, argv[2] the checkout. agent-control.json:
  {"delay_ms": 0}          slows every message
  {"trust_prompt": true}   shows Claude's folder-trust dialog until cleared (aoe reads Waiting)
  {"exit_on_message": true} quits at the next message
  {"hold_decisions": true}  leaves decisions queued (for Undo)
"""
import json
import os
import re
import select
import subprocess
import sys
import time

STATE, ROOT = sys.argv[1], sys.argv[2]
sys.path.insert(0, ROOT)

PLUGIN = "dev.njbrake.review-desk"
seen = []
busy = False


def load(name, default):
    try:
        with open(os.path.join(STATE, name)) as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return default


def save(name, obj):
    p = os.path.join(STATE, name)
    with open(p + ".tmp", "w") as f:
        json.dump(obj, f)
    os.replace(p + ".tmp", p)


def log(*a):
    with open(os.path.join(STATE, "orchestrator.log"), "a") as f:
        f.write(time.strftime("%H:%M:%S ") + " ".join(str(x) for x in a) + "\n")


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
    show()
    sys.stdout.write(" Do you trust the files in this folder?\n\n Is this a project you created or one you trust?\n\n"
                     " ❯ 1. Yes, I trust this folder\n   2. No, exit\n")
    sys.stdout.flush()


def desk(name, params=None):
    out = subprocess.run(["aoe", "plugin", "call", PLUGIN, name, "--params", json.dumps(params or {})],
                         capture_output=True, text=True, timeout=120)
    log(name, out.returncode, out.stdout.strip()[:300], out.stderr.strip()[:300])
    show(f"⏺ Bash(aoe plugin call {PLUGIN} {name})")
    try:
        return json.loads(out.stdout)
    except ValueError:
        return {"ok": False, "error": out.stderr.strip()}


def gh_list(path):
    out = subprocess.run(["gh", "api", path], capture_output=True, text=True, timeout=60)
    try:
        return json.loads(out.stdout) if out.returncode == 0 else []
    except ValueError:
        return []


# ---- one look: what a real orchestrator does after the brief, a refresh or events ---------------
def look():
    st = desk("desk.state")
    if not st.get("ok"):
        return
    if st.get("setup"):
        desk("desk.instructions.put", {"text": "E2E desk: card every open PR and issue.", "why": "Set up with the maintainer"})
    ev = desk("desk.events")
    for e in ev.get("events") or []:
        if e.get("type") == "followup":
            desk("desk.card.put", {"key": e["key"], **followup_answer(e)})
    carry(ev.get("decisions") or [], st.get("cards") or [])
    repos = sorted({p["repo"] for p in st.get("projects") or [] if p.get("repo")})
    if repos and st.get("watch") != repos:
        desk("desk.view.set", {"watch": repos})
    done = load("orch-carded.json", [])
    keys = [c["key"] for c in st.get("cards") or []]
    for repo in repos:
        items = [("pr", i) for i in gh_list(f"repos/{repo}/pulls?state=open")]
        items += [("issue", i) for i in gh_list(f"repos/{repo}/issues?state=open") if "pull_request" not in i]
        for kind, i in items:
            if "[no-review]" in (i.get("title") or ""):
                continue
            num = i["number"]
            if kind == "issue":
                key, d = f"{repo}#i{num}", issue_draft(num)
            else:
                d = pr_draft(repo, num)
                key = f"{repo}#{'s' if d['kind'] == 'stale' else ''}{num}"
            if key in keys or key in done:
                continue
            if desk("desk.card.put", {"key": key, "draft": d, "section": "needs_you", "note": ""}).get("ok"):
                done.append(key)
                keys.append(key)
        for num in [int(k.split(":")[1]) for k, v in load("agent-drafts.json", {}).items()
                    if k.startswith("pr:") and v.get("merge")]:
            key = f"{repo}#m{num}"
            if key in keys or key in done or not desk("desk.merge.ready", {"repo": repo, "num": num}).get("ready"):
                continue
            if desk("desk.card.put", {"key": key, "body": f"PR {num} is approved at its head and green.",
                                      "section": "needs_you"}).get("ok"):
                done.append(key)
                keys.append(key)
    save("orch-carded.json", done)
    order = [k for k in st.get("order") or [] if k in keys] + [k for k in keys if k not in (st.get("order") or [])]
    if order != st.get("order"):
        desk("desk.view.set", {"order": order})


# ---- decisions: take, re-check by dry run, carry out ----------------------------------------------
def carry(decisions, cards):
    if load("agent-control.json", {}).get("hold_decisions"):
        return
    keys = [d["key"] for d in decisions]
    keys += [c["key"] for c in cards if c.get("state") in ("decided", "working") and c["key"] not in keys]
    for key in keys:
        took = desk("desk.decision.take", {"key": key})
        if not took.get("ok") and "being carried out" in str(took.get("error")):
            took = desk("desk.decision.take", {"key": key, "resume": True})
        if not took.get("ok"):
            continue
        for step in took["steps"]:
            if step.get("done"):
                continue
            p = {**step["params"], **adjusted(took, step["command"])}
            if not desk(step["command"], {**p, "dry": True}).get("ok"):
                break
            out = desk(step["command"], p)
            if not out.get("ok") and "GitHub refused it" in str(out.get("error")):
                out = desk(step["command"], p)  # a transient GitHub error: once more (a retry never posts twice)
            if not out.get("ok"):
                break


def adjusted(took, command):
    """With a note, the text changed to do what it says: here, one line added."""
    note = (took.get("note") or "").strip()
    body = (took.get("shown") or {}).get("body")
    if not note or command not in ("desk.post.review", "desk.post.comment") or not body:
        return {}
    return {"body": f"{body}\n\nAdjusted to the note: {note.rstrip('.')}."}


# ---- the drafts a review session would leave in its result file ---------------------------------
def head_of(repo, num):
    routes = load("gh-routes.json", {})
    return ((routes.get(f"repos/{repo}/pulls/{num}") or {}).get("head") or {}).get("sha", "")


def pr_draft(repo, num):
    spec = load("agent-drafts.json", {}).get(f"pr:{num}", {})
    verdict = spec.get("verdict", "APPROVE")
    lead = {"APPROVE": "Approve.", "REQUEST_CHANGES": "Request changes: the exit code is lost on error.",
            "COMMENT": "Comment: one question on the retry loop."}[verdict]
    if spec.get("stale_kind"):
        return {"kind": "stale", "pr": num, "head": head_of(repo, num), "stage": spec["stale_kind"],
                "what": "erin asked for a test; no push since.", "waitingSince": "2026-11-20T00:00:00Z",
                "stageNote": "Waiting 20 days.", "recNote": "No reply to the change request.",
                "body": f"PR {num} e2e nudge: the requested test is still missing."}
    return {"kind": "pr_review", "pr": num, "head": head_of(repo, num), "verdict": verdict,
            "what": spec.get("what", f"E2E PR {num}."), "impact": "None visible.", "fit": "fits",
            "fitNote": "Small and in scope.", "findings": spec.get("findings", []),
            "rec": {"APPROVE": "approve", "REQUEST_CHANGES": "request_changes", "COMMENT": "comment"}[verdict],
            "recNote": "Scripted draft.", "inline": [], "stale": spec.get("stale", []),
            "body": f"{lead} PR {num} e2e draft."}


def issue_draft(num):
    spec = load("agent-drafts.json", {}).get(f"issue:{num}", {})
    decision = spec.get("decision", "REPLY")
    rec = {"REPLY": "issue_reply", "READY_FOR_AGENT": "issue_ready", "CLOSE": "issue_close",
           "NO_REPLY": "issue_skip"}[decision]
    return {"kind": "issue_triage", "issue": num, "asOf": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "decision": decision, "type": "bug", "what": f"E2E issue {num}.", "checked": "Read it.",
            "findings": [], "related": "", "fit": "fits", "fitNote": "In scope.", "options": "Reply.",
            "rec": rec, "recNote": "Scripted draft.",
            "body": "" if decision == "NO_REPLY" else f"Issue {num} e2e reply."}


def followup_answer(e):
    """A send back: an answer to the note, or the draft rewritten as the verdict asked for."""
    kind = "issue" if "#i" in e["key"] else "pr"
    num = re.sub(r"\D", "", e["key"].split("#", 1)[1])
    rewrite = e.get("rewrite")
    if not rewrite:
        return {"answer": f"E2E answer to: {e.get('note', '')}"}
    if rewrite == "decline":
        return {"decline": f"Declining PR {num}: e2e decline."}
    n = load("agent-redrafts.json", {})
    key = f"{kind}:{num}"
    n[key] = n.get(key, 0) + 1
    save("agent-redrafts.json", n)
    note = (e.get("note") or "").strip()
    return {"draft": {"recNote": "Redrafted.", "inline": [],
                      "body": f"Redraft {n[key]} as {rewrite}" + (f" ({note})" if note else "")
                              + f" on {kind} {num}."}}


# ---- the terminal ------------------------------------------------------------------------------
def main():
    global busy
    log("started", " ".join(sys.argv[3:]), os.getcwd())
    trusting = None
    while True:
        ctl = load("agent-control.json", {})
        if bool(ctl.get("trust_prompt")) != trusting:
            trusting = bool(ctl.get("trust_prompt"))
            trust() if trusting else box()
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
        if ctl.get("exit_on_message"):
            log("exit_on_message: quitting")
            os._exit(3)
        busy = True
        show(f"> {text[:100]}")
        if ctl.get("delay_ms"):
            time.sleep(ctl["delay_ms"] / 1000)
        try:
            if "desk.brief" in text:
                brief = desk("desk.brief")
                log("brief", brief.get("bytes"))
            look()
            # decisions that came in during the turn: carry them out before going idle
            st = desk("desk.state")
            if any(c.get("state") == "decided" for c in st.get("cards") or []):
                carry([], st.get("cards") or [])
        except Exception as e:  # a broken script must still finish the turn
            log("error", type(e).__name__, e)
        box()


if __name__ == "__main__":
    main()
