"""What protects a review decision beyond the core's checks (desk_core/flow.py: the effect is one
the decision asked for, in its order, once; a dismissal only for a ticked review):

- with no note, the text posted is the text the card showed (shown_text);
- only the runs the maintainer ticked (picked_runs);
- an admin merge carries the reason and the rule it bypasses that the card showed (admin_reason).

The head, a close, and anything new on GitHub since the card (a change request, a comment) are
re-checked against GitHub by decisions.py. Posting style (length, words, sign-off) is the
person's, in the desk instructions; the orchestrator checks a text against it, code never does.
"""
from desk_core.flow import CommandError as Refused  # a refusal that writes nothing and fails nothing

from .decisions import EVENTS

COMMENT_ACTIONS = ("post_decline", "issue_reply", "issue_ready", "issue_close", "stale_nudge", "stale_close")


def plan_of(d):
    """The effects a decision asks for, in order; "dismiss" runs once per ticked review."""
    a = d.get("action")
    if a == "approve_queue":  # the approval first, then the merge checks and the queue
        return ["dismiss", "review", "merge"]
    if a == "merge_admin":  # only this click: a merge decision never becomes one
        return ["merge_admin"]
    if a in EVENTS:
        return ["dismiss", "review"]
    if a == "dismiss_stale":
        return ["dismiss"]
    if a in COMMENT_ACTIONS:
        return ["comment"] + (["close"] if a in ("issue_close", "stale_close") else [])
    if a == "merge":
        return ["merge"]
    if a == "ci_approve":
        return ["runs"]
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
