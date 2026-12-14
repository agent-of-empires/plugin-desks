# plugin-desks (`dev.njbrake.desks`)

An [Agent of Empires](https://agent-of-empires.com/docs/plugin-api/) plugin of **desks** for
GitHub work. Each desk that is on has its own orchestrator (an aoe terminal session), its own
instructions and its own page of cards to decide on; a section on the dashboard overview lists
what needs you across all of them. All desks are built on one framework, `desk_core` (see
[docs/framework.md](docs/framework.md)).

There are two desks:

- The **Build desk** takes your ideas and GitHub issues to merged pull requests: the **Build
  orchestrator** routes each piece of work through a **work session** that builds it on its own
  branch. Nothing starts without your Start click, and nothing reaches GitHub
  without a click, except a work session's push to its own branch.
- The **Review desk** turns the open PRs and issues of your repositories into cards: the
  **Review orchestrator** decides what needs you and starts **review sessions**, whose
  drafts become the cards. Nothing posts, merges, closes or approves a workflow run until you
  click. It was the [review desk plugin](https://github.com/agent-of-empires/plugin-review-desk)
  (`dev.njbrake.review-desk`).

## Desks

**Which desks are on.** Each desk has a switch in the plugin's settings, **Build desk on** and
**Review desk on**, both on by default. A desk that is off starts no orchestrator and no
sessions, its commands refuse with the reason, its page says it is off and names the setting,
and its data stays for when it is turned on again.

**The pages.** Each desk has its own page (*Build desk*, *Review desk* in aoe's page buttons and
command palette) that opens straight on it. The dashboard overview's *Desks* section counts what
needs you across the desks that are on, with a row per desk opening its page, lists the top
three with their desk, and pauses or resumes every orchestrator at once. With one desk on it is
that desk's section.

**What each desk has of its own**: its orchestrator session (titled by the desk, such as *Build
orchestrator*, in the desk's sidebar group), its brief, instructions and their history, its
session cap, its batched messages and its Retry, its `<desk>.*` commands and its page state (the
64 KiB page state cap is per desk). **What the desks share**: the disk floor and the GitHub
quota floor. Every desk's sessions count toward the disk check, a desk that is off included.

**Moving from the Build desk plugin.** On its first start the plugin copies the data of the
earlier `dev.njbrake.build-desk` plugin into its Build desk (the old folder stays as it was).
Its orchestrator session carries on and is briefed again with the new commands. Uninstall the old plugin afterwards
(`aoe plugin uninstall dev.njbrake.build-desk`) so two workers do not drive the same session.

**Moving from the Review desk plugin.** On its first start the plugin also takes in the data of
`dev.njbrake.review-desk` (the old folder stays as it was) and converts it: every card with its
decision, history and result, the instructions and their history, the orchestrator's memory,
its placements and order, the skip list, the watched repositories, the paused state, and each
review session's binding to its card. A card that was queued or being carried out comes across
as it was. Live review sessions keep working: they are the same aoe sessions. Its commands are now `review.*` (`desk.card.put` is
`review.card.put`); the new Review orchestrator is told so once, in an event asking it to update
the command names in its saved instructions with `review.instructions.put`, and the desk does
not rewrite them itself. The new *Review orchestrator* session replaces the old *Orchestrator*;
the old session belongs to the old plugin, and removing it is yours to do at the cutover
(the new one leaves it alone), along with `aoe plugin uninstall dev.njbrake.review-desk`.

## What the Build desk does

```mermaid
flowchart LR
  You -- New work, clicks --> P[Build desk page]
  P -- a decision --> W[Plugin worker<br/>store, guards, facts]
  W -- "Desk: 1 decision" --> O[Build orchestrator<br/>terminal session]
  O -- build.* commands --> W
  O -- aoe add, aoe send --> S[Work sessions<br/>any profile and harness, own worktree]
  S -- push to build/ branch --> GH[GitHub]
  S -- result files --> W
  W -- cards --> P
  W == guarded posts: PR, reply, merge ==> GH
```

Each job is an **item** (`w12`): an idea or issue on its way to a merged PR, or any one-off job
the orchestrator takes on, such as a release, a CI rerun, a dependency update or research. An
item needs only a title; a repository, issue, PR, branch and link are optional, and the
repository need not be watched. Its stage is a label the orchestrator sets ("building",
"releasing", "waiting on CI"): the page shows it and nothing checks an order. The suggested
labels are idea, start, plan, build, demo, pr, review and merge; a merged or closed PR ends the
item as done or dropped.

1. **New work.** Type an idea, an issue number or an issue URL in the page's **New work** box,
   or let the orchestrator find issues your instructions point at. Either way you get a
   **Start** card (Start, Start with a note, Not now).
2. **Start.** Your click starts a work session: a terminal session in a new worktree on
   `build/<key>-<slug>`, started the way your instructions say, made from the repository's
   default branch, with a brief that holds the issue or idea, your note verbatim and what your
   instructions say this work needs.
3. **Questions.** The session writes result files; each becomes a card. A plan to approve, a
   choice, or a demo to look at is a **question** card, a form of one to four questions: each
   with a short header, two to four options (a label and a line on what it means, one maybe
   recommended and shown first), pick one or pick several, and always an Other answer in your
   own words. The card has one note. Submit records nothing until every question has an
   answer; then all the answers and the note go back into the session the card names.
4. **Demo.** A demo's question card shows the session's screenshots or a recording's poster
   frame with captions and a link to the recording (any card can carry such a media pick).
5. **Open PR.** An **Open PR** card shows the title and description the session wrote, bound to
   the branch head it pushed (Open PR, Open as draft, Edit with a note). What posts is the text
   the card showed, unless your note changes it.
6. **Review.** The session follows CI and review comments itself and pushes fixes to its
   branch. A comment it wants to answer becomes a **Reply** card (Post reply, Change it, Leave
   it). A draft PR's card offers Mark ready for review.
7. **Merge.** A **Merge** card (Merge, or Add to the merge queue when the base has one; an admin
   merge only when the orchestrator offers it, behind a switch naming what it bypasses).
8. **Done.** When its PRs merge or close the item ends and its session is purged. Drop (and
   Drop and close the PR) ends work at any stage. A job with no PR (research, a CI rerun) ends
   when the orchestrator says it is over (`build.item.end`, done or dropped with a reason).

**Several PRs and stacks.** An item can hold several PRs (a change split in parts, a stack),
which the orchestrator lists on it; the page lists them on the item. Open PR, Reply, Mark ready
and Merge cards name the PR they act on, and each guard checks that one: its head, that it is
open, and that it comes from the item's own branch in the repository (not a fork). A stack opens
bottom-up, either an Open PR card per branch (each based on the branch below) or one **Open
stack** card that shows every PR's title and description and posts them as shown. A **Merge
stack** card merges bottom-up, one PR at a time under the merge checks, and stops at the first
refusal. Sessions never open PRs, `gh stack submit` included: the desk does.

**GitHub chores.** Cards that each show what they post, posted as shown: a **new issue** or a
**comment** on any open issue or PR, both only in a repository your instructions name; **labels**
added or taken off one of the item's PRs (only labels the repository has; one label in both is
taken off and put back, to rerun a workflow keyed on it); a review **re-requested** from people
who reviewed before; a stale change request (on a commit older than the head) **dismissed** with
the message shown, after which an admin merge may go past it. Each has Change it, which sends the
card back to the orchestrator with your note.

**Other jobs.** The orchestrator may take on any job, and may take over a running aoe session it
did not start (any profile, any harness, no brief) as an item's session. Work outside the
guarded GitHub effects (a release, a CI rerun, a dependency update) is done by a session after
your answer on a question card, the way your instructions say. A question card has no GitHub
effect: its answers and note go to the session it names, or to the orchestrator to act on.
Older cards (Plan, Decision, Demo, and one-question cards with option buttons) read as
one-question forms; a decided one keeps its relay.

**Tasks.** Something only you can do (approve a sign-in on your phone, run a login, push from
your own machine) is a **task** card under **Your tasks**, apart from Needs you: what to do,
and optional steps, each command in a block you can copy. Done and Can't do it each take an
optional note and are relayed like an answer.

**Updates.** Results and progress are not cards: the orchestrator posts short lines to the
item's feed (`build.item.update`), shown on the item newest first, the last 30 kept. They never
ask for a click.

**Context.** Every card opens with its item's context, above the ask: what the work is and
why, where it came from (your New work text, an issue, a PR, a session handed over) with its
link, and what is happening now, with each session's aoe status and the last three updates.
The orchestrator writes it before the item's first card (a card is refused until it does) and
keeps it current; on the Review desk the origin is the PR's author and link. It folds, and
stays folded on that item while the page is open. An item from before shows no context until
its next card.

**HTML in cards.** Bodies, the context, option texts and shown texts mix Markdown with a short
list of HTML tags: folds (`details`, `summary`), tables, `kbd`, `mark`, `code`, `pre`, `sub`,
`sup`, lists, quotes, `h3`/`h4` and a callout (`<div class="callout" data-tone="info|warn|danger">`
or `<aside data-tone>`). A sanitizer (rehype-sanitize, with an explicit schema) removes
everything else: scripts, styles, classes, ids, handlers, forms and buttons, frames, SVG.
Images show as their alt text and links do not open. Bodies quote GitHub text written by
anyone, and a click on this page counts as yours, so markup can never run, add a control or sit
over the card's buttons; those stay drawn by the page, outside the body. A body with folds shows
whole; one without is cut at about 600 characters under "more". Folds remember their state per
card while the page is open.

Every word a card says is the orchestrator's: the page shows only the item's link and title,
its stage, the head a decision is bound to, the card's state (Queued, Working, Failed with the
guard's words verbatim), the item's context, the orchestrator's body, the questions or a task's steps, the media
pick, the shown text a decision posts and the buttons the card offers. A click only records your decision; the
orchestrator takes it and carries it out through the desk's guarded commands.

The page: a list (Needs you, Your tasks, In progress by stage, Done) beside the open card, a home pane with
the desk's state, Instructions with their History, a phone layout with the note sheet at the
top of the screen, the warning banner. A section on the dashboard overview shows how many
items need you (tasks included) and the top three.

## What the Review desk does

```mermaid
flowchart LR
  GH[GitHub] -- reads what changed --> W[Plugin worker<br/>facts, cards, posting guard]
  W -- one-line messages --> O[Review orchestrator<br/>terminal session]
  O -- review.* commands --> W
  O -- aoe add, aoe send --> R[Review sessions<br/>any profile and harness]
  R -- result files --> O
  W -- cards --> P[Review desk page]
  You -- decides --> P
  P -- a decision --> W
  O -- guarded review.post.*, review.merge --> W
  W == posts what you decided ==> GH
```

A card is keyed by what it is about: `owner/repo#17` a PR review, `#i17` an issue reply,
`#s17` a stale PR, `#m17` a merge, `#ci` the repository's fork CI runs waiting for approval.

- **The Review orchestrator** decides which repositories to watch, what needs you, where each
  card goes and which review sessions to start, by its brief and your desk instructions. Items
  it chose not to look at are listed under Done, each with its reason and **Bring back**.
- **Review sessions** draft PR reviews, issue replies and stale-PR nudges, each in a worktree of
  its own (in a sandbox when your instructions say so), and write one result file; the
  orchestrator reads it and writes the card. A session at work with no card yet has a row in In
  progress.
- **A PR card** shows the orchestrator's note, the review the click posts and its inline
  comments, verbatim, the PR's place in a stack, and only the draft's own verdict as a decide
  button (Approve, Request changes or Comment); the others are **Rewrite as** buttons that send
  it back to the review session. Stale reviews are a checklist the click dismisses, named in
  the button ("Approve and dismiss bob's review"). **Approve and queue** shows only when the
  orchestrator offers it.
- **Issue and stale cards** post a reply or a nudge, and may also mark the issue ready for an
  agent or close it; **the fork CI card** approves the
  ticked PRs' runs, each PR saying what it touches; **a merge card** is the Build desk's (Merge,
  or Admin merge behind a switch naming its reason and what it bypasses).
- **Send back** goes to the review session with your note, **Review again** starts a new look,
  **Set aside** parks a card and **Bring back** returns it. A card whose review session closed
  says so and offers to bring the session back.
- A click records your decision (**Queued**, with Undo); the orchestrator takes it (**Working**)
  and carries it out through the guarded commands; the result shows what was posted, at which
  head. A done card is not changed again: a new draft writes a new card in its place.
- **Job items** (`j12`) are any other work the orchestrator takes on beside reviews, as on the
  Build desk: a free stage label, question and task cards, new issue, comment and labels cards,
  a feed of updates, and sessions it started or took over in any profile. The review cards and their buttons are unchanged.

## Install

```sh
aoe plugin install gh:agent-of-empires/plugin-desks
```

A release installs from the git tree of its tag: the built page (`page/desk.html`) is
committed, so no Node is needed, and the one build step writes a launcher that pins the
`python3` on your PATH (3.11 or later; the worker is stdlib only). Needs aoe 1.27.0 or later
(`api_version = 35`), a container runtime for the sandboxed sessions, and `gh` on the
daemon's PATH, signed in.

Then register the projects the Build desk should build in (any aoe project with a GitHub
remote), open the *Build desk* page (its button beside the dashboard search, the *Desks* section
on the overview, or the command palette) and click **Set up with the orchestrator**. It asks,
one question at a time, which repositories to build in, which issues get Start cards on their
own, how sessions start and on which harness, which harnesses you have credits on and how to
spread work across them, which one-off jobs it may take on, how many work sessions may run at
once (it offers 3), when work needs a plan approved, when and how to record a demo, how PR text and replies should read, and how PRs merge; then it proposes
the desk instructions and saves them once you agree. A desk you do not want is turned off in the
plugin's settings.

To install a checkout instead, run `tools/stage.sh` and `aoe plugin install ./dist`: it copies
the manifest, `desks/`, `desk_core/`, the built page and the build script. The checkout
itself is refused while `page-src/node_modules` exists, since npm puts symlinks there.

## Grants, and why

| Grant | Why |
|---|---|
| `runtime.worker` | Run the worker. |
| `session.read` | `sessions.list`, `projects.list`, status and lifecycle events, and the page bridge's `plugins.uiState`. |
| `session.message` | One-line messages typed into each orchestrator's terminal and, for your answers, into a work session's (`sessions.message.send`). |
| `process.spawn` | Run `gh`, `git remote get-url`, and `aoe add` to create the orchestrator (a plugin can create only structured sessions); and, for a session in another aoe profile, `aoe profile list`, `aoe -p <profile> list --json`, `session show` and `send` (the host lists and messages only its own profile's sessions). |
| `net` | `gh` talks to GitHub's API. |
| `fs.read`, `fs.write` | Each desk's store, `~/.agent-of-empires/plugin-data/dev.njbrake.desks/<desk>/desk.json` (mode 0600, written atomically), the page's choice of desks beside them, the Build and Review desk plugins' old folders (read once, to import them), and each session's brief, answers and result files in its aoe artifact folder. |

**Commands.** The manifest's `provider_calls` are each orchestrator's way into its desk, under
the desk's prefix: `aoe [-p PROFILE] plugin call dev.njbrake.desks <name> --params '<json>'`,
each answering `{"ok": true, ...}` or `{"ok": false, "error": "..."}`; every command of a desk
that is off answers `ok: false` with the reason. The core's: `build.brief`,
`build.events`, `build.state`, `build.view.set`, `build.item.put` (with `prs`, the item's PRs),
`build.item.update`, `build.item.end`, `build.card.put`,
`build.card.drop`, `build.decision.take`, `build.decision.fail`, `build.session.attach`,
`build.session.forget`, `build.github.read`, `build.instructions.put`. `build.state` lists the
tracked sessions by tool (`byTool`: running and total per tool; each session's profile, start
time and status). The Build desk's effects, each a step of a
decision you clicked and re-checking what it guards:

| Effect | Guards |
|---|---|
| `build.work.start` | The session cap your instructions name, 40 GB free on aoe's volume, the GitHub quota floor, the issue still open, a registered project for the repository. |
| `build.session.answer` | The card's question is still the session's open one: the session is live and has not written that file again since the card. The only effect of a question's Submit and a task's Done or Can't do it. |
| `build.post.pr` | The card's branch head is the one it showed; no PR is open for the branch yet; its labels exist. Into the branch's base. |
| `build.post.stack` | Once per branch, bottom first: its head is the card's, no PR open for it, the branch below got its PR in the step before. |
| `build.post.reply` | The card's PR is open and the item's own; the thread is unresolved and has no comment newer than the card's. |
| `build.pr.ready` | The card's PR is open and the item's own, at the card's head; no required check is failing. |
| `build.merge`, `build.merge.admin` | The card's PR is the item's own; open, at the card's head, no change request standing or new since the card, no conflict; the plain merge also needs an approval and GitHub's clean merge state. |
| `build.merge.stack` | Once per PR, bottom first: every PR below has merged, it is the item's own and now based on the stack's base, then the merge checks at the card's head. The first refusal stops the stack. |
| `build.issue.file` | Your instructions still name the repository; its labels exist. |
| `build.issue.comment` | Your instructions still name the repository; the issue or PR is open and nobody wrote on it since the card. |
| `build.pr.labels` | The card's PR is open and the item's own; every label exists. Takes labels off, then adds. |
| `build.review.request` | The card's PR is open and the item's own; each reviewer has reviewed it before. |
| `build.review.dismiss` | The card's PR is open and the item's own, at the card's head; the reviewer's latest review is still the change request the card showed, on an older commit. |
| `build.work.drop` | Not while another command on the item runs; closes its open PRs only for Drop and close the PR. |

`build.merge.ready` reads what a merge of one of an item's PRs needs. `build.item.end` ends an
item with no open card and no open PR, its sessions listed for purge.

The Review desk has the same core commands under `review.` (its `review.card.put`, `state`,
`github.read`, `session.attach` and `session.forget` keep the review desk's own params), and
`review.review.start` (the plan for a review session), `review.card.fail`, `review.card.revive`
and `review.merge.ready`. A job item goes through the core's commands (`review.item.put`, and
`review.card.put`, `review.session.attach` on a `j` key or with no PR number, `review.item.update`,
`review.item.end`), and a question's or task's answer through `review.session.answer`. A job item
also takes new issue, comment and labels cards (`review.issue.file`, `review.issue.comment`,
`review.pr.labels`, guarded as on the Build desk). Its effects:

| Effect | Guards |
|---|---|
| `review.post.review` | The PR is open at the head the card showed; an approve is refused while a person's change request stands (Approve over it is its own button); inline comments only on lines of the diff. |
| `review.post.dismiss` | Once per ticked stale review, before the review; a refusal is recorded and the review goes on. |
| `review.post.comment`, `review.post.close` | The item is open and nobody wrote on it since the card. |
| `review.merge`, `review.merge.admin` | The shared merge checks; an admin merge only for an Admin merge decision, with the card's reason. |
| `review.runs.approve` | Only the runs of the ticked PRs, each still at the head the card showed. |

Every review command re-checks the head and refuses anything the decision did not ask for.

**Who can click.** The worker refuses a page action whose host-set `origin` is not
`dashboard`, so an agent on the daemon socket cannot decide anything. Serve aoe with `--auth
passphrase` (or behind a proxy or tailnet login): under aoe's default token auth every click
arrives as `token` and the desk refuses it, saying so.

## Configuring the orchestrator

Four optional settings, under the *Orchestrator session* labels on the plugin's settings page,
shape every desk's orchestrator session; blank keeps the default.

| Setting | Blank means |
|---|---|
| `orchestrator_agent` | The `claude` agent. |
| `orchestrator_model` (advanced) | The agent's default model. |
| `orchestrator_mode` (advanced) | `auto`, Claude Code's mode that judges each action. |
| `orchestrator_dir` | Each desk's own folder under `plugin-data`, so Claude asks to trust it once. A harness folder with its own `CLAUDE.md`, skills and `.mcp.json`; never a repository a desk builds in. Every desk's orchestrator starts there. |

Each orchestrator is titled by its desk (*Build orchestrator*).

A saved change starts a new orchestrator session when it is next Idle. Work sessions have no
settings: the orchestrator may give a start its own `agent` and `model`.

## The desk instructions

Everything about how you work lives in the desk instructions, which the orchestrator writes
with you in the onboarding interview and keeps (`build.instructions.put`). The page shows them
read only, with **Change with the orchestrator** (it opens the session) and **History**, where
any of the last 50 versions can be restored. They hold, among what you tell it:

- `Keep at most N work sessions at a time.`: the desk reads the cap from this line and refuses a
  start at it.
- How sessions start (profile, sandbox, harness, model) and how work spreads across the
  harnesses you have credits on, under `## Sessions`. The desk sets no limit or ratio per
  harness; the orchestrator follows these lines, and may check a harness's remaining usage with
  that harness's own CLI before choosing.
- `## Other jobs`: the one-off jobs it may take on, each after your pick on a question card, and
  whether it may take over running sessions.
- When a plan needs approving on a card (the interview offers: anything beyond one small file, none for a
  fix the issue spells out).
- When a demo is needed and how it is made (for agent-of-empires the interview offers the
  record-pr-demo flow: the session runs a real `aoe serve`, drives it in Chromium and attaches
  the MP4 to the PR).
- How PR titles, descriptions and replies read. The desk adds no footer or style of its own.
- How PRs merge, and when an admin merge may be offered.
- A default ownership line: branches starting with `build/` are this desk's; it opened their
  PRs and owns them through merge, with its own Merge card, so other desks and sweeps leave
  them alone.
- `## Card style`: how the orchestrator writes card bodies.

The Review desk's instructions hold, among what you tell its orchestrator: which
repositories to watch and what needs you there, how reviews are done, `Keep at most N desk
sessions at a time, yourself included.` (the cap it reads), the posting style of reviews,
replies and nudges (with any footer you want: the desk adds none), whose PRs get merge cards and
when an admin merge or Approve and queue may be offered, and its card style.

When you ask for something the desk cannot do because the plugin lacks it, the orchestrator
says so and points you to https://github.com/agent-of-empires/plugin-desks/issues with a
drafted issue to paste. It never posts it itself.

## How the orchestrator works

Each orchestrator is one long-lived terminal session that the worker creates with `aoe add`
(terminal view, its desk's group, *Build desk* or *Review desk*) and types short lines into when
it is Idle. Its brief (`build.brief`, `review.brief`, written to a file) is the desk's rules and
commands (for the Build desk after the core's), your instructions and its memory from the last
session. The Build desk's, below; the Review desk's works the same way with review sessions,
whose one result file is the review done event.

- **Messages are batched**: "Desk: 3 events, 1 decision" at most once every 5 minutes, and
  "Desk refresh HH:MM" about every 15 minutes. A click, new work from the page and a session's
  question file wake it at once.
- **Decisions**: `build.decision.take` turns a queued decision into working and answers with the
  action, the choice, your note, the shown text, the head and the steps. It runs each step with
  `"dry": true` first, then for real. With no note it posts what the card showed; with a note,
  the note is your instruction and the result shows the posted text in full. A guard's refusal
  fails the card with its words. Two failed creates or sessions in a row stop it until you
  click Retry.
- **Work sessions**: `build.work.start` answers with what the desk owns (the item, the branch
  and base, the brief, the attach) and an example `aoe add`. The orchestrator starts the session
  its own way, as your instructions say: the aoe profile, sandbox or not, the harness
  (`--tool`, any tool aoe offers), its flags and the model. It attaches the session
  with that profile, sandbox and tool (`build.session.attach` checks aoe lists the session in
  that profile and copies the brief into its artifact folder) and sends it the brief. The desk
  keeps each session's profile and uses it for every later line about it (send, status, capture,
  purge), and it reads a session only through aoe's status and its files, whatever its harness.
  A session stored before profiles were recorded is in the plugin's own profile. An item may
  have several sessions, for example a second review of the change on another harness, each
  attached with its own role and tool. **Taking over a session**: `build.session.attach` with a
  `key` (or a `title`, for a new item) and no brief tracks any live aoe session in any profile
  with any tool, even as an item's first session. It refuses only the orchestrator's own session,
  a session another item holds, and one aoe does not list in that profile, and answers with the
  session's artifact folder and result-file names (`question`, `result`) for the orchestrator to
  tell it. Each result file the session writes (`plan`, `question`,
  `demo`, `pr`, `reply`, `done`) is an event; aoe's Idle alone never means it is done. Answers
  go back as a file in the session's folder and one line pointing there. A session may push only
  to its own branch and never opens PRs, comments, reviews or merges; once its PR is open it
  follows CI and review comments itself. It lives for days and is purged when its PR merges or
  closes, or the work is dropped.
- **GitHub reads**: one listing of each watched repository's open PRs (with its ETag), then the PR
  of each item that left the list and the issue of each item not started. A merged PR ends its
  item as done, a closed one as dropped, and a moved head withdraws an Open PR or Merge card
  bound to the old head.

## Limits

- **Session cap**: each desk's instructions' number; every session the desk tracks counts until
  it is purged, trashed ones and taken-over ones too, whatever its profile or harness. No desk starts a session
  below 40 GB free on aoe's volume or while fewer than 1,500 GitHub requests are left; one
  GitHub client serves every desk.
- **Done items** go 14 days after their PR merged or closed (a done fork CI card after a day);
  `build.state` and `review.state` list ended items (and the Review desk's closed ones) only as
  counts unless asked.
- **Video**: the page frame's CSP allows only `data:` and `blob:` images and has no `media-src`
  (aoe issue #6911), so no video plays on the page: a demo's card shows a poster frame or
  screenshots and links to the recording.
- **Worktree isolation is an instruction**, not an enforced boundary; the sandbox is aoe's.
- **Page state** is capped at 64 KiB per desk: summaries, the open card in full, and its
  neighbours when they fit.
- **Each desk's page** is its own entry in aoe's page buttons: page state is capped per entry,
  and this keeps each desk's own 64 KiB.
- **Data** lives under `~/.agent-of-empires/plugin-data/dev.njbrake.desks/`, a folder per desk
  and `desks.json` (which old plugin folders were imported); `DESK_DATA_DIR` overrides it.

## Development

```sh
python3 -m unittest            # core, desks, the Build desk and the Review desk (tests/review):
                               # decision flow, guards, orchestrator, desks on and off, GitHub
                               # budget, the import of the old plugins, manifest, and contract
                               # tests that play the host
python3 -m tests.review.page_fixture   # rewrites page-src/harness/review-desk.json, the
                               # Review desk payloads the page's tests run on
cd page-src && npm ci
npm run typecheck && npm run lint && npm run test:unit
npm run build                  # writes ../page/desk.html; commit it with the source
npx playwright test            # the page in a harness that frames it as the dashboard does
npm run e2e                    # a real aoe with fake gh and agent; see CONTRIBUTING.md
```

`gh` is faked in every test (`tests/fake_gh.py` refuses writes); no test touches GitHub.
`desk_core/` is the framework, `desks/` the list of desks and each desk's declaration
(`desks/build/`, `desks/review/`: kinds, effects, facts, prompts; the Review desk also has its own
worker subclass and the conversion of the old plugin's store); [docs/framework.md](docs/framework.md)
is the seam between them.
`scripts/write_worker_launcher.py` is the `[[runtime.build]]` step: it writes
`.aoe-build/bin/desks-worker`. Worker diagnostics go to stderr, each line naming its desk
(`aoe plugin logs dev.njbrake.desks`).

Releases: PR titles follow Conventional Commits; release-please keeps a release PR that bumps
`aoe-plugin.toml`, `desks/__init__.py` and `page-src/package.json` and writes
`CHANGELOG.md`.
