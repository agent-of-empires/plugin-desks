"""The Review desk's store from before the one card kind, in today's shape, at load: each review
card (pr, stale, issue, merge, fork CI), whose fields sat on the item, becomes a core item with
its open card (the orchestrator's body, the drafted text under a fold, the old buttons as plain
buttons) or its record; job items and the rest go through the core's conversion."""
from desk_core import convert

VERDICT = {"approve": "Approve", "approve_over": "Approve", "request_changes": "Request changes",
           "comment": "Comment", "decline": "Decline", "dismiss_stale": "Dismiss the stale review"}
BUTTONS = {"stale": ["Post nudge", "Post note and close the PR"], "issue": ["Post reply", "Close as not planned"],
           "merge": ["Merge", "Set aside"], "ci": ["Approve the runs"]}
STAGE = {"pr": "review", "stale": "stale", "issue": "issue", "merge": "merge", "ci": "fork CI"}
LABEL = {"approve": "Approve", "request_changes": "Request changes", "comment": "Comment", "merge": "Merge",
         "merge_admin": "Admin merge", "send_back": "Send back", "stale_nudge": "Post nudge",
         "stale_close": "Post note and close", "issue_reply": "Post reply", "issue_close": "Close as not planned",
         "issue_ready": "Mark ready for an agent", "ci_approve": "Approve the runs", "dismiss_stale": "Dismiss",
         "set_aside": "Set aside", "post_decline": "Decline"}
KEEP = ("key", "title", "url", "repo", "num", "author", "state", "result", "createdAt", "updatedAt", "session",
        "about", "origin", "originUrl", "now", "updates", "lastUpdate", "history", "note", "setAsideAt")


def label(action):
    return LABEL.get(action) or str(action or "").replace("_", " ").capitalize()


def review_item(it, view, events, notes):
    kind = it.get("kind")
    v = view.get(it["key"]) or {}
    shown = []
    if kind in ("pr", "stale", "issue") and it.get("body"):
        shown.append(("The drafted text, as it would post", it["body"]))
    if kind == "pr" and it.get("inline"):
        shown.append((f"Inline comments ({len(it['inline'])})", "\n".join(
            f"- {x.get('path')}:{x.get('line')}: {x.get('text')}" for x in it["inline"] if isinstance(x, dict))))
    if kind == "merge" and (it.get("admin") or {}).get("why"):
        shown.append(("The admin merge's reason", it["admin"]["why"]))
    n = len(it.get("qa") or []) + 1
    card = {"kind": kind, "n": n, "asOf": it.get("asOf") or it.get("updatedAt"),
            "body": v.get("body") or it.get("what") or "", **({"session": it["session"]} if it.get("session") else {})}
    rec = v.get("rec") or it.get("rec")
    buttons = ([VERDICT.get(rec, "Comment"), "Send back"] if kind == "pr" else BUTTONS.get(kind, []))
    history = []
    for i, h in enumerate(it.get("qa") or [], 1):
        done = h.get("done") or {}
        history.append({"kind": kind, "n": i, "action": done.get("action") or "send_back",
                        "label": label(done.get("action") or "send_back"), "note": h.get("q") or "",
                        "result": h.get("a") or "", "at": h.get("at")})
    d = it.get("decision") or {}
    state = {"closed": "done", "with_reviewer": "active"}.get(it.get("state"), it.get("state") or "active")
    out = {k: it[k] for k in KEEP if it.get(k) not in (None, "", [], {})}
    out.update({"stage": STAGE.get(kind, "review"), "state": state, "history": [*(it.get("history") or []), *history],
                "note": v.get("note") or it.get("note") or ""})
    if it.get("author") and not out.get("origin"):
        out["origin"] = f"{'Filed' if kind == 'issue' else 'Opened'} by @{it['author']}"
        if it.get("url"):
            out["originUrl"] = it["url"]
    if not out.get("about") and it.get("what"):
        out["about"] = it["what"]
    if state in ("done", "dropped"):
        out["closedAt"] = it.get("itemClosedAt") or it.get("doneAt") or it.get("updatedAt")
        if d.get("action"):  # the last card, as its record
            lines = [e.get("line") for e in d.get("effects") or [] if e.get("line")]
            out["history"].append({"kind": kind, "n": n, "action": d["action"], "label": label(d["action"]),
                                   "note": d.get("note") or "", "result": "; ".join(lines) or it.get("result") or "",
                                   "at": d.get("at")})
        return convert.item(out, events, card={}, notes=notes)
    if d.get("action") and state in ("decided", "working"):
        out["decision"] = {**d, "label": label(d["action"])}
    return convert.item(out, events, card=card, buttons=buttons, extra=shown, notes=notes)


def store(data):
    view = ((data.get("orch") or {}).get("view") or {}).get("cards") or {}

    def item(it, events, notes):
        if it.get("job") or it.get("kind") not in STAGE:
            return convert.item(it, events, notes=notes)
        return review_item(it, view, events, notes)
    for sid, s in list((data.get("sessions") or {}).items()):
        if isinstance(s, dict):
            data["sessions"][sid] = {"session": sid, "key": s.get("key") or s.get("card"), "role": s.get("role") or "review",
                                     "title": s.get("title") or s.get("sessionTitle") or "", "created": s.get("created"),
                                     "state": "running", "files": s.get("files") or {},
                                     **{k: s[k] for k in ("sandbox", "tool", "profile", "lastStatus", "adopted") if s.get(k)}}
    return convert.store(data, item)
