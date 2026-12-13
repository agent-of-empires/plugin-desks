# The desk framework

A desk is one long-lived orchestrator session, the work or review sessions it starts, and a
page of cards the maintainer decides on. The Desks plugin (`dev.njbrake.desks`) runs every desk
that is on in one worker process. `desk_core` (Python) and the shared page (`page-src`) are the
parts every desk has; a desk module (the Build desk is `desks/build/`) declares what is its own.
This document is the seam between them, kept to what the Build desk and the Review desk need.

## What the core owns

**Host.** One per process (`desk_core.host`): JSON-RPC over stdio with aoe, one job thread that
runs every desk's jobs in order under one lock, page clicks on their own thread, a sender thread
for `ui.state.set`, one GitHub client (so the quota floor is shared) and the disk reading. It
decides which desks are on: the plugin's `desks` setting when it lists any, else the Desks
page's choice (`desks.json`, written by the `desks.set` page action, since a plugin cannot write
its own settings). It starts a Worker for each desk that is on and stops the Worker of a desk
turned off; a command of a desk that is off answers `ok: false` with the reason. On first start
it copies a desk's old plugin folder (`Desk.imports`) into the desk's folder, once. It sends the
Desks page its index and the home pane its combined count.

**Worker.** One per desk that is on, on the host's threads. Its store (`desk.json` under
`~/.agent-of-empires/plugin-data/dev.njbrake.desks/<desk id>/`, written atomically, mode 0600)
holds items, sessions, the orchestrator's state, the instructions and their history (last 50).
Growth is bounded: an item that ended (done or dropped) goes 14 days after it closed;
`<prefix>.state` lists ended items only as counts unless asked; events and notes are capped.

**Orchestrator lifecycle.** Created with `aoe add` (terminal view, the desk's group and title),
messaged with `sessions.message.send` when it is Idle, at most one batch every 5 minutes; a
decision, an intake and an urgent event (a session's question file) wake it at once. Two failed
creates or sessions in a row stop it until Retry. With no instructions its brief is the
onboarding interview; it owns the instructions (`<prefix>.instructions.put`), with history and
Restore on the page. Its brief is the core's rules (messages, decisions, sessions, cards, page
text, instructions, missing features) followed by the desk's own rules, commands and
instructions.

**Sessions.** A start plan (`aoe add` line: project, title, group, terminal view, tool, sandbox,
yolo, worktree branch and base), the brief copied into the session's aoe artifact folder at
attach, and the result files the session's role declares watched there: each file written (new
or rewritten) is an event, never aoe's Idle alone. Guards on every start: the session cap the
instructions name, the 40 GB disk floor, the GitHub quota floor. A session counts toward the cap
until purged (trashed ones too); the orchestrator purges with `aoe remove --purge` and
`<prefix>.session.forget`. Answers go into a session through a file in its artifact folder and
a one-line `sessions.message.send`.

**Items and cards.** An item is one thing the desk follows (a work item, a PR under review). It
has a stage (the desk's list), a state, and at most one open card: the question the maintainer
answers now. `<prefix>.card.put` writes a card of a declared kind on an item, or creates the
item; the core checks the shape (body, note, rec, choices, shown text, media, source file) and
calls the desk's check for the rest. Placement is the orchestrator's: the note, the order of
Needs you, the body. `<prefix>.card.drop` withdraws a card.

**Decisions.** A click names an action the card's kind declares and that is available now, and
the card version it saw. It is recorded (state `decided`, Queued, with Undo) with what the card
showed, the note, ticks, switches and choice. The orchestrator takes it
(`<prefix>.decision.take`, state `working`), gets the steps (one effect command each, in order)
and runs each with `"dry": true` first. Each effect command passes the core's checks (taken, in
the plan, in order, not done) and then the desk's guard. With no note, posted text must be the
shown text; with a note the orchestrator's adjustment is posted and shown in full in the result.
A guard's refusal fails the decision with its words verbatim. When every effect ran, the desk's
`finished` hook says where the item goes next. `<prefix>.decision.fail` fails one the
orchestrator cannot carry out; `"resume": true` takes one an earlier session left working.

**Page.** One built page (`page/desk.html`) for every desk: a switcher between the Desks Home
(what needs you across desks) and each desk that is on, the chooser of desks, and in a desk the
list beside the open card, a home pane, the warning banner, the phone layout and note sheet,
Instructions and History. The list groups items as Needs you (an open or failed card), In
progress (decided, working, or no card, subgrouped by stage, set aside last), Done (done,
dropped). The card view shows only the item's link and title, its stage, the head the decision
is bound to, the state, a refusal verbatim, the orchestrator's markdown body, the choices, the
media pick, the shown text, and the buttons the payload lists for the card. It has no per-desk
code: it renders the `desk` schema in the payload.

## What a desk declares

`desk_core.desk.Desk`, exported as `DESK` by the desk's module `desks/<id>/` and listed in
`desks.NAMES`; the host loads each desk by name. A new desk also adds its page entry
(`[[ui]] slot = "page"`, id the desk's id) and its commands to the manifest.

| Field | What |
|---|---|
| `id`, `title`, `prefix`, `icon` | Desk id (its data folder, its page id, its name in the `desks` setting), title, command prefix (`build`), icon. |
| `about` | One line on what the desk does, for the chooser. |
| `imports` | Plugin ids whose data folder the desk takes over on its first start (the Build desk: `dev.njbrake.build-desk`). |
| `orch_title`, `group`, `issues_url` | Orchestrator session title, sidebar group, where missing features are requested. |
| `stages` | `[(id, label)]`, in order; the In progress subgroups. |
| `kinds` | `Kind(id, label, buttons, shown, stage, choices, media, ticks)`: a card kind, its buttons, the shown text fields that post (`Shown(field, label, format)`), the stage its card puts the item in, and whether it carries choices, the session's media pick or a checklist. |
| `effects` | `Effect(id, command, run, timeout_ms)`: a guarded command. `run(ctx, item, decision, params, dry)` returns `Done(line, text, changed, answer)`, or `Pending(line, answer)` when a later command completes it; it raises `Refused` (the decision fails with its words) or `Retry` (nothing written, run it again). |
| `plans` | `{action: [effect id, ...]}`: what each decision action runs. |
| `roles` | `Role(name, files)`: a session role's result files, each `File(name, urgent)`. |
| `facts` | `read(ctx, repo)` and `apply(ctx, facts)`: the GitHub reads for one watched repository, and what they change on items. |
| `check_card(ctx, item, card, params)` | The desk's checks on a card put (a head that is the branch head, a comment that exists); returns the card or raises. |
| `new_item(ctx, params)` | An item from a card put with no key (repo, title, link, author), or a refusal. |
| `intake` | `Intake(label, placeholder, stage)`: the page's box for new work, or None. |
| `finished(ctx, item, decision)` | Where an item goes when every effect of its decision ran (stage, state). |
| `rules`, `commands_help`, `setup` | The desk's part of the orchestrator brief, and the onboarding interview's questions and starter instructions. |
| `attached(ctx, item, session)` | After a session attach (the Build desk completes its start there). |
| `facts_of(ctx, item)` | What `<prefix>.state` says of an item beyond the core's fields. |
| `extra` | Commands that are not effects (`{name: (handler, timeout_ms)}`). |

`Button(action, label, tone, note, group, when, label_of, switch, choice, aside)`: `tone` is go, stop or say
(the filled colour); `note` is optional, required or none; `group` is decide, send or aside
(where it sits under More); `when(item)` says whether it is offered now and `label_of(item)` its label now; `switch` is a
label (or a function of the item) the maintainer turns on before the button acts; `choice` makes one button per card choice; `aside`
parks the item at the click with no decision to carry out.

### The page schema

Every desk's payload goes to the page entry named by its id (`ui.state.set` slot `page`, id
`build`), so the 64 KiB cap is per desk; a desk turned off gets `{v, off: true}`. The Desks
page's index goes to id `desk`: `{desks: [{id, title, icon, about, on, setup, need, paused,
orch}], choice: {from: "setting" | "page" | null, enabled, unknown}, home: {items, more},
status: {disk, github}, msgs, msgAt}`, where each Home item is an item summary with `desk`,
`stageLabel` and `kindLabel`. The page is one build for every entry; the bridge's `pageId` says
which it was opened as, and it reads the index and every desk's entry. Every action it sends
carries `desk`; `desks.set {enabled}` chooses the desks while the setting is blank.

A desk's payload carries `desk`: `{id, title, prefix, stages: [{id, label}], kinds: {id: {label}},
intake: {label, placeholder} | null}`. Each item summary carries `key, title, url, num, repo,
author, stage, state, head7, note, rec, result, updatedAt, decision, session, card: {kind, n}`.
The full item adds `card: {kind, n, body, shown: [{field, label, text, format}], choices:
[{id, label, text, pick}], media, actions: [{action, label, tone, note, group, switch, choice, aside}],
ticks: [{id, label, url, on}]}` and `history: [{kind, n, action, label, choice, note, result,
at}]`; a decision and a history entry keep the `label` of the button clicked. A click sends `decide {key, action, choice?,
reason, ticks?, switches?, seen: {updatedAt, head7}}`; the intake box sends `intake {text}`.

## The Build desk on the core

Kinds: start (Start, Not now, Drop), plan (Approve plan, Send back), decision (one button per
option, Other), demo (Looks right, Send back), pr (Open PR, Open as draft, Mark ready, Edit with
note), reply (Post reply, Change it, Leave it), merge (Merge or Add to the merge queue, Admin
merge behind its switch). Every kind but merge also offers Drop, and Drop and close the PR once a
PR is open. Effects: `build.work.start`, `build.session.answer`, `build.post.pr`,
`build.post.reply`, `build.pr.ready`, `build.merge`, `build.merge.admin`, `build.work.drop`.
Role `work` with files plan, question (urgent), demo, pr, reply, done. Facts: one listing of each
watched repository's open PRs (its `build/` branches), then the PR of each item that left it
(merged: done; closed: dropped) and the issue of each item not started (closed: dropped). A head
that moved withdraws an Open PR or Merge card bound to the old one.

## The Review desk as a declaration

Each review desk feature, expressed with the same parts (for its later move onto the core):

| Feature | Declaration |
|---|---|
| Review posting | Kind `pr` with buttons approve, approve_over, request_changes, comment, each with `when` matching the draft's verdict; shown fields body (markdown) and inline (path, line, text); effect `review.post.review` guarded by the head and standing change requests. |
| Send back, Rewrite as | Buttons with group send, note required, and `choice`-less variants per verdict; effect `review.session.answer` into the review session. |
| Dismiss stale review | Card `ticks` (one per stale reviewer); a button whose plan runs `review.post.dismiss` per ticked login before the review. |
| Stale nudges | Kind `stale` (Post nudge, Post note and close), shown field body; effects comment then close. |
| Fork CI approval | Kind `ci` with `ticks` per fork PR, the facts read making the card (a card put by the desk itself); effect `review.runs.approve` with only the ticked runs. |
| Issue replies | Kind `issue` (Post reply, Mark ready, Close), shown field body; effects comment, label, close. |
| Merge and admin merge | Kind `merge`, shared with the Build desk: `desk_core.merge` holds the merge checks, the queue and the admin merge behind its switch. |
| Approve and queue | A `pr` button with `when` set by the orchestrator's offer; plan review then merge. |
| Review sessions | Role `review` with one result file; its write is the review done event. |
