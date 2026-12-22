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

## Settings

Choose one good default instead of adding a setting. Add a setting, a switch or a per-desk option
only when njbrake asked for it, and link to where in the PR. A PR that adds one without that is not
ready for review.

- Each setting shows in one place: the plugin's settings in aoe (`aoe-plugin.toml`). Not also on
  the page, in a desk's menu or in the terminal view. One that njbrake asked for per desk goes in
  the desk's menu and the terminal view's.
- Don't add what aoe already has a setting for, such as how many agents may run at once.
- How a desk works goes in its instructions, not in a setting or a new `DESK_*` variable.
- A PR that removes or merges a setting says what happens to the values people saved.

## Existing installs keep working

A change must not break a desk, an orchestrator or a setup that an earlier plugin version made.

- Saved data (`desk.json` and the other files in a desk's folder) written by an earlier version loads
  unchanged. A new field is optional; a changed shape gets a migration. A migration may be deleted
  once no install can still have data in the old shape; the PR says why none can.
- A running orchestrator keeps the brief it was given. A PR may remove or change a command, a
  parameter or a reply key when `desk_core/changes.py` tells running orchestrators in the same
  release. Otherwise a command it already runs keeps its name, its optional parameters and the keys
  of its reply: add keys and optional parameters, do not rename or drop them.
- A PR that cannot keep this says what breaks and for whom, and is not ready for review without
  njbrake's agreement.
