# Agents

The checks are in the guide's [Development](docs/guide.md#development) section; changing
the orchestrator's brief and the end to end rig are in [CONTRIBUTING.md](CONTRIBUTING.md).

## A change you can see covers both views

The desks show in two places: the page (`page-src/`, built to `page/desk.html`) and the
terminal view (`desk_core/view.py`, drawn by `desk_terminal/`). A change the maintainer can
see covers both, and its PR shows a screenshot of each, or says in a sentence why one view does
not apply.

- The page: `npm run e2e` writes screenshots to `e2e-artifacts/screenshots/`; CI's browser job
  uploads them.
- The terminal: run `.aoe-build/bin/desk-terminal` in a tmux pane and capture it
  (`tmux capture-pane -e -p`).

The terminal view only reads. Anything that decides (answer a card, approve a change to the
desk instructions) stays on the signed-in page: any agent that can type into tmux can press a
key in the terminal.
