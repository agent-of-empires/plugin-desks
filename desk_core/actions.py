"""The terminal view's actions: one table for `?` help.

Plain data only: nothing here imports desk_terminal, so both views and the tests can read it.
`keys` are the words the help shows.
"""
from dataclasses import dataclass

TAB_NEEDS = "_needs"  # the leading tab: every desk, what waits for you first (not a valid desk id)


@dataclass(frozen=True)
class Action:
    id: str
    title: str
    keys: tuple = ()


ACTIONS = (
    Action("quit", "Quit the terminal view", ("q", "Ctrl-C")),
    Action("help", "Show help", ("?",)),
    Action("tab.next", "Next desk tab", ("]", "Tab")),
    Action("tab.prev", "Previous desk tab", ("[", "Shift-Tab")),
    Action("tab.jump", "Go to a desk tab (1-9)", ("1-9",)),
    Action("up", "Move up", ("↑", "k")),
    Action("down", "Move down", ("↓", "j")),
    Action("enter", "Open the selected row", ("Enter",)),
    Action("back", "Back or close", ("Esc",)),
    Action("pgdn", "Page down", ("PgDn", "Space")),
    Action("pgup", "Page up", ("PgUp",)),
    Action("next", "Next waiting card in this tab", ("n",)),
    Action("prev", "Previous waiting card in this tab", ("p",)),
    Action("ask", "Ask the orchestrator", ("a",)),
    Action("order", "Sort the list", ("o",)),
    Action("less", "Narrow the list", ("<",)),
    Action("more", "Widen the list", (">",)),
    Action("browser", "Open in the browser", ("b",)),
    Action("undo", "Take the answer back", ("u",)),
    Action("yes", "Send it (confirm)", ("y",)),
)
ACTION_BY_ID = {a.id: a for a in ACTIONS}
