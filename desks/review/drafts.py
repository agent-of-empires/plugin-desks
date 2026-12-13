"""Check a review's result object and turn it into a card."""
import re

SEVERITIES = ("P1", "P2", "P3")


class DraftError(Exception):
    pass


def _s(v, limit=8000):
    return v.strip()[:limit] if isinstance(v, str) else ("" if v is None else str(v)[:limit])


def _findings(v):
    out = []
    for f in v if isinstance(v, list) else []:
        if isinstance(f, dict):
            sev = _s(f.get("sev")).upper()
            text = _s(f.get("text"), 2000)
            if text:
                out.append(f"{sev}: {text}" if sev in SEVERITIES else text)
        elif isinstance(f, str) and f.strip():
            out.append(f.strip()[:2000])
    return out


def _inline(v):
    out = []
    for c in v if isinstance(v, list) else []:
        if not isinstance(c, dict):
            continue
        try:
            line = int(c.get("line"))
        except (TypeError, ValueError):
            continue
        path, text = _s(c.get("path"), 400), _s(c.get("text"), 3000)
        if path and text and line > 0:
            out.append({"path": path, "line": line, "text": text})
    return out


def _stale(v):
    out = []
    for s in v if isinstance(v, list) else []:
        if not isinstance(s, dict) or not s.get("allFixed") or not _s(s.get("message")):
            continue
        try:
            rid = int(s.get("reviewId"))
        except (TypeError, ValueError):
            continue
        login = _s(s.get("login"), 100)
        if login:
            out.append({"login": login, "reviewId": rid, "head7": _s(s.get("head7"), 12),
                        "why": _s(s.get("why"), 600), "message": _s(s.get("message"), 3000)})
    return out


REC_PR = {"approve", "request_changes", "comment", "decline", "dismiss_stale"}
REC_ISSUE = {"issue_reply", "issue_ready", "issue_close", "issue_skip"}
VERDICTS = {"APPROVE", "REQUEST_CHANGES", "COMMENT"}


def full_head(v, heads=()):
    """The draft's head as a full sha: a 40-character one as is, or a shorter one (7 or more
    hex digits) that is the prefix of one and only one sha the desk knows for the PR (its head, its
    commits). Anything else is refused."""
    head = _s(v, 64).lower()
    if re.fullmatch(r"[0-9a-f]{40}", head):
        return head
    if not head:
        raise DraftError("draft has no head sha (the session did not say which commit it reviewed)")
    if not re.fullmatch(r"[0-9a-f]{7,39}", head):
        raise DraftError("draft head is not a 40-character sha")
    hits = {h.lower() for h in heads if h and h.lower().startswith(head)}
    if len(hits) != 1:
        raise DraftError(f"draft head {head} is not a 40-character sha and "
                         f"{'matches several' if hits else 'matches none'} of the PR's known commits")
    return hits.pop()


def pr_card(obj, number, heads=()):
    if obj.get("kind") not in (None, "pr_review"):
        raise DraftError(f"expected a pr_review draft, got {obj.get('kind')!r}")
    if str(obj.get("pr", number)) != str(number):
        raise DraftError(f"draft is for PR {obj.get('pr')}, not {number}")
    head = full_head(obj.get("head"), heads)
    verdict = _s(obj.get("verdict")).upper()
    if verdict not in VERDICTS:
        raise DraftError(f"unknown verdict {verdict!r}")
    findings = _findings(obj.get("findings"))
    rec = _s(obj.get("rec")).lower()
    if rec not in REC_PR:
        rec = {"APPROVE": "approve", "REQUEST_CHANGES": "request_changes"}.get(verdict, "comment")
    fit = _s(obj.get("fit")).lower()
    return {
        "kind": "pr", "num": str(number), "head": head, "head7": head[:7], "verdict": verdict,
        "what": _s(obj.get("what"), 1200), "impact": _s(obj.get("impact"), 1500),
        "fit": fit if fit in ("fits", "questionable", "unwanted") else "questionable",
        "fitNote": _s(obj.get("fitNote"), 1500), "findings": findings,
        "levels": " ".join(f"{s}x{n}" for s in SEVERITIES
                           if (n := sum(f.startswith(s + ":") for f in findings))),
        "rec": rec, "recNote": _s(obj.get("recNote"), 1200), "body": _s(obj.get("body"), 6000),
        "inline": _inline(obj.get("inline")), "stale": _stale(obj.get("stale")),
        "draftVerdict": verdict,
    }


def stale_card(obj, number, heads=()):
    if obj.get("kind") != "stale":
        raise DraftError(f"expected a stale draft, got {obj.get('kind')!r}")
    if str(obj.get("pr", number)) != str(number):
        raise DraftError(f"draft is for PR {obj.get('pr')}, not {number}")
    head = full_head(obj.get("head"), heads)
    stage = _s(obj.get("stage")).lower()
    if stage not in ("nudge", "close"):
        raise DraftError(f"unknown stage {stage!r}")
    body = _s(obj.get("body"), 6000)
    if not body:
        raise DraftError("stale draft body is empty")
    return {
        "kind": "stale", "num": str(number), "head": head, "head7": head[:7], "stage": stage,
        "what": _s(obj.get("what"), 1200), "waitingSince": _s(obj.get("waitingSince"), 40),
        "stageNote": _s(obj.get("stageNote"), 600), "recNote": _s(obj.get("recNote"), 1200),
        "rec": "stale_close" if stage == "close" else "stale_nudge", "body": body, "findings": [],
    }


def pr_draft(obj, number, heads=()):
    """A PR look's draft: a review card, or a stale card when the look drafted a nudge. heads:
    the full shas a short draft head may stand for."""
    return stale_card(obj, number, heads) if obj.get("kind") == "stale" else pr_card(obj, number, heads)


def issue_card(obj, number):
    if obj.get("kind") not in (None, "issue_triage"):
        raise DraftError(f"expected an issue_triage draft, got {obj.get('kind')!r}")
    if str(obj.get("issue", number)) != str(number):
        raise DraftError(f"draft is for issue {obj.get('issue')}, not {number}")
    decision = _s(obj.get("decision")).upper()
    rec = _s(obj.get("rec")).lower()
    if rec not in REC_ISSUE:
        rec = {"REPLY": "issue_reply", "READY_FOR_AGENT": "issue_ready", "CLOSE": "issue_close",
               "NO_REPLY": "issue_skip"}.get(decision)
        if not rec:
            raise DraftError(f"unknown decision {decision!r}")
    body = _s(obj.get("body"), 6000)
    if rec != "issue_skip" and not body:
        raise DraftError("reply draft is empty")
    return {
        "kind": "issue", "num": str(number), "asOf": _s(obj.get("asOf"), 40),
        "type": _s(obj.get("type"), 40), "what": _s(obj.get("what"), 1500),
        "checked": _s(obj.get("checked"), 1500), "findings": _findings(obj.get("findings")),
        "related": _s(obj.get("related"), 1000), "fit": _s(obj.get("fit"), 20),
        "fitNote": _s(obj.get("fitNote"), 1500), "options": _s(obj.get("options"), 2000),
        "rec": rec, "recNote": _s(obj.get("recNote"), 1200), "body": body,
    }


def followup(obj, rewrite=None):
    """The reviewer's answer to a send back: {answer, body, inline, rec, recNote, verdict}, any of
    them, at least an answer or a body. A rewrite needs the body written for it."""
    if obj.get("kind") not in (None, "answer", "pr_review", "stale", "issue_triage"):
        raise DraftError(f"expected an answer, got {obj.get('kind')!r}")
    out = {}
    if _s(obj.get("answer"), 3000):
        out["answer"] = _s(obj.get("answer"), 3000)
    if _s(obj.get("body"), 8000):
        out["body"] = _s(obj.get("body"), 8000)
    if rewrite and "body" not in out:
        raise DraftError(f"the rewrite as {rewrite} has no body")
    if not out:
        raise DraftError("answer and body are both empty")
    if "inline" in obj:
        out["inline"] = _inline(obj.get("inline"))
    for k in ("rec", "recNote"):
        if obj.get(k):
            out[k] = _s(obj.get(k), 1200)
    verdict = _s(obj.get("verdict")).upper()
    if verdict in VERDICTS:
        out["verdict"] = verdict
    return out


HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")


def diff_lines(patch):
    """The new-side line numbers a review comment can sit on in one file's unified diff (added
    and context lines of its hunks): GitHub refuses an inline comment on any other line."""
    out, line = set(), None
    for raw in (patch or "").split("\n"):
        m = HUNK.match(raw)
        if m:
            line = int(m.group(1))
            continue
        if line is None or raw.startswith("\\"):
            continue
        if raw.startswith("-"):
            continue
        out.add(line)
        line += 1
    return out
