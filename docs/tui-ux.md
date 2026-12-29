# The terminal view's UX rules

`desk_terminal/` is the desks view for terminal users: it draws the view `desk_core/view.py`
builds, and it talks to aoe only through `Host.act`. This document is the design home for how
that view looks and behaves, and for the checks in `tests/test_tuiux_*.py` that keep it so.

The short version: a keyboard UI has to teach what it can do now, name where you are, keep
state visible, confirm what leaves, and never hide a way out. Each rule below is a named
fitness function (`FF-nn`) with a check. A check fails the build when it finds a violation that
is not in the ratchet baseline.

## The guidance behind it

- Recognise rather than recall: a context bar shows the keys that matter here; `?` lists every
  binding from one table; `:` searches the same table by action name.
- One meaning per key: `Esc` cancels or goes back one step; `Ctrl-C` quits from anywhere; `q`
  quits wherever `q` is not text; `?` opens help from anywhere it is not text.
- State is visible: the head, the tab strip, the pane titles and the note say what is on screen
  and whether it is fresh. Truncation ends in `…`, and opening the item shows the whole text.
- Safety: every outbound or destructive action confirms and names its target; harmless actions
  do not, and the same action uses the same rule on every path.
- No new settings: the size floor, split width and key set are fixed defaults (AGENTS.md).

## Keys and contexts

Contexts are `list`, `card`, `confirm`, `editor`, `help` and `palette`. The single action table
is `desk_core/actions.py` (`ACTIONS`); `?` help, the bar and `:` palette read it.

- `q` and `Ctrl-C` quit (`Control-C` is refused in an editor with unsent words, with a note
  saying what would be lost; `Esc` keeps the words and closes the field).
- `?` opens help over the same state, and `Esc` closes it without moving anything.
- `:` (or `Ctrl-K`) opens the action palette for the current context. Type to filter by the
  action title's prefix, move with arrows, `Enter` runs the action's own key, `Esc` restores
  the state exactly.
- Tabs: the leading **Needs you** tab shows every desk; one tab per desk follows in registry
  order. `[` / `]` (and `Tab` / `Shift-Tab`) cycle, `1`-`9` jump to the tab that names them, and
  the tab strip is clickable. Inside a tab, `n` / `p` move between its waiting cards only.
- Each tab remembers its selected row, scroll position, open card and back trail; drafts stay
  with their card across tabs. A desk that disappears moves to its neighbour and says so.
- The size floor is `MIN_COLS=40` by `MIN_ROWS=10`. Below it the screen says the size needed and
  that `Enter` and `q` still work.

## Fitness functions

The checks live in `tests/test_tuiux_keys.py`, `tests/test_tuiux_layout.py` and
`tests/test_tuiux_state.py`, with fixtures in `tests/tuiux/hosts.py`. They read the drawn
screen and the key table, never a real desk store, and need no pty.

| FF | Property | Check |
|----|----------|-------|
| FF-01 escape | There is always a way out | `q` quits in non-text contexts and `Ctrl-C` everywhere; an editor with words refuses `Ctrl-C` and says why; `main()` restores the terminal in its `finally`. |
| FF-02 hints-complete | The bar never hides an action silently | At `MIN_COLS..200` and `MIN_ROWS..60`, for every context, every hint is drawn or the bar ends with `… ?`. |
| FF-03 hints-true | The bar does not lie | Every hint key maps to the press it shows, and every bound press is hinted somewhere or listed in `HELP_ONLY` with a reason. |
| FF-04 help | `?` teaches from anywhere | `?` opens help from list, card and confirm; help reads the action table; `Esc` restores the state exactly; in an editor `?` is text. |
| FF-05 confirm | What leaves is confirmed and named | Outbound acts open a `Confirm` before `App.out`; harmless acts do not; the title names the desk; `y` counts only after `CALM` and a refusal says when; one rule per action. |
| FF-06 focus | The selection moves only when a key moves it | A seeded random key walk keeps the cursor on a visible line that has a `do` and draws the selection glyph; a removed row is announced. |
| FF-07 preview | The split preview is the selection | At `SPLIT` width the Card pane is the selected row's card, or its title says what it shows instead — no stale card under `Card`. |
| FF-08 breadcrumb | Where you are and one step back | `Esc` pops one step; every screen names its mode; an `n`/`p` jump that drops the trail says so. |
| FF-09 reachable | Every visible target has a key path | Every line with a `do` can be reached from the top with arrows and `Enter`. |
| FF-10 resize | The size contract | Every sampled size draws exactly `rows` lines with no overflow or leaked escape; the tiny-size note names the size and the keys that still work; the selected row survives a resize. |
| FF-11 truncation | Cut, but say so | Cut rows end with `…`; a row with a long note keeps at least 12 cells of its own text; opening a cut row shows the full text. |
| FF-12 ui-latency | No key blocks the screen | With a fake `act` that sleeps 2 s, the key that triggers it returns in under 50 ms. |
| FF-13 parity | Both views, one set of actions | Every act id `desk_core` produces is handled by `desk_terminal`; action ids are unique and titled. |
| FF-14 colour | Never colour alone | `PLAIN`, 24-bit and 16-colour styles draw the same glyphs; selected text contrast is at least 4.5:1; `NO_COLOR=1` emits no SGR. |
| FF-16 tabs-visible | The tab strip is honest | With 1..12 desks and widths 40..200, the active tab is fully drawn, a clipped strip ends with `…`, order matches the view, and every tab is reachable by key. |
| FF-17 tabs-state | Tabs keep your place | Switching tabs and back keeps the selected row, scroll, open card and draft; a gone desk moves to its neighbour with a note. |
| FF-18 palette | `:` runs the same actions as their keys | The palette lists exactly the table's actions for the context, filters by title prefix, `Esc` restores state, and running an entry matches pressing its key. |

FF-15 (golden text snapshots of ten screens at two sizes) is planned as tier-3 polish and is
not enforced yet.

## The ratchet baseline

Some rules have known violations in the tree today. `tests/tuiux/baseline.json` records those
exact violations per FF. Each check reports only violations **outside** the baseline and prints
`N known, M new`; a new violation fails the test with the property, what was found, and the
`docs/tui-ux.md#ff-...` anchor.

The baseline can only shrink for a reason. Regenerate it only on purpose, from the repository
root:

```sh
python3 -m tests.tuiux.baseline --update
```

The PR that runs it names which violations it retires. Current known violations when the
checks landed:

- FF-05: confirm titles for `ask`, `do` and the Undo row do not name the desk; `u` takes back
  with no confirm while the `[ Undo ]` row opens one.
- FF-06: a removed selected row falls back with no note; the random walk finds one case where
  the selection is not on a visible line.
- FF-07: a fold title leaves a stale card under the `Card` title in the split layout.
- FF-08: `n`/`p` discard the back trail with no note.
- FF-11: a row with a long note can lose its own title at narrow widths.
- FF-12: `b` (browser) calls its action on the key's thread and blocks the screen.
- FF-14: `NO_COLOR=1` still emits SGR.

When a fix retires one of these, update the baseline in the same PR and remove the line here.
