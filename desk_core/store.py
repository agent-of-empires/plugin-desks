"""The desk store: one JSON file the plugin owns, written atomically.

The host gives a worker no data directory (it sets only AOE_PLUGIN_ID and
AOE_PLUGIN_WORKER_ID, with the plugin directory as cwd, which an update replaces), so the
store lives at ~/.agent-of-empires/plugin-data/dev.njbrake.review-desk/desk.json.
REVIEW_DESK_DATA_DIR overrides it (tests).
"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

from . import PLUGIN_ID
from .keys import legacy_key

VERSION = 3
# Version 2 desks watched one repository, the old `repo` setting, whose default was this.
LEGACY_REPO = "agent-of-empires/agent-of-empires"
# The built-in instructions desks ran on before a desk was set up with the orchestrator. A store
# from then that never changed them (instructions null) keeps them as its own.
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


def data_dir():
    env = os.environ.get("REVIEW_DESK_DATA_DIR")
    if env:
        return Path(env)
    return Path.home() / ".agent-of-empires" / "plugin-data" / PLUGIN_ID


def empty():
    return {
        "version": VERSION,
        "cards": {},      # key -> card (keys: keys.card_key, "owner/repo#<N>" and so on)
        "workers": {},    # session_id -> review session record
        "orch": None,     # the orchestrator's state (orchestrator.empty_state)
        "status": {"lastPass": None},
        "trashed": {},    # review sessions in aoe's trash, kept (and counted) until purged
        "focus": None,
        "watch": [],      # owner/repo the orchestrator watches (desk.view.set "watch")
        "paused": None,   # when the maintainer paused the desk (ISO time); None: running
        "instructions": None,  # the desk instructions (the orchestrator's or a restore); None: not set up yet
        "instructionsOwn": True,  # no built-in default: a store without this key predates onboarding
        "instructionsImported": False,  # the old desk_instructions setting was read once
    }


OLD_KEYS = ("looked", "stale_seen", "log", "spawned",  # version 1: code-made judgement
            "notified",  # the toasts the desk no longer sends
            "notices")  # the page's dismissed notices: the page has no notices to dismiss

REWRITE = {"approve": "approve", "approve_over": "approve", "request_changes": "request_changes",
           "comment": "comment", "decline": "decline"}
SKIPS = ("skip", "issue_skip", "stale_skip")


def upgrade(d):
    """Cards, sections and folds a six-group desk stored, in the three-group desk's terms. Runs on
    every load; a store already in these terms passes through unchanged."""
    from .orchestrator import OLD_SECTIONS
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
    for v in d["orch"]["view"]["cards"].values():
        if isinstance(v, dict) and v.get("section") in OLD_SECTIONS:
            v["section"] = OLD_SECTIONS[v["section"]]
    old = d.pop("folds", None)
    if isinstance(old, dict) and not isinstance(d.get("listFolds"), dict):
        d["listFolds"] = {g: f for g, f in old.items() if g in ("need", "done") and isinstance(f, bool)}


class Store:
    def __init__(self, path=None):
        self.path = Path(path) if path else data_dir() / "desk.json"
        self.data = self.load()

    def load(self):
        """The store, or a fresh one when there is none. A file that does not parse as the
        store (cut short, hand-edited) is moved aside, not fatal: the worker starts empty
        and logs where the old file went."""
        try:
            with open(self.path) as f:
                data = json.load(f)
        except FileNotFoundError:
            data = {}
        except (OSError, ValueError) as e:
            data = self.set_aside(f"it does not parse ({e})")
        if not isinstance(data, dict):
            data = self.set_aside(f"it holds a {type(data).__name__}, not an object")
        base = empty()
        base.update({k: v for k, v in data.items() if k not in OLD_KEYS})
        # a null or wrongly typed section reads as empty, like a missing one
        for k, v in empty().items():
            if v is not None and not isinstance(base.get(k), type(v)):
                base[k] = v
        base["version"] = data.get("version") if isinstance(data.get("version"), int) else (2 if data else VERSION)
        if data and "instructionsOwn" not in data and not base["instructions"]:
            base["instructions"] = LEGACY_INSTRUCTIONS
        from .orchestrator import empty_state, migrate
        orch = migrate(base["orch"]) if isinstance(base.get("orch"), dict) else {}
        base["orch"] = {**empty_state(), **orch}
        for k, v in empty_state().items():
            if v is not None and not isinstance(base["orch"].get(k), type(v)):
                base["orch"][k] = v
        upgrade(base)
        return base

    def set_aside(self, why):
        dest = self.path.with_name(f"{self.path.name}.unreadable-{int(time.time())}")
        try:
            os.replace(self.path, dest)
            print(f"review-desk: {self.path} is unreadable: {why}; moved to {dest}, starting empty",
                  file=sys.stderr, flush=True)
        except OSError as e:
            print(f"review-desk: {self.path} is unreadable: {why}; could not move it ({e})",
                  file=sys.stderr, flush=True)
        return {}

    @property
    def needs_migration(self):
        return self.data["version"] < VERSION

    def migrate(self, repo=LEGACY_REPO):
        """Version 2 to 3: every key and record gets the one repository the desk watched."""
        d = self.data
        if d["version"] >= VERSION:
            return
        key = lambda k: legacy_key(k, repo)
        d["cards"] = {key(k): {**c, "key": key(k), "repo": c.get("repo") or repo} for k, c in d["cards"].items()}
        for w in d["workers"].values():
            w.setdefault("repo", repo)
            if w.get("card"):
                w["card"] = key(w["card"])
        if d.get("focus"):
            d["focus"] = key(d["focus"])
        o = d["orch"]
        v = o["view"]
        v["cards"] = {key(k): x for k, x in v["cards"].items()}
        v["order"] = [key(k) for k in v["order"]]
        v["skips"] = [{**x, "repo": x.get("repo") or repo} for x in v["skips"]]
        o["events"] = [{**e, "key": key(e["key"])} if e.get("key") else e for e in o["events"]]
        d["watch"] = d.get("watch") or [repo]  # what it watched; the orchestrator can change it
        d["version"] = VERSION

    def save(self):
        from .rules import HISTORY_MAX
        hist = self.data.get("rulesHistory")
        if isinstance(hist, list):
            del hist[:-HISTORY_MAX]  # the last changes only: each holds the instructions' full text
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".desk.", suffix=".json", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w") as f:
                json.dump(self.data, f, indent=1, sort_keys=True)
                f.flush()
                os.fsync(f.fileno())
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except FileNotFoundError:
                pass
            raise

    @property
    def cards(self):
        return self.data["cards"]
