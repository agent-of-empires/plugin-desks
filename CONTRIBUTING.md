# Contributing

Unit tests and the page harness are in the guide's [Development](docs/guide.md#development) section. This file covers
the orchestrator's brief and the end to end rig. [AGENTS.md](AGENTS.md) has the rule for a change you can see: it
covers the page and the terminal view, and its PR description has a screenshot or short video of each.

Optional: run `pre-commit install` to enable the repository's file and commit-message hooks.

## Changing the orchestrator's brief

A running orchestrator is not sent its brief again after a plugin update; it gets the entries of
`desk_core/changes.py` since the version it was given. So a change that alters what the brief
says (`desk_core/orchestrator.py`, a desk's `prompts.py` rules or card writing) adds an entry
there with the next version number: a few lines in the brief's own words, `{P}` for the command
prefix, and the desk ids when it is about one desk only. Keep the brief short: say a thing once,
and leave to the starter instructions what they already say.

## `npm run e2e`

Runs the page on a real aoe, first with the Build desk on and the Review desk off: chooses a project on the desk's page, checks the off desk's page and commands, then takes one issue from a message
in the Build orchestrator's session to a merged PR. Then it turns the Review desk on, answers
its review cards (approve, Change it, Undo, merge, fork CI, an issue reply) and puts its
orchestrator through a prompt, a removal, a refused folder and a restart. It sends a question with a picture and a log
after a reload, and finds both in the orchestrator's folder and the session's. Last it speaks into a
card's reply, with a tone as the microphone and a stand-in Speech server. Every check of an answer is on
what would have reached GitHub, or the orchestrator.

```sh
cd page-src && npm ci
npx playwright install chromium   # arm64 Linux: see the note below
npm run e2e
```

What it does (`scripts/e2e/rig.sh up`, run by the Playwright global setup):

- Downloads the aoe Linux release or nightly named in `rig.sh` (sha256-checked, cached in
  `e2e-artifacts/cache`; aoe deletes a nightly after seven newer ones), or uses `AOE_BIN` (required on macOS). Needs `tmux`
  and `git`.
  aoe's tmux server is the rig's own (`AOE_TMUX_SOCKET`), never the caller's, even when run
  from inside tmux.
- Serves it on `localhost:18480` with `--auth passphrase` from its own HOME and XDG dirs
  under `/tmp/bdesk-e2e`. Desk clicks need a signed-in login; token auth is refused.
- Makes a git project for `acme/widgets` with a `main` branch, which the first test registers with aoe from the page (`rig.sh up` by hand registers it itself), so a work session's
  `aoe add -w build/... -b` makes a real worktree.
- Puts a fake `gh` (`scripts/e2e/fake_gh.py`) first on the worker's PATH. It serves
  `acme/widgets` (`scripts/e2e/fixture.py`): the Build desk's two open issues; for the Review
  desk, contributors' PRs at fixed heads, two fork runs held for approval and an issue
  labelled question. It reports any `build/` branch as pushed, approves a PR as soon as it is
  opened, keeps a review or comment on its PR or issue, approves a held run, merges at the
  matching head, and logs every write to `gh-writes.jsonl`. Nothing reaches GitHub.
- Puts a stand-in `claude` on PATH. In the Build orchestrator's folder it runs
  `scripts/e2e/fake_claude.py`, which draws Claude's input box, takes the lines the desk
  types and works through `aoe plugin call`, the fake gh and the aoe CLI. It sets the desk up
  as soon as it starts, turns a line typed to it as `New work: ...` (the specs send it with
  `aoe send`) into an item and a card with Start and Not now, answers `This one: ...` on the feed
  of the card open on the page (`viewing`), and carries out each answer itself after a re-check: the
  plan's `aoe add` for real, the PR opened with `gh api` (its body following the reply), the
  merge with `gh pr merge --match-head-commit`, each reported on the item's feed. It stands in
  for the work session by writing its `plan.json` and `pr.json`, and purges a finished session
  as the purge event says. In the Review orchestrator's folder it runs
  `scripts/e2e/fake_review.py`, which uses the same terminal and follows the Review desk's
  rules. It lists the open PRs with gh and starts a real review session for each one to review
  (`review.session.plan`, `aoe add`, attach), writing the session's `result.json` from
  `review-drafts.json`. It writes a card from each result file and stands in for the review
  session the desk relays each answer to. The relay has no posting rule. The fake chooses, on a
  verdict, to re-check the head, post the review itself (its text following the reply), report its
  link and end the item; on Change it it redrafts. It merges, approves the picked runs and posts the issue's reply itself. `review-control.json` holds it (it reads
  no events, so an answer stays Undo-able) or shows Claude's folder-trust prompt. Elsewhere
  `claude` only waits for input. No worker code is stubbed; `DESK_E2E_NO_SANDBOX=1` only turns off
  the container sandbox, and `DESK_NUDGE_GAP` shortens the pause between two messages to
  the orchestrator.
- Writes the Review desk's `definition.json` before the daemon starts, off, until the Review specs turn it
  on on its page.
- Installs this checkout with `aoe plugin install`.

The desktop project (1440x900) runs the whole flow: the Review desk's page saying it is off
and its `review.state` refusing (only the *Build orchestrator* runs), then on the Build
desk new work typed in the orchestrator's session, Start (a session on a `build/` branch), Approve plan (the answer in
the session's folder), Open PR with a reply, a "this one" typed to the orchestrator, Merge, then
the item done with each card's record and its session purged. It also opens the orchestrator in aoe's
split pane, which keeps it, and a work session opens in a browser tab. The iPhone project (Chromium with iPhone
13 emulation) has new work typed with an issue URL, answers Not now with a reply (the
orchestrator parks it and starts nothing) and reads its update on the item.

Then the Review desk's projects, in order. `review` (desktop) turns the desk on and waits for a
card per PR from its review session. It then covers: Approve, where a double click posts one
review with the drafted text, and Request changes; Change it with a reply, where the answer
lands in the session's folder and its redraft comes back as card 2, then a "this one" typed to the
orchestrator and Comment; Undo while the orchestrator is held, then a reply that changes the posted text;
another card staying live and a reload keeping an answer; two answers at once past the page's
guard; Merge at the shown head; the fork runs as a pick-several question; an issue reply; Pause
and Resume; instructions saved by command; a review session trashed in aoe and purged with
its card still answerable. `review-iphone` taps Approve again and again for one review.
`review-orchestrator` runs last: a trust prompt in the orchestrator's pane, the session
removed in aoe, a folder that is gone, which `aoe add` refuses (stopped after one retry until the setting is
cleared), and a plugin restart that keeps the same orchestrator. `E2E_WEBKIT=1` adds both
phone specs on WebKit where Playwright supports it.

Output, all in `e2e-artifacts/` (gitignored): `videos/` (one per test), `screenshots/`,
`report/` (HTML), `results/` (raw).

Knobs: `E2E_KEEP=1` leaves the rig running after the run, `E2E_REUSE=1` runs against a
running rig (a run uses up its issues; `rig.sh up` again for fresh ones),
`sh scripts/e2e/rig.sh down` stops it.

On arm64 Linux, which Playwright does not list, install and run with
`PLAYWRIGHT_HOST_PLATFORM_OVERRIDE=ubuntu24.04-arm64` and
`PLAYWRIGHT_SKIP_VALIDATE_HOST_REQUIREMENTS=1`.
