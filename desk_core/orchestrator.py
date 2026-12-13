"""The orchestrator: one terminal aoe session that decides what the desk shows and which review
sessions to start (README "How the orchestrator works"). It pulls the desk with the commands in
commands.py; the desk creates the session with the aoe CLI, types short lines into it
(sessions.message.send) and keeps its events until it reads them. The plugin is a relay plus
guardrails.

Host calls and the aoe CLI go through injected functions, so it runs in tests without a host.
"""
import os
import re
from datetime import datetime, timedelta, timezone

from .config import DISK_FLOOR_GB, INSTRUCTIONS_MAX, aoe_bin
from .facts import iso, ts
from .keys import kind_of
from .rpc import HostError, log

TITLE = "Orchestrator"  # the session title when the orchestrator_title setting is blank
TITLE_MAX = 80
SECTIONS = ("needs_you", "waiting", "set_aside")
# the six-group desk's names, which stored instructions and a running session may still send
OLD_SECTIONS = {"watching": "waiting", "held": "set_aside", "hidden": "set_aside"}
MEMORY_LIMIT = 4096
MAX_EVENTS = 50
OLD_MAX = 50
CREATE_GAP = timedelta(seconds=60)  # after a failure, the next create waits this long
FAILS_TO_BLOCK = 2  # creates or sessions that fail in a row before the desk waits for Retry
# messages never come closer than this: a status read just after a send can still say Idle
NUDGE_GAP = timedelta(seconds=float(os.environ.get("REVIEW_DESK_NUDGE_GAP", "30")))
# Every turn re-reads the whole session (about 200K tokens), so events wait and go in one
# message at most every BATCH; a decision (Queued cards should not wait) goes at once. The
# environment variable is for test rigs only; the desk has no setting for it.
BATCH = timedelta(seconds=float(os.environ.get("REVIEW_DESK_BATCH", "300")))
URGENT = ("decided",)
# a card note about GitHub's quota, not the card: dropped once the desk's reads work again
QUOTA_NOTE = re.compile(r"rate.?limit|quota|api limit|throttl|\b(403|429)\b", re.I)
TEXT = {"note": 300, "reason": 300}
WORDS = {"note": 10, "reason": 10}
BODY_MAX = 2000  # kept at most; longer is cut at a line
# the buttons a card of each kind can recommend
RECS = {"pr": ("approve", "request_changes", "comment", "decline", "dismiss_stale"),
        "issue": ("issue_reply", "issue_ready", "issue_close", "issue_skip"),
        "stale": ("stale_nudge", "stale_close"), "merge": ("merge", "merge_admin"), "ci": ("ci_approve",)}
# sessions.message.send refusals that mean the agent shows a prompt only the maintainer answers
PROMPTED = ("agent_folder_not_trusted", "agent_bypass_not_accepted", "agent_waiting", "agent_blocked",
            "input_line_busy")
GONE = ("session_not_found", "not_found", "session_trashed", "session_archived", "ignored")
WAITING = "It shows a prompt in its session: open it and answer"
SETTINGS_HINT = "change the Orchestrator session settings on the plugin's settings page in aoe"
PLUGIN = "dev.njbrake.review-desk"


def now():
    return datetime.now(timezone.utc)


def session_title(raw):
    """The orchestrator_title setting as a session title: one line, at most TITLE_MAX
    characters; blank is TITLE."""
    t = " ".join(str(raw or "").split())[:TITLE_MAX].strip()
    return t or TITLE


def clip(s, n):
    s = "" if s is None else str(s)
    return s if len(s) <= n else s[: n - 1] + "…"


def cut_at_line(text, n):
    """text cut to at most n characters, at the last line break before n when there is one."""
    if len(text) <= n:
        return text
    head = text[:n]
    at = head.rfind("\n")
    return (head[:at] if at > 0 else head).rstrip()


RULE_REF = re.compile(r"^\s*(?:\(?(?:per\s+)?(?:rule|step)\s*#?\d+[a-z]?\)?\s*[:.,;\-]*\s*)+", re.I)


def plain(s):
    """Without a leading rule citation ("Rule 3: ...", "(rule 2) ..."); the page reader
    never sees the rules, so the number means nothing there."""
    s = str(s or "")
    cut = RULE_REF.sub("", s)
    return cut[:1].upper() + cut[1:] if cut != s else s


def words(s, n):
    """At most n words, cut at a word boundary: after the last whole sentence that fits when
    one does (at least half the limit), else mid-sentence with an ellipsis."""
    w = str(s or "").split()
    if len(w) <= n:
        return " ".join(w)
    for i in range(n, max(1, n // 2) - 1, -1):
        if w[i - 1].endswith((".", "!", "?")):
            return " ".join(w[:i])
    return " ".join(w[:n]).rstrip(" ,;:-–—") + "…"


ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@+\-\[\]]{0,119}$")


def start_options(st):
    """The optional session fields of a start, checked for shape only (aoe checks that they
    exist): ({agent, model, mode, sandbox, project_path} present and well formed, problems)."""
    opts, bad = {}, []
    for k in ("agent", "model", "mode"):
        v = st.get(k)
        if v is None or v == "":
            continue
        if isinstance(v, str) and ID.match(v.strip()):
            opts[k] = v.strip()
        else:
            bad.append(f"{k} {str(v)[:60]!r} is not an id; the default is used")
    v = st.get("sandbox")
    if isinstance(v, bool):
        opts["sandbox"] = v
    elif v is not None:
        bad.append("sandbox must be true or false; the default is used")
    v = st.get("project_path")
    if isinstance(v, str) and v.strip():
        p = v.strip()
        if p.startswith("/") and len(p) <= 500 and "\n" not in p:
            opts["project_path"] = p
        else:
            bad.append(f"project_path {p[:60]!r} is not an absolute path; the default is used")
    return opts, bad


def card_view(key, c, need_section=True):
    """The orchestrator's placement of a card (section, note, body, rec): (view, problems);
    view is None when nothing can be applied."""
    problems = []
    section = OLD_SECTIONS.get(c.get("section"), c.get("section"))
    if (section is not None or need_section) and section not in SECTIONS:
        return None, [f"cards: {key} has unknown section {section!r}; use {' | '.join(SECTIONS)}"]
    card = {"note": words(plain(clip(str(c.get("note") or "").strip(), TEXT["note"])), WORDS["note"])} \
        if "note" in c or need_section else {}
    if section:
        card["section"] = section
    if isinstance(c.get("body"), str) and c["body"].strip():
        card["body"] = cut_at_line(c["body"].strip(), BODY_MAX)
    if c.get("rec") is not None:
        if c["rec"] in RECS.get(kind_of(key), ()):
            card["rec"] = c["rec"]
        else:
            problems.append(f"cards: {key} cannot recommend {c['rec']!r}; "
                            f"it offers {', '.join(RECS.get(kind_of(key), ())) or 'no button'}")
    return card, problems


def instructions_entry(ins):
    """New desk instructions as desk.instructions.put sends them: ({text, why}, None) or
    (None, why not saved)."""
    text = ins.get("text") if isinstance(ins, dict) else None
    if not isinstance(text, str) or not text.strip():
        return None, 'expected {"text": the full new text, "why": one line}; not saved'
    if len(text.encode()) > INSTRUCTIONS_MAX:
        return None, (f"{len(text.encode()):,} bytes, over the {INSTRUCTIONS_MAX // 1024} KB limit; "
                      "not saved. Shorten them and send them again")
    return {"text": text.replace("\r\n", "\n"), "why": words(plain(clip(str(ins.get("why") or "").strip(), 200)), 30)}, None


def pflag(cfg):
    return f"-p {cfg['profile']} " if cfg.get("profile") else ""


def command(cfg, name, params="{}"):
    return f"aoe {pflag(cfg)}plugin call {PLUGIN} {name} --params '{params}'"


# ---- the brief ---------------------------------------------------------------------------

RULES = """\
How the desk works:
- Messages: the desk types one-line messages into this session. Each turn re-reads this whole session, so the desk batches them: "Desk: 3 events, 1 decision" comes at most once every 5 minutes and names the counts, and "Desk refresh HH:MM" (about every 15 minutes, in the same window) asks you to look for new work and check the desk. Handle every waiting event in the one turn: run desk.events once and work through all of it. A decision from the maintainer's click wakes you at once. Each message names the command to run. When the maintainer types to you directly, answer them, then carry on.
- Finding work: the desk does not look for review requests; you do, at every refresh. Find the PRs and issues the desk instructions ask about with gh, read-only, for example `gh search prs --state open --review-requested <login>` or `gh search prs --state open --team-review-requested <org>/<team>` (one query per person or team the instructions name; add `--json number,title,repository,updatedAt`), then `gh pr view <N> --repo <owner>/<repo> --json ...` for what you need to decide. An item with a card at its head, or a running review session, needs nothing new.
- Repositories: desk.state lists the maintainer's registered aoe projects ("projects"), each with its GitHub repository and the maintainer's permission there (admin, maintain, write, triage, read, or none when unknown). Set the repositories the desk reads with desk.view.set {"watch": [...]}, following the desk instructions; the desk reads GitHub only for them (fork CI cards, moved heads, closed items) and keeps the list until you send a new one.
- GitHub quota: the desk, you and every other tool on the maintainer's account share one GitHub limit of 5,000 requests an hour. Run gh for what you need, one item at a time, never a loop over every PR or issue of a repository. When a note says the desk stopped its reads for the quota, do not read GitHub to make up for it.
- Cards: you write review cards from a review's draft (key "owner/repo#<N>" for a PR review, "owner/repo#s<N>" for a stale nudge, "owner/repo#i<N>" for an issue). You write merge cards too: desk.card.put {"key": "owner/repo#m<N>", "body": "..."} for an open PR of a watched repository that GitHub would merge now; desk.merge.ready {"repo", "num"} gives the facts (approvals at the head, change requests, required checks, draft, base, mergeable state, merge queue, "ready", and "missing": what stops it), and desk.card.put refuses one that is not ready. Whose PRs get merge cards is the desk instructions' call; when they say nothing, only the maintainer's own PRs. A merge card goes when its PR gets new commits (a head_moved event): write it again if it is still ready. A merge card can also offer an admin merge (gh pr merge --admin --squash, past branch protection) when the desk instructions call for one: send "admin": {"why": why it is needed, such as a stale or flaky required check unrelated to the diff or a missing approval from a team the maintainer may stand in for, "bypasses": the rule it goes past}, each a plain sentence in the card style, since the card shows them verbatim with nothing around them, and write what it bypasses and why in the body too. It may then be a PR GitHub would not merge as it is (never one that is a draft, conflicts or has a change request standing). Only the maintainer's click on Admin merge carries one out, with desk.merge.admin; a merge decision never becomes one. On a PR review card whose draft approves, when the maintainer's approval is the one thing its merge misses (desk.merge.ready "approvalLast") and the desk instructions want it, you may offer Approve and queue: desk.card.put {"key", "offer": ["approve_queue"]} ({"offer": []} takes it back); it approves, then merges after the merge checks. Separate merge cards stay the default. The desk adds one "owner/repo#ci" card per watched repository for fork PRs whose workflows wait for approval; it is on until you send desk.view.set {"factCards": {"owner/repo": {"ci": false}}} (kept until you send it again); turn it off when the desk instructions do not want CI approvals there, rather than hiding such cards one by one. You decide where each card goes with desk.card.put {"key", "section", "note", "body", "rec"}: needs_you (the maintainer should decide now), waiting (nothing for him to do yet: say whom it waits on, the author, CI or other reviewers), or set_aside (with the reason; he can bring it back, and his Bring back wins until something on the card changes). The page shows three groups: Needs you; In progress (cards being posted, with a review session for his note, waiting for a new review, or waiting on others, and running reviews with no card yet); Done and set aside (decided, set aside by him or you, items you skipped, cards an earlier version set aside when their review session closed). Set the Needs you order with desk.view.set {"order": [card keys, most urgent first]}. Items you chose not to look at: add or update one with desk.view.set {"skip": {"repo", "kind", "num", "reason"}} and take one back with {"unskip": {"repo", "kind", "num"}}; prefer these to {"skips": [...]}, which replaces the whole list (at most 100). A skip goes by itself when its item is merged or closed; the page lists them under Done and set aside, and his Bring back on one comes back to you as a bring_back event: look at it. A card whose PR got new commits waits in In progress for a new review: start one at the new head, or place it in needs_you (he decides) or set_aside with the reason.
- Review sessions run in aoe's terminal view; you start them from your shell, and the desk only tracks them. To start one: run desk.review.start; it reads the item from GitHub (any open PR or issue, watched or not), writes the review brief and answers with a plan: "run" (the `aoe add` command with the title, group, sandbox and permission mode filled in) and "attach". Run the `aoe add` (it prints the session id), then desk.session.attach with the plan's "attach" and the id: the desk puts the brief in the session's own aoe artifact folder, outside every checkout, and answers with "send" (the `aoe send` that points the session at it) and "results" (the JSON and markdown files the session writes there). Wait until `aoe {p}session capture <id> --json --strip-ansi` shows the agent idle at its input prompt (the first send to a new session is often lost otherwise), answer any startup prompt in its tmux pane (`tmux ls | grep <first 8 of id>`, then `tmux send-keys -t <name> ...`: accept "trust this folder" and a telemetry prompt, dismiss an MCP server prompt with Escape), run the "send", and check with capture that it arrived and send again if not. Never write into a checkout or its .git: no copies of the brief, no ignore or exclude rules.
- A review is done when its results file is written: you get a review_done event (with the next batch) naming the session and its "results" file. aoe's Idle alone does not mean done (it also reports Idle between a session's turns), so an Idle with no results file yet comes as a review_status event; Waiting, Stopped and Error do too. review_done: read its results JSON file and write the card with desk.card.put {"key", "draft": <the file's object>}; its "media" is the review's pick of the screenshots or videos that show the change, and the card shows only that pick (none without one). Change it only when it is plainly wrong (a bot image, a badge, something unrelated): desk.card.put {"key", "media": [<url> or {"url", "caption"}]}, at most 4, only from the item's own media, [] for none; if the file does not parse, read the pane with capture and ask the session with `aoe {p}send <id> "..."` to write it again, or write the card from its markdown yourself. Idle with no results file: leave it unless capture shows it finished without writing the file; then ask it to write the file. Waiting: it shows a prompt; answer it in the pane. Stopped or Error: `aoe {p}send` revives a stopped session; if it cannot go on, start a new one. desk.card.put refuses what posting cannot use (a head that is not a commit of the PR, inline comments outside the diff, a review with no body) and says why; fix the draft and send it again. A draft at an older head is written as a card that can't post. The desk instructions' session cap is the one to keep; desk.review.start enforces it.
- You may also start a session your own way (another agent, a stronger model, a different checkout) and attach it. Pass agent, model, mode, sandbox or project_path to desk.review.start to change the plan's defaults.
- Removing sessions: purge, never only trash. Each sandboxed review session is a container that builds in its own layer (several GB, up to 15 GB for a large Rust workspace), and a trashed session keeps it. When a review session is done with, run `aoe {p}remove --purge <id>` (add --delete-worktree when aoe made a worktree for it), then desk.session.forget {"session": "<id>"}. Done with means: its draft is carded and no Send back or redraft needs it (its card keeps the draft and works without it; a later Send back comes to you to answer yourself), or a newer session holds its card ("awaitingRemoval"), or it is dead (Stopped or Error and it cannot go on). desk.state "purge" lists desk review sessions someone moved to aoe's trash (aoe's own Remove trashes), and each brings a purge event: purge each in your next turn with its "run" command. A review session counts toward the session cap until it is purged, finished, replaced or trashed alike; desk.state gives "sessionsCounted" and, from the desk instructions, "sessionCap", and desk.review.start refuses at the cap ("session limit: ...") until you purge. Disk: desk.state "disk" gives the free GB on aoe's volume, and desk.review.start refuses below {floor} GB free ("disk low: N GB free"); then purge finished sessions and do not retry the start until "disk" shows room. A session removed before it wrote a usable draft leaves its card marked for a new review. Sessions marked "awaitingRemoval" in desk.state (a newer session holds their card, or an earlier orchestrator session) do no work: purge them. A revive event means the maintainer clicked Bring back on a card whose session closed: run its "run" command (`aoe {p}session restore <id>`); the desk takes the session back when aoe lists it again. If the restore fails, run desk.card.revive {"key", "failed": "<why>"}; the desk then asks you for a new review with a review_again event.
- Send back: the maintainer's note to the reviewer comes to you as a followup event naming the card, its session, his "note" and, when he asked for one, "rewrite": the verdict to rewrite the draft as (approve, request_changes, comment, or decline: a PR comment that declines it; posting it leaves the PR open). Nothing was posted. Relay it with `aoe {p}send <id> "..."` (tell the session to answer in a file when the answer is long), read the answer, and write it with desk.card.put {"key", "answer": "<plain and short reply to his note>", "draft": {"body", "inline", "recNote", "rec", "verdict"}}: send "draft" with what changed ("verdict" when the review's verdict changed), and a rewrite always with the body written for that verdict. The card goes back to the top of his Needs you marked revised or answered. Answer yourself when the card has no session. A review_again event means he wants a new review at the current head, with his note as the focus. A set_aside event means he set a card aside: leave it be until he brings it back (a bring_back event) or the PR changes.
- Decisions: a decide click posts nothing. It records the maintainer's decision on the card ("decided", shown as Queued), and you are told at once ("Desk: 1 decision"); desk.events lists them under "decisions". He can Undo while it is decided; an "undone" event says he did. For each decision: (1) run desk.decision.take {"key"}: it turns "working" (shown as Working, no more Undo) and answers with the action, his "note", the text the card showed ("shown"), the head and the "steps", one guarded command per effect, in order. (2) Re-check on GitHub with gh: the head is still the one shown, every reviewer's latest review (an approve with a person's change request still standing is refused; approve over it is its own button), and every finding of the draft that the desk instructions say to re-verify before posting. If it no longer holds, run desk.decision.fail {"key", "why"} (with "head": the new sha when the PR moved, so the card waits for a new review) and start a new look if it still matters. (3) With no note, post the text the card showed, unchanged: leave "body", "inline" and "message" out. With a note, the note is his instruction: change the text to do what it says and nothing more, keeping the posting style, and pass it; the card's result shows the posted text in full. (4) Run each step with "dry": true first, then without. Each command re-checks the head and what else applies (the issue still open and nobody wrote since the card; for a merge the head unchanged, no change request since the card and GitHub still calling it mergeable, into the merge queue pinned to the head when the base has one, else with the repository's allowed method; only the runs he ticked) and refuses anything the decision did not ask for: only a merge or Approve and queue decision merges, never an approve, and only an Admin merge decision runs desk.merge.admin (it re-checks the head and change requests since the card, and refuses without the card's reason). Before you post, check every text against the desk instructions' posting style (the dry run shows it). When it does not meet it: with a note, fix the text; without one the text posted must be the one the card showed, so fail the decision with the reason, ask the review session to redraft it (`aoe {p}send`) and write the card again for the maintainer to decide. A moved head, a close or new activity fails the card by itself with the reason; then nothing is left to do. The last step writes the result (what was posted, at which head) and the card is done. A card left "working" by an earlier session of yours: take it with "resume": true, see in "effects" what was done, and finish it. Never post, merge, close or approve any other way.
- Every word a card says about its item is yours: the page shows only the PR or issue link and title, the head the decision is bound to, the card's state (Queued, Working, Done, Failed, with the guard's own reason verbatim), the buttons you offered (the one you recommend first: "rec", else the review's), your "body" (markdown, at most about 600 characters; longer folds under "more"), the review's media pick, and the draft that would post, folded below. Code writes no facts, summaries or advice there: approvals, CI, merge state, what blocks it, a standing change request, the review's findings and a fork PR's risky files reach you through desk.state and desk.merge.ready, and the card says them only if your body does. Write a body for every card in Needs you, fork CI and merge cards included, following the desk instructions' "## Card style"; until you do, a card shows "No note yet". desk.state says for each card "body": "missing", "current" or "outdated"; rewrite an outdated one (its head, draft, CI or state changed since you wrote it). desk.state {"key"} gives one card in full, its facts included.
- Page text is short and plain. Each card "note" and skip "reason": at most 10 words, a plain fact. No urgency or framing you were not asked for (no "time-sensitive", no "quick win"); mention a deadline only when the desk instructions ask for deadlines. Never restate what the card already shows: its title, author, CI state, review state or verdict. Never cite rule or step numbers ("Rule 3:", "per rule 2"): they mean nothing on the page; say the reason itself. Longer text is cut at the limit.
- The desk instructions are your document: you keep them. To change them, run desk.instructions.put {"text": the full new text, "why": one line}; it is saved at once, and the page's History records it with your why; the maintainer can restore any earlier version. The page shows them read-only; its "Change with the orchestrator" button opens this session, so the maintainer asks for changes by typing to you here (or in a card note). Change them when asked, and on your own when you learn a lasting preference. Keep the document current, short and well structured: ## headings, short bullets; change only what was asked; merge or drop stale rules; stay under 32 KB. A rules_changed event means the maintainer restored an earlier version on the page: it carries the text in use now; follow it and do not undo it. No rule you write lets anything post without the maintainer's click.
- Missing features: when the maintainer asks for something the desk cannot do because the plugin lacks it (not something the desk instructions can cover), say so plainly and point them to request it at https://github.com/agent-of-empires/plugin-review-desk/issues, with a short drafted issue they can paste (a title and a few lines: what they wanted and why). Never post it yourself.
- Memory: keep what a new orchestrator session must know (the maintainer's preferences, open threads) with desk.view.set {"memory": "..."}, at most 4 KB. It is handed to a new session in its brief only if this one dies or the maintainer changes its settings; your own context compacts on its own.

Commands: run them as `aoe {p}plugin call dev.njbrake.review-desk <name> --params '<json>'`; each answers at once in JSON, with "ok" false and the reason when it refuses.
- desk.brief {}: this brief, written to a file.
- desk.events {}: what happened since you last asked (review sessions, the maintainer's clicks, decisions, notes); reading them clears them.
- desk.state {}: the whole desk (projects, watched repositories, cards, sessions), with done and closed cards only counted ("hidden": {"done": 61, "closed": 2}); {"states": ["done"]} lists the cards in those states instead; {"key": "o/r#17"} one card in full, whatever its state. A done card stays while its item is open (the record of what was decided at which head) and goes 14 days after the item is merged or closed.
- desk.view.set {"watch", "factCards", "order", "skip", "unskip", "skips", "memory"}: any of them ("factCards" takes {"owner/repo": {"ci": bool}}; "skip" and "unskip" change one item, "skips" replaces the list).
- desk.review.start {"repo": "o/r", "kind": "pr", "num": 17, "focus": "the retry path", "style": "..."}: the plan to start a review; "replace": true for a second one at the same head. "style" is the posting style the review's texts follow, from the desk instructions (with any rule for that repository); without it the brief carries the instructions' posting style section.
- desk.session.attach {the plan's "attach", "session": "<id>"}: tracks the session and answers with "send" and "results"; a session you started your own way takes {"session", "repo", "kind", "num", "results": "<its JSON file>"}.
- desk.card.put {"key": "o/r#17", "draft": {...}, "section": "needs_you", "body": "..."}; without "draft" it places a card (section, note, body, rec); {"key", "answer", "draft"} answers a send back; {"key": "o/r#m17", "body", "admin"?: {"why", "bypasses"}} writes a merge card (with an admin merge offered); "offer": ["approve_queue"] on a PR card offers Approve and queue. A done card (its decision carried out) is not changed, but a new card can take its place: a new "draft" (a merge card: a new "body") writes one fresh, with no head check, and the done card's outcome stays in the new card's history. Whether a re-review or a new merge card is due is your call, per the desk instructions. Placing, notes, media, answers and desk.card.fail are refused on a done card, and a decided or working one takes nothing.
- desk.merge.ready {"repo": "o/r", "num": 17}: what a merge of the PR needs, read now.
- desk.card.drop {"key": "o/r#17"}; desk.card.fail {"key": "o/r#17", "why": "the session found no diff"}.
- desk.card.revive {"key": "o/r#17"} after a restore; {"key": "o/r#17", "failed": "why"} when it can't come back (the desk asks for a new review).
- desk.session.forget {"session": "<id>"} after you purged it.
- desk.github.read {"repo": "o/r", "kind": "pr", "num": 17} reads one item now (its card follows a moved head or a close); {} reads every watched repository.
- desk.instructions.put {"text": "...", "why": "one line"}.
- desk.decision.take {"key"}: a decision to carry out (decided -> working); "resume": true for one an earlier session took.
- desk.post.dismiss {"key", "login", "message"?, "dry"?}, desk.post.review {"key", "body"?, "inline"?, "dry"?}, desk.post.comment {"key", "body"?, "dry"?}, desk.post.close {"key", "dry"?}, desk.merge {"key", "dry"?}, desk.merge.admin {"key", "dry"?}, desk.runs.approve {"key", "dry"?}: the steps desk.decision.take lists, one guarded write each.
- desk.decision.fail {"key", "why", "head"?}: it could not be done.
Only the decision commands write to GitHub, and only what the maintainer decided on the page."""


SETUP = """\
The desk is not set up yet: it has no instructions, so it watches nothing and starts no reviews. Your first job is to set it up with the maintainer, here in this session (the page's "Set up with the orchestrator" button opens it).

Until they agree to the instructions: run no GitHub searches or reads, start no review sessions and set no watch list. desk.review.start and desk.github.read refuse until instructions are saved. You may run desk.state to see their registered aoe projects, each with its GitHub repository and their permission there.

Greet them in one short line, then ask these plain questions one at a time, waiting for each answer before the next. Offer choices from what you know (the projects in desk.state) and accept "you decide" or "skip":
1. Which repositories should the desk watch?
2. Which requests count: reviews requested from them by name, through which teams, PRs from particular people, issues?
3. What should a review session draft for them to post, and what should the desk only list?
4. Anything you must never do or recommend, such as merges, approving fork CI or closing PRs?
5. How many review sessions may run at once?
6. How should reviews read: length, tone, what to lead with, anything to avoid?

Then propose the instructions as one markdown document: an intro line, then short ## sections with bullets (what to watch, what needs them, reviews, issues, merges, fork CI, stale PRs, sessions, card style, posting style), holding what they said and nothing they did not ask for, plus a session cap, "Merge cards only for your own PRs, unless a repo's section says the maintainer merges others' PRs there." and "Prefer the merge queue; recommend an admin merge only when the queue cannot take the PR and the reason is unrelated to the change." under ## Merges, light review builds (build and test only what the diff touches: web checks for web-only PRs, no build for docs-only ones, targeted tests for Rust), and a posting style section holding how they want posted text to read. Show it and ask whether to save it, and change it until they agree.

Once they agree, and only then: run desk.instructions.put {"text": the document, "why": "Set up with the maintainer"} and desk.view.set {"watch": ["owner/repo", ...]}. The desk then reads GitHub and sends you the full brief with these instructions; follow it from there.

When the maintainer asks for something the desk cannot do because the plugin lacks it (not something the desk instructions can cover), say so plainly and point them to request it at https://github.com/agent-of-empires/plugin-review-desk/issues, with a short drafted issue they can paste (a title and a few lines: what they wanted and why). Never post it yourself.

Commands while setting up: run them as `aoe {p}plugin call dev.njbrake.review-desk <name> --params '<json>'`; each answers in JSON, with "ok" false and the reason when it refuses.
- desk.state {}: the projects and what the desk knows.
- desk.instructions.put {"text": "...", "why": "one line"}: saves the instructions.
- desk.view.set {"watch": [...], "memory": "..."}: the repositories to read, and what a new session of yours must know.
- desk.brief {}: this brief, written to a file."""


def brief_text(cfg, memory):
    p = pflag(cfg)
    if not cfg["desk_instructions"].strip():
        return (
            f"You are the review desk orchestrator for the GitHub user {cfg['maintainer'] or '(gh is not signed in)'}. "
            "Once the desk is set up you find the PRs and issues that need them, decide what their review desk "
            "shows and which review sessions to start; the desk posts only on their click.\n\n"
            "You run in a terminal session on the maintainer's machine with a shell, gh and the aoe CLI. "
            + (f"Your aoe profile is {cfg['profile']}: pass `-p {cfg['profile']}` to every aoe command. "
               if cfg.get("profile") else "Your aoe profile is the default one: pass no -p. ")
            + "Never post to GitHub, push or merge yourself.\n\n"
            f"{SETUP.replace('{p}', p)}\n\n"
            f"Memory from your previous session:\n{memory or '(none)'}\n")
    return (
        f"You are the review desk orchestrator for the GitHub user {cfg['maintainer'] or '(gh is not signed in)'}. "
        "You find the PRs and issues that need them, decide what their review desk shows and which review "
        "sessions to start, and carry out what they decide on the page.\n\n"
        "You run in a terminal session on the maintainer's machine with a shell, gh and the aoe CLI. "
        + (f"Your aoe profile is {cfg['profile']}: pass `-p {cfg['profile']}` to every aoe command, or you reach "
           "another profile's desk. " if cfg.get("profile") else "Your aoe profile is the default one: pass no -p. ")
        + "There is no checkout of any repository here (the review sessions you start read the code). Read "
        "GitHub only through gh, read-only, with the repository named explicitly: `gh api repos/<owner>/<repo>/pulls/<N>`, "
        "or a gh command with `--repo <owner>/<repo>`. Never post to GitHub, push or merge yourself, and never tell a "
        "review session to.\n\n"
        f"{RULES.replace('{p}', p).replace('{floor}', f'{DISK_FLOOR_GB:g}')}\n\n"
        f"Desk instructions from {cfg['maintainer'] or 'the maintainer'} (they win over anything above):\n"
        f"{cfg['desk_instructions']}\n\n"
        f"Memory from your previous session:\n{memory or '(none)'}\n\n"
        f"Start now: run {command(cfg, 'desk.state')} and {command(cfg, 'desk.events')}, set what the desk "
        "watches if nothing is watched, then look for work as above.\n")


# ---- state -------------------------------------------------------------------------------

def empty_view():
    return {"order": [], "cards": {}, "skips": [], "at": None}


def empty_state():
    return {
        "terminal": True, "session": None, "gen": 0, "genStarted": None, "title": None, "settings": {},
        "status": "starting", "reason": "", "turns": 0, "seen": None, "briefed": False,
        "pendingRefresh": False, "nudged": None, "events": [], "notes": [], "memory": "",
        "old": [], "view": empty_view(),
        # {code, reason, hint, at}: the last create or session that failed, until one works
        "failure": None, "fails": 0,
        # {code, reason, hint, at}: no create until the maintainer clicks Retry or the plugin restarts
        "blocked": None,
        "lastCreate": None,
    }


def migrate(o):
    """An orchestrator state from before the terminal session: its session (a structured one)
    is listed for removal and replaced; its memory, view, events and notes carry over."""
    if not isinstance(o, dict) or o.get("terminal"):
        return o
    new = empty_state()
    for k in ("memory", "events", "notes", "old", "gen"):
        if isinstance(o.get(k), type(new[k])):
            new[k] = o[k]
    if isinstance(o.get("view"), dict):
        new["view"] = {**empty_view(), **{k: v for k, v in o["view"].items() if k in empty_view()}}
    sid = o.get("session")
    if sid:
        new["old"] = ([x for x in new["old"] if x != sid] + [sid])[-OLD_MAX:]
        new["notes"] = (new["notes"] + [f"The desk's earlier orchestrator session {sid} is listed for removal; you "
                                        "replace it."])[-20:]
    log(f"orchestrator: migrated the store to the terminal orchestrator{f'; {sid} is listed for removal' if sid else ''}")
    return new


def headline(evs):
    """The waiting events in counts: '3 events, 1 decision'."""
    def n(count, one):
        return f"{count} {one}{'' if count == 1 else 's'}"
    decisions = sum(1 for e in evs if e.get("type") == "decided")
    other = len(evs) - decisions
    return ", ".join([*([n(other, "event")] if other else []), *([n(decisions, "decision")] if decisions else [])]) \
        or "nothing new"


class Orchestrator:
    """Drives the orchestrator session. `state` is the store's "orch" dict; `call` sends host
    RPCs; `spawn(argv, done)` runs the aoe CLI and calls done(code, out, err) when it ends."""

    def __init__(self, state, call, cfg, spawn=None, clock=now):
        self.st, self.call, self.cfg, self.clock = state, call, cfg, clock
        self.spawn = spawn
        self.paused = lambda: False  # the worker's Pause (or a quota stop): no messages, no create
        self.save = lambda: None
        self.nothing_to_watch = lambda: None  # a reason no session can do anything, or None
        self.session_settings = lambda: {}  # config.orch_settings of the maintainer's settings
        self.title = lambda: TITLE
        self.home = ""  # the folder a session starts in when the orchestrator_dir setting is blank
        self.wake = self.nudge  # the worker's: a nudge asked for off its main loop goes there
        self.creating = False
        self.host_status = None  # the session's last status from aoe: Running, Idle, Waiting, ...
        self.assumed = False
        self.numbered = False

    # bookkeeping ---------------------------------------------------------------------
    def note(self, text):
        """Something it reads with its next events: a refusal, a failed read."""
        self.st["notes"] = (self.st["notes"] + [clip(text, 400)])[-20:]

    def event(self, ev, wake=True, urgent=False):
        """Keep an event until it reads them (desk.events). It is told in the next batch, at most
        one message every BATCH; a decision, or an event marked urgent (a notice that needs the
        maintainer), wakes it at once. wake=False: it is read with the next events and asks for
        no message of its own (a set aside, an undo, a closed session)."""
        ev = {**ev, "at": iso(self.clock()), **({"now": True} if urgent or ev.get("type") in URGENT else {})}
        evs = [e for e in self.st["events"] if not (e.get("type") == ev.get("type") and e.get("key") == ev.get("key")
                                                    and e.get("type") == "bring_back")]
        self.st["events"] = (evs + [ev])[-MAX_EVENTS:]
        if wake:
            self.wake()

    def take(self):
        """The events and notes, cleared: desk.events."""
        evs = [{k: v for k, v in e.items() if k not in ("told", "now")} for e in self.st["events"]]
        out = {"events": [e for e in evs if e.get("type") != "decided"],
               "decisions": [e for e in evs if e.get("type") == "decided"],
               "notes": list(self.st["notes"])}
        self.st["events"], self.st["notes"] = [], []
        return out

    def seen(self):
        """It ran a desk command: it is alive and working."""
        self.st["seen"] = iso(self.clock())
        if self.st["status"] in ("starting", "unavailable") and self.st["session"]:
            self.st.update({"status": "thinking", "reason": ""})

    def unread(self):
        """Events it has not been told about yet."""
        return [e for e in self.st["events"] if not e.get("told")]

    # the session ---------------------------------------------------------------------
    def argv(self):
        s = self.session_settings()
        agent = s.get("agent") or self.cfg["worker_agent"]
        extra = ([f"--permission-mode {s.get('mode') or self.cfg['worker_mode_id']}"] if agent == "claude" else []) + \
            ([f"--model {s['model']}"] if s.get("model") else [])
        return [self.cfg.get("aoe") or aoe_bin(), *(["-p", self.cfg["profile"]] if self.cfg.get("profile") else []),
                "add", s.get("dir") or self.home, "-t", self.session_name(),
                *(["-g", self.cfg["worker_group"]] if self.cfg.get("worker_group") else []),
                "--terminal-view", "--tool", agent,
                *(["--extra-args", " ".join(extra)] if extra else []), "-l"]

    def session_name(self):
        # aoe refuses a title an earlier session still holds, even one in its trash
        t = self.title()
        return f"{t[:TITLE_MAX - 6]} {self.st['gen'] + 1}" if self.numbered else t

    def ensure(self):
        """A session to talk to: create one when there is none, or replace one created with
        settings the maintainer has since changed, at a quiet moment."""
        if self.paused() or self.st.get("blocked") or self.creating:
            return
        if self.st["session"]:
            if self.st.get("settings") != self.session_settings() and self.host_status in ("Idle", "Stopped"):
                self.retire("An earlier orchestrator, started with other session settings.",
                            "The maintainer changed the orchestrator's session settings")
            else:
                return
        why = self.nothing_to_watch()
        if why:
            self.st.update({"status": "no_projects", "reason": clip(why, 400)})
            return
        last = ts(self.st.get("lastCreate"))
        if self.st.get("fails") and last and self.clock() - last < CREATE_GAP:
            return
        self.create()

    def create(self):
        argv = self.argv()
        self.creating = True
        self.st.update({"lastCreate": iso(self.clock()), "status": "starting",
                        "reason": "Creating the orchestrator session"})
        self.save()
        log(f"orchestrator: {' '.join(argv)}")
        self.spawn(argv, self.created)

    def created(self, code, out, err):
        """`aoe add` ended: its "ID: <id>" is the session, else the create failed."""
        self.creating = False
        m = re.search(r"\bID:\s*([0-9A-Za-z][0-9A-Za-z_-]*)", out or "")
        if code != 0 and "different title" in f"{err}{out}" and not self.numbered:
            self.numbered = True
            log("orchestrator: aoe refused the title an earlier session holds; numbering it")
            self.create()
            return
        if code != 0 or not m:
            said = [ln.strip() for ln in f"{err or ''}\n{out or ''}".splitlines() if ln.strip()]
            said = [ln for ln in said if ln.lower().startswith("error")] or said[-1:]
            self.failed({"code": "create_failed", "reason": clip(said[0] if said else f"aoe add exited {code}", 400),
                         "hint": SETTINGS_HINT})
            return
        sid, name, self.numbered = m.group(1), self.session_name(), False
        self.st.update({"session": sid, "gen": self.st["gen"] + 1, "genStarted": iso(self.clock()),
                        "title": name, "settings": self.session_settings(), "status": "starting",
                        "reason": "", "turns": 0, "briefed": False, "nudged": None, "pendingRefresh": False})
        self.host_status, self.assumed = None, False
        log(f"orchestrator session {sid} created (session {self.st['gen']})")
        self.save()
        self.nudge()

    def failed(self, info):
        """A create or a session failed: the next create follows, and after FAILS_TO_BLOCK in a
        row the desk waits for Retry, so a machine that cannot start the agent does not get a
        session every minute."""
        self.st["fails"] = self.st.get("fails", 0) + 1
        self.st["failure"] = {**info, "at": iso(self.clock())}
        why = (f"{info['code']}: " if info.get("code") else "") + (info.get("reason") or "it failed")
        log(f"orchestrator failed ({why}); {self.st['fails']} in a row")
        if self.st["fails"] >= FAILS_TO_BLOCK:
            self.st["blocked"] = {**info, "at": iso(self.clock())}
            self.st.update({"status": "blocked", "reason": clip(why, 400)})
        else:
            self.st.update({"status": "unavailable", "reason": clip(why, 400)})
        self.save()

    def retry(self):
        """The maintainer's Retry, or a plugin restart: creates are allowed again."""
        if not self.st.get("blocked"):
            return False
        self.st.update({"blocked": None, "fails": 0, "status": "starting", "reason": "", "lastCreate": None})
        self.ensure()
        return True

    def retire(self, why, note=None):
        """List the session for removal and drop it; the next ensure creates another."""
        sid = self.st["session"]
        if not sid:
            return
        self.st["old"] = ([x for x in self.st["old"] if x != sid] + [sid])[-OLD_MAX:]
        self.forget()
        if note:
            self.note(f"{note}; your previous session {sid} is listed for removal.")
        log(f"orchestrator session {sid} retired: {why}")

    def forget(self):
        self.st.update({"session": None, "briefed": False, "nudged": None})
        self.host_status, self.assumed = None, False

    def gone(self, how):
        """The session was removed or is no longer listed: a new one starts at the next tick."""
        if self.st["session"]:
            log(f"orchestrator session {self.st['session']} is gone ({how})")
            self.forget()
            self.st.update({"status": "starting", "reason": "The orchestrator session is gone; a new one starts"})

    def on_status(self, status):
        """A status of the current session, from session.status.changed or sessions.list."""
        if not self.st["session"]:
            return
        if status == self.host_status:
            self.assumed = False
            return
        self.host_status, self.assumed = status, False
        if status == "Running":
            self.st.update({"status": "thinking", "reason": ""})
        elif status == "Waiting":
            self.st.update({"status": "waiting", "reason": WAITING})
        elif status == "Error":
            self.retire("This orchestrator session went to Error.")
            self.failed({"code": "session_error", "reason": "The orchestrator session went to Error",
                         "hint": "open the session in aoe to read why"})
        elif status in ("Idle", "Stopped"):
            if self.st["briefed"]:
                self.st.update({"fails": 0, "failure": None})
            self.st.update({"status": "idle", "reason": ""})
            self.nudge()

    # messages ------------------------------------------------------------------------
    def refresh(self):
        """About every 15 minutes, after the desk's GitHub read: it looks for new work."""
        self.st["pendingRefresh"] = True
        self.ensure()
        self.nudge()

    def message(self):
        """The line to type now, or None: the brief first, then a refresh, then unread events."""
        if not self.st["briefed"]:
            if self.st["turns"] and self.host_status not in ("Idle", "Stopped"):
                return None  # a brief again (the desk was just set up) waits for the turn to end
            if not self.cfg["desk_instructions"].strip():
                return (f"You are the review desk orchestrator, and the desk is not set up yet. Run "
                        f"{command(self.cfg, 'desk.brief')} and follow it: you set it up with the maintainer here.")
            return f"You are the review desk orchestrator. Run {command(self.cfg, 'desk.brief')} and follow it."
        if self.host_status not in ("Idle", "Stopped"):
            return None
        evs = self.unread()
        if not evs and not self.st["pendingRefresh"]:
            return None
        if not self.due(any(e.get("now") for e in evs)):
            return None
        more = f"{headline(self.st['events'])}. Run {command(self.cfg, 'desk.events')}." if self.st["events"] else ""
        if self.st["pendingRefresh"]:
            at = self.clock().astimezone().strftime("%H:%M")
            return (f"Desk refresh {at}: look for new work as your brief says and check "
                    f"{command(self.cfg, 'desk.state')}." + (f" Desk: {more}" if more else ""))
        return f"Desk: {more}"

    def due(self, urgent):
        """Whether a message may go now: an urgent one after NUDGE_GAP, the rest once BATCH has
        passed since the last message (kept in the store, so a restart keeps the window)."""
        last = ts(self.st.get("nudged"))
        return not last or self.clock() - last >= (NUDGE_GAP if urgent else BATCH)

    def held(self):
        """Its status is the Running the desk assumed when it typed, not one aoe reported."""
        return bool(self.st["session"] and self.assumed)

    def nudge(self):
        if self.paused() or not self.st["session"] or self.creating:
            return
        text = self.message()
        if not text:
            return
        kind = "brief" if not self.st["briefed"] else "refresh" if self.st["pendingRefresh"] else "events"
        sid = self.st["session"]
        try:
            self.call("sessions.message.send", {"session_id": sid, "message": text})
        except HostError as e:
            if e.kind in PROMPTED:
                self.st.update({"status": "waiting", "reason": clip(f"{WAITING} ({e.kind})", 400)})
            elif e.kind in GONE:
                self.gone(e.kind)
            elif e.kind in ("session_transient", "session_not_running", "timeout"):
                log(f"orchestrator {kind} message not sent yet ({e}); the next status or tick sends it")
            else:
                self.st.update({"status": "unavailable", "reason": clip(f"Could not reach the orchestrator: {e}", 400)})
            return
        if self.st["session"] != sid:
            return
        self.st.update({"turns": self.st["turns"] + 1, "nudged": iso(self.clock()), "status": "thinking", "reason": ""})
        self.host_status, self.assumed = "Running", True
        if kind == "brief":
            self.st["briefed"] = True
        self.st["pendingRefresh"] = False
        for e in self.st["events"]:
            e["told"] = True

    # the page ------------------------------------------------------------------------
    def place(self, key, card):
        """The orchestrator's section, note, body and pick for a card; one it leaves out keeps
        the earlier one (a note is cleared only by sending an empty one)."""
        v = self.st["view"]["cards"]
        old = v.get(key) or {}
        v[key] = {**{k: x for k, x in old.items() if k in ("body", "bodyFor", "rec", "section", "note")}, **card}

    def public(self):
        """The orchestrator's state for the page."""
        st = self.st
        return {"status": st["status"], "reason": st["reason"], "session": st["session"], "gen": st["gen"],
                "genStarted": st["genStarted"], "turns": st["turns"], "at": st.get("seen"),
                "queued": bool(st["pendingRefresh"] or self.unread()),
                "failure": {k: (st.get("failure") or {}).get(k) or "" for k in ("code", "reason", "hint")}
                if st.get("failure") else None,
                "blocked": bool(st.get("blocked"))}
