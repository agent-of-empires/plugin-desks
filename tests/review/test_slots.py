"""The home-pane payload: shape (plugin-api.md 'Pane payload' and 'Link targets'), the call
to action, the summary note, rows, tone, hrefs; the worker pushing it, and clearing the
header-start chip earlier versions pushed: never touched now."""
import io
import re
import tempfile
import unittest

from desk_core.slots import build_slots as core_slots
from desk_core.slots import link as core_link
from desk_core.slots import page_href
from desk_core.slots import row as core_row
from desks.review import DESK
from desk_core.config import Config
from desk_core.store import Store
from tests.review.compat import Worker
from tests.review.helpers import FakeGh

TONES = {"neutral", "info", "success", "warn", "danger"}
PANE_KEYS = {"title", "body", "blocks", "default_location", "icon", "footer"}
BLOCKS = {
    "note": ({"text"}, {"tone"}),
    "row": (set(), {"label", "value", "prefix", "icon", "avatar", "sublabel", "tone", "value_tone", "color", "href",
                    "tooltip", "mono", "selected", "badges", "method", "params"}),
    "section": (set(), {"title", "children", "value", "value_tone", "badges", "icon", "tone", "boxed", "scroll",
                        "collapsible", "collapsed"}),
    "action": ({"label"}, {"method", "href", "disabled", "icon", "tone", "tooltip", "variant", "params"}),
}


def card(key, num, kind="pr", state="open", title=None, at="2026-12-01T00:00:00Z"):
    return {"key": key, "kind": kind, "num": num, "title": title or f"Change {num}", "state": state, "updatedAt": at}


def cards(*cs):
    return {c["key"]: c for c in cs}


def orch(summary="", status="idle", reason=""):
    return {"status": status, "summary": summary, "reason": reason}


def need(cs, view=None):
    """The review worker's Needs you rows for these cards, as the home pane gets them."""
    w = Worker(io.StringIO(), io.StringIO(), gh=FakeGh(), store=Store(tempfile.mkdtemp() + "/d.json"))
    w.store.items.update({k: dict(c) for k, c in cs.items()})
    w.store.data["orch"]["order"] = list((view or {}).get("order") or [])
    w.store.data["orch"]["view"]["cards"] = dict((view or {}).get("cards") or {})
    return w.needs_you()


def build_slots(cs, view, o, paused=None, no_projects=None, setup=False):
    return core_slots([{"desk": DESK, "need": need(cs, view), "orch": o, "paused": paused,
                        "no_projects": no_projects, "setup": setup}])


def slots(cs, view=None, o=None, **kw):
    return {slot: (sid, p) for slot, sid, p in build_slots(cs, view or {}, o or orch(), **kw)}


def title(c, kind):
    return core_row(DESK, {"key": "k", **c})["label"]


def link(key):
    return core_link(DESK, key)


PAGE_HREF = page_href(DESK)


def valid_href(h):
    return h.startswith("https://") or (h.startswith("/") and not h.startswith("//")
                                         and not re.search(r"[\\\t\r\n]", h))


class HomePane(unittest.TestCase):
    def check_blocks(self, blocks):
        for b in blocks:
            need, opt = BLOCKS[b["kind"]]
            self.assertLessEqual(need, set(b))
            self.assertLessEqual(set(b) - {"kind"}, need | opt)
            if b["kind"] == "row":
                self.assertTrue({"label", "value", "prefix", "icon", "avatar"} & set(b))
            for k in ("tone", "value_tone"):
                if k in b:
                    self.assertIn(b[k], TONES)
            if "href" in b:
                self.assertTrue(valid_href(b["href"]), b["href"])
            self.check_blocks(b.get("children") or [])

    def pane(self, cs, view=None, o=None, keep_pause=False, **kw):
        sid, p = slots(cs, view, o, **kw)["home-pane"]
        self.assertEqual(sid, "desk")
        self.assertLessEqual(set(p), PANE_KEYS)
        self.check_blocks(p["blocks"])
        # one small Pause (or Resume) button closes every pane; the tests below look at the rest
        self.assertEqual((p["blocks"][-1]["kind"], p["blocks"][-1]["method"]), ("action", "desk.pause"))
        # one way into the desk: the count row
        self.assertEqual(sum(1 for b in p["blocks"] if b.get("value") == "Open desk"), 1)
        return p if keep_pause else {**p, "blocks": p["blocks"][:-1]}

    def test_pause_is_one_small_button_and_paused_shows_on_the_count_row(self):
        from desk_core.slots import clock
        cs = cards(card("acme/widgets#4", 4))
        last = self.pane(cs, keep_pause=True)["blocks"][-1]
        self.assertEqual((last["label"], last["params"]), ("Pause", {"paused": True, "desk": "review"}))
        self.assertNotIn("variant", last)  # quiet: the secondary style
        paused = build_slots(cs, {"order": []}, orch("Merge #3 first."), paused="2026-12-10T14:05:00Z")[0][2]
        self.check_blocks(paused["blocks"])
        head, last = paused["blocks"][0], paused["blocks"][-1]
        self.assertEqual((head["label"], head["tone"]), ("1 needs you, paused", "neutral"))
        self.assertEqual((last["kind"], last["label"], last["method"], last["params"]),
                         ("action", "Resume", "desk.pause", {"paused": False, "desk": "review"}))
        self.assertIn(f"Paused since {clock('2026-12-10T14:05:00Z')}", last["tooltip"])
        self.assertEqual(sum(1 for b in paused["blocks"] if b.get("method") == "desk.pause"), 1)
        self.assertNotIn("the desk", str([b.get("label") for b in paused["blocks"]]))

    def test_shape_call_to_action_top_three_and_more(self):
        view = {"order": ["m3", "i8", "ci", "s2", "1"],
                "cards": {"m3": {"section": "needs_you", "note": "green, two approvals"}}}
        cs = cards(card("1", 1), card("s2", 2, kind="stale"), card("m3", 3, kind="merge", title="fix(web): keep the sidebar"),
                   card("i8", 8, kind="issue"), {**card("ci", "0", kind="ci"), "title": "Fork CI"})
        p = self.pane(cs, view, orch("Merge #3 first. Two stale PRs can wait a day."))
        self.assertEqual(p["title"], "Desks")  # one pane for every desk that is on
        head, *rows, more = p["blocks"]
        # the host draws the title, so the first row is the call to action, not a second heading
        self.assertEqual((head["kind"], head["label"], head["value"], head["tone"], head["href"]),
                         ("row", "5 need you", "Open desk", "warn", PAGE_HREF))
        self.assertNotIn("Review desk", str(p["blocks"]))
        # the orchestrator's summary is for its session transcript, not the pane
        self.assertNotIn("stale PRs", str(p["blocks"]))
        self.assertFalse([b for b in p["blocks"] if b["kind"] == "note"])
        self.assertEqual([r["href"] for r in rows], [PAGE_HREF + "?link=m3", PAGE_HREF + "?link=i8",
                                                    PAGE_HREF + "?link=ci"])
        # the fork CI card's num is "0" (facts.py): it shows as CI, never #0
        self.assertEqual([(r["prefix"], r["value"]) for r in rows], [("#3", "Merge"), ("#8", "Issue"), ("CI", "Fork CI")])
        self.assertEqual(rows[0]["label"], "keep the sidebar")
        self.assertFalse([r for r in rows if "sublabel" in r])
        self.assertEqual(rows[0]["tooltip"], "fix(web): keep the sidebar: green, two approvals")
        # "+2 more" is a link to the desk too, and says nothing the count row says
        self.assertEqual((more["kind"], more["label"], more["href"]), ("row", "+2 more", PAGE_HREF))
        self.assertNotIn("value", more)
        labels = [b.get("label") for b in p["blocks"]] + [b.get("value") for b in p["blocks"] if b is head]
        self.assertEqual(len(labels), len(set(labels)))
        self.assertFalse([b for b in p["blocks"] if b["kind"] == "section"])

    def test_kind_vocabulary(self):
        cs = cards(card("1", 1), card("s2", 2, kind="stale"), card("m3", 3, kind="merge"))
        view = {"order": ["1", "s2", "m3"]}
        rows = self.pane(cs, view)["blocks"][1:]
        self.assertEqual([r["value"] for r in rows if r["kind"] == "row"], ["Review", "Stale", "Merge"])

    def test_nothing_needs_you(self):
        p = self.pane({}, None, orch())
        self.assertEqual(len(p["blocks"]), 1)
        head = p["blocks"][0]
        self.assertEqual((head["label"], head["tone"], head["value"], head["href"]),
                         ("Nothing needs you", "neutral", "Open desk", PAGE_HREF))

    def test_one_card_and_no_more_row(self):
        head, r = self.pane(cards(card("4", 4)), None, orch("CI is red on main.")) ["blocks"]
        self.assertEqual((head["label"], head["tone"], r["href"]), ("1 needs you", "warn", PAGE_HREF + "?link=4"))

    def test_no_note_row_even_when_unavailable(self):
        blocks = self.pane(cards(card("4", 4)), None, orch("old", "unavailable", "Its reply did not parse"))["blocks"]
        self.assertEqual([b["kind"] for b in blocks], ["row", "row"])

    def test_only_a_stopped_orchestrator_warns_on_the_home_pane(self):
        blocks = self.pane(cards(card("4", 4)), None, orch("x", "blocked", "two failures"),
                           no_projects="No registered projects")["blocks"]
        notes = [b for b in blocks if b["kind"] == "note"]
        self.assertEqual([(b["text"], b["tone"]) for b in notes], [("Orchestrator stopped: Retry on the desk", "warn")])

    def test_title_drops_conventional_prefix_and_cuts_at_a_word(self):
        self.assertEqual(title({"title": "feat(plugin-api)!: declare templated launch environment"}, "Review"),
                         "declare templated launch environment")
        t = title({"title": "fix: " + "longword " * 20}, "Review")
        self.assertLessEqual(len(t), 60)
        self.assertTrue(t.endswith("longword…"))
        self.assertEqual(title({"title": "Docs: clarify sandbox"}, "Review"), "clarify sandbox")

    def test_card_keys_escape_into_deep_links(self):
        from desks.review.keys import card_key, link_of
        for key in (card_key("acme/widgets", "pr", 17), card_key("acme/wid.gets_2", "merge", 3),
                    card_key("acme/widgets", "ci"), card_key("acme/widgets", "issue", 52)):
            self.assertRegex(link_of(key), r"^[A-Za-z0-9._~-]{1,128}$")
        self.assertEqual(link("acme/widgets#s9"), PAGE_HREF + "?link=acme~widgets~s9")
        self.assertIsNone(link_of("a" * 39 + "/" + "b" * 100 + "#17"))  # too long for a link: the plain page

    def test_rows_name_the_repo_only_when_they_span_repos(self):
        w4 = {**card("acme/widgets#4", 4), "repo": "acme/widgets"}
        w5 = {**card("acme/widgets#5", 5), "repo": "acme/widgets"}
        gci = {**card("acme/gadgets#ci", "0", kind="ci"), "repo": "acme/gadgets"}
        # every row shown is from one repo: no repo prefix
        same = [b for b in build_slots(cards(w4, w5), {"order": ["acme/widgets#4", "acme/widgets#5"]},
                                       orch())[0][2]["blocks"] if b.get("prefix")]
        self.assertEqual([r["prefix"] for r in same], ["#4", "#5"])
        self.assertTrue(same[0]["tooltip"].startswith("acme/widgets: "))
        mixed = [b for b in build_slots(cards(w4, gci), {"order": ["acme/widgets#4", "acme/gadgets#ci"]},
                                        orch())[0][2]["blocks"] if b.get("prefix")]
        self.assertEqual([r["prefix"] for r in mixed], ["widgets#4", "gadgets CI"])
        self.assertEqual({r["value_tone"] for r in mixed}, {"neutral"})  # the kind is one quiet word

    def test_first_row_is_the_phone_entry_and_fits_375px(self):
        # on a phone the home pane is the only way into the desk: a short label, "Open desk"
        for n in (0, 1, 6, 23, 140):
            first = build_slots(cards(*[card(f"acme/widgets#{i}", i) for i in range(1, n + 1)]),
                                {"order": []}, orch())[0][2]["blocks"][0]
            self.assertEqual((first["value"], first["href"]), ("Open desk", PAGE_HREF))
            self.assertLessEqual(len(first["label"]) + len(first["value"]), 28, first["label"])
            paused = build_slots(cards(*[card(f"acme/widgets#{i}", i) for i in range(1, n + 1)]),
                                 {"order": []}, orch(), paused="2026-12-10T14:05:00Z")[0][2]["blocks"][0]
            self.assertLessEqual(len(paused["label"]) + len(paused["value"]), 30, paused["label"])

    def test_link_keeps_to_the_hosts_deep_link_rule(self):
        self.assertEqual(link("i12"), PAGE_HREF + "?link=i12")
        self.assertEqual(link("a b"), PAGE_HREF)
        self.assertEqual(link("x" * 129), PAGE_HREF)


class Pushed(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.w = Worker(io.StringIO(), io.StringIO(), gh=FakeGh(), store=Store(self.tmp.name + "/d.json"))
        self.w.cfg = Config({"repo": "acme/widgets", "maintainer": "alice"})
        self.calls = []
        self.w.call = lambda m, p=None, **kw: self.calls.append((m, p)) or {}
        self.w.orch = self.w.make_orch()

    def tearDown(self):
        self.tmp.cleanup()

    def sets(self):
        out = [(p["slot"], p["id"], p["payload"]) for m, p in self.calls if m == "ui.state.set"]
        self.calls.clear()
        return out

    def test_pushed_with_the_page_and_only_when_changed(self):
        self.w.push()
        self.assertEqual([s[:2] for s in self.sets()], [("page", "review"), ("page", "desk"), ("home-pane", "desk")])
        self.w.push()
        self.assertEqual([s[:2] for s in self.sets()], [("page", "review")])
        self.w.store.items["4"] = card("4", 4)
        self.w.push()
        sets = self.sets()
        self.assertEqual([s[:2] for s in sets], [("page", "review"), ("page", "desk"), ("home-pane", "desk")])
        self.assertEqual((sets[2][2]["blocks"][0]["label"], sets[2][2]["blocks"][0]["tone"]), ("1 needs you", "warn"))

    def test_no_chip_and_no_call_for_the_dropped_slot(self):
        # the manifest no longer declares header-start, so the host refuses any call for it
        # (-32001): nothing is sent there, not even a remove
        self.w.push()
        self.assertNotIn("header-start", str(self.calls))

    def test_a_desk_not_set_up_points_at_the_desk(self):
        pane = build_slots(cards(), {"order": []}, orch(), setup=True)[0][2]
        self.assertEqual([b.get("label") or b.get("text") for b in pane["blocks"]],
                         ["Set up your desk", "Not set up yet: tell the orchestrator how you work"])
        self.assertEqual(pane["blocks"][0]["href"], "/plugins/dev.njbrake.desks/review")

    def test_no_projects_line_on_the_home_pane(self):
        self.w.no_projects = "No registered projects in this aoe profile"
        self.w.store.items["4"] = card("4", 4)
        self.w.push()
        pane = [s for s in self.sets() if s[0] == "home-pane"][-1][2]
        line = [b for b in pane["blocks"] if b.get("text") == "No registered projects in this aoe profile"]
        self.assertEqual([b["kind"] for b in line], ["note"])  # a line, not a second Open desk
        self.assertEqual(line[0]["tone"], "neutral")  # quiet: only a stopped desk warns here


if __name__ == "__main__":
    unittest.main()
