"""What protects a decision, checked by the guarded commands (commands.py desk.post.*, desk.merge,
desk.merge.admin, desk.runs.approve) before GitHub is written to:

- the effect is one the decision asked for, in its order (plan_of): an approve never merges, a
  merge needs a merge decision, an admin merge its own click;
- with no note, the text posted is the text the card showed (shown_text);
- only the runs the maintainer ticked (picked_runs);
- an admin merge carries the reason and the rule it bypasses that the card showed (admin_reason).

The head, a close, and anything new on GitHub since the card (a change request, a comment) are
re-checked against GitHub by decisions.py. Posting style (length, words, sign-off) is the
person's, in the desk instructions; the orchestrator checks a text against it, code never does.
"""
from .decisions import EVENTS


class Refused(Exception):
    """The decision does not allow this; nothing was written."""


# A decision's effects, in the order they run: each is one guarded command. The decision allows
# these and nothing else.
EFFECT_COMMAND = {"dismiss": "desk.post.dismiss", "review": "desk.post.review", "comment": "desk.post.comment",
                  "close": "desk.post.close", "merge": "desk.merge", "admin": "desk.merge.admin",
                  "runs": "desk.runs.approve"}
COMMENT_ACTIONS = ("post_decline", "issue_reply", "issue_ready", "issue_close", "stale_nudge", "stale_close")


def plan_of(d):
    """[(effect, who)] the decision asks for."""
    a = d.get("action")
    dismiss = [("dismiss", x) for x in d.get("dismiss") or []]
    if a == "approve_queue":  # the approval first, then the merge checks and the queue
        return dismiss + [("review", None), ("merge", None)]
    if a == "merge_admin":  # only this click: a merge decision never becomes one
        return [("admin", None)]
    if a in EVENTS:
        return dismiss + [("review", None)]
    if a == "dismiss_stale":
        return dismiss
    if a in COMMENT_ACTIONS:
        return [("comment", None)] + ([("close", None)] if a in ("issue_close", "stale_close") else [])
    if a == "merge":
        return [("merge", None)]
    if a == "ci_approve":
        return [("runs", None)]
    return []


def canon(inline):
    try:
        return [(str(x["path"]), int(x["line"]), str(x["text"]).strip()) for x in inline or []]
    except (KeyError, TypeError, ValueError):
        raise Refused('inline: a list of {"path", "line", "text"}') from None


def shown_text(d, field, sent, shown):
    """The text to post: the card's, unchanged, without a note; the orchestrator's adjustment
    with one."""
    if sent is None:
        return shown
    if not d.get("note"):
        same = canon(sent) == canon(shown) if field == "inline" else str(sent).strip() == str(shown or "").strip()
        if not same:
            raise Refused(f"{field}: with no note from the maintainer the {field} posted is the one the card "
                          "showed; leave it out or send it unchanged; nothing posted")
    return sent


def picked_runs(d, asked):
    """The PRs whose runs to approve: every one the maintainer ticked, and no other."""
    picked = [str(x) for x in d.get("picks") or []]
    asked = [str(x) for x in asked] if isinstance(asked, list) else picked
    extra = [x for x in asked if x not in picked]
    if extra:
        raise Refused(f"the maintainer did not tick {', '.join('#' + x for x in extra)} (ticked: "
                      f"{', '.join('#' + x for x in picked)}); nothing approved")
    if sorted(asked) != sorted(picked):
        raise Refused(f"approve every PR the maintainer ticked in one call: {', '.join('#' + x for x in picked)}")
    return picked


def admin_reason(d):
    """(why, bypasses) the card showed for an admin merge, both said, or Refused."""
    adm = (d.get("shown") or {}).get("admin") or {}
    why, bypasses = str(adm.get("why") or "").strip(), str(adm.get("bypasses") or "").strip()
    if not why or not bypasses:
        raise Refused("the card gave no reason for an admin merge, or no rule it bypasses; nothing merged")
    return why, bypasses
