"""An item's context (about, origin, now) on every card: the orchestrator writes it before the
first card (a shape guard on card.put), the page gets it with the sessions' aoe status, an item
from before renders without it until its next card, and a Review desk card gets its origin from
the PR. Also: the largest HTML body with a full context stays under the page's 64 KiB."""
from desk_core.state import LIMIT, size
from tests.base import Case
from tests.helpers import REPO
import unittest

from tests.review import test_commands as rc
from tests.review.test_commands import K17, draft

ABOUT = "Grace wants a <kbd>--dry-run</kbd> flag on plugin update. It prints what would change and writes nothing."


class Guard(Case):
    def test_a_card_needs_about_and_origin_first(self):
        self.run_("item.put", title="Add --dry-run")
        out = self.run_("card.put", key="w1", kind="question", body="b", questions=[self.q()], bare=True)
        self.assertIn("w1 has no about or origin: write the item's context first", out["error"])
        self.assertIn('build.item.put {"key", "about"', out["error"])
        self.assertNotIn("card", self.item())
        self.assertTrue(self.run_("item.put", key="w1", about=ABOUT,
                                  origin={"text": "Issue #7 from grace", "url": f"https://github.com/{REPO}/issues/7"},
                                  now="Nothing started.")["ok"])
        self.assertTrue(self.run_("card.put", key="w1", kind="question", body="b", questions=[self.q()], bare=True)["ok"])
        it = self.item()
        self.assertEqual((it["about"], it["origin"], it["originUrl"], it["now"]),
                         (ABOUT, "Issue #7 from grace", f"https://github.com/{REPO}/issues/7", "Nothing started."))

    def test_a_new_item_takes_its_context_with_its_first_card(self):
        out = self.run_("card.put", kind="question", title="Pick a name", body="b", questions=[self.q()], bare=True,
                        about=ABOUT)
        self.assertIn("the new item has no origin", out["error"])
        out = self.run_("card.put", kind="question", title="Pick a name", body="b", questions=[self.q()], bare=True,
                        about=ABOUT, origin="Handed over from session S9")
        self.assertTrue(out["ok"], out)
        self.assertEqual(self.item(out["key"])["origin"], "Handed over from session S9")

    def test_the_shape_is_checked(self):
        self.run_("item.put", title="t")
        for p, why in (({"about": " "}, "about: what the work is and why"), ({"about": "x" * 1201}, "at most 1200"),
                       ({"now": "y" * 401}, "now: what has happened"), ({"origin": {"url": "https://x"}}, "origin: where"),
                       ({"origin": {"text": "Issue", "url": "javascript:alert(1)"}}, "origin.url: an https:// URL")):
            self.assertIn(why, self.run_("item.put", key="w1", **p)["error"])

    def test_new_work_from_the_page_has_its_origin_and_the_card_asks_only_for_about(self):
        self.w.intake({"text": "Add a --dry-run flag", "origin": "dashboard"})
        self.assertEqual(self.item()["origin"], "Your New work: Add a --dry-run flag")
        out = self.run_("card.put", key="w1", kind="question", body="b", questions=[self.q()], bare=True)
        self.assertIn("w1 has no about:", out["error"])

    def q(self):
        return {"header": "Name", "question": "Which name?", "options": [{"label": "a"}, {"label": "b"}]}


class Page(Case):
    def focus(self, key="w1"):
        self.w.focus({"key": key})
        return [p["payload"] for m, p in self.calls if m == "ui.state.set" and (p["slot"], p["id"]) == ("page", "build")][-1]

    def test_the_focused_item_carries_its_context_and_its_sessions_status(self):
        self.started()
        self.run_("item.put", key="w1", about=ABOUT, origin={"text": "Issue #7", "url": f"https://github.com/{REPO}/issues/7"},
                  now="Waiting for Start.")
        self.w.store.data["sessions"]["S1"]["lastStatus"] = "Running"
        ctx = self.focus()["focus"]["context"]
        self.assertEqual({k: ctx[k] for k in ("about", "origin", "originUrl", "now")},
                         {"about": ABOUT, "origin": "Issue #7", "originUrl": f"https://github.com/{REPO}/issues/7",
                          "now": "Waiting for Start."})
        self.assertEqual(ctx["sessions"], [{"id": "S1", "role": "work", "status": "Running"}])

    def test_an_item_from_before_shows_no_context_and_its_next_card_asks_for_it(self):
        self.w.store.items["w1"] = {"key": "w1", "title": "Old work", "stage": "build", "state": "open", "history": [],
                                    "card": {"kind": "question", "n": 1, "body": "Which?", "questions": []}}
        f = self.focus()["focus"]
        self.assertNotIn("context", f)
        self.assertEqual(f["card"]["body"], "Which?")
        out = self.run_("card.put", key="w1", kind="question", body="b", bare=True,
                        questions=[{"header": "N", "question": "Q?", "options": [{"label": "a"}, {"label": "b"}]}])
        self.assertIn("w1 has no about or origin", out["error"])
        self.assertEqual(self.item()["card"]["n"], 1)

    def test_the_largest_html_body_and_context_fit_whole(self):
        # quotes and non-ASCII cost the most once the payload is JSON
        cell = '<td colspan="2">é "q"</td>'
        body = ("<details open><summary>Logs</summary>\n\n<table>" + "<tr>" + cell * 3 + "</tr>" * 1) * 1
        body = (body + (cell * 200))[:2000]
        ctx = {"about": "é\"" * 600, "origin": {"text": "é\"" * 200, "url": "https://github.com/" + "x" * 480},
               "now": "é\"" * 200}
        qs = [{"header": f"H{i}", "question": "q" * 300, "multi": True,
               "options": [{"label": f"{i}{j}" + "l" * 57, "description": "d" * 200} for j in range(4)]} for i in range(4)]
        self.assertTrue(self.run_("card.put", kind="question", title="t" * 200, body=body, questions=qs, bare=True,
                                  **ctx)["ok"])
        for i in range(30):
            self.run_("item.update", key="w1", text="é\"" * 150)
        for k in range(2, 40):
            self.run_("card.put", kind="task", title="t" * 200, body=body, steps=[{"text": "s" * 300}], **ctx)
        page = self.focus()
        self.assertLessEqual(size(page), LIMIT)
        self.assertEqual(len(self.item()["card"]["body"]), 2000)
        self.assertEqual(page["focus"]["card"]["body"], self.item()["card"]["body"])
        self.assertNotIn("cut", page["focus"]["card"])
        self.assertEqual(page["focus"]["context"]["about"], "é\"" * 600)


class Review(unittest.TestCase):
    setUp, run_, card = rc.Commands.setUp, rc.Commands.run_, rc.Commands.card

    def test_a_review_card_needs_about_and_gets_its_origin_from_the_pr(self):
        out = self.run_("review.card.put", key=K17, draft=draft(), bare=True)
        self.assertIn(f"{K17} has no about: write what the PR or issue is", out["error"])
        self.assertIsNone(self.card())
        out = self.run_("review.card.put", key=K17, draft=draft(), bare=True, about="Adds a flag to skip the cache.",
                        now="Reviewed at aaaaaaa; one nit.")
        self.assertTrue(out["ok"], out)
        c = self.card()
        self.assertEqual((c["about"], c["origin"], c["originUrl"], c["now"]),
                         ("Adds a flag to skip the cache.", "Opened by @outsider", f"https://github.com/{REPO}/pull/17",
                          "Reviewed at aaaaaaa; one nit."))
        # a placement keeps it and may move "now"; a new draft keeps "about"
        self.assertTrue(self.run_("review.card.put", key=K17, note="n", bare=True, now="Waiting on CI.")["ok"])
        self.assertTrue(self.run_("review.card.put", key=K17, draft=draft(), bare=True)["ok"])
        self.assertEqual((self.card()["about"], self.card()["now"]), ("Adds a flag to skip the cache.", "Waiting on CI."))
        item = self.w.page_items()[K17]
        self.assertEqual((item["about"], item["origin"]), ("Adds a flag to skip the cache.", "Opened by @outsider"))

    def test_a_card_from_before_places_without_it(self):
        self.run_("review.card.put", key=K17, draft=draft())
        for k in ("about", "origin", "originUrl", "now"):
            self.card().pop(k, None)
        self.assertTrue(self.run_("review.card.put", key=K17, note="n", bare=True)["ok"])
        self.assertIn("has no about", self.run_("review.card.put", key=K17, draft=draft(), bare=True)["error"])
