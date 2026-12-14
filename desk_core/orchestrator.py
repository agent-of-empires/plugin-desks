"""The orchestrator: one terminal aoe session that decides what the desk shows and which
sessions to start (docs/framework.md "What the core owns"). It pulls the desk with the commands in
commands.py; the desk creates the session with the aoe CLI, types short lines into it
(sessions.message.send) and keeps its events until it reads them. The plugin is a relay plus
guardrails.

Host calls and the aoe CLI go through injected functions, so it runs in tests without a host.
"""
import os
import re
from datetime import datetime, timedelta, timezone

from .config import DISK_FLOOR_GB, INSTRUCTIONS_MAX, PLUGIN_ID, aoe_bin
from .facts import iso, ts
from .rpc import HostError, log

TITLE = "Orchestrator"  # the session title when neither the desk nor the setting names one
TITLE_MAX = 80
MEMORY_LIMIT = 4096
MAX_EVENTS = 50
OLD_MAX = 50
CREATE_GAP = timedelta(seconds=60)  # after a failure, the next create waits this long
FAILS_TO_BLOCK = 2  # creates or sessions that fail in a row before the desk waits for Retry
# messages never come closer than this: a status read just after a send can still say Idle
NUDGE_GAP = timedelta(seconds=float(os.environ.get("DESK_NUDGE_GAP", "30")))
# Every turn re-reads the whole session, so events wait and go in one message at most every
# BATCH; a decision, an intake and an urgent event go at once. The environment variable is for
# test rigs only; the desk has no setting for it.
BATCH = timedelta(seconds=float(os.environ.get("DESK_BATCH", "300")))
URGENT = ("decided", "intake")
# a note about GitHub's quota, not the item: dropped once the desk's reads work again
QUOTA_NOTE = re.compile(r"rate.?limit|quota|api limit|throttl|\b(403|429)\b", re.I)
NOTE_WORDS = 10
BODY_MAX = 2000  # kept at most; longer is cut at a line
# sessions.message.send refusals that mean the agent shows a prompt only the maintainer answers
PROMPTED = ("agent_folder_not_trusted", "agent_bypass_not_accepted", "agent_waiting", "agent_blocked",
            "input_line_busy")
GONE = ("session_not_found", "not_found", "session_trashed", "session_archived", "ignored")
WAITING = "It shows a prompt in its session: open it and answer"
SETTINGS_HINT = "change the Orchestrator session settings on the plugin's settings page in aoe"


def now():
    return datetime.now(timezone.utc)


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
    """Without a leading rule citation ("Rule 3: ...", "(rule 2) ..."); the page reader never
    sees the rules, so the number means nothing there."""
    s = str(s or "")
    cut = RULE_REF.sub("", s)
    return cut[:1].upper() + cut[1:] if cut != s else s


def words(s, n):
    """At most n words, cut at a word boundary: after the last whole sentence that fits when one
    does (at least half the limit), else mid-sentence with an ellipsis."""
    w = str(s or "").split()
    if len(w) <= n:
        return " ".join(w)
    for i in range(n, max(1, n // 2) - 1, -1):
        if w[i - 1].endswith((".", "!", "?")):
            return " ".join(w[:i])
    return " ".join(w[:n]).rstrip(" ,;:-") + "…"


def note_of(s):
    """A card note: plain, at most NOTE_WORDS words."""
    return words(plain(clip(str(s or "").strip(), 300)), NOTE_WORDS)


ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@+\-\[\]]{0,119}$")


def start_options(st):
    """The optional fields of a start's suggested `aoe add`, checked for shape only (aoe checks
    that they exist): ({tool, sandbox} present and well formed, problems). "agent" is an older
    name for "tool"."""
    opts, bad = {}, []
    if isinstance(st.get("sandbox"), bool):
        opts["sandbox"] = st["sandbox"]
    for k in ("tool", "agent"):
        v = st.get(k)
        if v is None or v == "":
            continue
        if isinstance(v, str) and ID.match(v.strip()):
            opts[k] = v.strip()
        else:
            bad.append(f"{k} {str(v)[:60]!r} is not an id")
    if "agent" in opts:
        opts.setdefault("tool", opts.pop("agent"))
    opts.pop("agent", None)
    return opts, bad


def instructions_entry(ins):
    """New desk instructions as instructions.put sends them: ({text, why}, None) or (None, why not)."""
    text = ins.get("text") if isinstance(ins, dict) else None
    if not isinstance(text, str) or not text.strip():
        return None, 'expected {"text": the full new text, "why": one line}; not saved'
    if len(text.encode()) > INSTRUCTIONS_MAX:
        return None, (f"{len(text.encode()):,} bytes, over the {INSTRUCTIONS_MAX // 1024} KB limit; "
                      "not saved. Shorten them and send them again")
    return {"text": text.replace("\r\n", "\n"), "why": words(plain(clip(str(ins.get("why") or "").strip(), 200)), 30)}, None


def pflag(cfg):
    return f"-p {cfg['profile']} " if cfg.get("profile") else ""


def command(cfg, desk, name, params="{}"):
    return f"aoe {pflag(cfg)}plugin call {PLUGIN_ID} {desk.prefix}.{name} --params '{params}'"


# ---- the brief ---------------------------------------------------------------------------

RULES = """\
How the desk works:
- Messages: the desk types one-line messages into this session. Each turn re-reads this whole session, so the desk batches them: "Desk: 3 events, 1 decision" comes at most once every 5 minutes and names the counts, and "Desk refresh HH:MM" (about every 15 minutes, in the same window) asks you to look for new work and check the desk. Handle every waiting event in the one turn: run {P}.events once and work through all of it. A decision from the maintainer's click, new work typed on the page and an urgent event (a session's question) wake you at once. When the maintainer types to you directly, answer them, then carry on.
- Repositories: {P}.state lists the maintainer's registered aoe projects ("projects"), each with its GitHub repository and the maintainer's permission there. Set the repositories the desk reads with {P}.view.set {{"watch": [...]}}, following the desk instructions; the desk reads GitHub only for them and keeps the list until you send a new one.
- GitHub quota: the desk, you, the sessions and every other tool on the maintainer's account share one GitHub limit of 5,000 requests an hour. Run gh for what you need, one item at a time, never a loop over every PR or issue of a repository. When a note says the desk stopped its reads for the quota, do not read GitHub to make up for it.
- Items: an item is any job the desk follows: the desk's own kind of work, or one-off work you take on (a release, a CI rerun, a dependency update, research). Make one with {P}.item.put {{"title", "repo"?, "issue"?, "pr"?, "branch"?, "link"?, "stage"?}} (no key), or by writing a card with no key; the repository need not be watched. {P}.item.put {{"key", ...}} changes its fields, its "stage" or its "note". An item may hold several PRs (a change split in parts, a stack): list them with {P}.item.put {{"key", "prs": [{{"pr"?: number, "branch"?, "base"?, "repo"?}}]}}, each with a number or a branch; it adds them and fills in what an entry lacks, and the first stays the one the item was made for. A card that acts on a PR names it with "pr" (a number or a branch) when the item has several, and its guards check that one. The stage is any short label you choose ("building", "releasing", "waiting on CI"); the page shows it, the desk instructions may suggest labels, and nothing checks an order. When its PRs merge or close, it ends (done or dropped) on its own, once every one has. An item with no open PR and no open card that is over (research written up, a CI rerun that passed) ends with {P}.item.end {{"key", "as": "done" or "dropped", "why"}}: its sessions are listed for purge.
- Cards: an item has at most one open card, what the maintainer answers or does now. Write a card with {P}.card.put {{"key", "kind", "body", ...}} (with no key it creates the item). Every word a card says is yours: the page shows only the item's link and title, its stage, the head a decision is bound to, the card's state (Queued, Working, Failed with the guard's own words verbatim), the item's context, your "body" (Markdown and the HTML below; about 600 characters show and the rest folds under "more", unless it has folds of its own), the questions, the task's steps, the media pick, the shown text a decision posts, and the buttons the card's kind offers now ("rec" names the one you recommend; it is filled and first). Code writes no facts, summaries or advice on a card: what you know from {P}.state and gh reaches the maintainer only through your body, written in the desk instructions' "## Card style". A card waits in Needs you until the maintainer clicks; {P}.card.drop {{"key"}} withdraws one that no longer applies. Set the Needs you order with {P}.view.set {{"order": [keys, most urgent first]}}.
- Question cards: kind "question" is a form for what is the maintainer's to decide: 1 to 4 "questions" [{{"header": at most 12 characters, "question", "options": 2 to 4 [{{"label", "description"?: one line on what it means}}], "rec"?: the label you recommend (shown first), "multi"?: true to let them pick several}}], an optional "body" above them, "session"?: the session the answers go to (one of the item's), "from"?: the result file it answers, "media"? as on any card. Every question also takes an "Other" answer in their own words, and the card has one note. Nothing is recorded until they press Submit, which needs an answer to every question. Group the related questions about one item into one card (push or not, and who pushes, are one card with two questions); never several cards, or one question whose options mix two decisions. A Submit records the answers and the note, and that is all it does: with a session named ("session", or "from" a session's result file), its one step {P}.session.answer writes every question with its answer, and the note, verbatim, into that session; with none, the decision has no steps and is yours to act on ({P}.decision.take gives "answers"). Nothing reaches GitHub from a question card.
- Task cards: kind "task" is something only the maintainer can do (approve a sign-in on their phone, run a login, push from their own machine). "body" says what to do; "steps"?: up to 12 [{{"text"?, "command"?}}], each command shown in a block they can copy. The buttons are Done and Can't do it, each with an optional note; the click relays like a question's answer (to "session" when named). Tasks show under "Your tasks", apart from Needs you. Do not dress a task as a question.
- Updates: results and progress are not cards. Post them to the item's feed with {P}.item.update {{"key", "text"}}: one short plain line (at most 300 characters), shown on the item, newest first, the last 30 kept. Use it for what finished, what was found and what is next; never write a card only to report something, and never add a status line to a card's body.
- One-off jobs: work outside the guarded GitHub effects (each card kind that posts, merges or closes, below) is done by a session after the maintainer answers a question card, the way the desk instructions say. Ask first, start or brief the session from the answer, and keep the item's stage current.
- Decisions: a click posts nothing. It records the maintainer's decision on the card ("decided", shown as Queued), and you are told at once; {P}.events lists them under "decisions". The maintainer can Undo while it is decided ("undone" event). For each: (1) {P}.decision.take {{"key"}}: it turns "working" and answers with the action, the choice, their "note", the shown text, the head and the "steps", one guarded command per effect, in order. (2) Re-check what the decision depends on with gh. If it no longer holds, run {P}.decision.fail {{"key", "why"}}. (3) With no note, carry out what the card showed, unchanged: leave the texts out of the commands. With a note, the note is their instruction: apply it and nothing more, keeping the posting style, and pass the changed text; the result shows it in full. (4) Run each step with "dry": true first, then without. Each command re-checks what it guards and refuses anything the decision did not ask for; a refusal fails the card with its reason, and then nothing is left to do. The last step closes the card with what was done. A decision left "working" by an earlier session of yours: take it with "resume": true, see in "effects" what was done, and finish it. Never post, push to another branch, merge or close any other way.
- Sessions: you choose how each session starts, from the desk instructions: its aoe profile, sandbox or not, the harness (`aoe add --tool`, any tool aoe offers) and its flags, the model, the worktree, any `aoe add` flag. You may use a mix, one harness to build and another for a second review. A start step answers with what the desk owns: the item, the project, the branch and base, the "brief" and the "attach"; its "suggestion" is only an example `aoe add`, so build your own line. Run it (it prints the session id), then {P}.session.attach with the plan's "attach", the id, "profile" (the aoe profile you started it in; leave it out for the plugin's own), "sandbox" (true when you passed -s) and "tool" (its harness). The desk refuses when aoe lists no such session in that profile. It puts the brief in the session's own aoe artifact folder and answers with the lines for that session, each with its profile's -p: "send" (points the session at its brief), "status" (aoe's status of it), "capture" (its pane), "purge", and "results" (the files it writes there). Use those lines, or the session's "profile" in {P}.state, for every later aoe command about it. Before the send, wait until "status" shows it Idle; if it stays Starting or Waiting, read its pane with "capture" and answer the harness's startup prompt in its tmux pane (`tmux ls | grep <first 8 of id>`, then `tmux send-keys -t <name> ...`). Run the "send" and check with capture that it arrived. The desk reads a session only through aoe's status and the files it writes, whatever its harness: each result file the session writes (new or rewritten) is a session_file event naming the item, the session, the file and its path; aoe's Idle alone never means it is done, so Idle, Waiting, Stopped and Error come as session_status events. Waiting: answer the prompt in its pane. Stopped or Error: the session's `aoe send` revives a stopped one; if it cannot go on, say so on the item's card.
- Several sessions on one item: when the desk instructions call for it (a second review on another harness, say), start another session and attach it with the item's key, its own "role" and "tool"; with no "brief" you brief it yourself, and the attach names its folder and result files. A card answers one session's file: pass "session" to {P}.card.put when the item has several. Every tracked session counts toward the session cap, whatever its profile or harness.
- Taking on sessions: {P}.session.attach also tracks a live aoe session you did not start from a start plan, in any profile and with any harness: {{"session", "profile"?, "tool"?, "sandbox"?, and "key" for an item or "title" for a new one}}, with no brief; it may be the item's first session. It refuses your own session, a session another item holds, and one aoe does not list in that profile. It answers with the session's "folder", its "results" file names and a "send" line telling it where they go; tell it its job yourself. From then on the desk follows it as its own (status, capture, result files, purge when done) and it counts toward the cap.
- Harnesses: how work is spread across harnesses (the credits the maintainer has on each) is the desk instructions' call, in "## Sessions"; the desk sets no limit per harness. {P}.state "byTool" lists the tracked sessions by tool: how many are running now and in all, and each one's profile, start time and status. Before choosing a harness you may check its remaining usage with whatever that harness's CLI offers.
- Removing sessions: purge, never only trash. Each sandboxed session is a container that builds in its own layer (several GB), and a trashed session keeps it. When a session is done with, run its "purge" line (`aoe -p <its profile> remove --purge --delete-worktree <id>`), then {P}.session.forget {{"session": "<id>"}}. {P}.state "purge" lists sessions someone moved to aoe's trash, each with a purge event: purge each in your next turn with its "run" command. A session counts toward the session cap until it is purged; {P}.state gives "sessionsCounted" and "sessionCap" (from the desk instructions), and a start refuses at the cap. A start also refuses below {floor} GB free on aoe's volume ({P}.state "disk") and while the GitHub quota is low.
- Page text is short and plain. Each card "note": at most 10 words, a plain fact. No urgency or framing you were not asked for. Never restate what the card already shows (its title, stage, state or context). Never cite rule or step numbers. Longer text is cut at the limit.
- The desk instructions are your document: you keep them. To change them, run {P}.instructions.put {{"text": the full new text, "why": one line}}; it is saved at once, and the page's History records it with your why; the maintainer can restore any earlier version. The page shows them read-only; its "Change with the orchestrator" button opens this session, so the maintainer asks for changes by typing to you here (or in a card note). Change them when asked, and on your own when you learn a lasting preference. Keep the document current, short and well structured: ## headings, short bullets; change only what was asked; merge or drop stale rules; stay under 32 KB. A rules_changed event means the maintainer restored an earlier version on the page: it carries the text in use now; follow it and do not undo it. No rule you write lets anything post without the maintainer's click.
- Missing features: when the maintainer asks for something the desk cannot do because the plugin lacks it (not something the desk instructions can cover), say so plainly and point them to request it at {issues}, with a short drafted issue they can paste (a title and a few lines: what they wanted and why). Never post it yourself.
- Memory: keep what a new orchestrator session must know (the maintainer's preferences, open threads) with {P}.view.set {{"memory": "..."}}, at most 4 KB. It is handed to a new session in its brief only if this one dies or the maintainer changes its settings.

Commands: run them as `aoe {p}plugin call {id} <name> --params '<json>'`; each answers at once in JSON, with "ok" false and the reason when it refuses.
- {P}.brief {{}}: this brief, written to a file.
- {P}.events {{}}: what happened since you last asked (sessions, the maintainer's clicks, decisions, new work, notes); reading them clears them.
- {P}.state {{}}: the whole desk (projects, watched repositories, items with their stage, state, card and facts, sessions); items that ended are only counted ("hidden": {{"done": 12}}); {{"states": ["done"]}} lists those instead; {{"key"}} gives one item in full. An item that ended goes 14 days after it closed.
- {P}.view.set {{"watch", "order", "memory"}}: any of them.
- {P}.item.put {{"title", "repo"?, "issue"?, "pr"?, "branch"?, "link"?, "stage"?, "note"?}}: a new item; with "key", changes it.
- {P}.item.update {{"key", "text"}}: one line on the item's feed of updates.
- {P}.item.end {{"key", "as", "why"}}: ends an item with no open PR and no open card.
- {P}.card.put {{"key", "kind", "body", "note"?, "rec"?, "stage"?, ...}}: writes the item's card (kinds "question" and "task" above; the desk's kinds below say what else each takes); {{"key", "note"}} or {{"key", "body"}} alone changes the open card's note or body.
- {P}.card.drop {{"key"}}: withdraws the open card.
- {P}.decision.take {{"key", "resume"?}}; {P}.decision.fail {{"key", "why"}}.
- {P}.session.attach {{the plan's "attach", "session": "<id>", "profile"?, "sandbox"?, "tool"?}}, or {{"key" or "title", "role"?, "session", "profile"?, "sandbox"?, "tool"?}} for a session you take on;
- {P}.session.answer {{"key", "text"?, "dry"?}}: the step of a question card's Submit and a task's Done or Can't do it; {P}.session.forget {{"session": "<id>"}} after you purged it.
- {P}.github.read {{}}: reads every watched repository now.
- {P}.instructions.put {{"text", "why"}}.
"""

SETUP = """\
The desk is not set up yet: it has no instructions, so it watches nothing and starts no sessions. Your first job is to set it up with the maintainer, here in this session (the page's "Set up with the orchestrator" button opens it).

Until they agree to the instructions: run no GitHub searches or reads, start no sessions and set no watch list. Starts and {P}.github.read refuse until instructions are saved. You may run {P}.state to see their registered aoe projects, each with its GitHub repository and their permission there.

Greet them in one short line, then ask these plain questions one at a time, waiting for each answer before the next. Offer choices from what you know (the projects in {P}.state) and accept "you decide" or "skip":
{questions}

Then propose the instructions as one markdown document: an intro line, then short ## sections with bullets, holding what they said and nothing they did not ask for, plus:
{holds}

Show it and ask whether to save it, and change it until they agree.

Once they agree, and only then: run {P}.instructions.put {{"text": the document, "why": "Set up with the maintainer"}} and {P}.view.set {{"watch": ["owner/repo", ...]}}. The desk then reads GitHub and sends you the full brief with these instructions; follow it from there.

When the maintainer asks for something the desk cannot do because the plugin lacks it, say so plainly and point them to request it at {issues}, with a short drafted issue they can paste. Never post it yourself.

Commands while setting up: run them as `aoe {p}plugin call {id} <name> --params '<json>'`.
- {P}.state {{}}: the projects and what the desk knows.
- {P}.instructions.put {{"text": "...", "why": "one line"}}: saves the instructions.
- {P}.view.set {{"watch": [...], "memory": "..."}}: the repositories to read, and what a new session of yours must know.
- {P}.brief {{}}: this brief, written to a file."""


# both desks' orchestrators: the item's context and the HTML a card may carry
CARD_WRITING = """\
Writing cards so they can be answered from the page alone:
- Context first: every item has a context the page shows at the top of each of its cards, open, above your body: "about" (what the work is and why, in plain words, 2 to 4 sentences), "origin" (where it came from: the maintainer's New work text, an issue, a PR, a session handed over, a Start card; as "text" or {{"text", "url"}}, with its link) and "now" (what has happened so far and what the session is doing at this moment, a line or two; the page adds each session's aoe status and the last three updates). Write them with {P}.item.put {{"key", "about", "origin", "now"}} or with the card.put itself; a card.put on an item without "about" or "origin" is refused until you write them. Keep "now" current whenever the work moves (a push, a CI result, an answer relayed), and "about" when the work changes.
- A card is the context block plus the ask: the body says what to decide and what the maintainer needs for it, and never makes them open a session, a log or another card to answer. Explain or link every term, PR, issue, branch or file the body or the questions use (on first use: "#41, the parser split"); say what each option does. The context carries the background, so the body need not repeat it.
- HTML: a body, the context, an option's text and a shown text may mix Markdown with these tags: details, summary, table, thead, tbody, tr, th, td (colspan, rowspan), kbd, mark, code, pre, sub, sup, br, hr, strong, em, ul, ol, li, p, blockquote, h3, h4, and a callout <div class="callout" data-tone="info|warn|danger"> (or <aside data-tone>). Anything else is removed (style, class, id, scripts, forms, images: an image shows as its alt text), and links show their target but do not open. Put evidence, logs, long tables and diffs under <details><summary>what is inside, with a count</summary>...</details>; a body with folds shows whole, one without folds is cut at about 600 characters under "more". Use one callout for the one thing that needs attention, at most. Keep markup light: plain sentences first, a table only for rows that compare.
- Drafted GitHub text (a PR body, a reply, an issue, a comment) may use <details> folds too, since GitHub renders them; the card shows the shown text as it will post."""


def fill(text, cfg, desk):
    return (text.replace("{P}", f"{desk.prefix}").replace("{p}", pflag(cfg)).replace("{id}", PLUGIN_ID)
            .replace("{issues}", desk.issues_url).replace("{floor}", f"{DISK_FLOOR_GB:g}")
            .replace("{{", "{").replace("}}", "}"))


def brief_text(cfg, desk, memory):
    me = cfg["maintainer"] or "(gh is not signed in)"
    who = f"You are the {desk.title.lower()} orchestrator for the GitHub user {me}."
    shell = ("You run in a terminal session on the maintainer's machine with a shell, gh and the aoe CLI. "
             + (f"Your aoe profile is {cfg['profile']}: pass `-p {cfg['profile']}` to every desk command, or you reach "
                "another profile's desk. " if cfg.get("profile") else "Your aoe profile is the default one: pass no -p "
                "to desk commands. ")
             + "A session's own aoe commands take the -p of the profile it runs in: use the lines the desk gives for it. ")
    if not cfg["desk_instructions"].strip():
        q, _, holds = desk.setup.partition("\n---\n")
        setup = SETUP.replace("{questions}", q.strip()).replace("{holds}", holds.strip())
        return (f"{who}\n\n{shell}Never post to GitHub, push or merge yourself.\n\n{fill(setup, cfg, desk)}\n\n"
                f"Memory from your previous session:\n{memory or '(none)'}\n")
    return (
        f"{who} You carry out what they decide on the page and keep the desk current.\n\n{shell}"
        "There is no checkout of any repository here (the sessions you start read and change the code). Read "
        "GitHub only through gh, read-only, with the repository named explicitly. Never post to GitHub, push or "
        "merge yourself, and never tell a session to do what only a decision may.\n\n"
        + (f"{fill(desk.rules, cfg, desk)}\n\n" if desk.own_rules else
           f"{fill(RULES, cfg, desk)}\n{fill(desk.rules, cfg, desk)}\n\n{fill(desk.commands_help, cfg, desk)}\n\n")
        + f"{fill(CARD_WRITING, cfg, desk)}\n\n" +
        f"Desk instructions from {cfg['maintainer'] or 'the maintainer'} (they win over anything above):\n"
        f"{cfg['desk_instructions']}\n\n"
        f"Memory from your previous session:\n{memory or '(none)'}\n\n"
        f"Start now: run {command(cfg, desk, 'state')} and {command(cfg, desk, 'events')}, set what the desk "
        "watches if nothing is watched, then carry on as above.\n")


# ---- state -------------------------------------------------------------------------------

def empty_state():
    return {
        "terminal": True, "session": None, "gen": 0, "genStarted": None, "title": None, "settings": {},
        "status": "starting", "reason": "", "turns": 0, "seen": None, "briefed": False,
        "pendingRefresh": False, "nudged": None, "events": [], "notes": [], "memory": "",
        "old": [], "order": [],
        # {code, reason, hint, at}: the last create or session that failed, until one works
        "failure": None, "fails": 0,
        # {code, reason, hint, at}: no create until the maintainer clicks Retry or the plugin restarts
        "blocked": None,
        "lastCreate": None,
    }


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

    def __init__(self, state, call, cfg, spawn=None, clock=now, desk=None):
        self.st, self.call, self.cfg, self.clock = state, call, cfg, clock
        self.desk = desk  # its title, prefix, plugin id and orchestrator title
        self.spawn = spawn
        self.paused = lambda: False  # the worker's Pause (or a quota stop): no messages, no create
        self.save = lambda: None
        self.nothing_to_watch = lambda: None  # a reason no session can do anything, or None
        self.session_settings = lambda: {}  # config.orch_settings of the maintainer's settings
        self.title = lambda: desk.orch_title if desk else TITLE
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
        """Keep an event until it reads them (the events command). It is told in the next batch, at most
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
        """The events and notes, cleared: the events command."""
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
        agent = s.get("agent") or self.cfg["agent"]
        extra = ([f"--permission-mode {s.get('mode') or self.cfg['mode']}"] if agent == "claude" else []) + \
            ([f"--model {s['model']}"] if s.get("model") else [])
        return [self.cfg.get("aoe") or aoe_bin(), *(["-p", self.cfg["profile"]] if self.cfg.get("profile") else []),
                "add", s.get("dir") or self.home, "-t", self.session_name(),
                "-g", self.desk.group,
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
            who = f"You are the {self.desk.title.lower()} orchestrator"
            if not self.cfg["desk_instructions"].strip():
                return (f"{who}, and the desk is not set up yet. Run {self.cmd('brief')} and follow it: you set it "
                        "up with the maintainer here.")
            return f"{who}. Run {self.cmd('brief')} and follow it."
        if self.host_status not in ("Idle", "Stopped"):
            return None
        evs = self.unread()
        if not evs and not self.st["pendingRefresh"]:
            return None
        if not self.due(any(e.get("now") for e in evs)):
            return None
        more = f"{headline(self.st['events'])}. Run {self.cmd('events')}." if self.st["events"] else ""
        if self.st["pendingRefresh"]:
            at = self.clock().astimezone().strftime("%H:%M")
            return (f"Desk refresh {at}: look for new work as your brief says and check "
                    f"{self.cmd('state')}." + (f" Desk: {more}" if more else ""))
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

    def cmd(self, name):
        return command(self.cfg, self.desk, name)

    # the page ------------------------------------------------------------------------
    def public(self):
        """The orchestrator's state for the page."""
        st = self.st
        return {"status": st["status"], "reason": st["reason"], "session": st["session"], "gen": st["gen"],
                "genStarted": st["genStarted"], "turns": st["turns"], "at": st.get("seen"),
                "queued": bool(st["pendingRefresh"] or self.unread()),
                "failure": {k: (st.get("failure") or {}).get(k) or "" for k in ("code", "reason", "hint")}
                if st.get("failure") else None,
                "blocked": bool(st.get("blocked"))}
