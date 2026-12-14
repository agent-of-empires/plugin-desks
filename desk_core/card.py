"""The one card kind (docs/framework.md "Cards"): written whole by the orchestrator, a body
(Markdown and the page's HTML), and any questions (a form as Claude Code's AskUserQuestion asks:
1 to 4, each pick-one or pick-several, every one with an Other answer) or plain buttons it names,
or neither; the page always adds a reply box. Code checks the shape only and attaches no meaning
to any option or button: an answer goes to the orchestrator as it was given."""
import json
import re

from .errors import CommandError

BODY_MAX = 2000  # characters of the stored body
QUESTIONS, OPTIONS, BUTTONS = (1, 4), (2, 4), (1, 4)
HEADER_MAX, TEXT_MAX, LABEL_MAX, DESC_MAX, BUTTON_MAX = 12, 300, 60, 200, 40
REPLY_MAX = 4000  # the maintainer's own words on an answer
MEDIA_PICK = 4
# a session's drafted replies on one card (replies.json): how many, each one's text, all of them
REPLIES_MAX, REPLY_BODY_MAX, REPLIES_TOTAL = 30, 4000, 24000
OTHER = "Other"


def one_line(v, n, what):
    s = " ".join(str(v or "").split())
    if len(s) > n:
        raise CommandError(f"{what}: at most {n} characters ({len(s)} sent)")
    return s


def questions(qs):
    """[{header, question, options: [{label, description?}], rec?: a label, multi?}] as the card keeps them."""
    lo, hi = QUESTIONS
    if not isinstance(qs, list) or not lo <= len(qs) <= hi:
        raise CommandError(f'questions: {lo} to {hi} of {{"header", "question", "options": [{{"label", "description"}}, '
                           '2 to 4], "rec"?, "multi"?}')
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
        if not isinstance(opts, list) or not OPTIONS[0] <= len(opts) <= OPTIONS[1]:
            raise CommandError(f'questions[{i}].options: 2 to 4 of {{"label", "description"}}; every question also '
                               f"takes an {OTHER} answer of its own")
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


def buttons(bs, rec):
    """Plain buttons: 1 to 4 labels, "rec" the one recommended (shown first and filled)."""
    if not isinstance(bs, list) or not BUTTONS[0] <= len(bs) <= BUTTONS[1]:
        raise CommandError('buttons: 1 to 4 labels, such as ["Done", "Can\'t do it"]')
    out = []
    for i, b in enumerate(bs, 1):
        lab = one_line(b.get("label") if isinstance(b, dict) else b, BUTTON_MAX, f"buttons[{i}]")
        if not lab or lab.lower() in {x["label"].lower() for x in out}:
            raise CommandError(f"buttons[{i}]: a short label of its own")
        out.append({"label": lab})
    if rec is not None:
        hit = next((b for b in out if b["label"].lower() == str(rec).strip().lower()), None)
        if not hit:
            raise CommandError(f"rec: one of the button labels ({', '.join(b['label'] for b in out)})")
        hit["rec"] = True
        out = [hit] + [b for b in out if b is not hit]
    return out


def media(folder, picks):
    """The session's pick: files it wrote in its artifact folder, each with a caption."""
    if not isinstance(picks, list):
        raise CommandError('media: a list of {"file", "caption"} from the session\'s own folder; [] for none')
    out, warnings = [], []
    for x in picks:
        f = str((x.get("file") if isinstance(x, dict) else x) or "").strip()
        if folder is None or not re.fullmatch(r"[A-Za-z0-9._/-]{1,200}", f) or ".." in f.split("/") \
                or not (folder / f).is_file():
            warnings.append(f"media: {f[:120]!r} is not a file in the session's folder; left out")
            continue
        cap = one_line(x.get("caption"), 200, "media caption") if isinstance(x, dict) else ""
        link = str(x.get("link") or "") if isinstance(x, dict) else ""
        if link and not re.fullmatch(r"https://[^\s]{1,300}", link):
            warnings.append(f"media: {link[:80]!r} is not an https link; left out")
            link = ""
        out.append({"file": f, **({"caption": cap} if cap else {}), **({"link": link} if link else {})})
    if len(out) > MEDIA_PICK:
        warnings.append(f"media: at most {MEDIA_PICK}; kept the first {MEDIA_PICK}")
        out = out[:MEDIA_PICK]
    return out, warnings


def shape(p):
    """The card's own fields from card.put's params; the caller adds n, at, session and media."""
    body = p.get("body")
    if body is not None and not isinstance(body, str):
        raise CommandError("body: Markdown and the page's HTML, as a string")
    body = (body or "").strip()
    if len(body) > BODY_MAX:
        raise CommandError(f"body: at most {BODY_MAX} characters ({len(body)} sent); put long evidence in the "
                           "session's files or on GitHub and link it")
    card = {"body": body}
    if p.get("questions") is not None and p.get("buttons") is not None:
        raise CommandError("send questions or buttons, not both: a form's Submit is its button")
    if p.get("questions") is not None:
        card["questions"] = questions(p["questions"])
        if p.get("rec") is not None:
            raise CommandError("rec: a form recommends an option per question (its \"rec\")")
    elif p.get("buttons") is not None:
        card["buttons"] = buttons(p["buttons"], p.get("rec"))
    elif p.get("rec") is not None:
        raise CommandError("rec: the label of one of the card's buttons")
    if not body and not card.get("questions") and not p.get("replies"):
        raise CommandError("body: what the maintainer is asked, or questions")
    return card


def _pos(v, what, i):
    try:
        n = int(str(v).lstrip("#"))
    except (TypeError, ValueError):
        n = 0
    if n <= 0:
        raise CommandError(f"replies[{i}].{what}: a number")
    return n


def replies(folder):
    """The session's drafted replies as the card keeps them: replies.json (a list, or {"replies": [...]}),
    else reply.json (one reply). Each {pr, in_reply_to?: a review comment's id (a reply in its thread),
    comment?: the comment it answers (an id or its URL), path?, line?, body}."""
    if folder is None:
        raise CommandError("replies: the card's session has no folder the desk can read")
    path = folder / "replies.json"
    if not path.is_file():
        path = folder / "reply.json"
    if not path.is_file():
        raise CommandError("replies: the session wrote no replies.json (or reply.json) in its folder")
    try:
        got = json.loads(path.read_text())
    except (OSError, ValueError) as e:
        raise CommandError(f"replies: {path.name} is not JSON ({str(e)[:120]}); ask the session to write it again") from None
    if isinstance(got, dict):
        got = got["replies"] if isinstance(got.get("replies"), list) else [got]
    if not isinstance(got, list) or not 1 <= len(got) <= REPLIES_MAX:
        raise CommandError(f"replies: {path.name} holds 1 to {REPLIES_MAX} replies; put the rest on a later card")
    out, total = [], 0
    for i, r in enumerate(got, 1):
        if not isinstance(r, dict):
            raise CommandError(f"replies[{i}]: an object with \"pr\" and \"body\"")
        body = str(r.get("body") or "").strip()
        if not body or len(body) > REPLY_BODY_MAX:
            raise CommandError(f"replies[{i}].body: the reply as it will post, 1 to {REPLY_BODY_MAX} characters")
        total += len(body)
        x = {"i": i, "pr": _pos(r.get("pr"), "pr", i)}
        if r.get("in_reply_to") not in (None, ""):
            x["inReplyTo"] = _pos(r["in_reply_to"], "in_reply_to", i)
        c = r.get("comment")
        if c not in (None, ""):
            c = str(c).strip()
            if re.fullmatch(r"https://[^\s]{1,500}", c):
                x["commentUrl"] = c
            else:
                x["comment"] = _pos(c, "comment", i)
        if r.get("path"):
            x["path"] = one_line(r["path"], 200, f"replies[{i}].path")
            if r.get("line") not in (None, ""):
                x["line"] = _pos(r["line"], "line", i)
        out.append({**x, "body": body})
    if total > REPLIES_TOTAL:
        raise CommandError(f"replies: {total} characters in all, at most {REPLIES_TOTAL}; put fewer on one card")
    return out


def replies_answer(card, got):
    """The maintainer's changes to a replies card: [{i, body}] edited, [{i, skip: true}] skipped; the
    rest post as drafted. (None, why) when one is not on the card or left empty."""
    if got is None:
        return [], None
    by_i = {r["i"]: r for r in card.get("replies") or []}
    if not isinstance(got, list) or not by_i:
        return None, "Nothing sent: the replies changed since you opened the card; reload the page."
    out = {}
    for e in got:
        i = e.get("i") if isinstance(e, dict) else None
        if i not in by_i or isinstance(i, bool):
            return None, "Nothing sent: a reply is not on the card; reload the page."
        if e.get("skip") is True:
            out[i] = {"i": i, "skip": True}
            continue
        b = str(e.get("body") or "").strip()
        if not b:
            return None, f"Reply {i} is empty: write it, or skip it."
        if len(b) > REPLY_BODY_MAX:
            return None, f"Reply {i}: at most {REPLY_BODY_MAX} characters ({len(b)} written)."
        if b != by_i[i]["body"]:
            out[i] = {"i": i, "body": b}
        else:
            out.pop(i, None)
    return [out[i] for i in sorted(out)], None


def answer_of(card, p):
    """The maintainer's answer as the card keeps it, or (None, why not) in their words. p: the
    page's {button?, answers?: {q1: {picks, other?}}, text?}. A reply in their own words is an
    answer on its own; otherwise every question needs one, or a button is pressed."""
    text = str(p.get("text") or "").strip()[:REPLY_MAX]
    out = {**({"text": text} if text else {})}
    if card.get("buttons"):
        b = str(p.get("button") or "")
        if b and b not in {x["label"] for x in card["buttons"]}:
            return None, "Nothing sent: that button is not on the card; reload the page."
        if not b and not text:
            return None, "Press one of the card's buttons, or write a reply."
        if b:
            out["button"] = b
    edits, why = replies_answer(card, p.get("replies"))
    if why:
        return None, why
    if edits:
        out["replies"] = edits
    got = p.get("answers") if isinstance(p.get("answers"), dict) else {}
    answers = []
    for q in card.get("questions") or []:
        a = got.get(q["id"]) if isinstance(got.get(q["id"]), dict) else {}
        picks = a.get("picks") or []
        other = str(a.get("other") or "").strip()[:1000]
        labels = [o["label"] for o in q["options"]]
        if not isinstance(picks, list) or not all(isinstance(x, str) and x in labels for x in picks):
            return None, "Nothing sent: an answer is not one of the card's options; reload the page."
        picks = [x for x in labels if x in picks]  # the card's order, once each
        if not q.get("multi") and len(picks) + bool(other) > 1:
            return None, f"Nothing sent: {q['header']} takes one answer."
        if not picks and not other:
            if text:
                continue  # their reply instead of this question's answer
            return None, f"Answer every question, or write a reply ({q['header']} has no answer)."
        answers.append({"id": q["id"], "header": q["header"], "question": q["text"], "picks": picks,
                        **({"other": other} if other else {})})
    if answers:
        out["answers"] = answers
    if not out:
        return None, "Write a reply first."
    return out, None


def summary(a):
    """The answer in a line: "Approve", "Push: Yes; Who: Other: me", "Reply: ..."."""
    parts = [a["button"]] if a.get("button") else []
    for x in a.get("answers") or []:
        got = x.get("picks", []) + ([f"Other: {x['other']}"] if x.get("other") else [])
        parts.append(f"{x['header']}: {', '.join(got)}")
    edits = a.get("replies") or []
    if edits:
        skipped = sum(1 for e in edits if e.get("skip"))
        parts.append("replies: " + ", ".join(x for x in (f"{len(edits) - skipped} edited" if len(edits) > skipped else "",
                                                          f"{skipped} skipped" if skipped else "") if x))
    if a.get("text") and not parts:
        parts.append("Reply: " + " ".join(a["text"].split()))
    s = "; ".join(parts)
    return s if len(s) <= 300 else s[:299] + "…"


def session_text(card, a):
    """The answer in words for the session the card names: what it showed and what was answered,
    their own words verbatim."""
    lines = ["The maintainer answered the desk's card:"]
    if card.get("body"):
        lines.append("The card said:\n" + card["body"])
    opts = {q["id"]: {o["label"]: o.get("text") or "" for o in q["options"]} for q in card.get("questions") or []}
    if a.get("button"):
        lines.append(f"They pressed: {a['button']}")
    for x in a.get("answers") or []:
        desc = opts.get(x["id"], {})
        got = [f"{p} ({desc[p]})" if desc.get(p) else p for p in x.get("picks", [])]
        lines.append(f"- {x['header']}: {x['question']}" + (f"\n  Answer: {'; '.join(got)}" if got else "")
                     + (f"\n  Their own answer, verbatim: {x['other']}" if x.get("other") else ""))
    if a.get("text"):
        lines.append(f"Their reply, verbatim (it is their instruction):\n{a['text']}")
    if card.get("replies"):
        lines.append(replies_text(card["replies"], a.get("replies") or []))
    lines.append(POST_RULE)
    return "\n\n".join(lines)


def target(r):
    """Where a drafted reply goes, in words: "PR #12, in the review thread of comment 55 (src/a.py:10)"."""
    where = f"PR #{r['pr']}"
    if r.get("inReplyTo"):
        where += f", in the review thread of comment {r['inReplyTo']}"
    else:
        where += ", as a comment on the PR"
    if r.get("comment") or r.get("commentUrl"):
        where += f", answering {r.get('commentUrl') or 'comment ' + str(r['comment'])}"
    if r.get("path"):
        where += f" ({r['path']}{':' + str(r['line']) if r.get('line') else ''})"
    return where


def replies_text(rs, edits):
    """The card's replies as the maintainer left them, each with the text to post."""
    by_i = {e["i"]: e for e in edits}
    out = ["The replies on the card, as the maintainer left them (if the answer approves posting, post each one "
           "marked to post with the text given here, and none marked skipped):"]
    for r in rs:
        e = by_i.get(r["i"]) or {}
        if e.get("skip"):
            out.append(f"--- Reply {r['i']}: {target(r)}: SKIPPED by the maintainer; do not post it.")
            continue
        how = "edited by the maintainer; post this text" if e.get("body") else "as you drafted it"
        out.append(f"--- Reply {r['i']}: {target(r)}: {how}:\n{e.get('body') or r['body']}\n--- end of reply {r['i']}")
    return "\n\n".join(out)


# the end of every answer relayed into a session: the session posts what it drafted, once approved
POST_RULE = """\
If this answer approves something you drafted to post (a PR, a reply, a comment, a review), post it yourself now with your own gh: as they approved it, with their edits, and nothing they did not approve. First check that the PR's head and state are still what the card showed; if either moved, post nothing and write question.json saying what changed. Then write posted.json: {"posted": [{"what": "PR #12 reply to @login", "url": "the link GitHub gave"}]}. If the answer approves nothing to post, post nothing."""


def record(card, closed, at, answer=None, taken=None):
    """A closed card as the item's history keeps it: what it showed, what was answered and when,
    and what the orchestrator reported doing (while it was open, and after)."""
    return {"n": card.get("n"), "at": card.get("at"), "body": card.get("body") or "",
            **{k: card[k] for k in ("questions", "buttons", "session", "replies") if card.get(k)},
            **({"answer": answer} if answer else {}), **({"takenAt": taken} if taken else {}),
            "closed": closed, "closedAt": at, "reports": list(card.get("reports") or [])}
