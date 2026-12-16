"""The card list's layout on a desktop page: its width and whether it is hidden, kept by the
worker (the sandboxed page has no storage of its own), bounded, and pushed back in ctx.layout."""
import io

from desk_core.store import Store
from desk_core.worker import LIST_WIDTH, PAGE_ACTIONS, Worker
from desks.build import DESK
from tests.base import Case
from tests.helpers import page_of


class Layout(Case):
    def page(self):
        return page_of([p["payload"] for m, p in self.calls if m == "ui.state.set" and p["slot"] == "page"][-1])

    def test_a_page_action(self):
        self.assertIn("layout.set", PAGE_ACTIONS)

    def test_width_and_hidden_are_kept_and_pushed(self):
        self.w.push()
        self.assertEqual(self.page()["ctx"]["layout"], {})
        self.w.set_layout({"listWidth": 333.6})
        self.assertEqual(self.page()["ctx"]["layout"], {"listWidth": 333})
        self.w.set_layout({"listCollapsed": True})
        self.assertEqual(self.page()["ctx"]["layout"], {"listWidth": 333, "listCollapsed": True})
        self.w.set_layout({"listCollapsed": False, "listWidth": 300})
        self.assertEqual(self.w.store.data["listLayout"], {"listWidth": 300, "listCollapsed": False})

    def test_bounded_and_junk_ignored(self):
        self.w.set_layout({"listWidth": 10})
        self.assertEqual(self.w.store.data["listLayout"]["listWidth"], LIST_WIDTH[0])
        self.w.set_layout({"listWidth": 99999})
        self.assertEqual(self.w.store.data["listLayout"]["listWidth"], LIST_WIDTH[1])
        for junk in ({"listWidth": "wide"}, {"listWidth": True}, {"listCollapsed": "yes"},
                     {"listCollapsed": 1}, {"other": 3}, {}):
            self.w.set_layout(junk)
        self.assertEqual(self.w.store.data["listLayout"], {"listWidth": LIST_WIDTH[1]})

    def test_a_null_width_goes_back_to_the_default(self):
        self.w.set_layout({"listWidth": 400, "listCollapsed": True})
        self.w.set_layout({"listWidth": None, "listCollapsed": False})
        self.assertEqual(self.w.store.data["listLayout"], {"listCollapsed": False})

    def test_survives_a_restart(self):
        self.w.set_layout({"listWidth": 420, "listCollapsed": True})
        again = Worker(DESK, io.StringIO(), io.StringIO(), gh=self.gh, store=Store(self.tmp.name + "/d.json"))
        self.assertEqual(again.store.data["listLayout"], {"listWidth": 420, "listCollapsed": True})

    def test_an_old_store_has_none(self):
        self.w.store.data.pop("listLayout")
        self.w.save()
        again = Store(self.tmp.name + "/d.json")
        self.assertEqual(again.data["listLayout"], {})
