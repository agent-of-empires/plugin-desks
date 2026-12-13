"""The old Review desk plugin's store (dev.njbrake.review-desk, store version 3, and the shapes
before it) as this desk's, once, at its first start here (Host.import_legacy calls convert).

Every card comes across as an item under its own key, as it is (a decided or working card keeps
its decision, which the core's decision path then carries out), with its history (qa) and
result. The orchestrator's placement of each card (section, note, body, rec) stays in its view;
its order, memory, waiting events and notes, the skip list, fact cards, the watch list, the
instructions and their history, the review sessions and what they were bound to, the trashed
sessions, the page's folds and recent cards and the paused state come across too. What the old
desk kept that nothing reads now (published, refused, started, carded and the like) is kept
under "legacy", unread.

The old orchestrator session is not taken over: a new "Review orchestrator" session replaces it,
and it is told once that the commands were renamed. Removing the old session is the maintainer's
step at the cutover."""
import copy

from .keys import legacy_key

VERSION = 3  # the old plugin's store version this reads
LEGACY_REPO = "agent-of-empires/agent-of-empires"  # what a version 2 desk watched
OLD_SECTIONS = {"watching": "waiting", "held": "set_aside", "hidden": "set_aside"}
REWRITE = {"approve": "approve", "approve_over": "approve", "request_changes": "request_changes",
           "comment": "comment", "decline": "decline"}
SKIPS = ("skip", "issue_skip", "stale_skip")
OLD_KEYS = ("looked", "stale_seen", "log", "spawned", "notified", "notices")
UNREAD = ("published", "refused", "started", "carded", "creating", "restarts", "instructionsOwn",
          "instructionsImported", "version")
EFFECT_IDS = {"admin": "merge_admin"}  # the old plugin's name for the admin merge effect
# The built-in instructions the old desk ran on before a desk was set up with the orchestrator. A
# store from then that never changed them (no "instructionsOwn", instructions null) keeps them.
LEGACY_INSTRUCTIONS = """\
How the desk works for me. The orchestrator reads these rules in its brief.

## What to watch
- PRs that request my review, in person or through a team I am in.
- Watch every repository of a registered project where I have maintain or admin permission, unless these instructions say otherwise.
- Insiders, per repository: its maintainers and anyone with write access. Everyone else is an outsider.

## What needs me
Card a PR only when:
1. Only I can unblock it: my change request stands and the head moved.
2. A person's change request sits on an older head and the author says it is addressed.
3. It changes what users see or do (UI, CLI, docs, settings or config) and I have not reviewed it at any head: one look per PR, for product fit.
4. Nobody has reviewed it, and it is requested from me or over a day old.

- Order: 1, 2, issues, 3, 4; oldest first.
- Skip drafts, bots, my own PRs, PRs two maintainers approve at the head, and PRs with a change request at the current head (unless rule 3).

## Reviews
- One look per head.
- Build and test only what the diff touches: web-only PRs get the web checks and no cargo; docs-only PRs no build; Rust PRs targeted tests, never the whole workspace.
- A rule 3 look that finds a fit and no P2+ on a PR others already review: hide the card with the note "fits; left to its reviewers".

## Issues
- Only issues opened after the desk first started; never from bots, never mine.
- Look when an outsider opened it and no insider answered, it mentions or is assigned to me, or it has a `needs-triage` label.
- A new comment after my last one counts only on an issue the desk carded before.

## Merges
- Merge cards only for your own PRs, unless a repo's section says the maintainer merges others' PRs there.
- Prefer the merge queue; recommend an admin merge only when the queue cannot take the PR and the reason is unrelated to the change.
- No merge card when an OS-sensitive change has no green check on every OS it touches.
- No merge card when a review at this head was dismissed.

## Fork CI
- Read the diff of risky files (workflows, build scripts, lockfiles) before saying to tick them.

## Stale PRs
- Outside PRs: when a change request or failing check has waited on the author 7+ days, start a stale look to draft a nudge.
- 7+ quiet days after the nudge: a close note.

## Sessions
- Keep at most 5 desk sessions at a time, yourself included; purge finished ones (`aoe remove --purge`) before starting more.
- Archived and snoozed sessions do not count.
- Review session settings: start with the defaults (my default agent and model, the sandbox on, the repository's registered checkout).
- Choose a smaller model only for small docs or dependency PRs, and a stronger one for large or security-sensitive changes.
- Never turn the sandbox off; set `project_path` only to a registered project's checkout.
- If aoe refuses a choice, start again without it.

## Card style
For every card body:
- At most 4 short lines; lead with what decides it.
- With several facts, labeled bullets: **What**, **Impact**, **Fit**, **Verdict**, **Approvals**, **Checks**, **Stale**.
- Never repeat the title, the author or the buttons.
- Plain words, no GitHub jargon (not "unstable" or "mergeable state": say which checks fail and whether they are required).
- Rewrite a body when the card's facts change.

## Posting style
For every draft:
- Lead with the decision.
- No greetings, thanks or praise.
- No em dashes or double hyphens as separators.
- Reviews under 150 words and comments under 100.
"""

RENAMED = ("The review desk moved into the Desks plugin ({id}): its commands are now named review.* in place of "
           "desk.* (desk.card.put is review.card.put, desk.state is review.state, desk.decision.take is "
           "review.decision.take, and so on for every one), called as `aoe plugin call {id} review.<name>`. Your "
           "saved desk instructions may name the old commands: update the command names in them with "
           "review.instructions.put, and change nothing else.")


def upgrade(d):
    """Cards and sections a six-group desk stored, in the three-group desk's terms."""
    for c in d["cards"].values():
        if not isinstance(c, dict):
            continue
        st, dec = c.get("state"), c.get("decision") if isinstance(c.get("decision"), dict) else {}
        if st == "held":
            c.update({"state": "set_aside", "setAsideAt": c.get("updatedAt")})
        elif st == "done" and dec.get("action") in SKIPS:
            c.update({"state": "set_aside", "setAsideAt": c.pop("doneAt", None) or c.get("updatedAt")})
        elif st in ("asking", "drafting"):
            rewrite = REWRITE.get(dec.get("action")) if st == "drafting" else None
            c["decision"] = {"action": "send_back", "reason": dec.get("reason") or "", "at": dec.get("at"),
                             **({"rewrite": rewrite} if rewrite else {})}
            c["state"] = "with_reviewer"
        elif st == "draft_ready":
            c.update({"state": "open", "draftFor": "decline", "decision": None})
        elif st == "removed":
            r = c.pop("removed", None) or {}
            asked = (r.get("revive") or {}).get("state") == "asked"
            c["closed"] = {k: v for k, v in r.items() if k != "revive"} | ({"revive": "asked"} if asked else {})
            c["state"] = "closed"
        c.pop("askedOrch", None)
    old = d.pop("folds", None)
    if isinstance(old, dict) and not isinstance(d.get("listFolds"), dict):
        d["listFolds"] = {g: f for g, f in old.items() if g in ("need", "done") and isinstance(f, bool)}


def to_v3(d):
    """Version 2: every key and record gets the one repository the desk watched."""
    key = lambda k: legacy_key(k, LEGACY_REPO)
    d["cards"] = {key(k): {**c, "key": key(k), "repo": c.get("repo") or LEGACY_REPO} for k, c in d["cards"].items()}
    for s in d["workers"].values():
        s.setdefault("repo", LEGACY_REPO)
        if s.get("card"):
            s["card"] = key(s["card"])
    if d.get("focus"):
        d["focus"] = key(d["focus"])
    v = d["orch"]["view"]
    v["cards"] = {key(k): x for k, x in v["cards"].items()}
    v["order"] = [key(k) for k in v["order"]]
    v["skips"] = [{**x, "repo": x.get("repo") or LEGACY_REPO} for x in v["skips"]]
    d["orch"]["events"] = [{**e, "key": key(e["key"])} if e.get("key") else e for e in d["orch"]["events"]]
    d["watch"] = d.get("watch") or [LEGACY_REPO]


def decision_of(c):
    """A decided or working card's decision, as the core's decision path reads it: the card it
    was bound to, its ticks, and the effect names it uses now."""
    d = c.get("decision")
    if not isinstance(d, dict) or c.get("state") not in ("decided", "working"):
        return d
    d = dict(d)
    d["card"] = {"kind": c.get("kind"), "head": c.get("head") or "", "asOf": c.get("asOf")}
    d.setdefault("asOf", c.get("asOf"))
    ticks = d.get("dismiss") or d.get("picks")
    if ticks:
        d["ticks"] = list(ticks)
    d["effects"] = [{**e, "effect": EFFECT_IDS.get(e.get("effect"), e.get("effect"))} for e in d.get("effects") or []]
    return d


def convert(old, plugin_id="dev.njbrake.review-desk", new_id="dev.njbrake.desks"):
    """The old store as this desk's store (desk_core/store.py), ready for Store to load."""
    d = copy.deepcopy(old if isinstance(old, dict) else {})
    if d and "instructionsOwn" not in d and not d.get("instructions"):
        d["instructions"] = LEGACY_INSTRUCTIONS
    for k in OLD_KEYS:
        d.pop(k, None)
    d.setdefault("cards", {})
    d.setdefault("workers", {})
    o = d.get("orch") if isinstance(d.get("orch"), dict) else {}
    view = o.get("view") if isinstance(o.get("view"), dict) else {}
    view = {"order": list(view.get("order") or []), "cards": dict(view.get("cards") or {}),
            "skips": list(view.get("skips") or []), "at": view.get("at")}
    o = {**o, "view": view, "events": list(o.get("events") or [])}
    d["orch"] = o
    if not isinstance(d.get("version"), int) or d["version"] < VERSION:
        to_v3(d)
    upgrade(d)
    for v in view["cards"].values():
        if isinstance(v, dict) and v.get("section") in OLD_SECTIONS:
            v["section"] = OLD_SECTIONS[v["section"]]

    items = {}
    for key, c in d["cards"].items():
        if not isinstance(c, dict):
            continue
        c = dict(c, key=key)
        c.setdefault("createdAt", c.get("asOf") or c.get("updatedAt"))
        c["decision"] = decision_of(c)
        items[key] = c
    sessions = {}
    for sid, s in d["workers"].items():
        if not isinstance(s, dict):
            continue
        sessions[sid] = {**s, "session": s.get("session") or sid, "role": "review", "key": s.get("card"),
                         "files": {}}
    old_session = o.get("session")
    orch = {k: o[k] for k in ("memory", "notes", "old", "gen") if k in o}
    if old_session:
        orch["notes"] = [*(orch.get("notes") or []), (
            f"The review desk's last orchestrator session {old_session} belongs to the old Review desk plugin; the "
            "maintainer removes it at the cutover. Leave it alone and do not purge it.")][-20:]
    orch.update({
        "view": {"cards": {k: v for k, v in view["cards"].items() if k in items}, "at": view.get("at")},
        "order": [k for k in view["order"] if k in items],
        "events": [*o["events"], {"type": "commands_renamed", "note": RENAMED.replace("{id}", new_id)}],
        "session": None, "briefed": False, "status": "starting",
    })
    legacy = {k: d[k] for k in UNREAD if k in d}
    legacy.update({"from": plugin_id, "orchSession": old_session,
                   "orchTitle": o.get("title"), "orchTurns": o.get("turns")})
    status = d.get("status") if isinstance(d.get("status"), dict) else {}
    status = {k: status[k] for k in ("lastPass", "readErrors", "github") if k in status}  # the rest nothing reads
    out = {
        "version": 1, "items": items, "nextId": 1, "sessions": sessions,
        "trashed": dict(d.get("trashed") or {}), "orch": orch, "status": status or {"lastPass": None},
        "focus": d.get("focus") if d.get("focus") in items else None,
        "recent": [k for k in d.get("recent") or [] if k in items],
        "watch": list(d.get("watch") or []), "paused": d.get("paused"),
        "instructions": d.get("instructions"), "rulesHistory": list(d.get("rulesHistory") or []),
        "listFolds": dict(d.get("listFolds") or {}) if isinstance(d.get("listFolds"), dict) else {},
        "skips": list(view["skips"]), "factCards": dict(d.get("factCards") or {}),
        "legacy": legacy,
    }
    return out
