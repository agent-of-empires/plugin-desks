"""How a review card reads on the shared page, worked out here so the page needs no review code:
its group (Needs you, In progress, Done and set aside), its status line, the buttons it offers
now, the recommended one, the checklist (stale reviews to dismiss, fork runs to approve) with what
is ticked at first, the texts a click posts, related items (its stack) and its history.

Every word here is the desk's frame (button labels, state names); what a card says about its item
is the orchestrator's body and the review's draft, shown verbatim."""
import re

LABEL = {
    "approve": "Approve", "approve_over": "Approve", "request_changes": "Request changes", "comment": "Comment",
    "post_decline": "Post the decline", "dismiss_stale": "Dismiss the stale review", "issue_reply": "Post reply",
    "issue_ready": "Post reply, mark ready for an agent", "issue_close": "Post reply, close as not planned",
    "merge": "Merge", "approve_queue": "Approve and queue", "merge_admin": "Admin merge", "stale_nudge": "Post nudge",
    "stale_close": "Post note and close the PR", "ci_approve": "Approve CI runs", "send_back": "Send back with note",
    "set_aside": "Set aside", "bring_back": "Bring back", "review_again": "Review again", "undo": "Undo",
}
# "Rewrite as change request": Send back's other verdicts for a pull request review
AS = {"approve": "approval", "request_changes": "change request", "comment": "comment", "decline": "decline"}
TONE = {"review_again": "go", "bring_back": "go", "approve": "go", "approve_over": "go", "approve_queue": "go",
        "dismiss_stale": "go", "merge": "go", "ci_approve": "go", "request_changes": "stop", "merge_admin": "stop",
        "issue_close": "stop", "stale_close": "stop"}
REVIEWS = ("approve", "approve_over", "request_changes", "comment")
VERDICT = {"APPROVE": "approve", "REQUEST_CHANGES": "request_changes", "COMMENT": "comment"}
REVIEWED = ("pr", "issue", "stale")
BUSY = ("decided", "working", "with_reviewer")
# "Read #58's workflow change before ticking it": the orchestrator wants a read first
READ_FIRST = re.compile(r"\bread\b[^.]*\b(first|before)\b", re.I)
WAIT_LABEL = {"again": "Waiting for a new review", "commits": "New commits since the draft",
              "author": "Waiting on the author", "ci": "Waiting on CI", "review": "Waiting on other reviewers",
              "other": "Waiting"}


def names(xs):
    xs = list(xs)
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1] if xs else ""


def own_verdict(c):
    """The verdict a PR card's draft was written as: the one it was rewritten as, else the review's."""
    return c.get("draftFor") or VERDICT.get(c.get("verdict") or "") or ""


def section_of(c):
    """Where the orchestrator put a card: the maintainer's Bring back (pinned) wins; an unplaced
    card needs him, unless its PR moved since the draft ("": it waits for a new review)."""
    if c.get("pinned"):
        return "needs_you"
    return c.get("section") or ("" if c.get("headMoved") else "needs_you")


def reviewed(c):
    return c.get("kind") in REVIEWED


def unusable(c):
    """Its draft can't be posted: new commits (or a new comment), or none came back."""
    return reviewed(c) and (bool(c.get("headMoved")) or ((c.get("state") or "open") == "failed" and bool(c.get("noDraft"))))


def new_review_due(c):
    return (c.get("again") or {}).get("state") != "running"


def renewing(c):
    """No usable draft, and its new review is on its way: nothing for the maintainer to do."""
    return unusable(c) and (c.get("state") or "open") in ("open", "failed") and \
        (not new_review_due(c) or (c.get("again") or {}).get("state") == "asked")


def parked(c):
    """Only Bring back acts on it: set aside, waiting on others, or closed with its session."""
    st = c.get("state") or "open"
    if st in ("set_aside", "closed"):
        return True
    if st not in ("open", "failed"):
        return False
    sec = section_of(c)
    return sec == "set_aside" or (sec == "waiting" and not unusable(c))


def group_of(c):
    """Needs you: only cards whose next step is his click. In progress: what moves without him.
    Done and set aside: decided, parked, or with its review session closed."""
    st = c.get("state") or "open"
    if st in ("done", "set_aside"):
        return "done"
    if st == "closed":
        return "wait" if (c.get("closed") or {}).get("revive") == "asked" else "done"
    if st in BUSY:
        return "wait"
    sec = section_of(c)
    if sec == "set_aside":
        return "done"
    if renewing(c) or sec in ("waiting", ""):
        return "wait"
    return "need"


def wait_reason(c):
    if renewing(c):
        return "again"
    if c.get("headMoved"):
        return "commits"
    if c.get("waitOn") == "author":
        return "author"
    if (c.get("checks") or {}).get("state") in ("pending", "failing"):
        return "ci"
    if c.get("waitOn") == "review":
        return "review"
    return "other"


def decide_of(c):
    """The card's decide buttons, the recommended first: each posts what the card shows."""
    rec = c.get("rec") or ""
    first = lambda l: [rec, *[x for x in l if x != rec]] if rec in l else l
    kind = c.get("kind")
    if kind == "ci":
        return ["ci_approve"]
    if kind == "merge":
        admin = ["merge_admin"] if "merge_admin" in (c.get("offer") or []) and (c.get("admin") or {}).get("why") else []
        return first([*([] if c.get("ready") is False else ["merge"]), *admin])
    if kind == "stale":
        return first(["stale_nudge", "stale_close"])
    if kind == "issue":
        return [] if rec == "issue_skip" else first(["issue_reply", "issue_ready", "issue_close"])
    if c.get("noDraft"):
        return []
    if c.get("dismissOnly"):
        return ["dismiss_stale"]
    own = own_verdict(c)
    if own == "decline":
        return ["post_decline"]
    if not own:
        return []
    if own == "approve" and c.get("blocked"):
        return ["approve_over"]
    return ["approve", "approve_queue"] if own == "approve" and "approve_queue" in (c.get("offer") or []) else [own]


def rewrites_of(c):
    """Send back's "Rewrite as" verdicts: a PR review's other verdicts, the review's recommendation first."""
    if c.get("kind") != "pr" or c.get("dismissOnly") or c.get("noDraft"):
        return []
    rest = [v for v in AS if v != own_verdict(c)]
    return [c["rec"], *[v for v in rest if v != c["rec"]]] if c.get("rec") in rest else rest


def offers(c):
    """Every button the card offers now, as (action, variant or None)."""
    st = c.get("state") or "open"
    if st in ("decided", "working", "done"):
        return []
    if st == "closed":
        return [] if (c.get("closed") or {}).get("revive") == "asked" else ["bring_back"]
    if parked(c):
        return ["bring_back"]
    if st == "with_reviewer":
        return ["set_aside"]
    if reviewed(c) and unusable(c):
        return [*(["review_again"] if new_review_due(c) else []), "set_aside"]
    out = decide_of(c)
    if c.get("kind") == "pr" and c.get("stale") and not c.get("dismissOnly"):
        out.append("dismiss_stale")
    if reviewed(c):
        out += ["send_back", "review_again"]
    return out + ["set_aside"]


def primary_of(c):
    """The filled button, or None when nothing is recommended to press."""
    st = c.get("state") or "open"
    if parked(c):
        return None if (c.get("closed") or {}).get("revive") == "asked" else "bring_back"
    if st not in ("open", "failed"):
        return None
    if reviewed(c) and unusable(c):
        return "review_again" if new_review_due(c) else None
    if c.get("kind") == "ci" and READ_FIRST.search(f"{c.get('note') or ''} {c.get('recNote') or ''}"):
        return None
    d = decide_of(c)
    return d[0] if d else "set_aside" if c.get("rec") == "issue_skip" else None


def ticks_of(c):
    """The checklist and what is ticked at first: on a PR card its stale reviews (all of them when
    the recommendation dismisses); on the fork CI card its PRs (each one touching no risky path)."""
    if c.get("kind") == "pr" and c.get("stale"):
        on = bool(c.get("dismissOnly")) or c.get("rec") in ("approve", "dismiss_stale")
        return [{"id": s["login"], "name": s["login"], "label": f"Dismiss {s['login']}'s stale review", "on": on,
                 **({"text": s["message"]} if s.get("message") else {})} for s in c["stale"] if s.get("login")]
    if c.get("kind") == "ci":
        out = []
        for i in c.get("items") or []:
            if not i.get("num"):
                continue
            words = " · ".join(x for x in (i.get("author"), (i.get("head") or "")[:7],
                                           *(["first-time contributor"] if i.get("first") else []),
                                           *([f"touches {', '.join(i['risk'])}"] if i.get("risk") else [])) if x)
            out.append({"id": str(i["num"]), "name": f"#{i['num']}", "label": f"#{i['num']} {i.get('title') or ''}".strip(),
                        "on": not i.get("risk"), **({"url": i["url"]} if str(i.get("url") or "").startswith("https://") else {}),
                        **({"text": words} if words else {})})
        return out
    return []


def shown_of(c):
    """The texts a click posts, verbatim: the review's body and inline comments, a decline, an
    issue reply or a nudge."""
    kind = c.get("kind")
    out = {}
    if kind in REVIEWED and c.get("body"):
        out["draft"] = c["body"]
    if kind == "pr" and c.get("inline"):
        out["inline"] = [{"path": x.get("path"), "line": x.get("line"), "text": x.get("text")} for x in c["inline"]]
    if kind == "pr" and c.get("declineDraft"):
        out["decline"] = c["declineDraft"]
    if kind == "merge" and (c.get("admin") or {}).get("why"):
        out["adminWhy"] = c["admin"]["why"]
        out["adminBypasses"] = c["admin"].get("bypasses") or ""
    return out


def related_of(c):
    """The PR's stack: the PR it is stacked on, the ones on top of it, its base branch."""
    s = c.get("stack") or {}
    repo = c.get("repo") or ""
    ref = lambda n: {"num": n, "key": f"{repo}#{n}", "url": f"https://github.com/{repo}/pull/{n}"}
    out = []
    if s.get("on"):
        out.append({"label": "Stacked on", "items": [ref(s["on"])]})
    if s.get("next"):
        out.append({"label": "Next in the stack", "items": [ref(n) for n in s["next"]]})
    if s.get("base"):
        out.append({"label": "Base", "text": s["base"]})
    return out


def did(d):
    """What a decision did, in the page's words."""
    d = d or {}
    picks, dismiss = d.get("picks") or [], d.get("dismiss") or []
    a = d.get("action") or ""
    if a == "ci_approve":
        return "Approve CI runs for " + names([f"#{n}" for n in picks])
    if a == "dismiss_stale":
        return "Dismiss the stale review" + ("s" if len(dismiss) > 1 else "") + " from " + names(dismiss)
    if a == "send_back":
        return f"Rewrite as {AS.get(d['rewrite'], d['rewrite'])}" if d.get("rewrite") else "Send back"
    return LABEL.get(a, a) + (f", and dismiss the stale review{'s' if len(dismiss) > 1 else ''} from {names(dismiss)}"
                              if dismiss else "")


def status_of(c, note=""):
    """The card's state line, with a result, a refusal or the orchestrator's note verbatim; None
    for an open card with nothing to say beyond it."""
    st = c.get("state") or "open"
    result = c.get("result") or None
    kind = c.get("kind")
    if st == "closed":
        return {"tone": "info", "title": "Bringing back" if (c.get("closed") or {}).get("revive") == "asked"
                else "Session closed"}
    if st == "decided":
        return {"tone": "info", "title": "Queued"}
    if st == "working":
        return {"tone": "info", "title": "Working"}
    if st == "with_reviewer":
        return {"tone": "info", "title": "With the reviewer"}
    if st == "done":
        return {"tone": "info", "title": "Done", **({"text": result} if result else {})}
    if st == "set_aside":
        return {"tone": "info", "title": "Set aside"}
    if c.get("headMoved") and kind not in ("merge", "ci"):
        if kind == "issue":
            return {"tone": "warn", "title": "New comment since the draft", **({"text": result} if result else {})}
        return {"tone": "warn", "title": "New commits since the draft",
                **({"text": f"{c.get('head7') or '?'} → {c['movedTo']}"} if c.get("movedTo") else {})}
    if st == "failed":
        return {"tone": "err", "title": "No usable draft" if c.get("noDraft") else "Failed", **({"text": result} if result else {})}
    sec = section_of(c)
    if sec == "set_aside":
        return {"tone": "info", "title": "Set aside", **({"text": note} if note else {})}
    if sec == "waiting":
        return {"tone": "info", "title": WAIT_LABEL[wait_reason(c)], **({"text": note} if note else {})}
    if c.get("back"):
        return {"tone": "info", "title": f"Back from the reviewer: {c['back']['kind']}"}
    return None


KIND = {"pr": "PR", "merge": "Merge", "issue": "Issue", "stale": "Stale", "ci": "CI"}
DONE = {"approve": "approved", "approve_over": "approved", "approve_queue": "approved, queued",
        "merge_admin": "admin merged", "request_changes": "changes asked", "comment": "commented",
        "post_decline": "declined", "dismiss_stale": "dismissed", "merge": "merged", "ci_approve": "CI approved",
        "issue_reply": "replied", "issue_ready": "replied", "issue_close": "closed", "stale_nudge": "nudged",
        "stale_close": "closed"}
WAIT = {"author": "waiting on author", "ci": "waiting on CI", "review": "waiting on reviewers", "other": "waiting"}


def chip_of(c):
    """The one thing to know about a row in the list, in a word or two: {label, tone, spin?}."""
    st = c.get("state") or "open"
    if st == "done":
        return {"label": DONE.get((c.get("decision") or {}).get("action") or "", "decided"), "tone": "quiet"}
    if st == "set_aside":
        return {"label": "set aside", "tone": "quiet"}
    if st == "closed":
        return {"label": "bringing back", "tone": "warn", "spin": True} \
            if (c.get("closed") or {}).get("revive") == "asked" else {"label": "session closed", "tone": "quiet"}
    if st == "decided":
        return {"label": "queued", "tone": "warn"}
    if st == "working":
        return {"label": "working", "tone": "warn", "spin": True}
    if st == "with_reviewer":
        return {"label": "with reviewer", "tone": "warn", "spin": True}
    if section_of(c) == "set_aside":
        return {"label": "hidden", "tone": "quiet"}
    if renewing(c):
        return {"label": "new review", "tone": "warn", **({"spin": True} if (c.get("again") or {}).get("state") == "running" else {})}
    if c.get("sessionClosed"):
        return {"label": "session closed", "tone": "warn" if c.get("headMoved") else "err"}
    if c.get("headMoved"):
        return {"label": "new commits", "tone": "warn"}
    if st == "failed":
        return {"label": "no draft" if c.get("noDraft") else "post failed", "tone": "err"}
    if section_of(c) == "waiting":
        return {"label": WAIT.get(wait_reason(c), "waiting"), "tone": "plain"}
    if c.get("back"):
        return {"label": c["back"]["kind"], "tone": "warn"}
    return {"label": KIND.get(c.get("kind") or "pr", "PR"), "tone": "plain"}


def history_of(c):
    """The card's earlier rounds: the maintainer's notes and what came back, and what earlier
    cards in its place did."""
    out = []
    for h in c.get("qa") or []:
        done = h.get("done") or {}
        out.append({"kind": c.get("kind"), **({"action": done["action"], "label": LABEL.get(done["action"], "")}
                                               if done.get("action") else {}),
                    **({"note": h["q"]} if h.get("q") else {}), **({"result": h["a"]} if h.get("a") else {}),
                    **({"at": h["at"]} if h.get("at") else {})})
    return out
