"""An item's PRs as the page and the terminal show them: `todo`, what needs doing now and by whom, short enough for two
lines on a phone; and `more`, a line for each PR with all the desk knows, behind a tap (watch.py, approvals.py)."""
from . import approvals
from .watch import CI_WORD, findings, follows, line, next_of, watch_of

TODO_MAX = 88  # characters after the PR's number: with it two lines on a 390 px phone
NAME_MAX = 20
DESK = "The desk"
CI_DO = {"failure": "fix CI", "cancelled": "rerun CI", "approval": "approve the CI run"}


def shown(it):
    """The item's PR line (watch.line) with the two texts, or None when it has none."""
    out = line(it)
    if not out:
        return None
    prs = follows(it)
    own = it.get("repo")
    ok = it.get("approvals") or {}
    rows = [(f"{'' if repo == own else repo}#{n}", watch_of(it, repo, n), ok.get(f"{repo}#{n}")) for repo, n in prs]
    do = []
    for i, (ref, st, approval) in enumerate(rows):
        do += [(who, what if i == 0 else f"{what} on {ref}") for who, what in todo(st, approval, (it.get("author") if i == 0 else None) or "its author")]
        if st.get("error"):
            do.append((DESK, f"check {ref} (unreadable)"))
    out["todo"] = f"PR {rows[0][0]}{joined(do)}" if do else f"PR {rows[0][0]}: {bare(rows[0][1])}"
    more = [f"PR {ref}: {whole(st, approval)}" for ref, st, approval in rows]
    if more != [out["todo"]]:
        out["more"] = more
    return out


def todo(st, approval, author):
    """[(who, what)] an open PR needs now."""
    if st.get("state") != "open":
        return []
    us = author if st.get("mine") is False else DESK
    moves = [m for m in st.get("moves") or [] if m.get("state") == "CHANGES_REQUESTED"]
    asking = list(dict.fromkeys(f["by"].removesuffix("[bot]") for f in findings(st)))
    out = []
    if st.get("conflict"):
        out.append((us, "resolve the conflict"))
    if st.get("ci") in CI_DO:
        out.append((DESK if st["ci"] == "approval" else us, CI_DO[st["ci"]]))
    if asking:
        out.append((us, f"answer {names(asking)}"))
    still = ["you" if m.get("you") else m["by"] for m in moves if not m.get("headMoved") and not m.get("youPosted") and m["by"] not in asking]
    if still:
        out.append((us, f"make the changes {names(still)} asked for"))
    if any(m.get("you") and m.get("headMoved") and not m.get("youPosted") for m in moves):
        out.append((DESK, "look again"))
    if st.get("askAgain"):
        out.append((us, f"ask {names(st['askAgain'])} to look again"))
    if st.get("left"):
        out.append((us, "put it back in the merge queue"))
    if st.get("autoTold"):
        out.append((us, "see why auto-merge is stuck"))
    if approval:
        left = approvals.waits(approval, st)
        if st.get("head") and st["head"] != approval["head"]:
            out.append((DESK, "decide on the new commit"))
        elif left == []:
            out.append((DESK, "merge"))
    asked = [x for x in st.get("requested") or [] if (st.get("reviewers") or {}).get(x) != "APPROVED"]
    if asked:
        out.append((names(asked), "review"))
    elif approval and left and not out:
        out.append(("", f"waits for {' and '.join(left)}"))
    return out


def joined(do):
    """" · The desk: answer carol, fix CI on #13 · dana: review", cut at a whole job."""
    by, size, kept = {}, 0, 0
    for who, what in do:
        size += len(what) + 2 + (0 if who in by else len(who) + 3)
        if kept and size > TODO_MAX:
            break
        by.setdefault(who, []).append(what)
        kept += 1
    parts = [f"{who}: {', '.join(what)}" if who else ", ".join(what) for who, what in by.items()]
    return "".join(f" · {x}" for x in parts) + (f" · +{len(do) - kept} more" if kept < len(do) else "")


def names(l):
    l = [x if len(x) <= NAME_MAX else x[:NAME_MAX - 1] + "…" for x in l]
    return l[0] if len(l) == 1 else f"{l[0]} and {l[1]}" if len(l) == 2 else f"{l[0]} and {len(l) - 1} others"


def bare(st):
    ci = st.get("ci") == "pending" and st.get("state") == "open"
    return (st.get("state") or "not read yet") + (f" · {CI_WORD['pending']}" if ci else "")


def whole(st, approval):
    n = sum(s == "APPROVED" for s in (st.get("reviewers") or {}).values())
    return " · ".join(x for x in (st.get("state") or "not read yet", CI_WORD.get(st.get("ci")) if st.get("state") == "open" else "",
                                  f"{n} approval{'s' * (n != 1)}" if n else "", next_of(st, approval)) if x)
