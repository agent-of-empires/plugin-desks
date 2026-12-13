# plugin-desks (`dev.njbrake.desks`)

An [Agent of Empires](https://agent-of-empires.com/docs/plugin-api/) plugin of **desks** for
GitHub work. Each desk you turn on has its own orchestrator (an aoe terminal session), its own
instructions and its own cards to decide on; one **Desks** page switches between them and
lists what needs you across all of them. All desks are built on one framework, `desk_core`
(see [docs/framework.md](docs/framework.md)).

The desk today is the **Build desk**, which takes your ideas and GitHub issues to merged pull
requests: the **Build orchestrator** routes each piece of work through a sandboxed **work
session** that builds it on its own branch. Nothing starts without your Start click, and
nothing reaches GitHub without a click, except a work session's push to its own branch. The
[review desk](https://github.com/agent-of-empires/plugin-review-desk) moves in as a second desk
next.

## Desks

**Which desks are on.** A fresh install has none on: the Desks page asks which you want, with a
line on what each does, and keeps your choice. The plugin's **Desks** setting (one desk per
line, `build`) overrides the page when it lists any; the page then shows the choice read only.
A desk that is off starts no orchestrator and no sessions, its commands refuse with the reason,
and its data stays for when it is turned on again. Turn desks on or off later with **Choose
desks** on the Desks page's Home.

**The Desks page.** The top bar switches between **Home** and each desk that is on, each with
its Needs you count. Home lists the cards that need you across desks, each row opening its card
in its own desk, with the shared disk and GitHub warnings. Each desk also has a page of its
own (*Build desk* in aoe's page buttons and command palette) that opens straight on it. The
dashboard overview's section counts across desks, lists the top three with their desk, and
pauses or resumes every orchestrator at once.

**What each desk has of its own**: its orchestrator session (titled by the desk, such as *Build
orchestrator*, in the desk's sidebar group), its brief, instructions and their history, its
session cap, its batched messages and its Retry, its `<desk>.*` commands and its page state (the
64 KiB page state cap is per desk). **What the desks share**: the disk floor and the GitHub
quota floor. Every desk's sessions count toward the disk check, a desk that is off included.

**Moving from the Build desk plugin.** On its first start the plugin copies the data of the
earlier `dev.njbrake.build-desk` plugin into its Build desk (the old folder stays as it was).
A Build desk you had set up there is on here; its orchestrator session carries on and is briefed
again with the new commands. Uninstall the old plugin afterwards
(`aoe plugin uninstall dev.njbrake.build-desk`) so two workers do not drive the same session.

## What the Build desk does

```mermaid
flowchart LR
  You -- New work, clicks --> P[Desks page<br/>Build desk]
  P -- a decision --> W[Plugin worker<br/>store, guards, facts]
  W -- "Desk: 1 decision" --> O[Build orchestrator<br/>terminal session]
  O -- build.* commands --> W
  O -- aoe add, aoe send --> S[Work sessions<br/>sandboxed, own worktree]
  S -- push to build/ branch --> GH[GitHub]
  S -- result files --> W
  W -- cards --> P
  W == guarded posts: PR, reply, merge ==> GH
```

One piece of work is an **item** (`w12`) that moves through stages: idea, start, plan, build,
demo, pr, review, merge, then done or dropped.

1. **New work.** Type an idea, an issue number or an issue URL in the page's **New work** box,
   or let the orchestrator find issues your instructions point at. Either way you get a
   **Start** card (Start, Start with a note, Not now).
2. **Start.** Your click starts a work session: a sandboxed terminal session in a new worktree
   on `build/<key>-<slug>`, made from the repository's default branch, with a brief that holds
   the issue or idea, your note verbatim and what your instructions say this work needs.
3. **Plan and decisions.** The session writes result files; each becomes a card. A **Plan**
   card (Approve plan, Send back with a note) when your instructions want one; a **Decision**
   card when it needs your choice (one button per option, or Other with a note). Your answer
   goes back into the session.
4. **Demo.** A **Demo** card shows the session's screenshots or a recording's poster frame with
   captions and a link to the recording (Looks right, Send back with a note).
5. **Open PR.** An **Open PR** card shows the title and description the session wrote, bound to
   the branch head it pushed (Open PR, Open as draft, Edit with a note). What posts is the text
   the card showed, unless your note changes it.
6. **Review.** The session follows CI and review comments itself and pushes fixes to its
   branch. A comment it wants to answer becomes a **Reply** card (Post reply, Change it, Leave
   it). A draft PR's card offers Mark ready for review.
7. **Merge.** A **Merge** card (Merge, or Add to the merge queue when the base has one; an admin
   merge only when the orchestrator offers it, behind a switch naming what it bypasses).
8. **Done.** When the PR merges or closes the item ends and its session is purged. Drop (and
   Drop and close the PR) ends work at any stage.

Every word a card says is the orchestrator's: the page shows only the item's link and title,
its stage, the head a decision is bound to, the card's state (Queued, Working, Failed with the
guard's words verbatim), the orchestrator's body, the choices, the media pick, the shown text a
decision posts and the buttons the card offers. A click only records your decision; the
orchestrator takes it and carries it out through the desk's guarded commands.

The page: a list (Needs you, In progress by stage, Done) beside the open card, a home pane with
the desk's state, Instructions with their History, a phone layout with the note sheet at the
top of the screen, the warning banner. A section on the dashboard overview shows how many
items need you and the top three.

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
remote), open the *Desks* page (the button beside the dashboard search, the *Desks* section on
the overview, or the command palette), turn the Build desk on and click **Set up with the
orchestrator**. It asks, one
question at a time, which repositories to build in, which issues get Start cards on their
own, how many work sessions may run at once (it offers 3), when work needs a Plan card, when
and how to record a demo, how PR text and replies should read, and how PRs merge; then it
proposes the desk instructions and saves them once you agree.

To install a checkout instead, run `tools/stage.sh` and `aoe plugin install ./dist`: it copies
the manifest, `desks/`, `desk_core/`, the built page and the build script. The checkout
itself is refused while `page-src/node_modules` exists, since npm puts symlinks there.

## Grants, and why

| Grant | Why |
|---|---|
| `runtime.worker` | Run the worker. |
| `session.read` | `sessions.list`, `projects.list`, status and lifecycle events, and the page bridge's `plugins.uiState`. |
| `session.message` | One-line messages typed into the orchestrator's terminal and, for your answers, into a work session's (`sessions.message.send`). |
| `process.spawn` | Run `gh`, `git remote get-url`, and `aoe add` to create the orchestrator (a plugin can create only structured sessions). |
| `net` | `gh` talks to GitHub's API. |
| `fs.read`, `fs.write` | Each desk's store, `~/.agent-of-empires/plugin-data/dev.njbrake.desks/<desk>/desk.json` (mode 0600, written atomically), the page's choice of desks beside them, the Build desk plugin's old folder (read once, to import it), and each work session's brief, answers and result files in its aoe artifact folder. |

**Commands.** The manifest's `provider_calls` are each orchestrator's way into its desk, under
the desk's prefix: `aoe [-p PROFILE] plugin call dev.njbrake.desks <name> --params '<json>'`,
each answering `{"ok": true, ...}` or `{"ok": false, "error": "..."}`; every command of a desk
that is off answers `ok: false` with the reason. The core's: `build.brief`,
`build.events`, `build.state`, `build.view.set`, `build.card.put`, `build.card.drop`,
`build.decision.take`, `build.decision.fail`, `build.session.attach`, `build.session.forget`,
`build.github.read`, `build.instructions.put`. The Build desk's effects, each a step of a
decision you clicked and re-checking what it guards:

| Effect | Guards |
|---|---|
| `build.work.start` | The session cap your instructions name, 40 GB free on aoe's volume, the GitHub quota floor, the issue still open, a registered project for the repository. |
| `build.session.answer` | The card's question is still the session's open one: the session is live and has not written that file again since the card. |
| `build.post.pr` | The branch head is the one the card showed; no PR is open for the branch yet. |
| `build.post.reply` | The thread is unresolved and has no comment newer than the card's. |
| `build.pr.ready` | The head is the card's; no required check is failing. |
| `build.merge`, `build.merge.admin` | Open, at the card's head, no change request standing or new since the card, no conflict; the plain merge also needs an approval and GitHub's clean merge state. |
| `build.work.drop` | Not while another command on the item runs; closes the PR only for Drop and close the PR. |

`build.merge.ready` reads what a merge of an item's PR needs.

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
- When a Plan card is needed (the interview offers: anything beyond one small file, none for a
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

When you ask for something the desk cannot do because the plugin lacks it, the orchestrator
says so and points you to https://github.com/agent-of-empires/plugin-desks/issues with a
drafted issue to paste. It never posts it itself.

## How the orchestrator works

The orchestrator is one long-lived terminal session that the worker creates with `aoe add`
(terminal view, the *Build desk* group) and types short lines into when it is Idle. Its brief
(`build.brief`, written to a file) is the core's rules, the Build desk's rules and commands, your
instructions and its memory from the last session.

- **Messages are batched**: "Desk: 3 events, 1 decision" at most once every 5 minutes, and
  "Desk refresh HH:MM" about every 15 minutes. A click, new work from the page and a session's
  question file wake it at once.
- **Decisions**: `build.decision.take` turns a queued decision into working and answers with the
  action, the choice, your note, the shown text, the head and the steps. It runs each step with
  `"dry": true` first, then for real. With no note it posts what the card showed; with a note,
  the note is your instruction and the result shows the posted text in full. A guard's refusal
  fails the card with its words. Two failed creates or sessions in a row stop it until you
  click Retry.
- **Work sessions**: `build.work.start` answers with a plan; the orchestrator runs its `aoe add`,
  attaches the session (`build.session.attach` copies the brief into its artifact folder) and
  sends it the brief. Each result file the session writes (`plan`, `question`, `demo`, `pr`,
  `reply`, `done`) is an event; aoe's Idle alone never means it is done. Answers go back as a file
  in the session's folder and one line pointing there. A session may push only to its own
  branch and never opens PRs, comments, reviews or merges; once its PR is open it follows CI and
  review comments itself. It lives for days and is purged when its PR merges or closes, or the
  work is dropped.
- **GitHub reads**: one listing of each watched repository's open PRs (with its ETag), then the PR
  of each item that left the list and the issue of each item not started. A merged PR ends its
  item as done, a closed one as dropped, and a moved head withdraws an Open PR or Merge card
  bound to the old head.

## Limits

- **Session cap**: each desk's instructions' number; every session the desk started counts until
  it is purged, trashed ones too. No desk starts a session below 40 GB free on aoe's volume or
  while fewer than 1,500 GitHub requests are left; one GitHub client serves every desk.
- **Done items** go 14 days after their PR merged or closed; `build.state` lists ended items only
  as counts unless asked.
- **Video**: the page frame's CSP allows only `data:` and `blob:` images and has no `media-src`
  (aoe issue #6911), so no video plays on the page: the Demo card shows a poster frame or
  screenshots and links to the recording.
- **Worktree isolation is an instruction**, not an enforced boundary; the sandbox is aoe's.
- **Page state** is capped at 64 KiB per desk: summaries, the open card in full, and its
  neighbours when they fit. The Desks page's Home lists the first 60 cards that need you.
- **Choosing desks on the page** writes the plugin's data, not its settings: a plugin cannot
  change its own settings in aoe, so the page's choice holds only while the Desks setting is
  blank.
- **Each desk's page** is its own entry in aoe's page buttons, beside *Desks*: page state is
  capped per entry, and this keeps each desk's own 64 KiB.
- **Data** lives under `~/.agent-of-empires/plugin-data/dev.njbrake.desks/`, a folder per desk
  and `desks.json` (the page's choice and what was imported); `DESK_DATA_DIR` overrides it.

## Development

```sh
python3 -m unittest            # core, desks and Build desk: decision flow, guards, orchestrator,
                               # desks on and off, GitHub budget, manifest, and a contract test
                               # that plays the host
cd page-src && npm ci
npm run typecheck && npm run lint && npm run test:unit
npm run build                  # writes ../page/desk.html; commit it with the source
npx playwright test            # the page in a harness that frames it as the dashboard does
npm run e2e                    # a real aoe with fake gh and agent; see CONTRIBUTING.md
```

`gh` is faked in every test (`tests/fake_gh.py` refuses writes); no test touches GitHub.
`desk_core/` is the framework, `desks/` the list of desks and each desk's declaration
(`desks/build/`: kinds, effects, facts, prompts); [docs/framework.md](docs/framework.md) is the
seam between them and maps every review desk feature onto it.
`scripts/write_worker_launcher.py` is the `[[runtime.build]]` step: it writes
`.aoe-build/bin/desks-worker`. Worker diagnostics go to stderr, each line naming its desk
(`aoe plugin logs dev.njbrake.desks`).

Releases: PR titles follow Conventional Commits; release-please keeps a release PR that bumps
`aoe-plugin.toml`, `desks/__init__.py` and `page-src/package.json` and writes
`CHANGELOG.md`.
