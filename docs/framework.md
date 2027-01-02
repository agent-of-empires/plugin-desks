# The desk framework

A desk is one long-lived orchestrator session, the sessions it starts or takes on, and a page
where it asks the maintainer in plain words and the maintainer answers or tells it what to do.
The orchestrator does the work itself, with its own `gh`, `git` and `aoe`, following the
maintainer's `CLAUDE.md`, skills and desk instructions; the desk writes nothing to GitHub. The
Desks plugin (`agent-of-empires.desks`) runs every desk that is on in one worker process.
`desk_core` (Python) and the shared page (`page-src`) are the parts every desk has; a starter's
module (`desks/build/`, `desks/review/`), or the definition of a desk of the maintainer's own, declares what is its own. This document is the seam
between them.

## What the core owns

**Host.** One per process (`desk_core.host`): JSON-RPC over stdio with aoe, one job thread that
runs every desk's jobs under one lock, in the order they come except that the ticks which wait go
after every other job, page actions on their own thread, a sender
thread for `ui.state.set`, one GitHub client (so the quota floor is shared) and the disk
reading. It reads at start which desks there are (below) and which are on from their definitions, and the page action
`desk.set {enabled}` turns one on or off. It starts a Worker for each desk that is on and stops the Worker
of a desk turned off, whose orchestrator session and data it leaves alone; a command of a desk that
is off answers `ok: false` with the reason, and its page entry says it is off. It sends the home
pane its count across desks.

**When aoe lists none of the sessions.** (`desk_core.listing`) aoe can suddenly answer `sessions.list` from another data folder. So a session that is missing counts as gone only when aoe
lists it as trashed or archived, or still lists another one that was there at the last good look, the maintainer's own too. When all of them are missing, no desk starts an orchestrator or a
session, forgets one or sends a message, until one is listed again; the page's frame has `noneListed {looks, none?, said?}` meanwhile, and the page action
`desks.look` asks aoe at once. A `deleted` event and a `session_not_found` only make it ask, since aoe makes that event by comparing its lists, and a look that fails changes nothing.
Nor does an answer that was asked for before the hold began or ended: the lock is free while aoe answers, and `Listing.turn` counts these changes. Once `desks.look`
got an answer and found none (`none`), `desks.start` looks once more and then starts a new orchestrator for each desk that is on; a desk turned off and on meanwhile starts its own (`orch.anew`), and
once each has, the desks go on too. The missing ids go to `away.json` first, and while that can't be saved the desks wait on (`said`): nothing needs them any more, and the work sessions stay attached as Stopped. When one of them is listed again, the old list is
back: they go on, an earlier orchestrator is listed for removal, and one still missing is gone. The worker sets `AOE_NO_AUTOSTART`, so no call of the CLI starts a daemon in whatever data folder it finds.

**The set of desks.** (`desk_core.roster`) `registry.json` in the plugin's data folder, `{"v": 1, "ids": [...]}`, holds
which desks there are, in the order both views show them. `desk.move {desk, to, after?}` puts a desk right before another, or right after it; a new one, and one brought back, goes to the end. Each is a folder with its `definition.json`, so a registry that can't be read costs
the order alone, and a folder that has a definition and is not listed is added at the end. With no registry the install is new when no
starter has data: then nothing starts until the page action `desk.add {starters, forms?}`. Otherwise it has both starters. `desk.remove` moves the folder to
`removed/<id>-<date>-<time>/`, saves the registry, takes the orchestrator session out of the moved store and archives it; its work sessions are left
running. Manage desks names a session aoe did not archive. `desk.restore {folder}` moves the folder back, unless its id is in use;
files written in its place meanwhile are set aside as `removed/<id>-<date>-<time>.late/`.

**Designing a desk.** (`desk_core.designer`) A form (`desk.add`) or a change to a desk of the maintainer's own
(`design.start {desk, note}`) starts a session of its own, which reads a brief with both starters as examples and writes `draft.json` in its artifact
folder. The Host reads it at every tick and when the session goes Idle, makes the definition (the id from the title, prefix `desk`)
and checks it as it would read it from disk; a draft that can't be one goes back to the session with the reason. `design.approve {n, rev}`
writes the definition of the draft the page showed: `rev` is its digest, so a file that changed since is refused, and so is a draft cut to
fit the page. The page keeps the draft it first showed and says when the session wrote another. A draft with characters nobody can see, or that
turn the text's direction, is no definition. `design.change`,
`design.redo`, `design.drop` and `design.show` are the other clicks. An edit keeps the id, the item keys and the store; the running Worker goes
on by the new definition and its orchestrator gets an urgent `desk_changed` event to read its brief again. `designs.json` keeps the designs across a restart; one that can't be used is set aside as `designs.json.unreadable-<time>`.
A session gone or stopped at two ticks ends its design as failed, with Start over. Sessions keep the result files they were started with (`watch` in their record) when an
edit renames or drops them.

**The definition.** (`desk_core.definition`) `definition.json`, next to the desk's `desk.json` and
written as atomically, in one of two forms. A starter's holds only what the maintainer chose,
`{"version": 1, "starter": "build", "enabled": true}`: what the desk is always comes from
`desks/build`, so plugin updates reach it. A full one carries every field of "What a desk declares"
itself, checked whole (an unknown or missing field, a wrong type or a text past its limit is
refused by name); an approved draft is written as one. Its fields are `version`, `enabled`, `id` (its
folder's name), `title`, `prefix` (a starter's own, else `desk`), `icon`, `about`, `orchTitle`, `group`,
`issuesUrl`, `itemPrefix`, `stages` (1 to 12 `{id, label, group?}`), `roles` (`work`, `review` or both: `{name, brief, branch,
files: [{name, urgent}]}`), `rules` and `setup`.

A desk's `name.json`, `{"v": 1, "name": ...}`, has the name the maintainer gave it (`desk.rename {desk, name}`), read
in place of the title on the page and in the terminal view; everything the orchestrator has keeps the title. A change to the desk that gives it
a new title takes the name's place.

A starter with no definition gets one at start, on. The store is not opened for it. A definition that can't be read (damaged, another
version, another desk's) holds back its own desk: no Worker, its page entry and its commands say why. The file is left as
it is, and once it is corrected or deleted the next tick starts the desk. A `desk.json` that the system does not let the
plugin read, or whose content is broken, holds back its desk the same way.

**One program for a data folder.** (`desk_core.alone`) Before it reads a desk the program takes a system lock (`flock`) on
`in-use.lock` in the plugin's data folder, and has it until it ends. While another program has it, commands answer that the
desks are still starting; after 10 seconds the page, the terminal view and each command say that Desks already runs in another
aoe. That program reads and writes no desk and asks aoe and GitHub for nothing. After 90 seconds it no longer tries for the folder:
it would have the desks as soon as the other aoe is stopped or updated, and that aoe's sessions are not in its list. A program whose own aoe is
gone ends within 75 seconds, after the page actions it was sent, so it keeps nobody out for longer.

**Worker.** One per desk that is on. Its store (`desk.json` under
`~/.agent-of-empires/plugin-data/agent-of-empires.desks/<desk id>/`, written atomically, mode 0600)
holds items, sessions, the orchestrator's state, the instructions and their history (last 50),
and the page's list folds and layout. Growth is bounded: an item that ended goes 14 days after it closed; feeds
keep their last 30 lines, items their last 30 card records, each record its last 10 reports;
notes and events are capped; an answer, a session's line, its result files, its end and its return do not count toward that, and
go once they are acknowledged; a call without `ack` clears what was already given twice. Of a session's
statuses only the latest waits, of a result file written again before it was read only the newest event, and a session's end or return only while it holds. Its own GitHub reads are who is signed in and the quota left,
every refresh (about 15 minutes), the look for new work and the GitHub watch below.

**The look for new work.** (`desk_core.look`) At each refresh the worker reads, with one conditional
request a repository (the registered projects' and the live items'; desks that read one within 5 minutes
of each other share the request), the last 50 updated issues and
PRs. One that changed since the last look, other than a PR the watch follows, becomes a `changed`
event `{repo, items: [{num, what: issue | pr, state, title, by}], more?}` and the refresh message goes
out with the next message (2 hours at most, below; it does not put off the refresh that comes anyway). With nothing changed it waits, at most 2 hours, for what this look does not see (a repository
that is no project, a label on a watched PR, a duty by the clock). When no repository could
be read it goes out every time. A start, a resume and the first look always send it. The code never
picks work: it says what changed.

**Orchestrator lifecycle.** Created with `aoe add` (`--no-sandbox`, terminal view, the desk's group and title),
messaged with `sessions.message.send` when it is Idle, at most one batch every 5 minutes
("Desk: 1 answer, 3 events"), and a refresh when the look for new work finds a change. An event that says little on its own goes
with the next message, whatever causes that, and asks for one itself after 20 minutes (`WAIT`):
a push, a merge, a close, passing CI unless the item's `waits` is on checks, a bot's comment or review that requests no changes, a failed check or a change request on a PR that is not the maintainer's own unless the item's `waits` is on checks or the maintainer's login is unknown (the page still says "more queued" for it), a session's `PLAN` line, an Idle with no line on why (it counts from the first one not told),
and a closed session with nothing left to purge. `changed` waits 2 hours (`HOLD`). When a message is due and only a Running status holds it back,
the desk reads a structured orchestrator's history at its next listing: an Idle that did not reach it would hold messages without end. An answer and an urgent
event (a session's question file, a new line in capitals in its state file, or a Review desk session's result) wake it at once, also while it is Running: aoe says that for up to 30 minutes
when only a background command of its still runs, and during a turn the harness takes the line itself. Before such
a line the desk reads the pane (`aoe session capture --json`) and types nothing into a prompt. When aoe refuses the line because its input box
holds text someone typed and did not send (`input_line_busy`), the status is `unsent` and the next
tick tries again; while it shows a prompt the status is `waiting`. The page warns of both, with the way to it. Two
failed creates or sessions in a row stop it until Retry; only a session that ran a desk command and went Idle ends the row, as a
brief typed into a first-run question ("Trust this folder?") ends the session instead. A session that fails, or that the maintainer archives or
removes in aoe, is replaced by a new one with the full brief and the memory. `orch.onHost` marks the session made with
`--no-sandbox`. One without the mark, from before, is replaced once when it was briefed and stayed idle for 10 minutes with no desk command
since it began: aoe reports no sandbox to a plugin, and in one there are no desk commands. A quota, an error, a sign-in or a pane
that can't be read starts the 10 minutes again. With no instructions its brief is the
onboarding interview; it owns the instructions (`<prefix>.instructions.put`), with history and
Restore on the page. Its brief is the core's rules (acting with its own tools, wake-ups, items,
cards, answers, sessions, page text, instructions, missing features, small output), the desk's
rules, card writing, the instructions and its memory.

**Brief versions.** `desk_core/changes.py` keeps one entry per brief version, a few lines each in
the brief's words (optionally for one desk only). The store records the version each session was
given (`orch.briefVersion`; none means 1). At start the worker queues the entries since then for
a briefed session and types one line asking it to run `<prefix>.events`, which returns them under
`changes`; it does not send the brief again. A new session gets the whole brief. Every change
that alters the brief adds an entry and raises the version.

**Sessions.** `<prefix>.session.plan` holds what the desk owns of a start (the item, project,
title, branch and base, the brief filled from the role's template in a file of this plan's own, the
attach params) and an
example `aoe add` marked as a suggestion: how a session starts (profile, sandbox, harness,
model, any flag) is the orchestrator's choice, from the desk instructions. The attach names the
session's profile, sandbox and tool; the desk checks aoe lists it there, stores them on the
session and gives every later line about it (send, status, capture, purge) that profile's `-p`.
Another profile's sessions are listed and messaged through the aoe CLI, since the host covers
only its own. An item may have several sessions, each with its role and tool. The attach also
takes on any live aoe session the orchestrator did not start from a plan: any profile, any tool,
no brief, for an item or a new one (role `job`, files `question` and `result`); it is refused
only for the orchestrator's own session, a session another item holds, and one aoe does not
list in that profile. The result files a session's role declares are watched in its aoe
artifact folder: each file written (new, or with other content) is a `session_file` event (the same content counts
again once an answer went to the session or it began to work again), and aoe's
status changes are `session_status` events. At each tick (30 seconds), also while the session works, and on a change to Idle or
Waiting the worker looks at the time and size of the session's state files, `state`, `state.md` and `state.txt`, there and one
folder down (20 folders at most), and reads the end (8 KB) of one that changed (`desk_core.requests`). A line counts when it
starts with a word of three or more capitals (`DONE-x`, `QUESTION: ...`, `SLOT wait`) and nothing before it, and is new when it was not there at the last look: after its end, or in a file written anew one it did not have
(`lines` on the session's record). New lines are a `session_line` event with `untrusted: {request, file, earlier?}`: the newest, and up
to 19 before it, those of an event not read yet with them. They wake the orchestrator at once, a `PLAN` line with the next message, or when
the session stops after it. After one that is not a `PLAN` the tick leaves the session's next ones for a minute, so they come together; a stop does not wait. The first look at a session tells one line of each file.
When the session stops, of the lines new since its last stop (`stops` on its record) the newest that starts with `NEED`, `PLAN`, `DONE`, `SLOT`, `READY` or `QUESTION`, or else the newest, goes on the
item as `asks: {text, file, session, at}` until it works again or the item ends. A line of another session on the item always replaces it. Among lines of the same session, one with one of these six words gives way only to another with one, and a `QUESTION` or `NEED` line stays whatever another file says; a newer one takes its place, or a newer line with one of the six words in its own file. The page and the terminal show it on its card, and in place of the item's
note when it is a question (`NEED-`, `PLAN-`, `QUESTION`); nothing acts on it. The worker reads and writes in that folder only through
`desk_core.folder`: no symlink at any level below it, regular files only, a size cap, and the checks
on the open file. Every role also has the posting files
(`desk_core.desk.POSTING`): `reply.json` and `replies.json`, replies it drafted, each waking the
orchestrator at once. Limits on every plan: the 40 GB disk floor, for a sandboxed session on a Mac the 15 GB floor
of the container VM's disk (`sandbox_disk.py`), the GitHub quota floor (1,500
requests), and Pause. No number of sessions is one; `sessionsCounted` in `<prefix>.state` counts each session
until it is purged (trashed and taken-on ones too), whatever its
profile. What to purge is read from the state at each `<prefix>.events` and `<prefix>.state`, never kept as an
order: the sessions in aoe's trash, those of an item that ended, and earlier orchestrator sessions (failed or replaced) still in aoe. One restored from the trash is
tracked again as it was (a `session_restored` event) and is not listed until its item ends again;
the orchestrator purges with the session's `aoe -p <profile> remove --purge` and
`<prefix>.session.forget`. The purge line carries `--delete-worktree` only for a session aoe lists
with a worktree it manages (`worktree.managed_by_aoe`, stored at attach and refreshed by each
sync); a session in a project's own checkout, or one the desk knows nothing of, never gets it.

**The GitHub watch.** (`desk_core.watch`) On each tick the host reads the PRs of every desk's live items
(their `repo` and `pr`, and the others in `otherPrs`) that are due: every 5 minutes, none for a paused desk, at most 6 PRs a tick for each running desk, the longest unread first. **A PR is read once for all the desks that follow it**
(`desk_core.prs`): what GitHub sent stays in a row for each PR, in memory and in `.prs/<owner>~<name>~<number>.json` in the data folder, slimmed to the fields a desk uses, with GitHub's tags and the login that read it: for another login, or on another GitHub, it is read anew. gh's file of logins tells of a change at once.
What is new to a desk is told from its own store as ever, so a row that is lost, damaged or of another version costs one more read (4 requests) and no news, and a version before
the rows goes on from the same stores. A row goes when no live item follows its PR.
The folder and its files are the owner's alone; a row over 4 MB, or over 64 MB with the others, has no file and is read again after a restart.

**When requests run short** (`watch.reads`) what waits is read later, whole, and raises its event then. Under 1,500 REST requests left in the hour (`QUOTA_FLOOR`, where no session starts either) only the PRs of items with an open card
or an answer being carried out are read, and what an orchestrator asks for with `"fresh"`; `<prefix>.state` has `github.onlyCards` until when. Under 300 (`QUOTA_LAST`) and after a refusal nothing is.

One read is the PR, its reviews and its conversation (every page of each), its newest 100 review comments, each a conditional request with the last answer's ETag, so a PR where
nothing changed costs no quota. While the PR's `updatedAt`, which the GraphQL query below reads, stands, these requests are not
made, but once an hour. After a refusal for GitHub's limit (`desk_core.gh`) nothing is asked until `Retry-After` or the
reset GitHub names, else for a minute, doubled each time up to an hour, also while GitHub's count still shows requests left: an
account may have several counts, and of those seen the lowest stands until its reset. The page's frame and `<prefix>.state` have
`readsWait {until, used?}` meanwhile, but not for a refusal's wait under 5 minutes, which makes a read late by no more than that.
A refusal of GraphQL alone stops only the checks and the merge state: each PR's `next` then says `last read failed`
and why. When others use 1% of the hour's requests a minute (at least 50) over 5 minutes, the desk's
own reads left out, a `github_fast` event `{perMinute, left, resetAt}` tells each orchestrator once until the count starts again.
Its checks and its merge state come from one GraphQL query for each
10 PRs of the tick (`desk_core.picture`), one point of GraphQL's own 5,000 an hour. It reads the review threads of the maintainer's own PRs too:
the last 20, and the ones before them by 100 where there are more, since GitHub counts what is asked for, not what is there.

**Asking for a PR.** `<prefix>.pr` with a `key` (that item's own PR), or `repo` and `pr` (any PR the gh login can see), answers from the same rows, so an orchestrator needs no `gh` for it.
What is over a minute old is read anew first: one GraphQL query, the review comments, and the other three parts only when the PR's `updatedAt` moved (an edited comment moves it; an edit in the code's threads may not). `"fresh": true` reads all of it in any case (what did not change
costs no quota). The answer has `ageSeconds` `{checks, texts}` (`null` when it is not known), the state, the head, the checks by name, whether it can merge, and the newest 40 texts (the description `b`, reviews `r…`, review
comments `c…`, comments `i…`) with their first 200 characters; `before` gives the ones before an id, `texts` those ids whole (60,000 characters at most, `left` names the rest). What the people on the PR named or
wrote (title, branches, checks, paths, texts) is under `untrusted`. When a new read fails, the answer is the last one, with `notReadAnew` and why; with `fresh`, or when there is no whole one (part of the conversation is missing, or the PR was pushed to, merged or closed between GitHub's two answers and again on a second try; or after a restart GitHub has not said yet who is signed in), it is an error, and
the orchestrator uses `gh`. A PR that no item follows stays in the table for an hour after it was asked for. Asking takes no news from a desk: each still tells what is new since its own last read.

**The item's PRs for its sessions.** (`desk_core.handout`) A session in a sandbox has no desk commands, so after each read the desk writes the PRs of a live session's own item into the session's folder,
`desk-prs/<owner>.<repo>-<number>.json`: what `<prefix>.pr` says with every text whole (512 KB, or the newest text alone when that is longer; the others are counted in `leftOut`), `readAt` in place of the age, and a `note` that
what is under `untrusted` is data and that the file permits nothing. It is written as every file there (`desk_core.folder`), never through a link. A file goes when the item ends, the PR leaves the item, the session
is archived, trashed or forgotten, GitHub answers that there is no such PR (404), or the desk is turned off; `desk.json` `prFiles` has which there are. A write or a removal that fails is tried again. The notice below names the file once it is there.

**While an item waits on checks** (`waits` with `"on": "checks"`) its PRs are looked at every minute (`watch.look_at_checks`): those of all desks in one such query, without threads, at most 10 PRs in it and
one query a tick, so at most 120 points an hour, and none without such an item. The result comes at once, also one that was there before the wait began, and so do a merge, a close, a conflict and leaving the merge queue. The
entry has what is needed to go on, the names of checks under `untrusted`: `open` (checks without a result), `canMerge` and `merge` (GitHub's word), `review`, `queued`. A new head, a merge or a close found there has the PR read whole at once.
It costs none of the REST requests, so it goes on while they run short, until the last 300; reading a PR whole then waits as above. Under 1,500 GraphQL points, after a refusal or a failed look the usual pace holds.

A desk with 25 open PRs sends at most 1,200 conditional requests an hour (4 a PR every 5 minutes; a PR with
more than 100 comments or reviews one more for each further 100), of which only the changed ones
count against the REST quota (usually far fewer are sent, since a PR whose `updatedAt` stands is skipped), and 60 GraphQL queries: 60 points, about 110 when all 25 are the maintainer's own.
The search for open PRs below adds 4 points.

The CI word judges the latest run of each check (an older cancelled or failed run was superseded)
and, when the base branch's rules require checks, only those; the others that failed are named in
`optional`. It is `failure`, `approval` (a fork's held workflow: it has no check runs, only a check suite
that says `action_required`; it counts while a required check has not reported and nothing runs),
`pending` (a required check that has not reported too), `cancelled`, `success` or `none`. Whether the
PR can merge is told apart from it: `conflict`, `left_queue` (by someone else than the maintainer, with GitHub's reason) and
`auto_merge_waiting` (auto-merge on, the same on two reads, with no check, conflict or review that
explains it).
The first read of a PR only records where it stands
(`item.watch`). News is what has an id past the last one seen, so reading more of the conversation
(for "you posted since") never makes an old comment new. A watch from before `shape` 2 is read
afresh once; what that finds from before its last read raises nothing. After the first read, what is new becomes a
`github` event (what a named session gets is one of its own, below) `{key, repo, pr, session?, sentTo?, new: [{what:
pushed | review | review_comment | comment | ci | conflict | left_queue | auto_merge_waiting | merged | closed |
reopened, by?, state?, id?, line?, inReplyTo?, url, text?, untrusted?: {path?, text}}]}` (at most 20; `untrusted` for a review or a comment). Reviews and comments by the
maintainer's own login are left out: the sessions post as them.

`pushed` carries the new `head`, and `card` when it left that open card behind. A CI entry comes when the checks settle on its `head` (a failure names the failed checks), on every new head again.

**Notices to a session.** `item.put` `news` names one of the item's sessions that hears of its PR itself (`""` takes it
off); with none named nothing is sent. It is the orchestrator's choice, from the desk instructions. On the maintainer's own
open PR that is the item's own (not one of `otherPrs`), the named session then gets a change request, a commented review or
a review comment (from a bot or someone whose `author_association` is owner, member or collaborator), such a person's
comment, failed CI and a conflict: one typed line in the desk's words with the PR's link and no text from GitHub. The
orchestrator gets the same entries as a `github` event with `sentTo`, with a later message (a change request still wakes
it). Nothing is sent on a parked item, to a session that is Stopped, Error or snoozed (aoe would start it again), or to
one at a prompt (the line would answer it; a terminal session not listed as Idle has its pane read first) or stalled
on a quota or API error: the event goes as below,
without `sentTo`. So does one whose line the session does not take, and it wakes the orchestrator.

An open card keeps the head it is about (`card.head`: card.put's, else the first one read after the card) and is `outdated` once the PR's head differs; it can still be answered, and the answer carries both. On the maintainer's own PR, or while the item's `waits` is on checks or the login is unknown, a CI failure that no session got and a
change request wake the orchestrator at once; the rest go in the next batch, except what waits for the next message (above). A merged
PR is read no more once the desk has it whole, and a closed one every 15 minutes, since it may be opened again; a failed read is logged on the item (`watch.error`), shown in the PR's line and tried at the next
turn; a PR that is not there (404), or a second failure in a row, is told once as `unread`. The full item carries the last read as `watch: {pr, state, ci?, conflict?, approved, changes, moves?,
next?, at, error?}`. `moves` is each reviewer's latest deciding review, the maintainer's own too (`you`), `{by, state, at?, commit?,
headMoved?, youPosted?, you?}`: an approval, a changes request or a dismissal. A comment is not one, and
a bot's comment is not one. `next`, on an open PR, is the plain phrase for
the card's header (a conflict, the merge queue or auto-merge, then each changes request: who, whether the head has moved since that commit, whether the maintainer has
posted since), then the open findings, a read that failed and the item's other PRs. A glance carries `next` and `parked`, not the moves list.

The item's own PR is read into `item.watch`, the others into `item.watches` by `owner/repo#12`. A card follows the
PR whose head its `head` names (`card.headOf`), else the item's own.

**Open findings.** On a PR the maintainer opened the watch keeps what reviewers said until it is answered:
- a review thread (`c<comment id>`) that is not resolved and where someone else wrote last, a bot's thanks under the maintainer's reply aside;
- the text of a review (`r<review id>`), until `item.put` `settled` names it, its reviewer approves, or it is dismissed. Reviewers
  write their points in too many shapes to count them, and a reply may meet only some, so no post closes a text by itself. An
  approval's own text is told as news and not kept.

The first read takes a text as answered when the maintainer posted after it. `<prefix>.state` with a `key` lists them as `findings`, the `text` and the `path` of each under `untrusted`; what the item's `watch` there keeps of comments and checks is under `untrusted` too.

`<prefix>.state` takes three optional fields, and a call without them answers as it always did. `limit` (a whole number above 0) returns the
next `limit` items of the same list, ordered as before; while items remain the reply has `more: {cursor, left}`, `cursor` being the position after the last
item returned (its `updatedAt` and key, opaque to you), and `cursor` (with `limit`) continues after it in the same order, so an item updated between two
pages is not skipped (it may come a second time); a cursor that is no position is refused. A page with a `cursor` holds only `items`, `more`, `viewing`, `paused` and `pending` (the rest of the desk is in the first page). With a `key`, `concise: true` cuts `feed`, `history` and
`findings` to their last 3 entries and adds `capped: {feed?, history?, findings?}`, the totals of the lists it cut (absent when none was cut). It also leaves out the quoted comments, request tags and settled marks of the item's `watch`.
A reviewer with nothing left open, who did not approve and was not asked again after the maintainer's last post or push, is told
once as `not_asked_again` and stays in the PR's line. A request to a whole team does not count: not every gh login may see one.

**Open PRs on no item.** (`look.read_loose`) At each refresh a desk that has followed one of the maintainer's PRs searches for their open ones
(one GraphQL point) in the repositories its items are in. One that no live item of any desk names, at two looks in a row, is told once as `loose_prs`;
`<prefix>.state` lists them all as `loosePrs`, and so do the page and the terminal, under the list.

The desk merges nothing.

**The status line.** (`desk_core.state.status_line`) The overview, the rows of the page and of the terminal view and
the card header show one line for an item that has not ended, the first of: its answer not read yet, its open card, its
session's question, what it waits for, what somebody has to do on its PR, a session working, stopped or in error, its
`note`, a session idle (not one that shows a prompt), its stage. Typed text is never shown over a fact, and there is no override of one. A row has
the stage beside the line only when the line is typed text.

**Promises and waits.** (`desk_core.due`) `item.put` sets `item.due = {what, at}`, what the orchestrator said happens by a time, and `item.waits =
{for, on: people | checks, since}`; `{}` takes either away, and the same one sent again keeps its record. Each tick (30 seconds) compares them with the clock:
- at its time a promise is a `due {key, what, by}` event that wakes the orchestrator at once. Still open 10 minutes later it is `late`: the item is listed
  under Late, unless a card of it is open, and the phone is told once (`Phone.late`): late ones that come together share one notification, it uses a place
  of the answers' under aoe's cap, and one that aoe refuses goes later, but not one whose outcome nobody knows. This asks nothing of the orchestrator, which may be out of usage. A
  desk whose notifications are off tells none, and a paused one waits;
- a wait is `old` after 24 hours on people and 2 hours on checks, once a `wait_old {key, for, since}` event.

The desk starts nothing at a due time. These events are told once and never dropped to make room; the next one about the
same item replaces it.

**Stall alerts.** (`desk_core.stall`) When a session the desk tracks turns Idle, Waiting or Error,
and at each refresh while it is not Running, the worker reads the bottom of its pane (`aoe [-p
<profile>] session capture <id> -n 30 --strip-ansi`) and looks at the last 15 lines that are not
blank for a refusal of billing, quota or rate (kind `quota`: "can't use your Claude subscription",
"You've hit your session limit" and the other windows, a low credit balance, an API error with 429) or an
API error (kind `error`: overloaded, 5xx, timeouts, a dropped stream). It must be a line of its own, as a
harness prints it: words inside a sentence, lines of the agent's own message and an error it went past do
not count. A new one is a `session_stalled` event `{key,
session, stall: quota | error, line, capture}` that wakes the orchestrator at once; the same line is not told
twice, and Running clears it. The orchestrator's own pane is read the same way when its status
changes, but a stalled orchestrator reads no events, so its stall goes to the page instead
(`orch.stall {kind, line, at}`), shown as a warning with the way to it until it runs again.

**Items.** An item is any job the desk follows (a work item, a PR under review, a release, a CI
rerun, research). It needs a title; repo, issue, PR, branch and link are optional.
`<prefix>.item.put` creates one (no key) or changes it, and writes its context: `about` (what
the work is and why), `origin` (a string or `{text, url}`) and `now` (what is happening),
Markdown and the page's HTML, at most 1200, 400 and 400 characters. `pr: ""` or `issue: ""` takes that number off an item,
with the PR's last read and a link that was its own; null is a field left out. Its stage is a free label of
at most 40 characters, kept in lower case; the desk's `stages` are only suggestions and the page's order.
`done` and `dropped` are not stages: end the item with `<prefix>.item.end`. A `stage` on an ended item reopens it as `active`
and drops its `result` and `closedAt`; without a stage, `item.put` refuses an ended item.
`parked: true` on `<prefix>.item.put` puts it in the page's Parked group and `false` takes it
out; omitting the field leaves it, and the stage stays. Its
states: `open` (a card waits on the maintainer), `answered` (answered, not read yet), `active`
(no card), `done`, `dropped`. A card that closes and is not replaced drops a stage `needs you`. `<prefix>.item.end {key, as, why}` ends one (an open card is
closed as `ended`; refused while an answer waits) and lists its sessions for purge.

**Cards.** One kind, written whole by the orchestrator with `<prefix>.card.put` (`desk_core.card`):
a `body` (Markdown and the page's HTML, at most 2000 characters), and either `questions` (1 to 4
`{header (at most 12 characters, unique), question, options: 2 to 4 {label, description?},
rec?, multi?}`, each also taking an Other answer), or `buttons` (1 to 4 labels, `rec` the
recommended one, shown first and filled, with `why`, at most 200 characters, as the reason for it), or neither; the page always takes a reply. Code
checks the shape only and attaches no meaning to any option or button. `session` names one of
the item's sessions the answer also goes to; `media` picks up to four files from that session's
folder, or with no `session` from the orchestrator's own; the card remembers which ("Pictures" below). `replies: true` (with `session`, and buttons, questions or none) puts that session's
`replies.json` (else `reply.json`) on the card: 1 to 30 replies `{i, pr, inReplyTo?, comment? or
commentUrl?, path?, line?, body}`, each body at most 4000 characters and 24000 in all, so a whole
review round is one card; the body may then be empty. `review: true` (with `session`, on an item with a
`pr`, buttons, questions or none) puts that session's `result.json` review in the same list: its `draft` as
`{i: 0, kind: review, pr, body}` and each of its `inline` comments as `{i: 1.., kind: inline, pr, path, line?, body}`,
and its `head` becomes the card's. At most 8000 characters of review text, 4000 a comment, 30 parts,
24000 characters in all and 36 KiB as the page gets it; past one, `card.put` is refused with that limit. A card
with drafts (replies or a review) is at most 48 KiB with its body and questions, as the page gets them. The
page gets a reply with the comment it answers (`comment`, else `inReplyTo`) as `quote: {by, text}`, from the last 100
others' comments the PR's watch read (300 characters each, `watch.said`); quotes are the first thing dropped when the
payload is too big. The page shows each part to read, groups the parts by file once they are about two files or more,
and edits one after Edit. The
verdict is only a button's label, or the pick of a question when the card asks more than that. A new card replaces an open one (closed as `replaced`); `<prefix>.card.drop` withdraws
it (`withdrawn`). `labels` are up to 5 free labels of at most 40 characters, kept in lower case, with single spaces and once each
(`desk_core.labels`); code attaches no meaning to them. A card is refused while an answer waits to be read. Cards are numbered per
item.

**Answers.** The page's `answer {key, card, button?, answers?, replies?, text?}`: with questions, every
question answered, or the reply alone (answered questions go along); with buttons, one pressed,
or the reply alone; with neither, the reply. On a replies card, `replies: [{i, body} | {i, skip: true}]` lists
only the replies the maintainer edited or skipped (an emptied one is refused); the rest stay as
drafted. On a drafted review the answer also gets `review`, what became of each part in a line
("review text edited; comment 2 skipped"). It is kept on the item (`answered`) with an urgent
`answer` event; `undo` takes it back, and its event, until the orchestrator reads it.
`<prefix>.events` gives each answer (the card's number, the button or each question with its
picks and Other text, the replies changed, the reply) and, as it reads it, closes the card into its record, puts the
answer on the item's feed and, after the reply, writes it into the card's session (a file in its
folder and one line pointing there; kept in the store's `relays` until done; one that does not
arrive is a `relay_failed` event, `{key, card, session, why}`, unless the item ended meanwhile; when
the desk no longer tracks the session nothing is sent, and the answer's `relay` says so). For a replies card it lists every reply
as drafted, edited, or skipped, with the text, and does not say who posts. The relay is the
answer only. The desk instructions decide who posts, pushes, or merges.

**Final drafts file.** Reading the answer to a card with drafts writes `final/<key>-<card>.json` in the desk's data folder:
`{desk, key, card, at, button?, answers?, text?, head?, outdated?, rewritten?, replies}`, `replies` as the maintainer left
them (edits applied, skipped ones out). The answer's `final` is its path (`finalLost` when it could not be written), and
whoever posts takes the texts from it only. The card's record keeps `final` or `finalLost`, so `<prefix>.state {key}`
still returns it. The file goes with its item. A card is `rewritten` while its session's drafts no longer read as the
card's copy; it can still be answered, and the file has the card's copy.

**Batches.** A reply to `<prefix>.events` can get lost, so what it held stays in `orch.sent` until a
call acknowledges it. Each reply has a `batch` number; `{"ack": n}` clears what was first given in
batch n or before, and the rest comes again with `again: true` (a note as `(again) ...`) beside
what is new. A call with no `ack` (an orchestrator from before batches, a new session) gets what
went out once again, and clears what was already given twice. The line the desk types has the command without
an `ack`, and names the last batch for a session that got one: only the orchestrator knows whether it read that reply. A message typed on the page before version 8,
when it had a box, is a `message` event, kept in the same way.

**Two names for a command.** `<prefix>.<command>` is a starter's own, as its brief says.
`desk.<command>` takes the desk's id in its params (`"desk": "build"`) and is the same command with
the same timeout; an unknown desk is refused with the ones there are.

**What a command takes.** `desk_core/fields.py` lists every command's fields and their types. An unknown
field or a wrong type is refused with its name and the fields the command takes, before anything
changes; `card.put` is checked whole, the session's files it shows included, before it changes the
item. What is cut or left out is in the reply's `warnings`.

**The maintainer's own words.** A question, a message to the desks, a reply, an Other, an edited draft and what the designer is told take up to
20,000 characters each (`WORDS_MAX` in `card.py`). A longer one is refused and stays in its box: nothing cuts it. The item and the event have
the text whole. The page gets the first 600 characters, and `more: {id, type, size}` to ask for all of it as for a picture ("Pictures").

`answer {desk: "all", label, by, cards: [[desk, key, card]], button?, text?}` is one press on cards that share a label: an ordinary answer on each,
with the checks above, marked `label` and `by`. `undo {desk: "all", at: by}` takes back those not read yet. In `events` each such answer has its `label`, and `with`,
the keys of the others of that press in the same reply, 20 at most.

**Feeds.** The maintainer types to the orchestrator in its session; the page takes questions only.
The page action `ask {key, card?, text}` (origin guard as `answer`) puts the question on
the item's feed (`ask: true`) and gives the orchestrator an urgent `question` event `{key, title, card?, text, reply}`,
kept like an answer; `reply` says how to answer. It is no answer: the card and the item's state stay as they were.
The orchestrator's next `item.update` about that card (with no `card`, about the item) answers it: its feed line gets
`re` (the question's `at`), it goes on no card record, so the question and its answer stay together in Updates, and
the reply has `answered` (how the question begins). The page asks about the open card, else the item's last card.
With no `key` the question is asked of the desk (`ask {text}`, refused while the desk is not set up): the worker makes an item
for it at stage `asked`, with the question as its title (cut to 80 characters), its context and the first line of its
feed, so it shows before the orchestrator reads it. The event is the same with that item's key, and the answer is the item's next
`card.put`, whose number goes on the feed line (`of: "desk"`) as `answered`. No code ends the item on *Got it*: the brief has the orchestrator do it.
While the item is at stage `asked`, its summary has `message {status, at}`, worked out from the feed line and the card (once that line is past the last 30, from its time, kept on the item as `askedAt`): where the answer is and when they last wrote.
`<prefix>.state` names the card they have open as `viewing` (the page's last `focus`, while that
item exists). The *This card* / *Anything else* switch over a card beside a session goes with it as `focus {key, aside}`:
with `aside`, `viewing` is absent. Every `focus` sets it anew, so another card is *This card*
again, and it wakes nobody. A phone has no switch. `<prefix>.item.update {key, card?, text}` is the
orchestrator's line (at most 1000 characters) on the item's feed, refused with no key; with
`card` it is a report on what it did about that card, kept on the card's record too. A feed entry is `{at, by: "you" | "orch",
text, more?, files?, card?, ask?, of?, re?, answered?}`, newest last, the last 30 kept.

**Attached files.** (`desk_core.attachments`) The page sends a file with the provider call `desks.attach {upload, name, size, at, b}`: `upload` is a
random id of 32 hex digits, `b` a slice in base64. The reply is `{got}`, the bytes that are there, so a lost slice goes on from
there; with `type` once the file is whole, `{gone}` when it has to start over, or `{why}`. The type comes from the first bytes (PNG, JPEG, PDF, or UTF-8 text) and a
picture loses its metadata. aoe does not say who makes this call, so it has a `pass`: 64 random hex digits the page chose and
sent in the action `draft.open {pass}`, which counts only with the origin `dashboard`. Without one the reply is `{locked}`; the worker keeps the last 50, in memory, and a page
that gets `{locked}` opens again once. `desks.media` asks for the same `pass` for a file that is not sent yet. A program that runs as the user can read `uploads/` and `drafts.json`.
Unsent files are capped at 50 MB and 20 together and go after a day, but for those of an answer not read yet, also on a desk that is off. A file counts when a signed-in `ask` or `answer` names it in `files: [upload]`, 4 at most. A question's
files move at once, an answer's when the orchestrator reads it, so Undo keeps them back: to `attachments/<item>/<upload>.<ext>` in the orchestrator's folder. The event
or answer has `files: [{path, name, type, bytes}]`, and `filesInSessions: {session: [path]}` for the copies in `files/` of the item's sessions'
artifact folders (`filesNotInSessions: [session]`: those that could not take them); `session.attach` makes them for a later session and names them in its `send` line, and an answer that goes to a session names them too. The feed line and
the card's record have `files: [{id, name, type, size}]`, which `desks.media` serves by that id.
The page action `draft.set {box, text, files: [{id, name}], gone}` (signed-in, else ignored) keeps what a box holds, as its frame has no storage; `desks.attach
{drafts: true}` gives them back. `box` is `ask <desk>`, `ask <desk> <key>` or `reply <desk> <key>@<card>`; sending clears it, and a reply to a card that was answered is not kept again. An answer given through a label sends none of it, so it stays.

**A message to the desks.** (`desk_core.broadcast`) The page action `desks.message {text, desks, by}` gives the orchestrator of each desk in `desks`
an urgent `broadcast` event `{id, text, reply}`, never dropped to make room; `reply` says that it changes no instructions and when to
answer with a card. It is accepted only with the origin `dashboard`: there is no desk command for it, and `desks.act` refuses it. It goes to all of
them or to none: one that is off or gone, or a store that can't be saved, refuses it, and a desk not named is not woken. `by` is the page's token:
its answer is in `desks.named` ("" or why not), and a token taken once is not taken again. `broadcast.json` keeps the last message, the desks it
went to and the last 20 tokens taken; the row of each has `told`: `read` once an events reply gave it to the orchestrator, else `waits`, `paused` or `off`.

**The record.** Each closed card is kept on its item: `{n, at, body, questions?, buttons?,
session?, replies?, answer?: {at, button?, answers?, replies?, text?}, takenAt?, closed, closedAt,
reports: [{at, text}]}` (the page gets a record's replies as their count, a drafted review as its answer's `review`), `closed` one of answered, replaced, withdrawn, ended, set aside.

**The origin guard.** `answer`, `undo`, Pause, Restore, Retry, Turn on, Turn off and a message to the desks are
accepted only with the host-set origin `dashboard`: a signed-in browser session sent it, which is not proof
that a person did. The desk commands carry no caller: any agent that reaches the daemon can run them.

**A change to the instructions.** `instructions.put` saves the first instructions at once (the setup).
After that it makes a card (`Worker.propose_rules`) on an item with `rules: true`, one at a time, a later put replacing it. The
card holds the full text (`rules`, which the page does not get) and its `diff` from the text in use; `card.put` takes neither
field. When the orchestrator reads an answer with Approve (`take_answer`), the text of that card is saved (a version `by: "you"` or
`"terminal"`, `kind: "approved"`) and the reply holds `instructions`; Approve and Discard end the item. An Approve from a page
counts only with `diff: true`, which a page sends that shows the diff; one from before an update is told to reload. An answer to the cards of a label
never takes it. A put whose diff is over 8 KB (`rules.DIFF_MAX`) is refused, and one
that changes no line (a last newline, say) changes nothing and makes no card; such a card in an older store is dropped at start. A Restore withdraws the card, as it was made from the text
before, and its `rules_changed` event names the item under `withdrawn`; a card from dream mode ends its item instead and is not named. A proposal in a store from before the cards (`proposed`) becomes a
card at start, or a `rules_too_long` event when its diff is too long. History lists each version with who
saved it, when and why. `focus` with `version` gets that version's diff, and
with `before: true` the text it replaced in place of the one in use (`instructions.shows` is `before`).

**Dream mode.** (`desk_core.dream`) At the first tick of a night (4:00 to 7:00 local time, or the first three of the desk's working hours when they leave out 4:00) the host looks at each desk that is on, once. A desk that
may dream gets a `dream` event that wakes nobody. The `events` reply builds the question from what is there then, puts it last and gives it
once: `{type: "dream", do, items, discarded}`, with its rules in `do`. The orchestrator answers with `instructions.put {"dream": {"question": n, ...}}`, which
counts once, for the open question, until the night ends; when only its form was wrong (`Slip`), it may answer once more. `checked` accepts the edits only when each quote stands in what the maintainer wrote
or chose on that card and the change is small, leaves what `kept` names as it is, and adds nothing that looks like an address or a key. The card
shows the whole sentence around a quote. Then `propose_rules` opens the card, with `dream` (its title), which `phone.py` is not told of.
`desk.json` `dream` keeps `{since, night, row, count, n, shown, stopped, no, asked}`: `since` is what the next dream starts from
(at first, the first look after the update), and `row` has when each suggestion since the last yes was made. `asked` is the open
question with what to go back to (`was`): when the night ends without an answer or the instructions changed meanwhile, the same day waits for the next night.

*Reviews.* `instructions.put {"dream": {"goal": "reviews"}}` proposes the instructions with the line `dream.GOAL`; any other goal is refused with what to tell the maintainer. While that whole
line stands in them, the GitHub watch hands what others wrote on the maintainer's own PRs to `Dreams.heard`, which keeps it in `dream.reviews` (60 texts, 7 days). A night asks about them or about
answers, never both (`turn`: they alternate): `{type: "dream", do, reviews: [{n, pr, cut?, untrusted: {by, text}}], discarded}`. The answer names the texts by number and gives
new `lines` alone; `added` puts them under `dream.REVIEWS`, below the line `dream.WINS`. `dream.asked` holds the records themselves, and the card takes words, author, link and date from there: what the
orchestrator read, also when a comment changed since. Once a desk is set up, only that goal proposes the line: any other `instructions.put`, and every night, is refused with it. `used` holds the comments that led to a suggestion, `heard` when
it last asked about reviews, `me` the GitHub login whose pull requests they are from. `forget` drops the texts when the line goes, `whose` when another login is signed in, and `switched` when the
switch is touched, also for a desk that is off or removed.

**A full disk** (`desk_core/space.py`). Under 100 MB or a tenth of the data folder's volume, the smaller of the two, `Host.no_room` gives the reason why nothing new is taken: clicks get it through `Host.refusal`, the
commands of `commands.NEED_ROOM` as their error, and uploads, copies of pictures and PR rows are not written. The desk goes on saving. A desk whose last save failed refuses the same way, for itself alone. An orchestrator that was refused something gets one
`room` event once there is room. `Worker.save` returns whether the store is on the disk, and every tick tries again; with `must` it raises. An answer or question that can't be saved is taken back; a
command that ran all the same has `notSaved` in its reply. An answer goes into its session only once it is saved.

**Older stores.** A store of version 1, from before the first release (0.2.0), is moved aside as
`desk.json.unreadable-<time>`. One that does not parse is left as it is.

**Page.** One built page (`page/desk.html`) for every desk, opened as the one page entry `desks`:
the overview of every desk, the list beside the open card, a home pane (with one desk), the warning banner, the phone layout, Instructions and History. The list groups items as
Needs you (`open`, including a parked item with an open card), In progress (`answered`, as *Sent*, and `active`, in the order of the stages), Waiting and Queued (`active` in a stage
the desk gives that `group`), Parked (`parked: true` or the stage `parked`, and not open, answered or ended) and
Done. The first is a frame that does not fold, all but the first two start folded, and only In progress is in the in-progress count. The card view shows its media, the item's title, a line with its PR's link or its own, its stage and state, its context, the body with the
reason for the recommended button under its first paragraph, the ask (one question at a time, the buttons or Send), or once answered what was sent
with Undo; then Updates (the feed's lines that no card record shows, read-only: the last 3, the
rest folded), then its records. The ask is a bar at the lower edge. From 46rem a card with media has them, the context,
the updates and the records in a column beside the text and the ask; any other card is one column, and the context opens from the line under the title; with no card to answer the updates take
the ask's place. Each thing that can be pressed is in one place: a control that only repeats another is left out.

With no card open, a desktop has the desk's home beside the list: the payload's `latest` (the last lines of the items' updates, at most
two of one item, left out when the entry is full), what ended lately and what is set aside.

**Pictures.** `card.put` copies each picked image and video into the desk's store (`media/<item>/`, named
on the pick as `kept`), so it outlives the session, and looks at each before it answers: its reply's
`warnings` name each file that can't be shown or is shortened, and why (`desk_core.media`). ffmpeg
then makes the forms the page shows, kept beside the copy:

| Form | What | At most |
|---|---|---|
| `small` | A WebP preview, 200 px on its longer side, in the payload itself. | 2 KB |
| `full` | An image, at most 1920 px wide, as WebP; one under 200 KB as it is. | 600 KB |
| `still` | A frame from the middle of a video. | 600 KB |
| `film` | The video's first 3 minutes with their sound as MP4: H.264 and AAC, 1920 px, 30 frames a second. One that is that already is copied, not encoded again. Needs libx264; a GIF gets none. | 12 MB |
| `play` | The video's first 30 seconds with no sound as an animated image: AVIF (1280 px, 8 frames a second), else WebP or GIF, by what ffmpeg can write. | 1.5 MB |

Three minutes of a browser at 1920 px come to 3 to 4 MB as `film`. One over 12 MB is made again, first with a lower
quality, then at 1280 px with only the bits a second that fit. If that is still too large, or the desk has no room
for it, only `play` is kept, and its note and a `media_shortened` event say that it stops after 30 seconds. A card from before there was
`film` keeps what it has.

Other limits: 4 files a card, 25 MB a file, 50 million pixels, 6 seconds a file while `card.put` waits,
20 seconds for a picture, 60 for a moving picture and 240 for an MP4 in one ffmpeg run after that, 200 MB of copies a desk (past
that the oldest no open card shows go first; an item's go with it). A file that takes longer than the 6 seconds is
looked at again after the reply, for up to 60. A file that fails after the reply is a
`media_failed` event, and a recording found too long only then a `media_shortened` one. A file's type is read from its first bytes, and ffmpeg gets a copy in a folder of its own,
the format by name and no protocol but `file`, so a playlist dressed up as a picture opens nothing. With no
ffmpeg, macOS's `sips` makes the pictures; with neither, a picture goes as it is up to 1.5 MB, with no preview,
and a video is a sentence.

The payload's `media` is `{key, n, items}` of the card in focus; an item is `{kind, name, caption?, link?, src? or
poster? (the preview), w?, h?, full? and orig?, or film?, play?, still? and secs?, note?, why?, wait?}`. `full`, `orig`, `still`,
`film` and `play` are `{id, type, size}`; `orig` is the copy itself, named when it is another file than `full` and at most 12 MB;
`secs` is the length of a video that `play` leaves some of out and `film` does not.
The large forms never go into a desk's payload: the page asks for a range of one by its id (`page-src/src/pictures.ts`).

The page calls the provider call `desks.media {desk, id, at}` with the bridge's `request` and gets `{at, size, b}`, up to 2 MB
from `at` on with `b` in base64, or `{gone: true}`. It asks for one slice at a time, as the worker answers everything over
one pipe. It asks for `orig` once the opened picture is zoomed in, and for `film` once the video is opened, in a browser that
plays H.264. There `play` is never asked for; else the page shows it, with a note of what it leaves out.
`desks.media {label}` gives `{rows}`, the cards of a label: a row of `waiting` each, with `n` (the card's number), `buttons` and `rec?`.
`desks.media {choices: desk, agent, probe?, again?}` gives what the desk's orchestrator can run on (`desk_core/choices.py`).
`desks.media {desk, key}` gives the `media` of a card that is not the one in focus, for a second page.
`desks.media {desk, done: true}` gives `{rows, more, snapshotId, rev}`, the ended cards the desk's last payload left out
(`omittedDone`), each `{key, title, result?, closedAt?}`, so that the page's Done section can list them. `rev` is the
revision of those rows, the same as the payload's `omittedDoneRev`; the page does not cache rows whose `rev` differs from
the `omittedDoneRev` it shows (another page may have focused a different card) and reads again. `more`
says another page follows. `from` and the reply's `snapshotId` continue that snapshot's pages: send the `from` offset
and the `snapshotId` the first page returned together on every continuation. When those rows changed meanwhile, or
the snapshot is gone, the reply starts at the first page again and says `reset`: the page discards the rows it already
had, keeps the returned first page and continues with its new `snapshotId`. A continuation whose `snapshotId` does not
match is reset the same way.

An id names only a file of a card the desk shows now; nothing the page sends is a path. Pictures never cost a row of the
list. A page keeps up to 48 MB of pictures for its visit.

**Swipes and shortcuts.** aoe puts its page script (`plugin-page-bridge.js`) in place of the tag in the page's head. It
forwards touches, aoe's own shortcuts and focus, so that on a phone a swipe to the right on All opens aoe's session
drawer. Any other swipe there is the page's (`page-src/src/swipe.ts`): to the left goes to the next desk in the order of
the header's icons, to the right to the one before, and aoe is not told. A table or code that can still scroll that
way does so instead, and an open menu, text sheet or picture stays. Manage desks and a single desk leave swipes to aoe.
The picture viewer and the handle between list and card have `data-aoe-gesture="off"`, so aoe leaves their touches alone.

**Links.** A web link in a body, a context line, a feed line or the instructions, and an item's link, opens in a new tab by
itself, which aoe allows for the capability `browser_open`. mailto and any other scheme are text everywhere. A body
can quote strangers, so where a link goes shows beside its text, whatever the text says: the host, the end of a long
one, or on github.com the repository and number, else the path. Only a github.com link whose whole text is its own
address goes without (`page-src/src/links.ts`). A link's text is one line with no direction marks, so that it cannot
push or turn the address beside it. An item's own links follow the same rule: in its repository "widgets#74" and
"PR #80", anywhere else the host or the full repository and number.

**Images in a text.** The page entry declares `web_images`. Where `context` then has `webImages: true`, each `https:` image of a card, an update or the
instructions loads by itself when it comes near the screen, at most 320 px or half the page high, and with no `Referer`.
aoe gives that to a featured plugin only, so to a desk release that this aoe pins. Its server learns the viewer's IP
address and when the text was on screen, also when a stranger's comment named it. An image that does not load, and an
`http:` one, shows its text as a link. A link with an image always has its address, and before the image; only its first
image shows. Any other aoe gets the image's text.

**Split view.** The page entry declares `split_view`. `openSession` shows a session in the pane with its own side panels
(diff, files, agents, GitHub, Linear, as the viewer's layout settings have them). *Orchestrator* (`page-src/src/components/OrchButton.tsx`)
and a card's *Open the session* (`OpenSession.tsx`) both use it; picking cards never changes the pane. Where the host says `splitView` is
not available (a narrow window), a desktop card keeps the desk with a browser tab: the page opens `/session/<id>` itself. On a phone it
opens in place. An older aoe omits `splitView` from the event, and the card keeps the same tab. The host's
`selection` event says which session the pane shows; the page then hides the button that would
open it again. The page never opens a pane by itself; only while the pane shows this desk's orchestrator does a session that replaces it take the pane over.
The bridge cannot pick a session's panes: aoe draws the session's own side panels in the split pane, and the page only asks for the session.

**The card's session panes.** Because the bridge cannot embed a session's side panels in the page, the desk draws its
own panes in the open card's context area (`page-src/src/components/Panes.tsx`): *Diff* from `git diff` of the item
branch against its base, *Terminal* from the last lines of the session's pane (`aoe session capture`), *Agent* from the
desk's session records. The item's links and what its PR needs are on the card itself. `desk_core/panes.py`
builds them with a short cache. The focused item's payload names the panes it has in `panes`; the page asks for them
with the worker request `desks.panes {desk, key}` only when that list is not empty. While it has none of them (a page that only reads, a
payload too full for the names, a request that failed) it says what each session does from the payload's `sessions`, at most three; a row's `status` is there for
one that waits or failed. With only the item's row, that and the button that opens the session stand under the title. The terminal view's card
(`desk_core/view.py`) shows the first lines of the diff and the last eight terminal lines as sections, with a note that
the page has a larger excerpt; its Sessions rows already show the agent status.

**Three layouts.** `page-src/src/index.css` defines them as the variants `phone` and `stack`, and
`usePhone.ts` has the same queries for code (a test compares the two). Phone: one full-width view at
a time, the list or the card. Stack: the list above the card, when the page is narrower than 720 px
with a mouse, as next to a pane; beside a session an open card folds the list to a line, until *All cards*. Wide: the list beside the card.

**The list's layout.** In the wide layout (720 px and wider) the list's right edge drags to resize it,
from 224 px to half the frame (at most 960 px); a double-click goes back to the default width. The
edge is a focusable separator: arrows resize it (Shift for 64 px steps), Home and End go to the
bounds. The page's frame has no storage, so the page action `layout.set {listWidth: px or null}`
saves the width in the worker's store per desk (bounded; null goes back to the default) and the
payload carries it in `ctx.layout`, as `folds.set` does for the list's folds. A `listCollapsed` there
is from before, when the list could be hidden, and is not read. Stacked and on a phone the edge does not show.

**Notifications.** The page action `notify.set {on}` keeps a desk's switch in its store; `ctx.notify` carries it, and
`ctx.noPhone` is there when the last reply came from an aoe that sends nothing to a phone. `card.put` hands a new card to
`phone.py`, one for all the desks, which decides between a notification for the card and one that counts. An
`item.update` that answers a question hands the answer to `phone.py` too: told at once, at most `ANSWERS` (2) in 10
minutes, so with the cards' at most 8 the plugin stays under aoe's cap of 10.

`notify.every {every}` with a desk's id sets its interval in minutes (`times.EVERY`; null: as all desks), kept as `every` in its store;
with `desk: "manage"` it sets the one of all desks, in `notify.json` in the plugin's data folder. `ctx.every`, `ctx.everyAll` and `every` of
the Manage desks body carry them. What waits is in the store's `batch`, `[{kind: card | late | answer, key, n, at, every, text?}]`, and leaves
it before the notification goes, so a restart tells nothing twice; one that aoe refuses goes back. A desk is due when a row is
older than the last mark (`phone.mark`, local time). A changed interval, and a pause for a late promise, set `at` anew. A batch takes the place of
a notification that counts under the cap, so it goes up to 2 minutes later when one just went.

## What a desk declares

`desk_core.desk.Desk`, exported as `DESK` by the desk's module `desks/<id>/` and listed in
`desks.NAMES`. A new starter also adds
its 14 commands to the manifest. A desk of the maintainer's own has a full definition with the same
fields instead, and nothing in the manifest: its commands are `desk.<command>` with its id, which its brief writes into every example.

| Field | What |
|---|---|
| `id`, `title`, `prefix`, `icon` | Desk id (its data folder), title, command prefix (`build`), icon. |
| `about` | One line on what the desk does. |
| `examples` | A starter's: `(title, status)` of items it could have, shown where the first desks are chosen. |
| `orch_title`, `group`, `issues_url` | Orchestrator session title, sidebar group, where missing features are requested. |
| `stages` | `[(id, label, group?)]`: suggested stage labels, in the In progress order. `group` is `waiting` or `queued`: the stage's items are listed in that group instead. A desk that marks none has all its stages under In progress. |
| `roles` | `Role(name, files, brief, branch)`: a session role's result files (each `File(name, urgent)`), its brief template (filled by `session.plan` with `{title} {maintainer} {key} {item} {repo} {branch} {base} {folder} {files} {extra}`), and its branch pattern (`build/{key}-{slug}`). |
| `rules`, `setup` | The desk's part of the brief, and the onboarding interview's questions, then `---` and what the proposed instructions hold, with the starter instructions. |
| `item_prefix` | The letter of new item keys (`w12`, the Review desk's `j12`). |

### The page schema

The manifest has one page entry, `desks` (aoe takes pages from the manifest alone, so a desk made later can't have
its own), so the desks share its 64 KiB: `{v, desks, waiting, aoe, viewed, acks, rev, progress, bodies}`
(`rev` counts what was sent).

- `desks: {rows: [{id, title, icon, orch?, need?, state?, why?, way?, first?, late?, live?, left?, own?}], from, total, cards, need, drafts?, designs?, named?, readsWait?, noneListed?, diskLeft?}` is the list for the
  tabs and the overview, at most 8 KiB of it (`desk.list {from}` moves on). `state` is `off`, `held`, `setup`, `paused`, `stopped`,
  `waits` (its session waits for an answer) or `busy`; `way` is how many items are under way, `first` the title of one, `late` how many of them are late; `live` counts its sessions at work and `left` its parked items. `named` has the
  token of a page's rename (`by`) with why it was not taken, or "".
  `cards` counts the cards that need an answer, `need` those, the desks that are stopped, held, waiting or not set up, and the `drafts`: how many
  desks being designed need the maintainer, the first five of them in `designs` (`{title, icon?, state}`).
- `waiting: [{desk, key, title, num?, repo?, at?, ask?}]` has those cards, the longest waiting first, at most 12 KiB.
- `labels: [{name, n}]` has the labels of two cards or more, 30 at most; `press: {by?, label?, what?, left, ms?, said: {by, n?, back?, note}}` is the newest answer to a label with `left` of it unread, and what became of the last press or Undo: `n` cards answered, or `back` taken back.
- `progress: {<desk>: {rows?: [{key, num?, title, status?, at?, live?, late?, left?, asked?, you?, open?}], done?: {n, rows: [{key, title, result?}], titles}}}` (`titles` again, for a page still open from before 0.20) has the jobs of
  the desks in `desks.rows`: the maintainer's messages to the desk (`you`, the last one first; `open` with the answer's card open, not counted in `way`), those in progress, `live` while a session of the item works, then up to three that are parked (`left`, with when
  their last card `asked`), and what was finished today (the machine's day). `status` is the one thing to say of a job, `at` since when: for a stage the item's `stageAt`,
  which moves only when the stage or `parked` does. Every desk's first job and its count of done ones go first, then each one's next; `way` and `left` of the desk's row less the rows is what was cut. It is at most
  10 KiB, and is shortened to 6 or 3 KiB, without results and with a short status, before a desk's body is cut or left out for it.
- `aoe: {count, label, sessions}` is for aoe: `count` is `need` again, for the page's row in the sidebar. `sessions` has the ids of the sessions
  that count speaks for, so that aoe does not count them as well: the desks' own, those of their items and the designer's, at most 8 KiB. A session that waits on a
  question of its own with no card open for its item is left out, so aoe counts it. A desk that is off names none.
- `bodies` has each desk's payload (below) by its id. The desks that open pages show come first, the others while they
  fit, so that a switch has them at once. When they don't all fit as they are, they go as `{z}`, base64 of their zlib-packed
  JSON (`unpack.ts`). A desk with no room even so is left out, and two pages on such desks take turns.
- A page says what it shows with `desk.open {desk, by: "<page>.<click>"}`, at a switch and again
  when its desk is missing from `viewed` (the desks the worker knows to be shown) or from `bodies`, at most every 10
  seconds. `acks` has the desk each of the last clicks led to, by its `by`.

Two names stand in place of a desk's id. `all` is the overview, where a page without a link starts: it is drawn from
`desks`, `waiting` and `progress`, so it has no body and the page asks for none. A card opened from it on a wide frame shows beside what waits: the page then tells the
worker it shows the card's desk, as on that desk's tab. `manage` is Manage desks: `{v, manage: true, about, every, starters, counts, removed, designs?, design?, wait?, msg?}`,
what there is when there is no desk. A desk that is off gets `{v, off: true, id, title, turnOn, why?, msg?, msgAt?}` (`why` it is held back,
`turnOn` false when only its definition can fix that, `msg` a refused click). Every action
the page sends carries `desk`. The home pane (`home-pane`, id `desk`) has a title that
links to the page without a desk, and a row per desk that needs the maintainer (`slots.py`), a link to the desk.

The payload: `{v, status: {disk?, sandboxDisk?}, items, focus, details?, omitted, omittedDone, omittedDoneRev?, ctx: {paused,
noProjects, setup, step?, folds, layout, notify, every, everyAll, noPhone?, aside, msgs}, orch, sessions, desk: {id, title, prefix, stages},
instructions?, media?}`. `step: {state, since?, session?, reason?, hint?, again?, paused?, project?, folders?, note?, took?, log?}` is how far the setup of a desk with no instructions is
(`Orchestrator.setup_step`, worked out from what is stored): `starting` since then, `ready` once the brief was typed (`took` seconds after the start), `failed` or `paused`; the desk's row has its `state` as `step`, with what the desk does (`about`) and how many questions its interview numbers (`questions`).
Of a failed `aoe add` only the desk's own words are kept, by aoe's known errors (`create_error`): its output can hold a secret of a hook. `log`, the last lines of the desk's own log, holds failed starts alone: no command, nothing aoe or an agent printed. With no project registered (`project`), `project.add {path}` has aoe register that folder; until then every tick looks for one. An item summary is `{key, title, url?, num?, repo?, stage, state, group, parked?, note?,
result?, updatedAt, session?, closedAt?, card?: {n}, lastFeed?}`; `group` is the group of the list it is in (`group_of` in
`state.py`), for the page and the terminal alike. `omittedDone` counts the done cards among the `omitted` ones; `omittedDoneRev` is a revision of those omitted rows (key, title, result, closedAt), present when `omittedDone` is above 0, so the page refetches them when their result or close time changes. The full item adds `prUrl`
(its PR's link, when `url` is another one: an item that began as an issue keeps the issue's), `context:
{about?, origin?, originUrl?, now?}`, `watch` (the PR's line, `desk_core.prline`: `todo`, what needs doing now and by whom, cut to about two lines on a phone, and `more`, a line for each PR, behind a tap; with `moves` and `next`), `card: {n, body,
questions?, buttons?, why?, replies?, outdated?, rewritten?, cut?}` (replies cut to 400 characters each, with `cut`, when the
payload would pass its cap, after `why`, the item's feed, records and context have made way; a drafted review, and drafts with questions, are never cut), `answer` (while `answered`), `feed` and `history` (records, the
answer in a line as `summary`). Text the page renders as Markdown (a body, the context, an
option's description, a feed line, the instructions) goes through rehype-raw and
rehype-sanitize with `page-src/src/sanitize.ts`'s schema. A refusal comes back in
`ctx.msgs[key]`. A deep link is `<desk>` or `<desk>.<item>`, the item's key with `/`
and `#` written as `~`; `manage` is Manage desks.

**The tabs.** The page sends its tabs to aoe's header with the request
`header.tabs {tabs: [{id, title, icon?, count?, mark?, label?}], selected}`, again after each `context` and when
they change, and follows the event `tab {id}`.

### The terminal

`desk_terminal/` is a program for aoe's terminal interface: the page's `terminal` in the manifest gives it a row above the sessions,
`[[agent_integrations]]` declares it as the agent `desks` too, and the build step writes its launcher, `.aoe-build/bin/desk-terminal`. It reads with the provider call `desks.view {desk?, key?, order?, tab?}`
every 3 seconds: the list across the desks, or one item whole, as `{ok, head, page, sections, tabs, active}` (`desk_core/view.py` has the
shape). `tab` names one desk's tab, or `_needs` for every desk; `tabs` is the strip the program draws, one `{desk, title, needs, cards}` per tab in registry order (empty while there is only one desk), and `active` is the tab the list is for. `needs` is what the first line counts, and `cards` are the keys of its waiting cards. That call changes nothing, and not which card is open on the page. What the maintainer sends goes with `desks.act {method, desk, ...}`,
answered with `{ok}` or `{ok: false, error}`, and `lost: true` when it failed on the way and may have been taken.

- **The worker decides, the program draws.** Every word, group, order and fold comes from `view.py`, which uses the page's own
  `state.full`; Markdown becomes plain rows in `plain.py`, but a drafted reply and the maintainer's own words show as written. The program imports nothing of the plugin.
- **One set of rules.** `desks.act` runs the worker's own action (`view.ACTS`), as a click on the page does, with the origin `terminal`: a
  card that changed, an option that is not on it or a question without an answer is refused in the same words. The answer keeps
  `from: "terminal"`, a version of the instructions `by: "terminal"`.
- **Only the terminal view's calls count** (`desk_core/seal.py`). aoe does not say who makes a provider call, and the dashboard's access link is enough
  to make one. So `desks.act` goes as `{call, sign}`: `call` is the JSON text of `{params, at, once}`, and `sign` its HMAC-SHA256 with the key in `terminal.key`
  (mode 0600, new with each worker and when missing). It is good once, for 60 seconds. The key itself is never sent: `aoe plugin call` takes its
  parameters only on the command line, which `ps` shows to every user. Who can still answer: guide.md, *Who can answer*.
- **Nothing is sent by one key.** A choice only marks a row (`draft.py`). Sending shows what will go (`box.py`), and `y` counts when it comes alone, 0.4 seconds
  after that showed and after the key before it, so neither a paste nor buffered keys confirm. Bracketed paste is on: pasted text is text in a
  field and nothing elsewhere.
- **A draft outlives the card.** A look every 3 seconds changes the rows under it, not the draft; a new card number drops the picks and keeps the words,
  and closes a confirm for the old one.
- **Clicks are keys.** It turns the terminal's mouse reports on, which aoe then passes on from its preview and the dashboard, and off
  again when it ends. A click counts when the button comes up on the thing it went down on, at most a cell away.
- **A drag selects text**, not cells: `lines()` keeps what wrapping dropped, so a paragraph is copied whole. The lines stand still while the button is
  down, and a fresh look that changes the selected ones ends the light. The copy is OSC 52, which nothing confirms, so `aoe.copy` asks tmux whether
  anyone passes it on: an attached terminal with `set-clipboard on`, or aoe reading along (`pane_pipe`). With `external`, tmux's default, tmux ignores a
  program's copy, so `tmux load-buffer -w` hands it to the terminal that was used last.
- **What a click would do something with is lit under the mouse**: a row with all its lines, a choice, a key, the other side's name. The
  light is a grey between the ground and the text, weaker than the fill of the selected thing, which it takes while the button is down. It
  goes with a key press and under a field or confirm. Nothing tells the program that the mouse left, so over aoe's own list the last light
  stays. aoe passes moves on from its preview, not from the dashboard. The screen is drawn again only when another thing is under the mouse.
- **Its colours are aoe's**: `aoe settings explain theme.name` and `aoe theme export`, on the theme's own background, so that they can be read on any
  terminal. Without them the terminal's own colours stay.
- **The first line is the count** (`slots.need_text`). The manifest's `waiting` rule reads it from the screen, so the two change together.
- **No text controls the terminal.** `desk_terminal/text.py` drops escape sequences, controls and characters that turn the direction
  from all it draws. Only `http` and `https` addresses open, and each is a row of its own that shows it.
- **No access token leaves `desk_terminal/aoe.py`**: an address from `aoe url` loses its query, and so does one in an error.
- **It runs nothing from the folder it starts in**: the launcher has Python look only in the plugin (`-P`), as the session can be in anyone's checkout.
- **Places** (`desk_core/places.py`) are keys beside the items': `desk`, `instructions` and `instructions.<version>` of a desk, and `manage` and
  `design.<n>` of the desk `manage`. A change to the instructions is approved only when its diff shows whole.
- **The open card** is the desk's `viewing`, as on the page: the program sends `focus` when one opens and when it is left.
- **It starts no Daemon** (`AOE_NO_AUTOSTART`), so one that was stopped stays stopped; it shows a line and tries again.

## The Build desk

`desks/build/`, prefix `build`. Role `work` (files plan, question urgent, demo, pr, done, and the posting files; its
brief says to push only to its own branch, and that the orchestrator tells it who posts, pushes, or merges), role `review`
for a second look, role `job` for a session taken on. Its rules: plan a work session with
`build.session.plan`, read its result files, ask on cards. When it starts or plans a session, the first message quotes what the desk instructions say about who acts. Who posts, pushes, or merges is the
desk instructions. Its starter instructions suggest
who acts, and that line can be edited or deleted; they also suggest post only what was
approved, as approved; merge, close, push to others' branches or post only after an answer;
check the head and state first.

## The Review desk

`desks/review/`, prefix `review`, item keys `j12` (items from before keep `owner/repo#123`). Role
`review` (files result urgent, question urgent; its brief asks for the verdict, findings and the drafted
review or reply, and does not say who posts). Its rules: find the PRs and issues the instructions name
with `gh`, start a review session, show the verdict and the draft (under a fold, as it would
post) on a card. When it starts or plans a session, the first message quotes what the desk instructions say about who acts. Who posts, nudges, closes, merges, or approves fork CI is the desk
instructions. Its conversion turns the cards of the earlier Review desk (review
verdicts, stale nudges, issue replies, merges, fork CI) into the one kind, their drafted text
and inline comments under folds.
