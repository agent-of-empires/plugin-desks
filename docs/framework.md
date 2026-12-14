# The desk framework

A desk is one long-lived orchestrator session, the work or review sessions it starts, and a
page of cards the maintainer decides on. The Desks plugin (`dev.njbrake.desks`) runs every desk
that is on in one worker process. `desk_core` (Python) and the shared page (`page-src`) are the
parts every desk has; a desk module (`desks/build/`, `desks/review/`) declares what is its own.
This document is the seam between them, kept to what the Build desk and the Review desk need.

## What the core owns

**Host.** One per process (`desk_core.host`): JSON-RPC over stdio with aoe, one job thread that
runs every desk's jobs in order under one lock, page clicks on their own thread, a sender thread
for `ui.state.set`, one GitHub client (so the quota floor is shared) and the disk reading. It
decides which desks are on from one bool setting per desk (`desk_<id>`, labelled "<title> on",
default true), read at start and again when one of them changes. It starts a Worker for each
desk that is on and stops the Worker of a desk turned off; a command of a desk that is off
answers `ok: false` naming the setting, and its page entry says it is off. On first start it
copies a desk's old plugin folder (`Desk.imports`) into the desk's folder, once (recorded in
`desks.json`), through the desk's `convert` when the old store has another shape. It sends the
home pane its count across desks.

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

**Sessions.** A start plan holds what the desk owns (the item, project, title, group, branch and
base, the brief, the attach params) and an example `aoe add` marked as a suggestion: how a
session starts (profile, sandbox, harness, model, any flag) is the orchestrator's choice, from
the desk instructions. The attach names the session's profile, sandbox and tool; the desk
checks aoe lists it there, stores them on the session and gives every later line about it
(send, status, capture, purge) that profile's `-p`. Another profile's sessions are listed and
messaged through the aoe CLI, since the host covers only its own; a session stored without a
profile is in the plugin's own. An item may have several sessions, each with its role and
tool. The attach also takes on any live aoe session the orchestrator did not start from a
plan: any profile, any tool, no brief, for an item or a new one, even as its first session (role
`job` by default, files `question` and `result`); it is refused only for the orchestrator's own
session, a session another item holds, and one aoe does not list in that profile, and answers
with the folder and result-file names. With a brief, the brief is copied into the session's aoe
artifact folder at attach. Either way the result files the session's role declares are watched
there: each file written (new
or rewritten) is an event, never aoe's Idle alone. Guards on every start: the session cap the
instructions name, the 40 GB disk floor, the GitHub quota floor. A session counts toward the cap
until purged (trashed ones and taken-on ones too), whatever its profile; `<prefix>.state` lists
them by tool (`byTool`: running and total per tool, each session's profile, start and status)
for the orchestrator to spread work as the instructions say, with no limit per tool in code; the orchestrator purges with the
session's `aoe -p <profile> remove --purge` and
`<prefix>.session.forget`. Answers go into a session through a file in its artifact folder and
a one-line `sessions.message.send`.

**Items and cards.** An item is any job the desk follows (a work item, a PR under review, a
release, a CI rerun, research). It needs a title; repo, issue, PR, branch and link are
optional, and the repo need not be watched. `<prefix>.item.put` creates one (no key) or changes
it, and writes its context: `about` (what the work is and why), `origin` (a string or `{text,
url}`) and `now` (what is happening), Markdown and the page's HTML, at most 1200, 400 and 400
characters. `<prefix>.card.put` takes the same three and refuses a card while the item has no
`about` or `origin` (a shape guard; cards code writes are not checked). New work from the page
gets its origin from the text; the Review desk fills a card's origin from the PR's or issue's
author and link and asks for `about` when it writes a card from a draft or a merge body.
`<prefix>.item.end {key, as: done | dropped, why}` ends one that has no open card, no decision
and no open PR (read now), and lists its sessions for purge.

**Several PRs.** `desk_core.prs` keeps an item's PRs. An item from before keeps its one PR in its
own fields (`repo, pr, branch, base, head, prDraft, prUrl`) and loads unchanged; `item.put
{"prs": [{pr?, branch?, base?, repo?}]}` makes `prs` the list, adding entries and filling in what
one lacks (an entry keeps its number and branch), its first entry the item's own and mirrored
into those fields. A card that acts on a PR keeps `pr: {repo, pr?, branch?}`, given as `"pr"` (a
number or a branch) when the item has several; `prs.of_card` finds it again, and `prs.owned` is
the guard's read: open, from the entry's branch, in its repository (not a fork). Its stage is a free label of at most 40 characters that the orchestrator sets (on
`item.put` or `card.put`); the desk's `stages` are only suggestions and the page's order, and
no code moves a stage or checks an order, beyond the facts that end an item when its PR merges
or closes. An item has a state and at most one open card: what the maintainer answers or does
now. `<prefix>.card.put` writes a card of a declared kind on an item, or creates the item; the
core checks the shape (body, note, rec, choices, shown text, media, source file) and calls the
desk's check for the rest. Any card may carry a media pick.

**Question cards.** `desk_core.question` gives every desk kind `question`, a form modeled on
Claude Code's AskUserQuestion: an optional body and 1 to 4 `questions`, each `{header (at most
12 characters, unique), question, options: 2 to 4 {label (unique, not "Other"), description?},
rec?: a label, shown first, multi?}`. Every question also takes an Other answer; the card has
one note. Its one button, Submit (a `Button` with `form`), sends `answers: {q1: {picks,
other?}, ...}`; `why_not` refuses it unless every question has an answer (a single-answer
question takes one pick or Other) and every pick is an option. The decision keeps `answers`
(per question its header, question, picks in the card's order and Other text), label
"Answered" and a one-line summary as its choice. Its only effect is the desk's `session.answer`
writing every question with its answer, and the note, into the session named by `session` (or
the session whose file the card answers); with none, the decision has no steps,
`decision.take` closes the card and gives the orchestrator the answers. Code checks only the
shape; grouping, wording and recommendations are the orchestrator's.

**Cards that write.** `desk_core.posts` gives a desk kinds `new_issue` (repo, title, body,
labels, assignee), `comment` (any open issue or PR), `labels` (add and remove on one of the
item's PRs; a label in both comes off and goes back on, in one effect), `rerequest` (reviewers who
reviewed before) and `dismiss` (a reviewer's latest change request, on a commit older than the
head, with the message shown), each with Change it (no steps: back to the orchestrator) and the
desk's own buttons. Issues and comments go only to a repository the desk instructions name as
owner/repo. Their effects are `<prefix>.issue.file`, `.issue.comment`, `.pr.labels`,
`.review.request` and `.review.dismiss`; each posts the card's shown text, or the orchestrator's
adjustment to the maintainer's note. A dismissed review no longer stands, so an admin merge goes
past it; a change request on the head still stops one.

**Task cards.** Kind `task` is something only the maintainer can do: a body, and `steps` (at
most 12 `{text?, command?}`, each command shown in a block to copy). Done and Can't do it each
take an optional note and relay like an answer. The page lists open tasks under Your tasks,
apart from Needs you; the overview counts them with what needs you. Neither kind has a GitHub
effect, and the desk's `check_card` is not called for them.

**Updates.** `<prefix>.item.update {key, text}` adds a line (at most 300 characters) to the
item's feed of updates, kept to the last 30 and pruned with the item. It is not a card: no
click, never in Needs you, and it does not change `updatedAt`, so a card being read stays
valid; the summary's `lastUpdate` tells the page a cached item is stale. The page shows the
feed on the item, newest first.

**Old cards.** `question.upgrade` (each desk's `upgrade`) loads a card from before the form
(Plan, Decision, Demo, and a question with option buttons) as a one-question form, its
options as the question's, a decision on one of them as a Submit with that answer; Drop and
Not now decisions keep their action, and a decided card keeps its relay. Placement is the orchestrator's: the note, the order of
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

**Page.** One built page (`page/desk.html`) for every desk, opened as each desk's own page
entry: the list beside the open card, a home pane, the warning banner, the phone layout and note
sheet, Instructions and History. The list groups items as Needs you (an open or failed card),
Your tasks (an open task card), In progress (decided, working, or no card, subgrouped by stage, set aside last), Done (done,
dropped). The card view shows only the item's link and title, its stage, the head the decision
is bound to, the state, a refusal verbatim, the orchestrator's markdown body, the choices, a question's form
or a task's steps, the item's updates, the media pick, the shown text, and the buttons the payload lists for the card. It has no per-desk
code: it renders the `desk` schema in the payload.

## What a desk declares

`desk_core.desk.Desk`, exported as `DESK` by the desk's module `desks/<id>/` and listed in
`desks.NAMES`; the host loads each desk by name. A new desk also adds its page entry
(`[[ui]] slot = "page"`, id the desk's id), its on setting (`desk_<id>`, bool, default true) and
its commands to the manifest.

| Field | What |
|---|---|
| `id`, `title`, `prefix`, `icon` | Desk id (its data folder, its page id, its setting `desk_<id>`), title, command prefix (`build`), icon. |
| `about` | One line on what the desk does: the start of its on setting's description. |
| `imports` | Plugin ids whose data folder the desk takes over on its first start (the Build desk: `dev.njbrake.build-desk`). |
| `orch_title`, `group`, `issues_url` | Orchestrator session title, sidebar group, where missing features are requested. |
| `stages` | `[(id, label)]`: suggested stage labels, in the In progress order (any other label comes after them). |
| `kinds` | `Kind(id, label, buttons, shown, choices, media, ticks, fact)`: a card kind, its buttons, the shown text fields that post (`Shown(field, label, format, optional)`, format markdown, plain or inline: a list of `{path, line, text}` review comments; an optional one may be left out), whether it carries choices, the session's media pick or a checklist, and `fact`: the desk's facts write these cards (fork CI), turned off per repository with `view.set {"factCards": {repo: {kind: false}}}`. |
| `effects` | `Effect(id, command, run, timeout_ms, each, soft)`: a guarded command. `run(ctx, item, decision, params, dry)` returns `Done(line, text, changed, answer)`, or `Pending(line, answer)` when a later command completes it; it raises `Refused` (the decision fails with its words) or `Retry` (nothing written, run it again). `each` runs it once per ticked row, named by that param (a dismissal per `login`); a `soft` one's refusal is recorded as not done and the decision goes on. |
| `plans` | `{action: [effect id, ...]}`: what each decision action runs. |
| `roles` | `Role(name, files)`: a session role's result files, each `File(name, urgent)`. |
| `facts` | `read(ctx, repo)` and `apply(ctx, facts)`: the GitHub reads for one watched repository, and what they change on items. |
| `check_card(ctx, item, card, params)` | The desk's checks on a card put (a head that is the branch head, a comment that exists); returns the card or raises. |
| `new_item(ctx, params)` | Fields of the desk's own on a new item (from `item.put` or a card put with no key), or a refusal; None: the core's fields only. |
| `item_prefix` | The letter of new item keys (`w12`; the Review desk's job items `j12`). |
| `intake` | `Intake(label, placeholder, stage)`: the page's box for new work (its starting label), or None. |
| `finished(ctx, item, decision)` | What an item's decision does to it when every effect ran (Drop ends it); the stage is the orchestrator's. |
| `rules`, `commands_help`, `setup` | The desk's part of the orchestrator brief, and the onboarding interview's questions and starter instructions. |
| `attached(ctx, item, session)` | After a session attach (the Build desk completes its start there). |
| `facts_of(ctx, item)` | What `<prefix>.state` says of an item beyond the core's fields. |
| `extra` | Commands that are not effects (`{name: (handler, timeout_ms)}`). |
| `overrides` | Core commands whose handler the desk replaces (`{"card.put": (handler, timeout_ms)}`): the params are the desk's own, and so are the checks, with the core's helpers. |
| `own_rules` | The desk's rules replace the core's in the orchestrator's brief (the Review desk's brief is its own). |
| `hidden` | States `<prefix>.state` only counts, beside the ended ones (the Review desk's closed cards). |
| `skip_kinds` | Item kinds the orchestrator may skip (`view.set` `skip`, `unskip`, `skips`), as a tuple or `{kind: "the word for one"}`; the page lists them under Done with Bring back. |
| `finish`, `why_not`, `record`, `taken`, `failed` | Hooks on the decision path, each optional: the desk closes an item its own way when every effect ran; refuses a click for its own reasons; adds to a decision at the click; adds to `decision.take`'s answer; acts after a refusal failed a decision. |
| `convert(old, old_id)` | The old plugin's store in this desk's shape, at the import. |
| `upgrade(data)` | An older store of this desk in today's shape, at every load, dropping nothing (both desks use `question.upgrade`: older question, Plan, Decision and Demo cards become one-question forms). |
| `worker` | The desk's own Worker subclass, for what a declaration does not say: its GitHub reads, its page projection (group, status, chip), its session records. |

`Button(action, label, tone, note, group, when, label_of, switch, choice, aside, ticks, ticked, offer,
variants, states, on_note)`: `tone` is go, stop or say (the filled colour); `note` is optional,
required or none; `group` is decide, send or aside (where it sits under More); `when(item)` says
whether it is offered now and `label_of(item)` its label now; `switch` is a label (or a function
of the item) the maintainer turns on before the button acts; `choice` makes one button per card
choice; `aside` parks the item at the click with no decision to carry out. `ticks` is "carry"
(the click carries the ticked rows) or "required" (at least one); `ticked` words the label as
the ticks stand (`{"some": "{label} and dismiss {names}'s review", "none": "Tick a review
first", "hide": True}`, with `{names}`, `{n}`, `{s}` filled on the page); `offer` shows it only
while the card's `offer` (the orchestrator's) lists it; `variants(item)` gives one more button
per `(id, label)`, needing no note (Rewrite as); `states` are the item states it is offered in
(open and failed by default); `on_note` makes it the filled button while a note is typed.

### The page schema

Every desk's payload goes to the page entry named by its id (`ui.state.set` slot `page`, id
`build`), so the 64 KiB cap is per desk; a desk that is off gets `{v, off: true, title,
setting}` and its page shows one line naming the setting. The page is one build for every
entry; the bridge's `pageId` says which desk it was opened as, and it reads only that desk's
entry. Every action it sends carries `desk`. The home pane (`home-pane`, id `desk`) counts what
needs the maintainer across the desks that are on, a row per desk linking to its page.

A desk's payload carries `desk`: `{id, title, prefix, stages: [{id, label}], kinds: {id: {label}},
skips?: {kind: word}, intake: {label, placeholder} | null}`. Each item summary carries `key,
ref, title, url, num, repo, author, stage, state, head7, note, rec, result, updatedAt, decision,
session, lastUpdate, card: {kind, n}`, and when the desk works them out itself `group` (need,
task, wait, done),
`status` (`{tone, title, text}`, the state line, or none), `chip` (`{label, tone, spin}`, the
row's word), `related` (`[{label, items: [{num, key, url}], text, session}]`: a stack, a new
review at work) and `badge`. `ref` names a row with no number (the fork CI card's `CI`). The
full item adds `card: {kind, n, body, shown: [{field, label, text, format}], choices: [{id,
label, text, pick}], questions: [{id, header, text, options: [{label, text, rec}], multi}],
steps: [{text, command}], media, actions: [{action, label, tone, note, group, switch, choice,
variant, aside, ticks, ticked, on_note, form}], ticks: [{id, label, name, text, url, on}]}`,
`updates: [{at, text}]` and `history: [{kind, n, action, label, choice, note, result, at}]`, and `card.targets: [{label, url?,
text?, head7?}]` (what the card acts on: the PR it names when the item has several, each branch
or PR of a stack, the issue a comment goes on) and `prs: [{label, url?, base?, state?, draft?}]`
(the item's PRs, when it has several), and `context: {about?, origin?, originUrl?, now?,
sessions?: [{id, role?, status?}]}` (the item's context with each session's last aoe status;
absent for an item from before). Text the page renders as Markdown (a body, the context, an
option's text, a Markdown shown text, the instructions) goes through rehype-raw and
rehype-sanitize with `page-src/src/sanitize.ts`'s schema: only its tags and attributes survive;
a `details` fold's open state is kept in the page's `open` state per card; a decision and a history entry
keep the `label` of the button clicked. The payload also lists `sessions` (a session at work
with no card yet is `pending`: the page gives it a row in In progress) and, for a desk with skip
kinds, `skips: [{key, repo, kind, num, reason}]`. A click sends `decide {key, action, choice?,
variant?, reason, ticks?, switches?, answers?, seen: {updatedAt, head7}}`; Bring back on a skip sends its
`skip:` key; the intake box sends `intake {text}`. A deep link names an item by its key with
`/` and `#` written as `~` (`acme~widgets~17` for `acme/widgets#17`).

## The Build desk on the core

Kinds: start (Start, Not now, Drop; its click runs `build.work.start` and its guards), question
(the core's, with Drop: a plan, a choice, a demo or any one-off job), task (the core's, with
Drop), pr (Open PR, Open as
draft, Mark ready, Edit with note; on the branch its "pr" names, with optional labels), stack
(Open the stack: a PR per branch, bottom first, each into the branch below; its texts per PR via
`Kind.shown_of`), reply (Post reply, Change it, Leave it), merge (Merge or Add to the merge queue,
Admin merge behind its switch), merge_stack (Merge the stack: bottom-up, one step per PR, the
first refusal fails it with what merged before), and the core's new_issue, comment, labels,
rerequest and dismiss (with Not now). Every kind but the merges also offers Drop, and Drop and
close the PR once a PR is open (it closes every open PR of the item, top first). Effects:
`build.work.start`, `build.session.answer`, `build.post.pr`, `build.post.stack`,
`build.post.reply`, `build.pr.ready`, `build.merge`, `build.merge.admin`, `build.merge.stack`,
the core's five, `build.work.drop`. A step run once per row of the card (`Effect.each`) takes its
row from the plan: a stack's branches or PRs, or the ticked rows.
Role `work` with files plan, question (urgent), demo, pr, reply, done; role `review` for a
second session; role `job` (question, result) for a session taken on. Stored Plan, Decision and
Demo cards and decisions load as one-question forms (`upgrade`), their old stage ids as labels. Facts: one listing of each
watched repository's open PRs, then each PR of an item that left it (an item ends once every one
of its PRs merged or closed: done when any merged, else dropped; a PR opened for a listed branch
is noted) and the issue of each item not started (closed: dropped). A head
that moved withdraws an Open PR, Open stack, Merge, Merge stack or Dismiss card bound to the old one.

## The Review desk on the core

`desks/review/`, prefix `review`, imported from `dev.njbrake.review-desk` (`legacy.convert`:
cards to items with their decisions bound to the card they showed, workers to sessions of role
`review`, the orchestrator's view to placements and order, its skips to the skip list, one
`commands_renamed` event, the old orchestrator session left for the maintainer to remove).

| Feature | Declaration |
|---|---|
| Review posting | Kind `pr`: approve, approve_over, request_changes, comment, each offered when it is the draft's verdict (`when`), carrying the ticked stale reviews (`ticks="carry"`, its label naming them); shown fields draft (markdown) and inline (inline, optional); plan dismiss (each login, soft) then `review.post.review`, guarded by the head and standing change requests. |
| Send back, Rewrite as | `send_back` (group send, note required, `on_note`) with `variants` per other verdict; Review again; both go to the review session and post nothing. |
| Dismiss stale review | Card `ticks` (one per stale reviewer); `dismiss_stale` with `ticks="required"`. |
| Stale nudges | Kind `stale` (Post nudge; Post note and close the PR), shown field draft; effects comment, then close. |
| Fork CI approval | Kind `ci` (`fact=True`, written by the desk's facts read, one per repository) with `ticks` per fork PR; effect `review.runs.approve` with only the ticked runs. |
| Issue replies | Kind `issue` (Post reply; Post reply, mark ready for an agent; Post reply, close as not planned), shown field draft; effects comment, then close. |
| Merge and admin merge | Kind `merge` from `desk_core.merge.kind`, shared with the Build desk, with Set aside and Bring back. |
| Approve and queue | A `pr` button with `offer=True`: shown only while the orchestrator offers it; plan dismiss, review, then merge. |
| Review sessions | Role `review` with one result file; its write is the review done event. |
| Job items | Keys `j<N>` (`item_prefix`), marked `job`: the core's items beside the review cards, with question, task, new issue, comment and labels cards (and Set aside), `review.item.put`, `review.item.update`, `review.item.end`, the core's attach for a session taken on (no PR number) and `review.session.answer`. The worker routes them through the core's paths (decide, page projection, session status, files, gone) and lists them under `items` in `review.state`. |
| Sections, order, skips | The orchestrator's placements (`card.put` section and note), `view.set` order, `skip_kinds` pr and issue. |
| Its own worker | `ReviewWorker`: the GitHub facts and their cache, the card projection (`item["card"]`) and the page's group, status and chip, review session records, the disk and session cap checks, the 14-day prune (a done CI card after a day). |
