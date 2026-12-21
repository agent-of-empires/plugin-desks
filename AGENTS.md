# Agents

The checks are in the guide's [Development](docs/guide.md#development) section; changing
the orchestrator's brief and the end to end rig are in [CONTRIBUTING.md](CONTRIBUTING.md).

## A change you can see covers both views

The desks show in two places: the page (`page-src/`, built to `page/desk.html`) and the
terminal view (`desk_core/view.py`, drawn by `desk_terminal/`). A change the maintainer can
see covers both.

A PR that changes a UI or UX element (how something looks, or how it behaves when used) must
include a screenshot or short video in its description, one for each view, or say in a
sentence why one view does not apply. A PR without them is not ready for review.

- The page: `npm run e2e` writes screenshots to `e2e-artifacts/screenshots/`; CI's browser job
  uploads them.
- The terminal: run `.aoe-build/bin/desk-terminal` in a tmux pane and capture it
  (`tmux capture-pane -e -p`).

What the maintainer can do on the page, the terminal view does too, through the worker's own
action (`Host.act`), never with a check of its own. Nothing there goes out without a confirm.
