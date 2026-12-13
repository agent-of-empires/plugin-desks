# plugin-review-desk (`dev.njbrake.review-desk`)

An [Agent of Empires](https://agent-of-empires.com/docs/plugin-api/) plugin that turns
the open PRs and issues of your repositories into a **review desk**: an aoe session reads
the GitHub state, decides what needs you and starts sandboxed review sessions, and a
dashboard page shows the drafts they write. Nothing reaches GitHub until you click.

## What it does

```mermaid
flowchart LR
  GH[GitHub] -- reads what changed --> W[Plugin worker<br/>facts, cards, posting guard]
  W -- one-line messages --> O[Orchestrator<br/>terminal session, long-lived]
  O -- desk.* commands --> W
  O -- gh: finds work --> GH
  O -- aoe add, aoe send --> R[Review sessions<br/>terminal view, sandboxed]
  R -- result files --> O
  W -- cards --> P[Desk page and home pane]
  You -- decides --> P
  P -- clicks: a decision --> W
  W -- "Desk: 1 decision" --> O
  O -- guarded desk.post.*, desk.merge --> W
  W == posts what you decided ==> GH
```

*GitHub facts go in, the orchestrator proposes, you decide, and only what you decided posts.*

- **An orchestrator session** ("Orchestrator", or the `orchestrator_title` setting) decides which repositories to
  watch, what needs you, where each card goes, and which review sessions to start. Its
  rules are its briefing plus your **desk instructions**, which it keeps and changes when you ask.
- **Review sessions** draft PR reviews, issue replies and stale-PR nudges in aoe's
  terminal view, each in a sandbox and a private worktree. The orchestrator starts them
  with the aoe CLI, reads their result files and writes the cards with the desk's commands.
- **A page**, *Review desk*: a list of cards beside the selected card, in one screen.
  With no card open it shows the desk home: the desk's state, the reviews running (each
  opens its card or session), what waits and on whom (new commits, the author, CI, other
  reviewers, a new review), what was decided lately, the last GitHub read and the
  next. The page opens there when nothing needs you, and on
  a phone always; the Home row tops the list.
  Cards are PR reviews, issue replies, merges, fork CI approvals and stale PRs, each with
  the orchestrator's note and the actions it allows. Nothing posts, merges, closes or
  approves workflow runs without a decision there.
  A decide button records your decision; only the draft's own verdict is one. The card shows
  **Queued** (with **Undo**) until the orchestrator takes it, **Working** while it carries it
  out through the desk's guarded commands, then the result. With no note it posts the text
  the card showed; with a note, the orchestrator changes the text to do what the note says
  and the result shows the posted text in full. **Send back** goes to the review session
  with a note, or as "Rewrite as change request / comment / decline", and posts nothing.
  **Set aside** parks a card and **Bring back** returns it.
  The one filled button is the card's recommendation (the draft's verdict, a merge, the
  drafted reply, or Send back once a note is typed), coloured by intent: approve and merge in the theme's brand
  colour, request changes or close in its error colour, comments in its accent.
  Ctrl/Cmd+Enter presses it. On a desktop or tablet the buttons sit in one row under the
  card's title, sticky while the card scrolls, with what does not fit under More and the
  note box open under them (it takes no focus until you click it); on a phone it leads the
  floating bottom bar, the rest go under More, and the note waits behind Add a note, which
  opens it in a sheet at the top of the screen (Cancel, Done, and Send back or Review again
  above the text), clear of the keyboard; Send back with no note yet opens it too. A typed
  note stays with its card when you switch.
- **A section on the dashboard overview**: how many cards need you (in amber) with the one
  Open desk link, the top three cards, "+N more", and a small Pause or Resume button. A card
  row opens the page on that card (deep link `?link=owner~repo~17`: a card key such as
  `owner/repo#17` with `/` and `#` written as `~`); rows name their repository only when
  they span several. In the header the desk shows once, as aoe's page button beside the
  search.

Code keeps only what aoe forces (the relay, page-state size, host session limits) and the
guard that protects a decision. Scope, card placement, which reviews to start, how many
sessions to keep and the posting style are the orchestrator's judgement, written in its
instructions, not in code.

## Install

```sh
aoe plugin install gh:agent-of-empires/plugin-review-desk
```

A release installs from the git tree of its tag: the built page (`page/desk.html`) is
committed, so no Node is needed, and the one build step writes a launcher that pins the
`python3` on your PATH (3.11 or later; the worker is stdlib only). Needs aoe 1.27.0 or
later (`api_version = 35`), a container runtime for the sandboxed sessions, and `gh` on
the daemon's PATH, signed in.

Then:

1. Register the projects whose repositories the desk should look at (any aoe project
   with a GitHub remote). The desk works for the login `gh` is signed in as, and the
   orchestrator runs `aoe` and `gh` from its shell.
2. Open the page from the button beside the dashboard search, the *Review desk* section
   on the dashboard overview, or the command palette.
3. Click **Set up with the orchestrator** on the page. Its session asks, one question at a
   time, which repositories to watch, which requests count, what to draft and what only to
   list, anything it must never do or recommend, how many review sessions may run at once,
   and how reviews should read; then it proposes the desk instructions and saves them once
   you agree. Until then the desk watches nothing and starts no reviews.

To install a checkout instead, run `tools/stage.sh` and `aoe plugin install ./dist`. The
checkout itself is refused while `page-src/node_modules` exists, since npm puts symlinks
there.

## Grants, and why

| Grant | Why |
|---|---|
| `runtime.worker` | Run the worker. |
| `session.read` | `sessions.list`, `projects.list`, status and lifecycle events (the orchestrator going Idle is when the desk messages it; a review session's status is passed to the orchestrator), and the page bridge's `plugins.uiState`. |
| `session.message` | One-line messages typed into the orchestrator's terminal (`sessions.message.send`): read the brief, a refresh, new events. |
| `process.spawn` | Run `gh`, `git remote get-url`, and `aoe add` to create the orchestrator (a plugin can create only structured sessions). |
| `net` | `gh` talks to the GitHub REST API. |
| `fs.read`, `fs.write` | The desk store, `~/.agent-of-empires/plugin-data/dev.njbrake.review-desk/desk.json` (mode 0600, written atomically), and each review brief, copied into its session's aoe artifact folder. |

Not requested: `session.create`, `session.prompt`, `session.transcript.read` and `browser_open`.

**Commands.** The manifest's `provider_calls` are the orchestrator's way into the desk:
`aoe [-p PROFILE] plugin call dev.njbrake.review-desk <name> --params '<json>'`. Each answers
`{"ok": true, ...}` or `{"ok": false, "error": "..."}`. Anyone on the daemon socket can run
them. Only the decision commands write to GitHub, and only what a decision on the page asked
for, with the checks below.

| Command | Params | Does |
|---|---|---|
| `desk.brief` | `{}` | Writes the orchestrator's brief (its role, these commands, the desk rules, the desk instructions, its memory) to a file and answers with the path. |
| `desk.events` | `{}` | What happened since it last asked (review session statuses, send-backs, set-asides, bring-backs, closed sessions, refusals) and your decisions; reading clears them. |
| `desk.state` | `{}`, `{"states"}` or `{"key"}` | The desk at a glance (projects, watched repositories, cards with their body state, sessions, the sessions counted and the cap, trashed sessions to purge, free disk, pending events, the GitHub read). Done and closed cards are only counted (`"hidden": {"done": 61, "closed": 2}`); `"states": ["done"]` lists the cards in those states instead. `"key"` gives one card in full, whatever its state. |
| `desk.view.set` | any of `{"watch", "factCards", "order", "skip", "unskip", "skips", "memory"}` | What the desk watches, whether it makes fork CI cards per repository, the card order, items it skipped and why (`skip` adds or updates one `{repo, kind, num, reason}`, `unskip` removes one, `skips` replaces the list of at most 100; a merged or closed item's skip goes by itself), and its memory for the next session. |
| `desk.review.start` | `{"repo", "kind", "num", "focus", "replace"?, "agent"?, "model"?, "mode"?, "sandbox"?, "project_path"?}` | Reads the item, writes its brief and answers with the plan to start its review session. |
| `desk.session.attach` | the plan's `attach` plus `"session"`, or `{"session", "repo", "kind", "num", "results"}` | Tracks a session the orchestrator started as the item's review; for a plan, puts the brief in the session's artifact folder and answers with the `send` line and the `results` paths. |
| `desk.card.put` | `{"key"` or `"repo", "kind", "num"`, `"draft"?, "section"?, "note"?, "body"?, "rec"?, "session"?, "answer"?, "decline"?, "offer"?}` | Writes a card from a review's result object (checked against GitHub), places one, or answers a follow-up. Kind `merge` (`owner/repo#m17`) with a `body` writes a merge card for an open PR of a watched repository that GitHub would merge now; with `"admin": {"why", "bypasses"}` it offers an admin merge. `"offer": ["approve_queue"]` on a PR card offers Approve and queue. On a done card only a new `draft` (merge: a new `body`) is taken: it writes a new card in its place, the done card's outcome kept in its history (`qa`). |
| `desk.merge.ready` | `{"repo", "num"}` or `{"key"}` | What a merge of the PR needs, read now: approvals at the head, change requests, required checks, draft, base, mergeable state, merge queue, the allowed methods, what is missing, and whether your approval is the last thing missing. |
| `desk.decision.take` | `{"key", "resume"?}` | Takes a queued decision (Queued to Working) and answers with what you decided, your note, the text the card showed and the steps. |
| `desk.post.review`, `desk.post.dismiss`, `desk.post.comment`, `desk.post.close`, `desk.merge`, `desk.merge.admin`, `desk.runs.approve` | `{"key", "dry"?}` plus the text for a noted decision | One guarded write each (see Decisions below). |
| `desk.decision.fail` | `{"key", "why", "head"?}` | Fails a decision the orchestrator could not carry out. |
| `desk.card.fail` | `{"key", "why"}` | Fails a card that will get no usable draft. |
| `desk.card.drop` | `{"key"}` | Deletes a card. |
| `desk.card.revive` | `{"key", "failed"?}` | Takes a restored session back for a card whose session closed, or marks its restore failed (a new review then starts). |
| `desk.session.forget` | `{"session"}` | Stops tracking a session after `aoe remove --purge`; its cards stay as they are. A session still in aoe's trash keeps counting, with a warning. |
| `desk.github.read` | `{}` or `{"repo", "kind", "num"}` | Starts a read of every watched repository, or reads one item now. |
| `desk.instructions.put` | `{"text", "why"}` | Saves the desk instructions. |

For example `aoe plugin call dev.njbrake.review-desk desk.review.start --params
'{"repo": "acme/widgets", "kind": "pr", "num": 17, "focus": "the retry logic"}'`.

**Who can post.** Page clicks reach the worker as `action` notifications, which anyone
who can use the dashboard can send. The worker refuses a decision whose host-set
`origin` is not `dashboard`, so an agent on the daemon socket cannot post through it.
The dashboard login is the gate: anyone signed in can click Approve as the maintainer.
A click counts only from a signed-in login: serve aoe with `--auth passphrase` (or behind
a proxy or tailnet login). Under aoe's default token auth every click arrives as `token`
and the desk refuses it, saying so on the card.

## Configuring the orchestrator

Five optional settings, on the plugin's settings page under the *Orchestrator session*
labels, shape the orchestrator's own session. Left blank, each keeps the desk's default.

| Setting | Blank means |
|---|---|
| `orchestrator_agent` | The `claude` agent. The list holds the agents aoe can run here. |
| `orchestrator_model` (advanced) | aoe's default model for that agent (`acp_defaults`). |
| `orchestrator_mode` (advanced) | `auto`, Claude Code's mode that judges each action. If the orchestrator stops on a prompt anyway, the page shows "Orchestrator waits · open its session". |
| `orchestrator_dir` | The desk's own folder, `plugin-data/dev.njbrake.review-desk/orchestrator`, so Claude asks to trust it once. |
| `orchestrator_title` | `Orchestrator`, the session's name in aoe's sidebar. |

`orchestrator_dir` is a **harness folder**: the orchestrator starts there and picks up its
`CLAUDE.md`, skills and `.mcp.json`. It need not be a registered project, and it must not
be a repository the desk reviews. For extra arguments, environment variables or a
separate config dir, define a custom agent in aoe and pick it as `orchestrator_agent`.

A saved change starts a new orchestrator session when it is next Idle, never while it
works. When `aoe add` refuses a setting (an agent or model
it does not know, a folder that is missing), the page's warning banner gives aoe's reason; after two failed
tries nothing starts until you change the setting or click Retry.

Review sessions have no settings. The orchestrator may give a start its own `agent`,
`model`, `mode`, `sandbox` and `project_path`, within the limits the desk instructions set;
any it leaves out take the defaults below. When aoe refuses one, it starts again without it.

## The desk instructions

The maintainer is the login `gh` is signed in as. `desk.state`
lists the registered aoe projects with their GitHub repository (the `upstream`
remote before `origin`) and your permission there, and the orchestrator picks which
repositories to watch; the plugin reads GitHub only for those. Review sessions start in
the project whose remote is the PR's repository, so a repository with no registered
project can be watched but not reviewed. Review sessions use the `claude` agent in its
`auto` permission mode, sandboxed, in the session group *Review desk*. Their prompt tells them not to post,
but that is an instruction, not a boundary: if the sandbox can reach a signed-in `gh`
or a GitHub token, a review session could write to GitHub. Keep GitHub credentials out
of the sandbox to make the page click the only path.

Everything else is in the **desk instructions**, shown read-only in the page's
**Instructions** view (the top bar button, or the deep link `?link=instructions`) with when
and by whom they last changed. To change them, **Change with the orchestrator** opens its
session: ask there in plain words. The text is stored in the desk store (at most 32 KB) and
is part of the orchestrator's brief: markdown the orchestrator wrote with you when the desk
was set up, an intro line, then a section each for what to watch, what needs you, reviews,
issues, merges, fork CI, stale PRs, sessions and the posting style. A desk with none has no
built-in default: the orchestrator's first brief is the setup conversation, and
`desk.review.start` and `desk.github.read` refuse until it saves them. A desk from an
earlier version that ran on the old built-in instructions keeps that text as its own.

**The orchestrator keeps the rules.** The instructions are the orchestrator's document: it
saves them with `desk.instructions.put` (the full new text and a one-line `why`), at once and
with no approval step. It changes them when you ask (in its session, which the Instructions
view opens, or a card note) and on its own when it learns a lasting preference; its brief
tells it to keep the document current, short and well structured, change only what was
asked, merge or drop stale rules and stay under the limit. History, in the Instructions
view, records each of its changes with its why, and keeps the last 50 versions (who, when, why, the diff, Restore); a Restore is itself a version, and
reaches the orchestrator as a `rules_changed` event, whose `desk.events` answer carries the
text. No rule lets anything post: posting stays on your click in code.

The desk reads the registered projects (`aoe project add`) of the profile the aoe
daemon serves; with none, or none whose GitHub repository your gh login can read, the page
and home pane say "No registered projects in this aoe profile" and no orchestrator starts.

**Warnings.** What needs you shows as one banner across the top of the page, under the top
bar, only while it is true, with nothing to dismiss: the orchestrator stopped (with Retry, the
only way to restart it), its session failed or is unavailable, the disk under the floor (no
new reviews), the GitHub quota low or used up, a repository read that failed, no projects to
watch, and a page error. Several at once show one line each, worst first; with none, there is
no banner. Nothing else warns: a change to the instructions is in History, read-only shows in
the disabled buttons, paused in the status button, and when old Done cards are left out to
fit the page, the Done list ends with a quiet "showing the latest N". A stopped orchestrator
also shows in the status button, with Retry in its details. The home pane shows at most one
line under the count, and a warning there only when the orchestrator stopped.
**Posting style** (length, tone, words to avoid) is yours: it lives in the desk
instructions' posting style section, never in code. The orchestrator passes it in each
review brief (`desk.review.start` `"style"`, else the brief carries that section), the
review session drafts to it along with its own setup's rules for posted text, and the
orchestrator checks each text against it on the dry run before posting: with your note it
fixes the text, without one it fails the decision and has the session redraft it.

**Pause.** The page's top bar has Pause (and the home pane a Pause row). While paused the
orchestrator gets no messages and no new session, no review session starts and GitHub is
not read; the page keeps its last view and cards, shows Paused with the time, and your
clicks on cards (posting, merging) still run. Drafts from review sessions already running
still land as cards. Resume sends one catch-up refresh. The state is kept in the desk
store, so it survives a restart.

**Opening a card.** The worker sends the opened card in full, plus its neighbours in the
list and the last few cards opened, as far as the 64 KiB page payload allows; the page
reads the worker's push right after the focus action instead of waiting for its 3s poll,
and keeps a few full cards it was sent, used only while the card is unchanged. Until a
card's full draft is on the page its posting buttons look normal but do nothing (a spinner
shows on the main one), so nothing posts unseen.

**The top bar** reads left to right: the desk's state as one button (Reading GitHub with
its progress, Orchestrator thinking, Idle since a time, Paused, Stopped and why, GitHub quota;
its details hold the session, the orchestrator's last command and the last GitHub read), how many cards need you
(a click opens the first), and one toolbar: Pause, Instructions and Open orchestrator. On a
phone the toolbar is icons only.

**Page text** stays short, with no summary line; the home pane has no summary either. Each card note or skip reason is at most 10
words (longer text is cut at a sentence or word boundary); the list shows it.

**Cards.** What a card says is the orchestrator's; code shows only what the guard needs you
to see to decide. Code shows `#N` (it copies the link) and the title ("Pull request" or
"Issue" when the desk has none yet), the head the decision is bound to, the repository when
several are watched, and the card's state: Queued (with Undo), Working, Done with the
result, Failed with the guard's own reason verbatim, With the reviewer, Set aside, New
commits since the draft (the old head and the new one), No usable draft, or Session closed.
Then the buttons the orchestrator offered, with the recommended one first and filled: its
pick (`rec` through `desk.card.put`) when it made one, else the review session's. Buttons say
only their label.

Everything else on the card is the orchestrator's markdown body (`body` through
`desk.card.put`; about 600 characters show, the rest under "more"), written in the desk
instructions' `## Card style` and rewritten when the card's facts change (each card in
`desk.state` says whether its body is missing, current or outdated). Code writes no facts,
summaries or advice onto a card. Approvals, CI, merge state, what blocks a merge, a standing
change request, the review's findings and a fork PR's risky files go to the orchestrator
through `desk.state` and `desk.merge.ready`, and the card says them only if the body does. A
card it has not written yet shows "No note yet". An admin merge also shows the orchestrator's
stated reason and the rule it bypasses, verbatim, with no words around them. Below come the
review's media pick and the draft, what a click posts, open while it can post; the fork CI
card keeps its list of PRs to tick (link and title). The same layout on a phone, with the
buttons in the bottom bar: the recommended one and More, which opens a sheet with the rest
under Decide, Send back and Set aside.

The card list has three groups. **Needs you**: cards whose next step is your click; a card
back from its review session goes to the top, marked "revised" or "answered". **In
progress**: queued and working decisions, with the reviewer, new reviews, running reviews with no card yet (each
opens its session), and what waits on others. **Done and set aside**: decided (kept while
the PR or issue is open, as the record of what was decided at which head, and for 14 days
after it is merged or closed; a CI card's for 24 hours), set aside, hidden by the orchestrator, items it did not look at, and cards an
earlier version set aside when their review session closed. Needs you and In progress start open and Done and set aside folded;
a group you open or close stays so (kept per desk in the desk store, as the page frame has
no storage), and the arrow keys skip folded groups. A row's second line starts with the author's GitHub login
(none on your own items or CI cards), then its note, cut to one line. On a phone the list is the landing view. A card's `PR #17` links to the PR on GitHub (a new tab), with a
copy button beside it.

**Images and videos** on a card are the review's pick, not everything posted. When a review
starts, `desk.review.start` downloads the media people posted on the PR or issue (its
description, comments, reviews and review comments, at most 8, at most 40 MB and 30 seconds in
all, a video up to 25 MB with a frame next to it when `ffmpeg` is installed). Accounts of type
Bot and logins ending in `[bot]` are skipped before anything is downloaded. The brief lists each
file with who posted it and its URL, and asks the session to pick the ones that show the change
working (before and after screenshots, a demo video, normally the author's) and to list them in
its results as `"media": [{"url", "caption"}]`, at most 4, or `[]`. The orchestrator can change
that pick with `desk.card.put {"key", "media": [...]}` (URLs or `{url, caption}`, only from the
item's own media; `[]` for none).

The open card shows only the pick, in its order, each with its caption and who posted it. No
pick means no media block, and before a review there is none. The worker reads the rendered
bodies for fresh URLs when a picked file is not cached (they are signed for a few minutes,
private repositories included, so no token is sent), downloads each image from
`*.githubusercontent.com`, shrinks one over 36 KB with macOS `sips`, and keeps it under the
desk's data folder (`media/`, by asset id, at most 40 MB). Images go to the page as `data:`
URLs while the page state fits; tap one for full size. Videos do not play: aoe's page CSP has
no `media-src`, so even a `data:` or `blob:` video is blocked. A video shows its poster frame
beside its link. An SVG, an image that will not fit or a failed download shows as a link with
the reason. Only the open card's media is sent, and none of it reaches the orchestrator.

The session's files move into its aoe artifact folder (`media/` next to `brief.md`) when it is
attached. aoe's purge leaves that folder, so the desk deletes its `media/` once the session is
purged or deleted (not while it is only in the trash). On a phone the page follows aoe's phone rules (44px tap targets, 16px inputs, a
floating action bar clear of the home indicator, a sheet for the card).

**Upgrading from a version with settings.** On first start the old `desk_instructions`
value, if the host still returns it, is imported into the store once. Cards and sessions
of the old single-repository store are moved under that repository (the old `repo`
setting, or `agent-of-empires/agent-of-empires`), so their keys and deep links keep
working; the orchestrator's watch list starts with it.

The desk reads GitHub every 15 minutes, and when the orchestrator runs `desk.github.read`;
never more than once a minute.

## How the orchestrator works

**Facts.** The desk reads GitHub for what the page and the posting guard need, mostly
over REST: the open PRs and issues of each watched repository, and for candidate PRs their
head, reviews by person and head, and CI at head with waiting fork runs. The orchestrator
reads anything else with `gh`. One card needs no judgement and comes straight from facts: the
fork CI card for runs waiting on approval: only runs a fork
PR's own `pull_request` event started, from the fork, at the PR's current head, held
(`waiting` or `action_required`). Base-repository runs, such as a workflow run for a
review event or a `pull_request_target` run, need no approval and GitHub refuses to
approve them, so they never make a card; if GitHub still answers that a run is not from
a fork, the decision reports nothing to approve and the desk reads the repository again.

**Merge cards** are the orchestrator's. It reads `desk.merge.ready` and writes one with
`desk.card.put` kind `merge`, for any open PR of a watched repository that GitHub would merge
now (the command refuses one that is not ready). Whose PRs get one is guidance in the desk
instructions; the default is "Merge cards only for your own PRs, unless a repo's section says
the maintainer merges others' PRs there." A merge card goes when its PR gets new commits, and
the orchestrator writes it again if it is still ready. A done card, once its decision has been
carried out, is not changed, but a new card can take its place: a new review draft at a new head,
or a new merge card after the PR left the queue, with no head check (whether one is due is the
orchestrator's call). The new card starts clean, and the old card's outcome (your note, what was
posted and at which head, when) shows in its notes. When your approval is the last thing a
PR's merge misses, the orchestrator may offer **Approve and queue** on its review card: it
approves, then runs the merge checks and queues it. Separate merge cards stay the default.

A merge card can also offer **Admin merge** (`gh pr merge --admin --squash
--match-head-commit <head>`, past branch protection). The orchestrator must give why it is
needed (a stale or flaky required check unrelated to the diff, or a missing approval from a
team you may stand in for) and which rule it bypasses, and the card shows both. It is its own
decision and its own command, `desk.merge.admin`: a Merge click never becomes an admin merge,
and the command refuses without the card's reason, when the head moved, when a change request
stands or came since the card, and on a draft or a conflict. When to recommend one is the desk
instructions' call; the default is "Prefer the merge queue; recommend an admin merge only when
the queue cannot take the PR and the reason is unrelated to the change."

**GitHub quota.** The desk shares the account's 5,000 requests an hour with every other
tool, so a read only asks for what changed. It lists the open PRs and issues, then reads a
PR's reviews only when its `updated_at` or head moved, CI once per head
while it is green (pending and failing CI every read, so a re-run shows without a push; a
head with no checks yet, for an hour), and branch rules and repository permissions once an
hour. The kept answers, facts and permissions are
saved next to the store (`github-cache.json`, at most 8 MB, pruned to open items), so a
restart is not a full read. A failed permission check keeps the last answer and never
counts as "no readable projects". Every read sends the last answer's ETag; GitHub answers an
unchanged one with 304, which does not count against the limit. A read with nothing new
costs a few requests per repository, almost all 304s. Every answer's rate headers are kept:
below 1,500 requests left the periodic read stops ("GitHub quota low, next read at
HH:MM"), and a rate-limit refusal (403 or 429, primary or secondary) stops it until
GitHub's reset ("GitHub quota used up"); repositories not read keep their cards, the
orchestrator gets no refresh until then, and the read resumes on its own after the reset.
Card notes the orchestrator wrote about the quota are dropped at the first read that works. A
secondary limit (GitHub says "rate limit" while the bucket still has requests) waits
`Retry-After`, or 1 minute doubling each time in a row up to 15.

Full facts (reviews and CI) are read only for candidates, picked from the listing before
any per-item read: your own PRs (requesting your review in person, or written by you), PRs
with a live card, a running review session or a place in the orchestrator's order, and the
20 most recently updated others from the last 30 days. Everything else gets the list's facts
only: on a busy repository CI, bots and rebases bump nearly every PR's `updated_at`, so a
window alone picks almost all of them. Decided cards and finished review sessions pin
nothing. A candidate PR the desk has no facts for (all of them on a first read) is read in
one GraphQL query per 10 PRs (reviews, merge state, CI at head); later reads use REST with
ETags, and a batch GraphQL refuses is read over REST. A first read of 300 open PRs and 150
issues costs about 16 REST requests and 3 GraphQL points.

A long read is incremental. After each repository the page shows what is known, and
`desk.state` names the repositories not read yet (`github.readPending`); on a first read the
page also shows each repository's listing before its details. Commands answer while a read
runs. The status button shows its progress, and its details say "Reading GitHub · 2 repos ·
245 requests" while a read runs. The orchestrator can turn the fork CI card off per
repository (`factCards` through `desk.view.set`, following the desk instructions); the desk
then reads nothing for them. Decisions still run below the floor. A repository whose read
fails for another reason gets one line with GitHub's short reason, and the details are
under the line.

**Messages.** Once the desk has listed the projects it creates the orchestrator with
`aoe add`: a terminal session titled *Orchestrator* in the group *Review desk*, in the desk's
own folder unless `orchestrator_dir` names one, running `claude` in `auto` mode
(see Configuring the orchestrator). It never needs a repository's files; review sessions
read the code. Everything after that is a one-line message typed into its terminal, only
while it is Idle. Each turn re-reads its whole session, so the desk batches them: at most one
message every 5 minutes (a constant, not a setting), with these exceptions, sent as soon as it
is Idle and 30 seconds after the last message: a decision from your click, so a Queued card
does not wait, and an event marked urgent (one that needs you).

- first "Run `aoe plugin call dev.njbrake.review-desk desk.brief` and follow it" (on a desk
  not set up yet, a brief that has it set the desk up with you; the full brief follows once
  it saves the instructions);
- after each GitHub read (about every 15 minutes), in the same window, "Desk refresh 14:05:
  look for new work as your brief says and check `desk.state`", with the waiting counts;
- when events wait, "Desk: 3 events, 1 decision. Run `desk.events`": one turn handles them
  all.

Events (a review done, a review session's status, Send back, Set aside, Bring back, a closed
session, a host refusal) wait in the store until `desk.events` reads them, so a worker
restart loses none, and the window carries over too. A review is done when its session writes
its results file: the desk checks for it each tick and sends a `review_done` event with the
next batch. aoe's Idle alone is not that signal, since aoe also reports Idle between turns;
an Idle with no results file comes as a plain status event in the batch. The orchestrator finds work itself with `gh` under the desk
instructions and does everything through the commands above; nothing it prints is parsed.

**Sessions.**

```mermaid
stateDiagram-v2
  [*] --> Creating
  Creating --> Running: aoe add
  Creating --> Creating: aoe add failed, again after a minute
  Creating --> Stopped: failed twice in a row
  Running --> Running: messages, auto-compacts
  Running --> Paused: Pause, or a GitHub quota stop
  Paused --> Running: Resume, or the quota reset
  Running --> Creating: Error, removed, or a setting changed
  Stopped --> Creating: Retry, a settings change, or a plugin restart
```

*One orchestrator session for as long as it lives; a new one only when it must.*

A new session reads the brief again, with the memory the last one saved (`desk.view.set`
`memory`, at most 4 KB). A session in Error counts as a failure, and the next session removes it; one
removed in aoe, or no longer listed, is replaced without counting. aoe refuses a title an earlier session
still holds, even in its trash, so a replacement may be numbered ("Orchestrator 3"). Two failures in a row stop
the desk ("Orchestrator stopped", with Retry) until Retry, a settings change or a plugin
restart. A prompt in its terminal that only you can answer (folder trust, a permission
auto mode asks for, a question) shows as "Orchestrator waits · open its session", and
messages wait until it is gone. A store from the structured orchestrator of earlier versions
keeps its memory, events, instructions and view; the new orchestrator removes that session.

**The title.** A change to `orchestrator_title` starts no session: aoe gives plugins no
way to rename one, so the running orchestrator keeps its name until the next session takes
the new one. Renaming the session in aoe meanwhile is fine; the desk knows it by id.

**After a disable or restart.** The session and its unread events are in the store. At
startup the desk checks that the session is still listed, and sessions deleted or trashed
while the plugin was off leave their cards and the desk's records.

**Review sessions** run in aoe's terminal view. `desk.review.start` reads the item, writes the review brief to the desk's data folder and answers with a
plan: an `aoe add` line (terminal view, sandboxed, group *Review desk*, the agent and its
permission mode) and the `attach` params. The orchestrator runs the line, answers any startup
prompt in the session's pane and calls `desk.session.attach` with the new id. The worker then
copies the brief into the session's aoe artifact folder (`<aoe dir>/artifacts/<id>/`, mounted
at `/aoe/artifacts` in a sandbox; the only host folder outside the checkout a sandbox sees) and
answers with an `aoe send` that points the session at it. Nothing is written into the checkout
or its `.git`. The brief tells the session to work in a private worktree under `/tmp`, never
touch the starting checkout, and write its result next to the brief as
`<repo>-<kind>-<N>-<head7>.json` (what posting needs) and `.md` (for a person). The worker passes an attached
session's Idle, Waiting, Stopped and Error to the orchestrator once per change
(`review_status`); the orchestrator reads the result file and writes the card with
`desk.card.put`, which checks what posting needs (the head is a commit of the PR, inline
comments sit in the diff, a review has a body) and says what to fix. A draft at an older
head becomes a card that can't post. Send back (a note, or a rewrite as another verdict or
a decline) reaches the orchestrator as a `followup` event; it relays it with `aoe send` and
writes the answer or the new draft with `desk.card.put`, and the card returns to Needs you. A session's status never changes what its card posts, and `aoe send`
revives a stopped one. The orchestrator never removes a session whose card is undecided.

**Titles.** A review session is titled `<repo>#<N> <title>` (for example
`widgets#317 Fix the upload retry`), or `#<N> <title>` when one repository is watched, so
aoe's sidebar shows what tells sessions apart. Sessions made earlier keep their titles: aoe
gives plugins no way to rename one.

**Removed sessions.** A review session that is trashed or deleted in aoe, or forgotten by
the orchestrator, never moves its card. A carded draft is all a click needs, so the
orchestrator purges finished sessions (see **Disk**) and their cards stay in Needs you; a Send back on such a card goes to
the orchestrator to answer. A session removed before it wrote a usable draft (a new review
after new commits) leaves its card where it was, marked, with Review again. A card waiting on
its session's answer to a Send back comes back to Needs you with its draft. Cards an earlier
version set aside as "session closed" come back at once on Bring back when their draft is
usable; one without a usable draft asks the orchestrator to restore its session from aoe's
trash (`aoe session restore`), or gets a new review when the session was deleted for good.

**Disk.** Each sandboxed review builds in its container's layer, several GB and up to 15 GB
for a large Rust workspace, and a trashed session keeps its container. So:

- `desk.review.start` refuses with "disk low: N GB free" while the volume of aoe's data folder
  has under 40 GB free (not a setting). The page's warning banner says so, and `desk.state` gives the
  free GB (`disk`).
- The orchestrator purges a review session once it is done with (carded and not needed for a
  Send back or a redraft, replaced by a newer one, or dead): `aoe remove --purge <id>`, with
  `--delete-worktree` when aoe made a worktree for it, then `desk.session.forget`. A plugin
  can trash a session but not purge one, so the page offers no Remove. A desk review session
  someone trashes in aoe is listed in `desk.state` `purge` (and a `purge` event), and the
  orchestrator purges it on its next turn.
- A review session counts toward the instructions' session cap until it is purged, finished,
  replaced and trashed alike, and `desk.review.start` refuses at the cap ("session limit").
- Reviews build and test only what the diff touches: web checks for a web-only PR, no build
  for docs, targeted Rust tests with `CARGO_BUILD_JOBS=4 CARGO_INCREMENTAL=0
  CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0`. Each removes its `/tmp` worktree and
  target dir before it writes its results.

**Decisions.**

```mermaid
flowchart LR
  C[Your click] --> V{Card version<br/>still on screen?}
  V -- no --> A[Refused: read it again]
  V -- yes --> Q[Queued: the decision on the card<br/>Undo until it is taken]
  Q --> O[Orchestrator: desk.decision.take,<br/>re-checks, adjusts to your note]
  O --> G{Guarded command:<br/>asked for? head unchanged?<br/>nothing new since the card?}
  G -- no --> X[Refused: card fails with why]
  G -- yes --> P[Posts, merges or approves<br/>result on the card]
```

*A click is a decision: nothing reaches GitHub from it, and only what it asked for posts.*

A click records the decision on the card: the action, your note, the ticks, the card version,
and the text and head it showed. The card is **Queued** and the orchestrator is told at once;
**Undo** takes it back until the orchestrator takes it with `desk.decision.take` (then
**Working**). The orchestrator re-checks GitHub, adjusts the text to your note when there is
one, and runs one guarded command per effect, each with `"dry": true` first:
`desk.post.dismiss`, `desk.post.review`, `desk.post.comment`, `desk.post.close`, `desk.merge`,
`desk.merge.admin`, `desk.runs.approve`. The guard protects the decision, not the style;
each command:

- refuses what the decision did not ask for: an approve never merges, a merge needs a merge
  decision (or Approve and queue), an admin merge needs an Admin merge click, and only the
  reviews and runs you ticked;
- re-checks the head and the rest: the issue still open with nobody writing since the card,
  a stale review still the named person's change request;
- with no note posts the text the card showed and nothing else; with a note posts the
  orchestrator's adjustment, and the card's result shows it in full;
- writes its result to the card.

`desk.merge` checks that the head is unchanged since the card, that nobody requested changes
since, and that GitHub still calls it mergeable (clean or unstable). It uses
`--match-head-commit`, into the merge queue when the base branch has one, else with the first
merge method the repository allows. Fork runs are approved only at the carded head. Decline
posts the decline comment and leaves the PR open. A retry after a partial failure does not
post a body GitHub already has. A card the orchestrator left Working resumes in its next
session (`"resume": true`). Set aside posts nothing and tells the orchestrator; it works on a
card whose draft can't post, and the card comes back by itself if the PR gets new commits. A
card that slides into place after a decision keeps its buttons inert for a moment, so a
double click never decides it.

A card started before the desk read its PR (the orchestrator can start one before the
desk's first read ends) reads the title and author from GitHub at once, and any card still missing them
is filled in at the next read.

## Limits

- **Terminal sessions go through the aoe CLI.** aoe lets a plugin create only structured
  sessions, so the desk creates its terminal orchestrator with `aoe add`, and the
  orchestrator starts, messages and removes review sessions the same way.
- **Worktree isolation is an instruction**, not an enforced boundary.
- **Not handled:** stacked or `--admin` merges, starting fixes, filing issues, and a PR
  already in the merge queue (REST does not show it; a merge decision on it fails at
  `gh pr merge`).
- **The page frame** (aoe 1.28.0) is sandboxed without popups and with a CSP that allows
  only `data:` and `blob:` images (`default-src 'none'`, no `media-src`): the PR link may not
  open a tab inside aoe (the copy button always works), videos never play (a poster frame
  and the link stand in), and images come through the worker.
- **Page state** is capped at 64 KiB: the page gets summaries, the card you have open,
  and when they fit its neighbours and a few recently opened cards; it polls every 3
  seconds.
- **Data** lives under `~/.agent-of-empires/plugin-data/`, since aoe gives a worker no
  data directory. `REVIEW_DESK_DATA_DIR` overrides it.

## Development

```sh
python3 -m unittest            # worker: orchestrator, facts, drafts, decisions, home pane,
                               # manifest, and a contract test that plays the host
cd page-src && npm ci
npm run typecheck && npm run lint && npm run test:unit
npm run build                  # writes ../page/desk.html; commit it with the source
npx playwright test            # the page in a harness that frames it as the dashboard does
npm run screenshots            # same, and writes ../screenshots/<scene>-<theme>-<size>.png
npm run e2e                    # a real aoe with fake gh and agent; see CONTRIBUTING.md
```

`gh` is faked in every test (`tests/fake_gh.py` refuses writes); no test touches
GitHub. The page harness (`page-src/harness/`) pushes aoe's default dark and light
themes and fails a scene on a console error, page scroll or an action bar outside the
viewport. Its fixtures use placeholder logins and the repo `acme/widgets`.
`AOE_SRC=/path/to/agent-of-empires python3 -m unittest tests.test_manifest` also parses
the manifest with aoe's crate, and `AOE_DOCS` points the docs checks at aoe's plugin API
docs.

`scripts/write_worker_launcher.py` is the `[[runtime.build]]` step: it writes
`.aoe-build/bin/review-desk-worker`. Worker diagnostics go to stderr
(`aoe plugin logs dev.njbrake.review-desk`).

Releases: PR titles follow Conventional Commits; release-please keeps a release PR that
bumps `aoe-plugin.toml`, `review_desk/__init__.py` and `page-src/package.json` and writes
`CHANGELOG.md`. Merging it tags the release. The first tag, `v0.1.0`, is cut by hand
with `gh workflow run release.yml -f tag=v0.1.0`.
