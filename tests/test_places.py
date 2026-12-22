"""The desks themselves in the terminal: a desk's menu and warnings, its instructions, Manage desks and a draft; each row sends what
a click on the page sends."""

import json
from desk_core import definition, roster, view
from desk_core.designer import ICONS
from desk_core.worker import DESIGN_ACTIONS
from tests.helpers import by_terminal
from tests.test_designer import DRAFT, Designs


def flat(out):
    return [r for s in out["sections"] for r in s["rows"]]


class Places(Designs):
    def setUp(self):
        super().setUp()
        self.w = self.host.workers["build"]

    def view(self, desk=None, key=None, **p):
        out = self.host.provider_call("provider.desks.view", {"desk": desk, "key": key, **p} if key else p)
        self.assertTrue(out["ok"], out)
        return out

    def texts(self, desk=None, key=None, title=None, **p):
        return [r["text"] for s in self.view(desk, key, **p)["sections"] if title in (None, s.get("title")) for r in s["rows"]]

    def press(self, desk, key, button, **fields):
        """The row's button, confirmed: as the program sends it."""
        do = next((r["open"] for r in flat(self.view(desk, key)) if r["text"].startswith(f"[ {button}")), None)
        self.assertIsNotNone(do, (button, self.texts(desk, key)))
        self.assertTrue(do["title"])
        self.assertIn(do["method"], view.ACTS)
        defaults = do.get("defaults") or {}
        words = {to: fields.get(name, defaults.get(name, "")) for to, name in (do.get("fields") or {}).items()}
        out = by_terminal(self.host, {"method": do["method"], "desk": do["desk"], **do.get("params", {}), **words})
        return out.get("note", "ok") if out["ok"] else f"refused: {out['error']}"

    def test_a_desk_is_paused_told_about_turned_off_and_on_again(self):
        self.assertEqual(self.press("build", "desk", "Pause"), "ok")
        self.assertTrue(self.w.paused())
        self.assertIn("Paused since", "".join(self.texts("build", "desk")))
        self.assertEqual(self.press("build", "desk", "Resume"), "ok")
        self.assertFalse(self.w.paused())
        self.assertEqual(self.press("build", "desk", "Notify"), "ok")
        self.assertTrue(self.w.store.data["notify"])
        self.assertEqual(self.press("build", "desk", "Stop the notifications"), "ok")
        self.assertFalse(self.w.store.data["notify"])
        self.assertEqual(self.press("build", "desk", "Turn off"), "ok")
        self.assertNotIn("build", self.host.workers)
        self.assertIn("The desk is off.", "".join(self.texts("build", "desk")))
        self.assertEqual(self.press("build", "desk", "Turn on"), "ok")
        self.assertIn("build", self.host.workers)

    def test_a_desk_has_no_limit_and_no_view_of_its_own(self):
        methods = {r["open"].get("method") for r in flat(self.view("build", "desk")) if "open" in r} - {None}
        self.assertLessEqual({"desk.pause", "desk.rename", "desk.set"}, methods)
        self.assertFalse({"cap.set", "view.set"} & methods)
        for method, p in (("cap.set", {"n": 5}), ("view.set", {"view": "acp"})):  # an older page or terminal still open
            before = json.dumps(self.w.store.data, sort_keys=True, default=str)
            self.host.handle(method, {"desk": "build", "origin": "dashboard", **p})
            self.assertEqual(json.dumps(self.w.store.data, sort_keys=True, default=str), before)

    def test_orchestrator_agent_and_model_are_overridden_in_the_desk_menu(self):
        self.w.settings = {"orchestrator_agent": "omp", "orchestrator_model": "omp-big"}
        texts = "".join(self.texts("build", "desk"))
        self.assertIn("Orchestrator agent (now no session, global omp)", texts)
        self.assertIn("Orchestrator model (now no session, global omp-big)", texts)
        do = next(r["open"] for r in flat(self.view("build", "desk")) if r["text"].startswith("[ Save orchestrator session"))
        self.assertIn("restarts at its next idle moment", " ".join(do["say"]))
        self.assertIn("Running sessions are untouched", " ".join(do["say"]))
        self.assertEqual(do["defaults"], {"agent": "", "model": ""})
        self.assertEqual(self.press("build", "desk", "Save orchestrator session", agent="pi"), "ok")
        self.assertEqual(self.w.store.data["orchestrator"], {"agent": "pi"})
        self.assertEqual(self.w.orch_session_settings(), {"agent": "pi"})
        self.assertIn("Orchestrator agent (now no session, global omp)", "".join(self.texts("build", "desk")))
        self.assertIn("Orchestrator model (now no session, global omp-big)", "".join(self.texts("build", "desk")))
        # saving again prefills the saved agent, so an untouched agent stays
        self.assertEqual(self.press("build", "desk", "Save orchestrator session", model="aoe-free"), "ok")
        self.assertEqual(self.w.store.data["orchestrator"], {"agent": "pi", "model": "aoe-free"})
        self.assertEqual(self.w.orch_session_settings(), {"agent": "pi", "model": "aoe-free"})
        self.assertEqual(self.press("build", "desk", "Save orchestrator session", model="fast"), "ok")
        self.assertEqual(self.w.store.data["orchestrator"], {"agent": "pi", "model": "fast"})
        self.assertIn("Orchestrator model (now no session, global omp-big)", "".join(self.texts("build", "desk")))
        self.assertIn("Not changed", self.press("build", "desk", "Save orchestrator session", agent="-x"))
        self.assertEqual(self.w.store.data["orchestrator"], {"agent": "pi", "model": "fast"})
        self.assertEqual(self.press("build", "desk", "Save orchestrator session", agent=""), "ok")
        self.assertEqual(self.w.store.data["orchestrator"], {"model": "fast"})
        self.assertEqual(self.press("build", "desk", "Save orchestrator session", model=""), "ok")
        self.assertEqual(self.w.store.data["orchestrator"], {})

    def test_the_terminal_menu_separates_running_and_pending_orchestrator_settings(self):
        self.w.settings = {"orchestrator_agent": "omp", "orchestrator_model": "omp-big"}
        self.w.store.data["orchestrator"] = {"agent": "pi", "model": "aoe-free"}
        self.w.store.data["orch"].update({"session": "O1", "settings": {"agent": "omp", "model": "omp-big"}})
        texts = "".join(self.texts("build", "desk"))
        self.assertIn("Orchestrator agent (now omp, global omp)", texts)
        self.assertIn("Orchestrator model (now omp-big, global omp-big)", texts)
        self.assertIn("Orchestrator session changes to pi / aoe-free at its next idle moment.", texts)
        rows = {r["text"]: r["open"] for r in flat(self.view("build", "desk")) if r.get("open", {}).get("act") == "field"}
        self.assertEqual(rows["Orchestrator agent (now omp, global omp)"]["value"], "pi")
        self.assertEqual(rows["Orchestrator model (now omp-big, global omp-big)"]["value"], "aoe-free")
        self.assertEqual(rows["Orchestrator agent (now omp, global omp)"]["base"], {"agent": "pi", "model": "aoe-free"})
        save = next(r["open"] for r in flat(self.view("build", "desk")) if r["text"].startswith("[ Save orchestrator session"))
        self.assertEqual(save["defaults"], {"agent": "pi", "model": "aoe-free"})
        self.w.store.data["orch"].update({"session": None, "settings": {}})
        texts = "".join(self.texts("build", "desk"))
        self.assertIn("Orchestrator agent (now no session, global omp)", texts)
        self.assertNotIn("Orchestrator session changes to", texts)

    def test_no_orchestrator_rows_while_the_desk_is_set_up(self):
        self.w.store.data["instructions"] = None
        self.assertTrue(self.w.setting_up())
        self.assertNotIn("orch.set", [r["open"].get("method") for r in flat(self.view("build", "desk")) if "open" in r])
        self.assertNotIn("Save orchestrator session", "".join(self.texts("build", "desk")))

    def test_all_desks_pause_and_resume(self):
        self.assertEqual(self.press("manage", "manage", "Pause all"), "ok")
        self.assertTrue(all(w.paused() for w in self.host.workers.values()))
        self.assertEqual(self.press("manage", "manage", "Resume all"), "ok")
        self.assertFalse(any(w.paused() for w in self.host.workers.values()))

    def test_a_stopped_orchestrator_says_why_and_is_retried(self):
        self.w.orch.st.update(status="blocked", blocked=True, failure={"code": "E1", "reason": "No credit.", "hint": "Top up"})
        self.assertIn("Orchestrator stopped: E1", self.texts())
        self.assertIn("No credit. Fix: Top up.", "".join(self.texts("build", "desk")))
        self.assertEqual(self.press("build", "desk", "Retry"), "ok")
        self.assertNotEqual(self.w.orch.st["status"], "blocked")
        self.assertNotIn("[ Retry ]", self.texts("build", "desk"))

    def test_each_warning_of_the_page(self):
        self.w.no_projects = None
        o, data = self.w.orch.st, self.w.store.data
        self.assertEqual(view.places.warnings(self.w), [])
        o.update(session="S", status="waiting")
        self.assertIn("shows a prompt", view.places.warnings(self.w)[0][0])
        data["orchStall"] = {"session": "S", "kind": "quota", "line": "limit reached", "at": "2026-12-18T10:00:00Z"}
        self.assertIn("usage or billing limit", view.places.warnings(self.w)[0][0])
        self.assertIn("“limit reached”", view.places.warnings(self.w)[0][1])
        o.update(session=None, status="unsent", reason="Your text waits.")
        data["status"]["github"] = {"state": "low", "resetAt": "2026-12-18T10:00:00Z", "detail": "3 of 5000 requests left"}
        self.w.disk = lambda: {"freeGB": 2, "floorGB": 10, "low": True}
        self.w.no_projects = "No registered projects"
        got = [x[0] for x in view.places.warnings(self.w)]
        for i, want in enumerate(("Your text waits.", "GitHub quota low", "Disk low: 2 GB", "No registered projects")):
            self.assertIn(want, got[i])

    def test_a_failed_prompt_being_retried_shows_one_notice_not_two(self):
        self.w.no_projects = None
        o, data = self.w.orch.st, self.w.store.data
        o.update(session="S", status="unavailable", briefed=True, settings={"acp": True},
                 reason="A prompt failed (API error); the session stays usable")
        self.w.orch.host_status = "Error"
        for kind, rows in (("error", ["Orchestrator unavailable · retrying"]),
                           ("quota", ["Orchestrator unavailable · retrying", "Orchestrator stalled on a usage or billing limit"])):
            data["orchStall"] = {"session": "S", "kind": kind, "line": "x", "at": "2026-12-18T10:00:00Z"}
            self.assertEqual([x[0] for x in view.places.warnings(self.w)], rows, kind)
        self.w.orch.host_status = "Idle"  # no longer a retry: the error shows as its own stall
        data["orchStall"]["kind"] = "error"
        self.assertIn("Orchestrator stalled on an error", [x[0] for x in view.places.warnings(self.w)])

    def test_a_retry_after_the_recovery_text_still_shows_the_notice(self):
        self.w.no_projects = None
        o, data = self.w.orch.st, self.w.store.data
        o.update(session="S", status="unavailable", briefed=True, settings={"acp": True}, nudged="2026-12-18T10:01:00Z",
                 reason="A prompt failed (API error); the session stays usable")
        self.w.orch.host_status = "Error"
        data["orchStall"] = {"session": "S", "kind": "error", "line": "x", "at": "2026-12-18T10:00:00Z"}
        self.assertEqual([x[0] for x in view.places.warnings(self.w)], ["Orchestrator unavailable · retrying"])

    def test_a_change_to_the_instructions_is_approved_or_discarded_in_the_terminal(self):
        self.w.propose_rules(self.w.instructions() + "\nNever force push.", "No force pushes.")
        self.assertIn("+Never force push.", self.texts("build", "instructions", "Change"))
        old = next(r["open"] for r in flat(self.view("build", "instructions")) if r["text"] == "[ Approve ]")
        self.w.propose_rules(self.w.instructions() + "\nAsk twice.", "Ask.")
        self.assertIn("no longer the one waiting", by_terminal(self.host, {"method": old["method"], "desk": "build", **old["params"]})["error"])
        self.assertEqual(self.press("build", "instructions", "Approve"), "Approved. The orchestrator hears of it now.")
        self.assertTrue(self.w.instructions().endswith("Ask twice."))
        self.assertIn("The terminal: Approved: Ask. (in use)", self.texts("build", "instructions", "History")[0])
        self.w.propose_rules("x", "Away with it.")
        self.assertEqual(self.press("build", "instructions", "Discard"), "Discarded. The orchestrator hears of it now.")
        self.assertIsNone(self.w.store.data["proposed"])
        self.w.propose_rules("\n".join(f"line {i} " + "x" * 80 for i in range(400)), "Long.")
        texts = self.texts("build", "instructions")
        self.assertNotIn("[ Approve ]", texts)
        self.assertIn("Too long to show here whole", "".join(texts))
        self.assertIn("too long", by_terminal(self.host, {"method": "instructions.approve", "desk": "build",
                                                                                "params": 1, "id": self.w.store.data["proposed"]["id"]})["error"])

    def test_an_earlier_version_is_read_and_restored(self):
        first = self.w.instructions()
        self.w.save_rules(first + "\nMore.", "orchestrator", "orchestrator", "Added a line")
        row = flat(self.view("build", "instructions"))[-1 - (len(self.w.store.data["rulesHistory"]) - 1)]
        self.assertIn("A desk command: Added a line (in use)", row["text"])
        self.assertIn("+More.", self.texts(**row["open"], title="Change"))
        self.assertFalse([t for t in self.texts(**row["open"]) if t.startswith("[ Restore")])  # it is the one in use
        self.w.save_rules("Other.", "orchestrator", "orchestrator", "Other")
        self.assertIn("Restored", self.press(**row["open"], button="Restore this version"))
        self.assertTrue(self.w.instructions().endswith("More."))
        self.assertEqual(self.texts("build", "instructions.99"), ["That version is no longer in the history."])

    def test_a_desk_of_your_own_from_the_form_to_its_start(self):
        self.assertIn("write something first", self.press("manage", "manage", "Design the desk", purpose="x"))
        self.assertEqual(self.press("manage", "manage", "Design the desk", name="Release desk", purpose="Releases.", icon="tag"), "ok")
        (x,) = self.host.designer.designs
        self.assertEqual(x["form"], {"name": "Release desk", "purpose": "Releases.", "icon": "tag"})
        self.ended()
        self.write(DRAFT)
        key = f"design.{x['n']}"
        self.assertIn(f"{x['title']}: Ready for you", self.texts(title="Manage desks"))
        texts = self.texts("manage", key)
        for part in (DRAFT["about"], *DRAFT["rules"].split("\n"), *DRAFT["roles"][0]["brief"].split("\n")):
            self.assertIn(part, texts)
        self.assertIn("write something first", self.press("manage", key, "Ask for the change"))
        old = next(r["open"] for r in flat(self.view("manage", key)) if r["text"] == "[ Start the desk ]")
        self.assertEqual(self.press("manage", key, "Ask for the change", text="Shorter."), "ok")
        self.assertEqual(x["notes"], ["Shorter."])
        self.write({**DRAFT, "about": "Shorter now."})
        for method in ("design.approve", "design.change", "design.redo", "design.drop"):  # each was for the draft before
            self.assertIn("read it again", by_terminal(self.host, {"method": method, "desk": "manage", **old["params"], "text": "x"})["error"])
        self.assertEqual((x["state"], x["notes"]), ("ready", ["Shorter."]))
        self.assertTrue(all("rev" in r["open"]["params"] for r in flat(self.view("manage", key)) if (r.get("open") or {}).get("act") == "do"))
        self.assertEqual(self.press("manage", key, "Start the desk"), "ok")
        self.assertIn("release", self.host.workers)
        self.assertEqual(self.texts("manage", key), ["That design is gone: it was started or dropped."])
        # a change to it
        self.assertEqual(self.press("release", "desk", "Draft the change", note="A stage for notes."), "ok")
        self.assertEqual(self.host.designer.designs[0]["desk"], "release")
        self.assertEqual(self.press("manage", f"design.{self.host.designer.designs[0]['n']}", "Drop"), "ok")
        self.assertEqual(self.host.designer.designs, [])

    def test_a_draft_the_page_had_to_cut_is_read_and_approved_in_the_terminal(self):
        rules = "\n".join(f"- Rule {i} " + "é" * 100 for i in range(100))
        roles = [{**DRAFT["roles"][0], "name": n, "brief": "é" * 8000} for n in ("work", "review")]
        page = self.ready(rules=rules, roles=roles, setup="é" * 7000 + "\n---\n" + "é" * 900)
        self.assertTrue(page["cut"])
        key = f"design.{page['n']}"
        self.assertEqual(self.texts("manage", key, "The orchestrator's rules"), rules.split("\n"))
        self.do("design.approve", n=page["n"], rev=page["rev"])
        self.assertIn("too long to show whole", self.all()["msg"])  # still so on the page
        self.assertEqual(self.press("manage", key, "Start the desk"), "ok")
        self.assertIn("release", self.host.workers)

    def test_a_desk_is_removed_brought_back_and_started_anew(self):
        self.assertEqual(self.press("build", "desk", "Remove the desk"), "ok")
        self.assertNotIn("build", self.host.registry)
        self.assertEqual(self.texts("build", "desk"), ["This item is not there any more."])
        self.assertIn("gone already", by_terminal(self.host, {"method": "desk.remove", "desk": "build"})["error"])
        self.assertIn("that desk is gone", by_terminal(self.host, {"method": "desk.set", "desk": "build", "enabled": True})["error"])
        self.assertEqual(self.press("manage", "manage", "Bring back the Build desk"), "ok")
        self.assertIn("build", self.host.workers)
        self.assertEqual(self.press("build", "desk", "Remove the desk"), "ok")
        self.assertEqual(self.press("manage", "manage", "Start the Build desk"), "ok")
        self.assertIn("build", self.host.workers)
        self.assertIn("remove the one that is there first", "".join(self.texts("manage", "manage", "Removed")))
        self.assertEqual(len(roster.removed(self.root, self.host.templates)), 1)

    def test_a_desk_renamed_is_the_same_desk_by_another_name(self):
        brief = self.host.provider_call("provider.build.brief", {})
        orch = (self.w.orch.message(), self.w.orch.title(), self.w.cfg["group"])
        self.assertEqual(self.press("build", "desk", "Rename", name=" Ship  shop "), "ok")
        self.assertEqual(self.texts("build", "desk")[0], "Ship shop")
        self.assertEqual((self.host.workers["build"], self.w.orch.message(), self.w.orch.title(), self.w.cfg["group"]), (self.w, *orch))
        self.assertEqual(self.host.provider_call("provider.build.brief", {}), brief)
        self.host.read_definitions(["build"])  # at the next start, and after an update of the plugin
        self.assertEqual(self.host.registry["build"].name, "Ship shop")
        self.assertEqual(self.press("build", "desk", "Remove the desk"), "ok")
        self.assertIn("Ship shop", "".join(self.texts("manage", "manage", "Removed")))
        self.assertEqual(self.press("manage", "manage", "Bring back the Ship shop"), "ok")
        self.assertEqual(self.press("build", "desk", "Rename", name="Build desk"), "ok")
        self.assertFalse(definition.name_path(self.root, "build").exists())  # its own name again

    def test_a_name_that_is_taken_or_none_changes_nothing(self):
        # U+2800 shows nothing, and the name's file is not read with it
        for name, why in (("notes DESK", "Another desk has that name"), ("", "1 to 40"), ("-x", "1 to 40"), ("x" * 41, "1 to 40"), ("Ships\u2800", "1 to 40")):
            with self.subTest(name):
                self.assertIn(why, self.press("build", "desk", "Rename", name=name))
        self.assertEqual(self.host.registry["build"].name, "Build desk")

    def test_each_rename_of_a_page_has_its_own_answer(self):
        for name, by in (("notes desk", "p.n1"), ("Ships", "p.n2")):
            self.host.handle("desk.rename", {"desk": "build", "name": name, "by": by, "origin": "dashboard"})
        self.assertEqual(self.host.front()["desks"]["named"], {"p.n1": "Another desk has that name.", "p.n2": ""})

    def test_a_removed_desk_stays_away_while_another_has_its_name(self):
        self.assertEqual(self.press("build", "desk", "Rename", name="Ships"), "ok")
        self.assertEqual(self.press("build", "desk", "Remove the desk"), "ok")
        self.assertEqual(self.press("notes", "desk", "Rename", name="ships"), "ok")
        self.assertIn("another desk is called Ships now", self.press("manage", "manage", "Bring back the Ships"))
        self.assertNotIn("build", self.host.registry)
        self.assertEqual(self.press("notes", "desk", "Rename", name="Notes desk"), "ok")
        self.assertEqual(self.press("manage", "manage", "Bring back the Ships"), "ok")

    def test_an_agent_s_token_still_does_none_of_it_through_the_page(self):
        before = (dict(self.host.registry), self.w.store.data["paused"])
        for method, p in (("desk.pause", {"paused": True}), ("desk.remove", {}), ("desk.set", {"enabled": False}), ("desk.rename", {"name": "x"}), ("desk.add", {"starters": ["review"]}),
                          ("notify.set", {"on": True}), ("orch.set", {"agent": "pi", "model": "aoe-free"}), ("instructions.restore", {"id": 1}), *((m, {"n": 1}) for m in DESIGN_ACTIONS)):
            self.host.handle(method, {"desk": "build", "origin": "token", **p})
        self.assertEqual((dict(self.host.registry), self.w.store.data["paused"]), before)
        self.assertFalse(self.w.store.data["notify"])
        self.assertEqual(self.w.store.data["orchestrator"], {})

    def test_the_groups_stay_as_the_desk_keeps_them(self):
        for i in range(2):
            self.assertTrue(self.host.provider_call("provider.build.item.put", {"title": f"Item {i}", "stage": "queued", "about": "a", "origin": "b", "now": "c"})["ok"])
        (q,) = [s for s in self.view()["sections"] if s.get("title") == "Queued"]
        self.assertEqual(q["group"], {"name": "queued", "desks": ["build"], "open": False})
        by_terminal(self.host, {"method": "folds.set", "desk": "build", "folded": {"queued": False}})
        (q,) = [s for s in self.view()["sections"] if s.get("title") == "Queued"]
        self.assertTrue(q["group"]["open"])
        self.assertIn("Item 0", self.texts("build", "desk", "Queued"))

    def test_every_icon_can_be_chosen(self):
        sets = [r["open"]["value"] for r in flat(self.view("manage", "manage")) if (r.get("open") or {}).get("act") == "set"]
        self.assertEqual(sets, list(ICONS))


del Designs  # its own tests run in test_designer
