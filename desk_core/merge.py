"""The only code that writes to GitHub: one guarded write per effect of a decision the maintainer
made on the page, run by the orchestrator's desk.post.* / desk.merge / desk.runs.approve commands
(commands.py). A click itself writes nothing; it records the decision.

Each method re-checks GitHub first and raises Refused (or HeadMoved) without writing when the
item is no longer what the maintainer decided on: a moved head, a closed item, a new comment, a
change request still standing for an approve, an approval gone for a merge. With dry=True it
checks and says what it would do, and writes nothing. What the decision allows is guard.py's,
checked by the command before it calls here; posting style is the desk instructions', not code's.
"""
import re
import time

from .facts import approvable_runs, is_bot, latest_reviews, login, ts
from .gh import GhError

# GitHub's answer when a run needs no approval from us (a base-repo run such as a review
# relay, or one already approved): "This run is not from a fork pull request or queued by
# the Actions bot (HTTP 403)"
NOT_APPROVABLE = re.compile(r"not from a fork pull request|queued by the Actions bot", re.I)


class Refused(Exception):
    pass


class HeadMoved(Refused):
    """The PR has new commits (or the issue a new comment) since the card. head: the PR's head now."""

    def __init__(self, msg, head=""):
        super().__init__(msg)
        self.head = head


class Gone(Refused):
    """The PR or issue is no longer open."""


EVENTS = {"approve": "APPROVE", "approve_over": "APPROVE", "approve_queue": "APPROVE", "request_changes": "REQUEST_CHANGES",
          "comment": "COMMENT"}
STATES = {"APPROVE": "APPROVED", "REQUEST_CHANGES": "CHANGES_REQUESTED", "COMMENT": "COMMENTED"}
WORDS = {"APPROVE": "an approval", "REQUEST_CHANGES": "a change request", "COMMENT": "a comment review"}


def would(dry, text):
    return f"Would post {text[0].lower()}{text[1:]}" if dry else text


class Decider:
    def __init__(self, gh, repo, sleep=time.sleep):
        self.gh, self.repo, self.sleep = gh, repo, sleep

    # checks ---------------------------------------------------------------------------
    def open_pr(self, card):
        """The PR, open and at the card's head."""
        p = self.gh.get(f"repos/{self.repo}/pulls/{card['num']}", etag=False) or {}
        if p.get("state") != "open":
            raise Gone(f"Nothing posted: the PR is {'merged' if p.get('merged') else p.get('state') or 'gone'}.")
        live = (p.get("head") or {}).get("sha", "")
        if live != card["head"] and card.get("kind") == "merge":
            raise HeadMoved(f"Not merged: the PR has new commits ({live[:7] or 'no head'}) since the card, which "
                            f"showed {card['head'][:7]}.", live)
        if live != card["head"]:
            raise HeadMoved(f"Nothing posted: the PR moved to {live[:7] or 'no head'} after the draft, which reviewed "
                            f"{card['head'][:7]}.", live)
        return p

    def latest(self, n):
        return latest_reviews(self.gh.get_all(f"repos/{self.repo}/pulls/{n}/reviews", etag=False))

    def quiet_since(self, card, paths, me):
        """Nobody but the maintainer and bots wrote on the item after the card was written."""
        since = ts(card.get("asOf"))
        if not since:
            return
        later = []
        for path in paths:
            for x in self.gh.get_all(f"repos/{self.repo}/{path}", etag=False):
                t = ts(x.get("created_at") or x.get("submitted_at"))
                if t and t > since and not is_bot(x) and login(x).lower() != str(me or "").lower():
                    later.append(x)
        if later:
            x = max(later, key=lambda x: x.get("created_at") or x.get("submitted_at") or "")
            raise HeadMoved(f"Nothing posted: {login(x)} wrote on it at {x.get('created_at') or x.get('submitted_at')}, "
                            "after the card was written.")

    # posting twice ------------------------------------------------------------------
    # A retry after a partial failure or after a gh timeout that hid a successful write must
    # not post the same text again: each post first looks for its own body on GitHub.
    def has_comment(self, n, body):
        return any((c.get("body") or "").strip() == body
                   for c in self.gh.get_all(f"repos/{self.repo}/issues/{n}/comments", etag=False))

    # reviews -------------------------------------------------------------------
    def review(self, card, action, body, inline, dry=False, over=()):
        """A review with the decision's verdict. An approve (not approve over) is refused while a
        person's change request stands, except those of `over` (dismissed in this decision)."""
        event = EVENTS[action]
        self.open_pr(card)
        n = card["num"]
        latest = self.latest(n)
        if action in ("approve", "approve_queue"):
            standing = sorted(u for u, r in latest.items() if r.get("state") == "CHANGES_REQUESTED"
                              and u.lower() not in {o.lower() for o in over})
            if standing:
                raise Refused(f"Nothing posted: {', '.join(standing)}'s change request still stands; approve over it "
                              "is a separate choice.")
        there = [r for r in self.gh.get_all(f"repos/{self.repo}/pulls/{n}/reviews", etag=False)
                 if (r.get("body") or "").strip() == body and r.get("state") == STATES[event]]
        if there:
            return (f"{WORDS[event].capitalize()} at {card['head'][:7]} was already on GitHub (review "
                    f"{there[-1].get('id')}); nothing posted twice")
        if dry:
            return would(True, f"{WORDS[event]} at {card['head'][:7]} ({len(body.split())} words, "
                               f"{len(inline)} inline)")
        payload = {"commit_id": card["head"], "event": event, "body": body,
                   "comments": [{"path": c["path"], "line": int(c["line"]), "side": "RIGHT", "body": c["text"]}
                                for c in inline]}
        r = self.gh.write("POST", f"repos/{self.repo}/pulls/{n}/reviews", payload) or {}
        return f"Posted {WORDS[event]} at {card['head'][:7]} (review {r.get('id')})"

    def dismiss(self, card, entry, message, dry=False):
        """Dismiss the named person's stale change request: the review the card names, still
        theirs and still a change request, at an older head than the PR's, with nothing from them
        on the PR since the card was written."""
        who = entry["login"]
        self.open_pr(card)
        n = card["num"]
        r = self.gh.get(f"repos/{self.repo}/pulls/{n}/reviews/{entry['reviewId']}", etag=False) or {}
        if login(r).lower() != str(who).lower():
            raise Refused(f"review {entry['reviewId']} is not {who}'s")
        if r.get("state") == "DISMISSED":
            return f"{who}'s review was already dismissed"
        if r.get("state") != "CHANGES_REQUESTED":
            raise Refused(f"{who}'s review {entry['reviewId']} is {str(r.get('state')).lower()}, not a change request")
        if r.get("commit_id") == card["head"]:
            raise Refused(f"{who}'s change request is at the current head; it is not stale")
        since = ts(card.get("asOf"))
        if since:
            for path in (f"issues/{n}/comments", f"pulls/{n}/comments", f"pulls/{n}/reviews"):
                for x in self.gh.get_all(f"repos/{self.repo}/{path}", etag=False):
                    t = ts(x.get("created_at") or x.get("submitted_at"))
                    if t and t > since and login(x).lower() == str(who).lower():
                        raise Refused(f"{who} wrote on the PR at {x.get('created_at') or x.get('submitted_at')}, after "
                                      "the card; read it before dismissing")
        if dry:
            return f"Would dismiss {who}'s review {entry['reviewId']}"
        self.gh.write("PUT", f"repos/{self.repo}/pulls/{n}/reviews/{entry['reviewId']}/dismissals",
                      {"message": message, "event": "DISMISS"})
        return f"Dismissed {who}'s review"

    # comments and closes ----------------------------------------------------------
    def comment(self, card, action, body, me, dry=False):
        """The decision's comment: a PR decline, an issue reply (and the ready label), or a
        stale nudge or closing note."""
        n, kind = card["num"], card.get("kind")
        if kind == "issue":
            i = self.gh.get(f"repos/{self.repo}/issues/{n}", etag=False) or {}
            if i.get("state") != "open":
                raise Gone(f"Nothing posted: the issue is {i.get('state') or 'gone'}.")
            self.quiet_since(card, [f"issues/{n}/comments"], me)
        else:
            self.open_pr(card)
            if kind == "stale":
                self.quiet_since(card, [f"issues/{n}/comments", f"pulls/{n}/comments", f"pulls/{n}/reviews"], me)
        what = {"post_decline": "the decline", "issue_reply": "the reply", "issue_ready": "the reply",
                "issue_close": "the closing reply", "stale_nudge": "the nudge", "stale_close": "the closing note"}[action]
        out = []
        if self.has_comment(n, body):
            out.append(f"{what[0].upper()}{what[1:]} on #{n} was already posted")
        elif dry:
            out.append(f"Would post {what} on #{n} ({len(body.split())} words)")
        else:
            self.gh.write("POST", f"repos/{self.repo}/issues/{n}/comments", {"body": body})
            out.append(f"Posted {what} on #{n}" + (f" at {card['head'][:7]}" if card.get("head") else ""))
        if action == "issue_ready":
            if dry:
                out.append("would label it ready-for-agent")
            else:
                self.gh.write("POST", f"repos/{self.repo}/issues/{n}/labels", {"labels": ["ready-for-agent"]})
                i = self.gh.get(f"repos/{self.repo}/issues/{n}", etag=False) or {}
                if "needs-triage" in {lb.get("name") for lb in i.get("labels") or []}:
                    self.gh.write("DELETE", f"repos/{self.repo}/issues/{n}/labels/needs-triage")
                out.append("labelled ready-for-agent")
        return ", ".join(out)

    def close(self, card, action, dry=False):
        n = card["num"]
        if card.get("kind") == "issue":
            i = self.gh.get(f"repos/{self.repo}/issues/{n}", etag=False) or {}
            if i.get("state") != "open":
                return f"Issue #{n} was already closed"
            if dry:
                return f"Would close issue #{n} as not planned"
            self.gh.write("PATCH", f"repos/{self.repo}/issues/{n}", {"state": "closed", "state_reason": "not_planned"})
            return f"Closed issue #{n} as not planned"
        self.open_pr(card)
        if dry:
            return f"Would close #{n}"
        self.gh.write("PATCH", f"repos/{self.repo}/pulls/{n}", {"state": "closed"})
        return f"Closed #{n}"

    # merges ---------------------------------------------------------------------
    def merge(self, card, dry=False, settle=0):
        """Merge at the card's head after re-checking it: open, not a draft, an approval and no
        change request standing, no conflict, and GitHub's clean or unstable merge state (the
        required checks passed). Into the merge queue (--match-head-commit) when the base branch
        has one, else with the first method the repository allows. settle: reads to wait for
        GitHub to recompute the merge state (right after the maintainer's approval)."""
        p = self.open_pr(card)
        n = card["num"]
        for _ in range(settle):
            if p.get("mergeable_state") not in ("blocked", "unknown", None) or dry:
                break
            self.sleep(2)
            p = self.open_pr(card)
        if p.get("draft"):
            raise Refused("Not merged: the PR is a draft again.")
        latest = self.latest(n)
        cr = sorted(u for u, r in latest.items() if r.get("state") == "CHANGES_REQUESTED")
        if cr:
            raise Refused(f"Not merged: {', '.join(cr)} requested changes.")
        since = sorted({login(r) for r in self.gh.get_all(f"repos/{self.repo}/pulls/{n}/reviews", etag=False)
                        if r.get("state") == "CHANGES_REQUESTED" and card.get("asOf")
                        and r.get("submitted_at") and ts(r["submitted_at"]) > ts(card["asOf"])})
        if since:
            raise Refused(f"Not merged: {', '.join(since)} requested changes since the card; read it first.")
        if not any(r.get("state") == "APPROVED" for r in latest.values()):
            raise Refused("Not merged: no approval stands (dismissed or withdrawn).")
        if p.get("mergeable") is False:
            raise Refused("Not merged: the PR has a merge conflict.")
        ms = p.get("mergeable_state")
        if ms not in ("clean", "unstable"):
            raise Refused(f"Not merged: GitHub says its merge state is {ms or 'unknown'} (required checks or "
                          "reviews are not satisfied).")
        base = (p.get("base") or {}).get("ref") or "main"
        rules = self.gh.get(f"repos/{self.repo}/rules/branches/{base}", etag=False) or []
        if any(isinstance(x, dict) and x.get("type") == "merge_queue" for x in rules):
            if dry:
                return f"Would add #{n} to the merge queue at {card['head'][:7]}"
            out = self.gh.merge(self.repo, n, card["head"])  # --match-head-commit
            return f"Added to the merge queue at {card['head'][:7]}" + (f" ({out[:200]})" if out else "")
        # no merge queue: gh needs a strategy; take the first one the repository allows
        repo = self.gh.get(f"repos/{self.repo}") or {}
        how = next((s for s, k in (("squash", "allow_squash_merge"), ("merge", "allow_merge_commit"),
                                   ("rebase", "allow_rebase_merge")) if repo.get(k)), None)
        if not how:
            raise Refused("Not merged: the repository allows no merge method the desk can use.")
        if dry:
            return f"Would merge #{n} ({how}) at {card['head'][:7]}"
        out = self.gh.merge(self.repo, n, card["head"], how)
        return f"Merged ({how}) at {card['head'][:7]}" + (f" ({out[:200]})" if out else "")

    def merge_admin(self, card, why, bypasses, dry=False):
        """gh pr merge --admin --squash --match-head-commit <head>: past branch protection, for
        the reason the card gave. Refused when the head moved, a change request stands or came
        since the card, it is a draft or it conflicts; GitHub's merge state is what it bypasses."""
        p = self.open_pr(card)
        n = card["num"]
        if p.get("draft"):
            raise Refused("Not merged: the PR is a draft again.")
        latest = self.latest(n)
        cr = sorted(u for u, r in latest.items() if r.get("state") == "CHANGES_REQUESTED")
        if cr:
            raise Refused(f"Not merged: {', '.join(cr)} requested changes; an admin merge does not go over that.")
        since = sorted({login(r) for r in self.gh.get_all(f"repos/{self.repo}/pulls/{n}/reviews", etag=False)
                        if r.get("state") == "CHANGES_REQUESTED" and card.get("asOf")
                        and r.get("submitted_at") and ts(r["submitted_at"]) > ts(card["asOf"])})
        if since:
            raise Refused(f"Not merged: {', '.join(since)} requested changes since the card; read it first.")
        if p.get("mergeable") is False:
            raise Refused("Not merged: the PR has a merge conflict.")
        h7 = card["head"][:7]
        if dry:
            return f"Would admin merge #{n} (squash) at {h7}, bypassing {bypasses}"
        out = self.gh.merge(self.repo, n, card["head"], "squash", admin=True)
        return (f"Admin merged (squash) at {h7}, bypassing {bypasses}: {why}" + (f" ({out[:200]})" if out else ""))

    # fork CI --------------------------------------------------------------------
    def approve_runs(self, card, picks, dry=False):
        """One line per picked PR; refused lines read '#N refused: ...'."""
        lines = []
        items = {str(i["num"]): i for i in card.get("items") or []}
        for num in picks:
            it = items.get(str(num))
            if not it:
                lines.append(f"#{num} refused: not on the card")
                continue
            try:
                p = self.gh.get(f"repos/{self.repo}/pulls/{num}", etag=False) or {}
                live = (p.get("head") or {}).get("sha", "")
                if p.get("state") != "open":
                    lines.append(f"#{num} refused: {p.get('state') or 'gone'}")
                    continue
                if live != it["head"]:
                    lines.append(f"#{num} refused: head moved to {live[:7] or 'nothing'}")
                    continue
                runs = self.gh.get(f"repos/{self.repo}/actions/runs?head_sha={live}&per_page=100", etag=False) or {}
                waiting = approvable_runs(runs.get("workflow_runs", []), self.repo, live)
                if dry:
                    lines.append(f"#{num} would approve {len(waiting)} runs at {live[:7]}" if waiting
                                 else f"#{num} nothing to approve at {live[:7]}")
                    continue
                done = []
                for r in waiting:
                    try:
                        self.gh.write("POST", f"repos/{self.repo}/actions/runs/{r['id']}/approve")
                        done.append(r)
                    except GhError as e:
                        if not NOT_APPROVABLE.search(str(e)):
                            raise
                        # GitHub says the run needs no approval (not a fork run, or already
                        # approved): nothing to do for it
                if not done:
                    lines.append(f"#{num} nothing to approve at {live[:7]}")
                    continue
                names = ", ".join(sorted({r.get("name", "?") for r in done}))
                lines.append(f"#{num} approved {len(done)} runs at {live[:7]}: {names}")
            except Exception as e:  # one PR's error never stops the others
                lines.append(f"#{num} error: {e}")
        return lines
