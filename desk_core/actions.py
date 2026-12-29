"""The terminal view's actions: one table for the key bar, `?` help, the `:` palette and the TUI checks.

Plain data only: nothing here imports desk_terminal, so both views and the tests can read it.
`press` is the name App.press takes for the action; `keys` are the words the help and palette show.
"""
from dataclasses import dataclass

TAB_NEEDS = "needs"  # the leading tab: every desk, what waits for you first


@dataclass(frozen=True)
class Action:
    id: str
    title: str
    press: str | None
    keys: tuple = ()
    contexts: tuple = ("list", "card")
    outbound: bool = False
    confirm: bool = False
    in_palette: bool = True


ACTIONS = (
    Action("quit", "Quit the terminal view", "quit", ("q", "Ctrl-C"), ("list", "card", "confirm", "help", "palette")),
    Action("help", "Show help", "help", ("?",), ("list", "card", "confirm")),
    Action("palette", "Open the action palette", "palette", (":", "Ctrl-K"), ("list", "card", "confirm")),
    Action("tab.next", "Next desk tab", "tab.next", ("]", "Tab"), ("list", "card")),
    Action("tab.prev", "Previous desk tab", "tab.prev", ("[", "Shift-Tab"), ("list", "card")),
    Action("tab.jump", "Go to a desk tab (1-9)", None, ("1-9",), ("list", "card"), in_palette=False),
    Action("up", "Move up", "up", ("↑", "k"), ("list", "card", "confirm", "help", "palette")),
    Action("down", "Move down", "down", ("↓", "j"), ("list", "card", "confirm", "help", "palette")),
    Action("enter", "Open the selected row", "enter", ("Enter",), ("list", "card")),
    Action("back", "Back or close", "back", ("Esc",), ("list", "card", "confirm", "help", "palette")),
    Action("pgdn", "Page down", "pgdn", ("PgDn", "Space"), ("list", "card", "confirm", "help")),
    Action("pgup", "Page up", "pgup", ("PgUp",), ("list", "card", "confirm", "help")),
    Action("next", "Next waiting card in this tab", "next", ("n",), ("list", "card")),
    Action("prev", "Previous waiting card in this tab", "prev", ("p",), ("list", "card")),
    Action("ask", "Ask the orchestrator", "ask", ("a",), ("list", "card")),
    Action("order", "Sort the list", "order", ("o",), ("list",)),
    Action("less", "Narrow the list", "less", ("<",), ("list",)),
    Action("more", "Widen the list", "more", (">",), ("list",)),
    Action("browser", "Open in the browser", "browser", ("b",), ("list", "card")),
    Action("undo", "Take the answer back", "undo", ("u",), ("card",), outbound=True),
    Action("yes", "Send it (confirm)", "yes", ("y",), ("confirm",), outbound=True, confirm=True),
)
ACTION_BY_ID = {a.id: a for a in ACTIONS}

# Bound press names that the bar does not show; each has a reason, and `?` help lists them.
HELP_ONLY = {
    "up": "arrow keys and k: move the selection (in ? help)",
    "down": "arrow keys and j: move the selection (in ? help)",
    "pgup": "PgUp scrolls up",
    "pgdn": "Space and PgDn scroll the open pane",
    "undo": "u takes an answer back while it is held (in ? help)",
    **{f"tab{i}": "1-9 jump straight to a tab (in ? help)" for i in range(1, 10)},
}
