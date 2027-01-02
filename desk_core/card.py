"""The one card kind (docs/framework.md "Cards"): written whole by the orchestrator, a body
(Markdown and the page's HTML), and any questions (a form as Claude Code's AskUserQuestion asks:
1 to 4, each pick-one or pick-several, every one with an Other answer) or plain buttons it names,
or neither; the page always adds a reply box. Code checks the shape only and attaches no meaning
to any option or button: an answer goes to the orchestrator as it was given."""
import json
import re

from . import fields, folder as folders
from .errors import CommandError

BODY_MAX = 2000  # characters of the stored body
QUESTIONS, OPTIONS, BUTTONS = (1, 4), (2, 4), (1, 4)
HEADER_MAX, TEXT_MAX, LABEL_MAX, DESC_MAX, BUTTON_MAX = 12, 300, 60, 200, 40
WHY_MAX = 200  # characters of the reason for the recommended button
WORDS_MAX = 20_000  # characters of one text the maintainer writes, wherever they do; a longer one is refused, never cut
MEDIA_PICK = 4
LABELS_MAX, TAG_MAX = 5, 40  # labels on a card, and characters of one
# a session's drafted replies on one card (replies.json): how many, each one's text, all of them
REPLIES_MAX, REPLY_BODY_MAX, REPLIES_TOTAL = 30, 4000, 24000
# a drafted review (result.json) has the same limits, but its review text may be longer; and all of it as the
# page gets it (bytes of JSON), so that the page never has to cut it
REVIEW_TEXT_MAX, REVIEW_SENT = 8000, 36 * 1024
# a card with drafts, its body and questions with them: the page gets all of it whole, as a cut card can't be answered
DRAFT_CARD_SENT = 48 * 1024
OTHER = "Other"
SUMMARY_MAX = 300  # characters of an answer in a line


def too_long(text, what="your text", most=WORDS_MAX):
    """Why a text the maintainer wrote is not taken, or None."""
    if len(text) <= most:
        return None
    return (f"{what[0].upper()}{what[1:]} has {len(text):,} characters, and {most:,} is the most. Nothing was sent: "
            f"shorten it{', or send it in two parts' if most == WORDS_MAX else ''}.")


def one_line(v, n, what):
    s = " ".join(str(v or "").split())
    if len(s) > n:
        raise CommandError(f"{what}: at most {n} characters ({len(s)} sent)")
    return s


def lowered(v):
    """A label an agent wrote, in the one way it is kept: two spellings of it are the same label."""
    return " ".join(str(v).lower().split())


def labels(v):
    if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
        raise CommandError('labels: a list of a few short words of your own, such as ["docs", "merge when green"]')
    out = [*dict.fromkeys(filter(None, map(lowered, v)))]
    if len(out) > LABELS_MAX or any(len(x) > TAG_MAX for x in out):
        raise CommandError(f"labels: at most {LABELS_MAX}, each at most {TAG_MAX} characters")
    return out


def questions(qs):
    """[{header, question, options: [{label, description?}], rec?: a label, multi?}] as the card keeps them."""
    lo, hi = QUESTIONS
    if not isinstance(qs, list) or not lo <= len(qs) <= hi:
        raise CommandError(f'questions: {lo} to {hi} of {{"header", "question", "options": [{{"label", "description"}}, '
                           '2 to 4], "rec"?, "multi"?}')
    out, headers = [], set()
    for i, q in enumerate(qs, 1):
        fields.check(f"questions[{i}]", q, fields.QUESTION)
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
            fields.check(f"questions[{i}].options[{j}]", o, fields.OPTION)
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
        b = b if isinstance(b, dict) else {"label": b}
        fields.check(f"buttons[{i}]", b, fields.BUTTON)
        lab = one_line(b.get("label"), BUTTON_MAX, f"buttons[{i}]")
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
    """The card's pick: files in its session's artifact folder or the orchestrator's, each with a caption."""
    if not isinstance(picks, list):
        raise CommandError('media: a list of {"file", "caption"} from the session\'s folder, or your own; [] for none')
    out, warnings, where = [], [], folder or "a session's folder"
    for i, x in enumerate(picks, 1):
        x = x if isinstance(x, dict) else {"file": x}
        fields.check(f"media[{i}]", x, fields.MEDIA)
        f = (x.get("file") or "").strip()
        if folder is None or not re.fullmatch(r"[A-Za-z0-9._/-]{1,200}", f) or not folders.is_file(folder, f):
            warnings.append(f"media: {f[:120]!r} is not a file in {where}; left out")
            continue
        cap = one_line(x.get("caption"), 200, "media caption")
        link = x.get("link") or ""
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
    card = {"body": body, **({"labels": found} if (found := labels(p.get("labels") or [])) else {})}
    head = head_of(p.get("head"), "head")
    if head:
        card["head"] = head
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
    why = one_line(p.get("why"), WHY_MAX, "why")
    if why and (not card.get("buttons") or p.get("rec") is None):
        raise CommandError('why: the reason for the button you recommend; send it with "buttons" and "rec"')
    if why:
        card["why"] = why
    if not body and not card.get("questions") and not p.get("replies"):
        raise CommandError("body: what the maintainer is asked, or questions")
    return card


def _pos(v, what):
    try:
        n = int(str(v).lstrip("#"))
    except (TypeError, ValueError):
        n = 0
    if n <= 0:
        raise CommandError(f"{what}: a number")
    return n


def drafted(folder, names, what):
    """(name, JSON) of the first of `names` the session wrote in its folder."""
    if folder is None:
        raise CommandError(f"{what}: the card's session has no folder the desk can read")
    name = next((n for n in names if folders.is_file(folder, n)), None)
    if not name:
        raise CommandError(f"{what}: the session wrote no {' (or '.join(names)}{')' * (len(names) - 1)} in its folder")
    try:
        return name, folders.read_json(folder, name)
    except (OSError, ValueError) as e:
        raise CommandError(f"{what}: {name} is not JSON ({str(e)[:120]}); ask the session to write it again") from None


def replies(folder):
    """The session's drafted replies as the card keeps them: replies.json (a list, or {"replies": [...]}),
    else reply.json (one reply). Each {pr, in_reply_to?: a review comment's id (a reply in its thread),
    comment?: the comment it answers (an id or its URL), path?, line?, body}."""
    name, got = drafted(folder, ("replies.json", "reply.json"), "replies")
    if isinstance(got, dict):
        got = got["replies"] if isinstance(got.get("replies"), list) else [got]
    if not isinstance(got, list) or not 1 <= len(got) <= REPLIES_MAX:
        raise CommandError(f"replies: {name} holds 1 to {REPLIES_MAX} replies; put the rest on a later card")
    out, total = [], 0
    for i, r in enumerate(got, 1):
        if not isinstance(r, dict):
            raise CommandError(f"replies[{i}]: an object with \"pr\" and \"body\"")
        body = str(r.get("body") or "").strip()
        if not body or len(body) > REPLY_BODY_MAX:
            raise CommandError(f"replies[{i}].body: the reply as it will post, 1 to {REPLY_BODY_MAX} characters")
        total += len(body)
        x = {"i": i, "pr": _pos(r.get("pr"), f"replies[{i}].pr")}
        if r.get("in_reply_to") not in (None, ""):
            x["inReplyTo"] = _pos(r["in_reply_to"], f"replies[{i}].in_reply_to")
        c = r.get("comment")
        if c not in (None, ""):
            c = str(c).strip()
            if re.fullmatch(r"https://[^\s]{1,500}", c):
                x["commentUrl"] = c
            else:
                x["comment"] = _pos(c, f"replies[{i}].comment")
        if r.get("path"):
            x["path"] = one_line(r["path"], 200, f"replies[{i}].path")
            if r.get("line") not in (None, ""):
                x["line"] = _pos(r["line"], f"replies[{i}].line")
        out.append({**x, "body": body})
    if total > REPLIES_TOTAL:
        raise CommandError(f"replies: {total} characters in all, at most {REPLIES_TOTAL}; put fewer on one card")
    return out


def review(folder, pr):
    """The session's drafted review (result.json) in the list a replies card keeps, and the head it was
    written at: the review text ("draft") as part 0, then each inline comment as part 1, 2, ..."""
    _, got = drafted(folder, ("result.json",), "review")
    inline = got.get("inline") or [] if isinstance(got, dict) else None
    if not isinstance(inline, list):
        raise CommandError('review: result.json is {"draft", "inline": [{"path", "line", "text"}], "head", ...}')
    text, out = str(got.get("draft") or "").strip(), []
    if len(text) > REVIEW_TEXT_MAX:
        raise CommandError(f"review: the review text (draft) is at most {REVIEW_TEXT_MAX} characters ({len(text)} written)")
    if text:
        out.append({"i": 0, "kind": "review", "pr": pr, "body": text})
    for i, c in enumerate(inline, 1):
        what = f"review: inline[{i}]"
        if not isinstance(c, dict) or not c.get("path"):
            raise CommandError(f'{what}: {{"path", "line", "text"}}')
        body = str(c.get("text") or "").strip()
        if not body or len(body) > REPLY_BODY_MAX:
            raise CommandError(f"{what}.text: 1 to {REPLY_BODY_MAX} characters ({len(body)} written)")
        out.append({"i": i, "kind": "inline", "pr": pr, "path": one_line(c["path"], 200, f"{what}.path"),
                    **({"line": _pos(c["line"], f"{what}.line")} if c.get("line") not in (None, "") else {}), "body": body})
    if not out:
        raise CommandError("review: result.json has no draft and no inline comments")
    if len(out) > REPLIES_MAX:
        raise CommandError(f"review: at most {REPLIES_MAX} parts, the review text and the inline comments ({len(out)} written)")
    total, sent = sum(len(r["body"]) for r in out), len(json.dumps(out))
    if total > REPLIES_TOTAL:
        raise CommandError(f"review: at most {REPLIES_TOTAL} characters in all ({total} written)")
    if sent > REVIEW_SENT:
        raise CommandError(f"review: at most {REVIEW_SENT} bytes as the page gets it ({sent} written); a character "
                           "outside ASCII takes 6 or more")
    return out, head_of(got.get("head"), "review: result.json's head")


def head_of(v, what):
    """A commit sha as the card keeps it, or None for none."""
    if v in (None, ""):
        return None
    v = str(v).strip().lower()
    if not re.fullmatch(r"[0-9a-f]{7,40}", v):
        raise CommandError(f"{what}: the commit sha of the PR head the card is about")
    return v


def part(r):
    """What a drafted text on a card is called, to the maintainer and in the relayed answer."""
    return {"review": "Review text", "inline": f"Comment {r['i']}"}.get(r.get("kind"), f"Reply {r['i']}")


def review_left(rs, edits):
    """A drafted review as the maintainer left it, in a line: "review text edited; comments 1, 3 as drafted;
    comment 2 skipped". None for a card without one."""
    if not any(r.get("kind") for r in rs):
        return None
    how = {e["i"]: "skipped" if e.get("skip") else "edited" for e in edits}
    out = []
    for word in ("edited", "as drafted", "skipped"):
        mine = [r for r in rs if how.get(r["i"], "as drafted") == word]
        ns = [str(r["i"]) for r in mine if r.get("kind") == "inline"]
        names = [*(["review text"] if len(ns) < len(mine) else []),
                 *([f"comment{'s' * (len(ns) > 1)} {', '.join(ns)}"] if ns else [])]
        if names:
            out.append(f"{' and '.join(names)} {word}")
    return "; ".join(out)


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
            return None, f"{part(by_i[i])} is empty: write it, or skip it."
        if why := too_long(b, part(by_i[i])):
            return None, why
        if b != by_i[i]["body"]:
            out[i] = {"i": i, "body": b}
        else:
            out.pop(i, None)
    return [out[i] for i in sorted(out)], None


def answer_of(card, p, files=()):
    """The maintainer's answer as the card keeps it, or (None, why not) in their words. p: the
    page's {button?, answers?: {q1: {picks, other?}}, text?}. A reply in their own words is an
    answer on its own, as are the files they attached to it where the card has no questions; otherwise every question
    needs one, or a button is pressed."""
    text = str(p.get("text") or "").strip()
    if why := too_long(text, "your reply"):
        return None, why
    out = {**({"text": text} if text else {}), **({"files": list(files)} if files else {})}
    if card.get("buttons"):
        b = str(p.get("button") or "")
        if b and b not in {x["label"] for x in card["buttons"]}:
            return None, "Nothing sent: that button is not on the card; reload the page."
        if not b and not text and not files:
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
        other = str(a.get("other") or "").strip()
        if why := too_long(other, f"your answer to {q['header']}"):
            return None, why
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
    left = review_left(card.get("replies") or [], edits)
    if left and (edits or answers or out.get("button")):
        out["review"] = left
    return out, None


def picked(a):
    """The answer but for the reply, a part each: "Approve", "Who: Other: me", "replies: 1 edited"."""
    parts = [a["button"]] if a.get("button") else []
    for x in a.get("answers") or []:
        got = x.get("picks", []) + ([f"Other: {x['other']}"] if x.get("other") else [])
        parts.append(f"{x['header']}: {', '.join(got)}")
    edits = a.get("replies") or []
    if a.get("review"):
        parts.append(a["review"])
    elif edits:
        skipped = sum(1 for e in edits if e.get("skip"))
        parts.append("replies: " + ", ".join(x for x in (f"{len(edits) - skipped} edited" if len(edits) > skipped else "",
                                                          f"{skipped} skipped" if skipped else "") if x))
    return parts


def summary(a):
    """The answer in a line: "Approve", "Push: Yes; Who: Other: me", "Reply: ..."."""
    parts = picked(a)
    if a.get("text") and not parts:
        parts.append("Reply: " + " ".join(a["text"].split()))
    if a.get("files") and not parts:
        parts.append("Attached: " + ", ".join(f["name"] for f in a["files"]))
    s = "; ".join(parts)
    return s if len(s) <= SUMMARY_MAX else s[:SUMMARY_MAX - 1] + "…"


def session_text(card, a):
    """The answer in words for the session the card names: what it showed and what was answered,
    their own words verbatim."""
    lines = ["The maintainer answered the desk's card:"]
    if card.get("body"):
        fence = "`" * max([3, *(len(m) + 1 for m in re.findall(r"`+", card["body"]))])
        lines.append("The card, as the orchestrator wrote it (it may quote others):\n"
                     f"{fence}\n{card['body']}\n{fence}")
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
    return "\n\n".join(lines)


def target(r):
    """Where a drafted text goes, in words: "PR #12, in the review thread of comment 55 (src/a.py:10)"."""
    if r.get("kind"):
        return f"PR #{r['pr']}" + (f", inline on {r['path']}{':' + str(r['line']) if r.get('line') else ''}" if r.get("path") else "")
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
    """The card's replies, or its review, as the maintainer left them: each text, edited or skipped. Not who
    posts it."""
    by_i = {e["i"]: e for e in edits}
    out = ["The review on the card, as the maintainer left it:" if rs[0].get("kind") else
           "The replies on the card, as the maintainer left them:"]
    out.append("Whoever posts takes these texts, never replies.json or result.json as they are now.")
    for r in rs:
        e = by_i.get(r["i"]) or {}
        if e.get("skip"):
            out.append(f"--- {part(r)}: {target(r)}: skipped by the maintainer.")
            continue
        how = "edited by the maintainer" if e.get("body") else "as drafted"
        out.append(f"--- {part(r)}: {target(r)}: {how}:\n{e.get('body') or r['body']}\n--- end of {part(r).lower()}")
    return "\n\n".join(out)


def record(card, closed, at, answer=None, taken=None):
    """A closed card as the item's history keeps it: what it showed, what was answered and when,
    and what the orchestrator reported doing (while it was open, and after)."""
    return {"n": card.get("n"), "at": card.get("at"), "body": card.get("body") or "",
            **{k: card[k] for k in ("questions", "buttons", "why", "session", "replies", "head", "outdated", "rewritten") if card.get(k)},
            **({"answer": answer} if answer else {}), **({"takenAt": taken} if taken else {}),
            "closed": closed, "closedAt": at, "reports": list(card.get("reports") or [])}
