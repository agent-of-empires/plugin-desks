#!/usr/bin/env python3
"""A stand-in Claude for the Review desk's orchestrator session in the e2e rig, on the Build
stand-in's terminal and helpers (fake_claude.py).

It follows the Review desk's rules with `aoe plugin call`, the fake gh and the aoe CLI. On a fresh
desk it saves the instructions and looks for work at once; it looks again at each "Desk refresh"
line. Looking for work: every open PR gets an item; a PR to review gets a review session started
with a real `aoe add` and attached (the fake writes the result.json the session would, from
<state>/review-drafts.json), a PR the fixture marks "merge" gets a merge card, the fork runs held
for approval get one card asking which to approve, and an issue labelled question gets a drafted
reply. Each review's result file (a session_file event) becomes a card: the verdict and what it
rests on, the draft under a fold as it will post, the verdict's button first, Comment and Change
it, with "session" set so the answer reaches the session. One with inline comments is shown with
"review" instead, each part to edit or skip. It stands in for the review session
too. The desk relays each answer and does not say who posts. This fake chooses, on a verdict
button, to re-check the PR's head, post the review itself with gh api (its text following the
reply) and write posted.json, whose link the desk reports on the card's record; the orchestrator
ends the item on that file. On Change it
the session redrafts its result.json, the next card. The orchestrator itself merges with gh pr
merge, approves the picked runs and posts the issue's reply, after the same re-check; each ends
its item, whose session is then purged.

  fake_review.py <state dir> <checkout> [claude's own arguments]

<state>/review-control.json: {"hold": true} reads no events (an answer stays Undo-able);
{"trust_prompt": true} shows Claude's folder-trust dialog until cleared. Everything it reads goes
to <state>/review-events.jsonl, every command to <state>/review-orchestrator.log.
"""
import json
import os
import re
import shlex

import fake_claude as fc
from fake_claude import desk, gh, load, log, record, run, this_one, write_json

fc.LOG, fc.EVENTS = "review-orchestrator.log", "review-events.jsonl"
CONTROL = "review-control.json"
MINE = "review-orch.json"  # what it keeps between turns: the items it made, their sessions and drafts
REPO = "acme/widgets"
LABEL = {"APPROVE": "Approve", "REQUEST_CHANGES": "Request changes", "COMMENT": "Comment"}
EVENT = {v: k for k, v in LABEL.items()}
INSTRUCTIONS = """\
Review desk instructions for the e2e rig.

## What needs me
- Repositories: acme/widgets
- Requests: every open PR; issues labelled question.

## Sessions
- Keep at most 12 review sessions at a time.
- Reviews build and test only what the diff touches.

## Asking first
- Post only what the maintainer approved on a card, as they approved it; with their reply, as their reply changes it.
- Post a review, a reply or a comment, merge, approve fork CI runs, close, or push to anyone's branch only after their answer on a card.
- Before posting, check the PR's head and state; if the head moved since the card, review again and ask again.

## Posting style
- Short, the verdict first.
"""


def mine():
    m = load(MINE)
    for k in ("prs", "items", "sessions"):
        m.setdefault(k, {})
    return m


def keep(m):
    write_json(os.path.join(fc.STATE, MINE), m)


def events():
    """The desk's events, unless held: then nothing is read, even mid-turn, so an answer that comes
    in while a turn is still going stays Undo-able too."""
    if load(CONTROL).get("hold"):
        log("hold: no events read this turn")
        return {}
    return fc.read_events("review.events")


# ---- one turn ---------------------------------------------------------------------------
def turn(text):
    if load(CONTROL).get("hold"):
        log("hold: no events read this turn")
        return
    if text.startswith("This one:"):
        this_one("review", text)
    if "review.brief" in text:
        desk("review.brief")
    st = desk("review.state")
    if st.get("setup"):
        desk("review.instructions.put", {"text": INSTRUCTIONS, "why": "Set up with the maintainer"})
        look()
    elif text.startswith("Desk refresh"):
        look()
    for _ in range(3):  # what came in during the turn too, before going idle
        out = events()
        if not (out.get("events") or out.get("answers")):
            return
        handle(out)


def handle(out):
    for ev in out.get("events") or []:
        record("event", ev)
        if ev.get("type") == "purge":
            run(shlex.split(ev["run"]))
            desk("review.session.forget", {"session": ev["session"]})
        elif ev.get("type") == "relay_failed":
            desk("review.item.update", {"key": ev["key"], "card": ev["card"], "text": f"Your answer did not reach the session: {ev['why']}"})
        elif ev.get("type") == "session_file" and ev.get("file") == "result":
            reviewed(ev)
        elif ev.get("type") == "session_file" and ev.get("file") == "posted" and ev.get("posted"):
            posted(ev)
    for a in out.get("answers") or []:
        record("answer", a)
        carry(a)


# ---- looking for work -------------------------------------------------------------------
def look():
    """Every open PR, the held fork runs and the issues labelled question, each once."""
    m = mine()
    drafts = load("review-drafts.json")
    for pr in gh(f"repos/{REPO}/pulls?state=open") or []:
        n = str(pr["number"])
        kind = (drafts.get(n) or {}).get("kind", "review")
        if n in m["prs"] or kind == "ci":
            continue
        put = desk("review.item.put", {
            "title": pr["title"], "repo": REPO, "pr": pr["number"], "stage": "merge" if kind == "merge" else "review",
            "about": f"{pr['title']}: a contributor's PR to {REPO}.",
            "origin": {"text": f"Opened by @{pr['user']['login']}", "url": pr["html_url"]},
            "now": "Approved and green." if kind == "merge" else "A review session reads it."})
        if not put.get("ok"):
            continue
        key = put["key"]
        m["prs"][n] = key
        m["items"][key] = {"kind": kind, "pr": pr["number"], "head": pr["head"]["sha"]}
        keep(m)
        if kind == "merge":
            desk("review.card.put", {"key": key, "buttons": ["Merge", "Not yet"], "rec": "Merge",
                                     "body": f"PR #{n} is approved at `{pr['head']['sha'][:7]}` and CI passed. Merge it?"})
        else:
            start_review(m, key, pr, drafts[n])
    runs = (gh(f"repos/{REPO}/actions/runs?status=action_required") or {}).get("workflow_runs") or []
    if len(runs) >= 2 and "ci" not in m["prs"]:
        opts = [{"label": f"#{r['pull_requests'][0]['number']} run {r['id']}",
                 "description": "Touches .github/workflows." if r["id"] == 7001 else "Docs only."} for r in runs[:4]]
        put = desk("review.card.put", {"title": "Fork CI runs waiting", "repo": REPO, "stage": "fork CI",
                                       "about": "Workflow runs from forks wait for a maintainer's approval.",
                                       "origin": "The desk's refresh", "now": f"{len(runs)} runs held.",
                                       "questions": [{"header": "Fork CI", "question": "Approve which held runs?",
                                                      "options": opts, "multi": True}],
                                       "body": "Each run below is a fork PR's CI, held until you approve it."})
        if put.get("ok"):
            m["prs"]["ci"] = put["key"]
            m["items"][put["key"]] = {"kind": "ci"}
            keep(m)
    for iss in gh(f"repos/{REPO}/issues?state=open&labels=question") or []:
        n = f"i{iss['number']}"
        if n in m["prs"]:
            continue
        draft = f"Set its size to 100% and let the parent's layout drive it; issue {iss['number']} has the details."
        put = desk("review.card.put", {
            "title": iss["title"], "repo": REPO, "issue": iss["number"], "stage": "issue",
            "about": f"@{iss['user']['login']} asks how to do something the docs do not say.",
            "origin": {"text": f"Filed by @{iss['user']['login']}", "url": iss["html_url"]}, "now": "A reply is drafted.",
            "buttons": ["Post reply", "Close as not planned"], "rec": "Post reply",
            "body": f"A question, answered by the docs' layout section. Post this reply?\n\n"
                    f"<details><summary>The reply, as it will post</summary>\n\n{draft}\n\n</details>"})
        if put.get("ok"):
            m["prs"][n] = put["key"]
            m["items"][put["key"]] = {"kind": "issue", "issue": iss["number"], "draft": draft}
            keep(m)


def start_review(m, key, pr, draft):
    """The review session for real: its own `aoe add` from the plan's suggestion with a harness
    chosen, attached; then the result.json the session writes."""
    plan = desk("review.session.plan", {"key": key, "role": "review", "brief": "The diff and CI; post nothing."})
    if not plan.get("ok"):
        desk("review.item.update", {"key": key, "text": f"Not started: {plan.get('error')}"})
        return
    add = shlex.split(plan["plan"]["suggestion"]["aoe add"]) + ["--tool", "claude"]
    code, out, err = run(add, 180)
    found = re.search(r"\bID:\s*([A-Za-z0-9_-]+)", out + err)
    if code or not found:
        desk("review.item.update", {"key": key, "text": f"aoe add failed: {(err or out).strip()[:200]}"})
        return
    sid = found.group(1)
    at = desk("review.session.attach", {**plan["plan"]["attach"], "session": sid, "tool": "claude", "sandbox": "-s" in add})
    if not at.get("ok"):
        desk("review.item.update", {"key": key, "text": f"attach failed: {at.get('error')}"})
        return
    m["items"][key].update({"session": sid, "result": at["results"]["result"], "redrafts": 0})
    keep(m)
    desk("review.item.put", {"key": key, "now": f"{sid} is reviewing it."})
    write_json(at["results"]["result"], {k: v for k, v in draft.items() if k != "kind"})


def reviewed(ev):
    """A review's result.json, new or rewritten: the card for it."""
    m = mine()
    it = m["items"].get(ev.get("key") or "")
    if not it or it.get("session") != ev.get("session"):
        return
    with open(ev["path"]) as f:
        res = json.load(f)
    rec = LABEL.get(res.get("verdict"), "Comment")
    buttons = [rec] + (["Comment"] if rec != "Comment" else []) + ["Change it"]
    if res.get("inline"):  # shown to edit or skip, each part on its own
        desk("review.card.put", {"key": ev["key"], "session": ev["session"], "stage": "review", "review": True,
                                 "buttons": [rec, "Comment", "Hold"], "rec": rec, "body": f"**{rec}.** {res['summary']}"})
        return
    found = "".join(f"\n- {x['sev']}: {x['text']}" for x in res.get("findings") or [])
    desk("review.card.put", {"key": ev["key"], "session": ev["session"], "stage": "review", "buttons": buttons, "rec": rec,
                             "body": f"**{rec}** at `{res['head'][:7]}`. {res['summary']}{found}\n\n"
                                     f"<details><summary>The review, as it will post</summary>\n\n{res['draft']}\n\n</details>"})


# ---- answers: re-check, carry out with gh, report ---------------------------------------
def carry(a):
    key, n = a["key"], a["card"]
    m = mine()
    it = m["items"].get(key) or {}
    picks = [p for x in a.get("answers") or [] for p in x.get("picks") or []]
    what = a.get("button") or ""
    note = (a.get("text") or "").strip()
    kind = it.get("kind")
    if kind == "ci":
        return approve_runs(key, n, picks)
    if kind == "issue":
        return reply(key, n, it, what)
    if kind == "merge":
        return merge(key, n, it, what)
    if what == "Change it" or (not what and note):
        return redraft(m, key, n, it, note, a)
    if what in EVENT:
        return session_posts(key, n, it, what, note, a)
    desk("review.item.update", {"key": key, "card": n, "text": f"Left as it is ({what or 'no button'})."})


def report_end(key, n, text, why):
    if text:
        desk("review.item.update", {"key": key, "card": n, "text": text})
    end = desk("review.item.end", {"key": key, "as": "done", "why": why})
    if end.get("ok"):
        handle(events())  # its purge event


def session_posts(key, n, it, what, note, a):
    """This fake, standing in for the review session: re-check the head the card showed, post the
    review as approved with the reply, and write posted.json. The relay did not tell it to."""
    with open(it["result"]) as f:
        res = json.load(f)
    folder = os.path.dirname(it["result"])
    pr = gh(f"repos/{REPO}/pulls/{it['pr']}") or {}
    if pr.get("state") != "open" or (pr.get("head") or {}).get("sha") != res["head"]:
        write_json(os.path.join(folder, "question.json"), {"questions": [{"header": "Head moved", "question": "The PR moved since the card; review it again?",
                                                                           "options": [{"label": "Review again"}, {"label": "Leave it"}]}]})
        return
    left = {e["i"]: None if e.get("skip") else e["body"] for e in a.get("replies") or []}
    notes = [{"path": c["path"], "line": c["line"], "body": left.get(i, c["text"])} for i, c in enumerate(res["inline"], 1)]
    notes = [c for c in notes if c["body"]]
    body = (left.get(0, res["draft"]) or "") + (f"\n\nAdjusted to your reply: {note}" if note else "")
    out = gh("-X", "POST", f"repos/{REPO}/pulls/{it['pr']}/reviews",
             body={"event": EVENT[what], "body": body, "commit_id": res["head"], **({"comments": notes} if notes else {})})
    if not out:
        desk("review.item.update", {"key": key, "card": n, "text": "GitHub refused the session's review; nothing posted."})
        return
    adj = ", adjusted to your reply" if note else ""
    write_json(os.path.join(folder, "posted.json"), {"posted": [{"what": f"PR #{it['pr']} {what.lower()} review{adj}", "url": out["html_url"]}]})


def posted(ev):
    """The session posted what the answer approved (the desk put its link on the card's record):
    the item is done."""
    it = mine()["items"].get(ev.get("key") or "")
    if it and it.get("session") == ev.get("session"):
        report_end(ev["key"], None, None, "Posted " + "; ".join(x["what"] for x in ev["posted"]))


def redraft(m, key, n, it, note, a):
    """Change it: the desk wrote the answer into the session's folder; the session redrafts and
    rewrites its result.json, which comes back as the next card."""
    it["redrafts"] = it.get("redrafts", 0) + 1
    keep(m)
    desk("review.item.update", {"key": key, "card": n, "text": "Sent your reply to the review session; it is redrafting."})
    with open(it["result"]) as f:
        res = json.load(f)
    res.update({"verdict": "COMMENT", "draft": f"Redraft {it['redrafts']} as comment: {note or 'as asked'}\n\n{res['draft']}"})
    write_json(it["result"], res)


def merge(key, n, it, what):
    if what != "Merge":
        desk("review.item.update", {"key": key, "card": n, "text": "Not merged; asking again when it changes."})
        return
    pr = gh(f"repos/{REPO}/pulls/{it['pr']}") or {}
    if pr.get("state") != "open" or (pr.get("head") or {}).get("sha") != it["head"]:
        desk("review.item.update", {"key": key, "card": n, "text": "The PR moved since the card; asking again."})
        return
    code, out, err = run(["gh", "pr", "merge", str(it["pr"]), "-R", REPO, "--squash", "--match-head-commit", it["head"]], 60)
    if code:
        desk("review.item.update", {"key": key, "card": n, "text": f"The merge failed: {(err or out).strip()[:200]}"})
        return
    report_end(key, n, f"Merged PR #{it['pr']} at {it['head'][:7]}.", f"Merged PR #{it['pr']}")


def approve_runs(key, n, picks):
    ids = [int(x.rsplit(" ", 1)[1]) for x in picks if re.fullmatch(r"#\d+ run \d+", x)]
    done = [i for i in ids if gh("-X", "POST", f"repos/{REPO}/actions/runs/{i}/approve", body={}) is not None]
    report_end(key, n, f"Approved {len(done)} run{'s' * (len(done) != 1)}: {', '.join(map(str, done)) or 'none'}.",
               f"Approved {len(done)} fork run{'s' * (len(done) != 1)}")


def reply(key, n, it, what):
    if what != "Post reply":
        desk("review.item.update", {"key": key, "card": n, "text": f"Left open ({what or 'no button'})."})
        return
    out = gh("-X", "POST", f"repos/{REPO}/issues/{it['issue']}/comments", body={"body": it["draft"]})
    if out is None:
        desk("review.item.update", {"key": key, "card": n, "text": "GitHub refused the reply."})
        return
    report_end(key, n, f"Posted the reply on #{it['issue']}.", f"Replied on #{it['issue']}")


if __name__ == "__main__":
    fc.main(turn, CONTROL)
