"""The desks themselves in the terminal: a desk's menu and warnings, its instructions, Manage desks and a draft; each row sends what
a click on the page sends."""

import json
from datetime import datetime, timedelta, timezone
from unittest import mock

from desk_core import definition, roster, view
from desk_core.designer import ICONS
from desk_core.times import iso
from desk_core.worker import DESIGN_ACTIONS
from desk_terminal import aoe
from desk_terminal.__main__ import App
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
        self.assertEqual(self.press("build", "desk", "Notifications: off"), "ok")
        self.assertTrue(self.w.store.data["notify"])
        self.assertEqual(self.press("build", "desk", "Notifications: on"), "ok")
        self.assertFalse(self.w.store.data["notify"])
        self.assertEqual(self.press("build", "desk", "Turn off"), "ok")
        self.assertNotIn("build", self.host.workers)
        self.assertIn("The desk is off.", "".join(self.texts("build", "desk")))
        self.assertEqual(self.press("build", "desk", "Turn on"), "ok")
        self.assertIn("build", self.host.workers)

    def test_when_notifications_come_for_all_desks_and_for_one(self):
        self.assertNotIn("[ Every hour ]", self.texts("build", "desk"))  # its switch is off
        self.press("build", "desk", "Notifications: off")
        self.assertEqual(self.press("manage", "manage", "Every hour"), "ok")
        self.assertIn(("When notifications come", "As all desks: every hour"),
                      [(s.get("title"), s.get("note")) for s in self.view("build", "desk")["sections"]])
        self.assertEqual(self.press("build", "desk", "Every 2 hours"), "ok")
        self.assertEqual((self.host.phone.all, self.w.store.data["every"]), (60, 120))
        self.assertEqual(self.press("build", "desk", "As all desks"), "ok")
        self.assertIsNone(self.w.store.data["every"])

    def test_a_desk_being_set_up_shows_its_steps_and_what_the_one_it_is_at_waits_for(self):
        self.w.store.data["instructions"] = None
        st, page = self.w.store.data["orch"], lambda: self.texts("build", "desk", "Set up")
        self.assertIn("✗ The orchestrator didn't start", page())
        self.assertEqual(self.press("build", "desk", "Use that folder", path="src"), "refused: Type the whole path of the folder, such as /home/you/project.")
        self.w.no_projects = None
        ago = lambda s: iso(datetime.now(timezone.utc) - timedelta(seconds=s))
        st.update({"status": "starting", "session": "S", "lastCreate": ago(12), "briefed": False})
        self.assertRegex(page()[1], r"Starting the orchestrator 0:1\d")
        self.assertEqual(page()[-1], "Usually under 30 seconds.")
        st["lastCreate"] = ago(45)
        self.assertEqual(page()[-2:], ["Taking longer than usual.", "Open its session"])
        st["briefed"] = True
        st["took"] = 18
        self.assertEqual((page()[1], page()[-1]), ("✓ Orchestrator started 0:18", "Answer questions"))
        self.w.orch.forget()
        self.w.orch.created(1, "Creating a session", "Error: no such profile: work")
        self.assertEqual(page()[5:8], ["The session could not be created.", "Run aoe logs -n 50 on the computer that runs aoe to see why.",
                                       "The desk tries once more by itself soon."])  # at once
        self.assertNotIn("[ Retry ]", page())
        self.w.store.data["paused"] = ago(1)
        self.assertIn("The desk is paused: it tries once more when you resume it.", page())
        self.assertIn("[ Resume ]", page())
        self.assertEqual(self.texts("build", "desk").count("[ Resume ]"), 1)
        self.w.no_projects = "No registered projects"
        self.assertEqual((self.texts("build", "desk").count("[ Resume ]"), page().count("[ Resume ]")), (1, 1))
        with mock.patch.dict(st, {"session": "S", "briefed": True}):
            self.assertEqual(page()[-2:], ["Answer questions", "[ Resume ]"])
        self.w.no_projects = None
        self.assertEqual(self.host.desk_row("build")["step"], "failed")
        self.w.store.data["paused"] = None
        self.w.orch.created(1, "", "Error: no such profile: work")
        self.assertEqual(page()[-3:], ["[ Retry ]", "[ Copy the log ]", "[ Remove the desk ]"])
        self.assertEqual(self.texts("build", "desk").count("[ Retry ]"), 1)
        copied = next(r["open"]["copy"] for r in flat(self.view("build", "desk")) if r["text"] == "[ Copy the log ]")
        self.assertRegex(copied, r"(?s)^\d\d:\d\d:\d\d orchestrator failed \(create_failed: .*1 in a row\n.*2 in a row$")

    def test_a_desk_with_cards_and_no_instructions_shows_both(self):
        self.w.store.items["w1"] = {"key": "w1", "title": "Fix the login", "state": "open", "sessions": []}
        self.w.store.data["instructions"] = None
        texts = "\n".join(self.texts("build", "desk"))
        self.assertIn("✓ Desk added", texts)
        self.assertIn("Fix the login", texts)

    def test_a_desk_has_the_order_of_its_page(self):
        self.w.store.data["orch"]["session"] = "S"
        self.assertEqual(self.texts("build", "desk", "This desk"), [
            "Orchestrator", "[ Pause ]", "[ Working hours on ]", "Another name (now Build desk)", "[ Rename ]", "[ Notifications: off ]", "Instructions"])
        self.assertEqual([s["title"] for s in self.view("build", "desk")["sections"] if "title" in s][-3:], ["This desk", "Agent", "Model"])
        self.assertEqual(self.texts("build", "desk")[-2:], ["[ Turn off ]", "[ Remove the desk ]"])

    def test_working_hours_edit_shows_weekday_names_and_accepts_them(self):
        self.assertEqual(self.press("build", "desk", "Working hours on"), "ok")
        row = next(r for r in flat(self.view("build", "desk")) if r["text"].startswith("[ Working hours edit"))
        self.assertEqual(row["open"]["defaults"]["days"], "Mon,Tue,Wed,Thu,Fri")
        self.assertEqual(self.press("build", "desk", "Working hours edit", days="Tue,Thu", start="08:00", end="18:00"), "ok")
        self.assertEqual(self.w.store.data["schedule"], {"days": [1, 3], "start": "08:00", "end": "18:00"})

    def test_a_desk_has_no_limit_and_no_view_of_its_own(self):
        methods = {r["open"].get("method") for r in flat(self.view("build", "desk")) if "open" in r} - {None}
        self.assertLessEqual({"desk.pause", "desk.rename", "desk.set"}, methods)
        self.assertFalse({"cap.set", "view.set"} & methods)
        for method, p in (("cap.set", {"n": 5}), ("view.set", {"view": "acp"})):  # an older page or terminal still open
            before = json.dumps(self.w.store.data, sort_keys=True, default=str)
            self.host.handle(method, {"desk": "build", "origin": "dashboard", **p})
            self.assertEqual(json.dumps(self.w.store.data, sort_keys=True, default=str), before)

    def offer(self, **got):
        got = {"agents": [{"id": "claude"}, {"id": "pi"}, {"id": "My agent", "custom": True}], "models": [{"id": "opus", "name": "Opus"}],
               "gone": {}, "reading": False, **got}
        patch = mock.patch.object(self.host.choices, "look", mock.Mock(return_value=got))
        self.addCleanup(patch.stop)
        return patch.start()

    def test_the_orchestrators_agent_and_model_are_chosen_from_aoes_lists(self):
        look = self.offer()
        self.w.settings = {"orchestrator_agent": "omp", "orchestrator_model": "opus"}
        self.assertEqual(self.texts("build", "desk", "Agent"), ["Default: omp", "claude", "pi", "My agent (Custom)", "Other…"])
        self.assertEqual(self.texts("build", "desk", "Model"), ["Default: Opus", "Opus", "Other…"])
        do = next(r["open"] for r in flat(self.view("build", "desk")) if r["text"].startswith("[ Save orchestrator session"))
        self.assertIn("The orchestrator's next session starts with this.", " ".join(do["say"]))  # none runs now
        self.assertEqual(self.press("build", "desk", "Save orchestrator session", agent="pi"), "ok")
        self.assertEqual(self.press("build", "desk", "Save orchestrator session", model="fast"), "ok")  # the saved agent stays
        self.assertEqual(self.w.orch_session_settings(), {"agent": "pi", "model": "fast"})
        self.assertIn("fast (Not in the list)", self.texts("build", "desk", "Model"))
        self.assertIn("fast is not in aoe's list for pi.", "".join(self.texts("build", "desk", "Model")))
        # another agent is picked and not saved: its models are listed, without the saved agent's, which isn't saved with it either
        self.assertEqual(self.texts("build", "desk", "Model", agent="claude"), ["Default: the agent's own", "Opus", "Other…"])
        self.assertEqual(look.call_args.args[0], "claude")
        do = next(r["open"] for r in flat(self.view("build", "desk", agent="claude")) if r["text"].startswith("[ Save orchestrator session"))
        self.assertEqual(do["defaults"], {"agent": "pi", "model": ""})
        self.assertIn("Not changed", self.press("build", "desk", "Save orchestrator session", agent="-x"))
        self.assertEqual(self.press("build", "desk", "Save orchestrator session", agent="", model=""), "ok")
        self.assertEqual(self.w.store.data["orchestrator"], {})

    def test_a_new_desk_s_agent_is_chosen_once_above_start_or_in_the_form_for_one_of_your_own(self):
        look = self.offer()
        self.press("manage", "manage", "Design the desk", name="Release desk", purpose="Releases.", agent="pi", model="opus")
        self.assertEqual(self.host.designer.designs[0]["runs"], {"agent": "pi", "model": "opus"})
        self.host.designer.drop(self.host.designer.designs[0]["n"])
        for did in ("build", "notes"):
            self.press(did, "desk", "Remove the desk")
        app = App({})
        called = mock.patch.object(aoe, "called", lambda name, p: self.host.provider_call(f"provider.{name}", p))
        called.start()
        self.addCleanup(called.stop)

        def titles():
            app.reading, app.open = True, ("manage", "manage")
            app.took(app.open, self.view(), out := aoe.view(*app.open, **app.chosen()), "")
            return [t for s in out["sections"] if (t := s.get("title")) and t != "Removed"]
        self.assertEqual(titles(), ["Agent", "Model", "Or design your own desk"])
        app.folds[("Or design your own desk",)] = True
        self.assertEqual(titles(), ["Or design your own desk", "Agent", "Model", "An icon for it, if you want to choose"])
        app.folds.clear()
        rows = flat(self.view("manage", "manage"))
        app.go(next(r["open"] for r in rows if r["text"] == "pi"))
        titles()
        self.assertEqual(look.call_args.args[0], "pi")  # whose models are listed
        app.go(next(r["open"] for r in rows if r["text"] == "Start"))
        self.assertIn("Agent: pi", [x["text"] for x in app.box.rows])
        self.assertTrue(by_terminal(self.host, app.box.params)["ok"])
        self.assertEqual([w.store.data["orchestrator"] for w in self.host.workers.values()], [{"agent": "pi"}] * 2)

    def test_a_saved_agent_that_is_gone_and_lists_that_can_not_be_read_say_so(self):
        self.w.store.data["orchestrator"] = {"agent": "codex"}
        self.offer(gone={"codex": {"mark": "Not installed", "why": "codex is not installed. Choose another agent."}}, models="reading")
        self.assertEqual(self.texts("build", "desk", "Agent")[:3], ["codex is not installed. Choose another agent.", "Default: claude", "codex (Not installed)"])
        self.assertEqual(self.texts("build", "desk", "Model"), ["Reading the models…", "Default: the agent's own", "Other…"])
        # so does one that is picked, not saved, and gone since
        self.offer(gone={"omp": {"mark": "Not installed", "why": "omp is not installed. Choose another agent."}})
        self.assertIn("omp (Not installed)", self.texts("build", "desk", "Agent", agent="omp"))
        self.offer(agents="failed")
        self.assertEqual(self.texts("build", "desk", "Agent"), ["The list of agents could not be read. It is tried again.", "Default: claude", "codex", "Other…"])

    def test_the_terminal_menu_separates_running_and_pending_orchestrator_settings(self):
        self.offer()
        self.w.settings = {"orchestrator_agent": "omp", "orchestrator_model": "omp-big"}
        self.w.store.data["orchestrator"] = {"agent": "pi", "model": "aoe-free"}
        self.w.store.data["orch"].update({"session": "O1", "settings": {"agent": "omp", "model": "omp-big"}})
        self.assertIn("Now: omp / omp-big. Changes to pi / aoe-free at its next idle moment.", self.texts("build", "desk"))
        save = next(r["open"] for r in flat(self.view("build", "desk")) if r["text"].startswith("[ Save orchestrator session"))
        self.assertEqual((save["defaults"], save["params"]["base"]), ({"agent": "pi", "model": "aoe-free"},) * 2)
        self.assertIn("restarts at its next idle moment", " ".join(save["say"]))
        self.w.store.data["orch"].update({"session": None, "settings": {}})
        self.assertIn("No orchestrator session is running.", self.texts("build", "desk"))

    def test_no_orchestrator_rows_while_the_desk_is_set_up(self):
        self.w.store.data["instructions"] = None
        self.assertTrue(self.w.setting_up())
        self.assertNotIn("orch.set", [r["open"].get("method") for r in flat(self.view("build", "desk")) if "open" in r])
        self.assertNotIn("Save orchestrator session", "".join(self.texts("build", "desk")))

    def test_manage_desks_says_one_status_for_each_desk_and_what_it_is_for(self):
        (rows,) = [s["rows"] for s in self.view("manage", "manage")["sections"] if s.get("title") == "Your desks"]
        self.assertEqual((rows[0]["text"], rows[0]["note"], rows[1]["text"]), ("Build desk", "Idle", self.w.desk.about))
        with mock.patch.object(self.host, "desk_row", lambda did: {"id": did, "need": 2, "state": "busy"}):  # what waits wins
            self.assertEqual(self.view("manage", "manage")["sections"][1]["rows"][0]["note"], "2 need you")

    def test_all_desks_pause_and_resume(self):
        self.assertEqual(self.press("manage", "manage", "Pause all"), "ok")
        self.assertTrue(all(w.paused() for w in self.host.workers.values()))
        self.assertEqual(self.press("manage", "manage", "Resume all"), "ok")
        self.assertFalse(any(w.paused() for w in self.host.workers.values()))

    def test_a_stopped_orchestrator_says_why_and_is_retried(self):
        self.w.orch.st.update(status="blocked", blocked=True, failure={"code": "E1", "reason": "No credit.", "hint": "Top up"})
        self.assertIn("Orchestrator stopped: E1", self.texts())
        self.assertIn("No credit. Fix: Top up.", "".join(self.texts("build", "desk")))
        self.assertEqual(self.texts("build", "desk", "This desk")[0], "[ Retry ]")
        self.assertNotIn("[ Pause ]", self.texts("build", "desk"))  # nothing runs until Retry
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
        self.w.disk = lambda: {"freeGB": 2, "floorGB": 10, "low": True}
        self.w.no_projects = "No registered projects"
        got = [x[0] for x in view.places.warnings(self.w)]
        for i, want in enumerate(("Your text waits.", "Disk low: 2 GB", "No registered projects")):
            self.assertIn(want, got[i])

    def test_an_address_in_a_stalls_line_is_not_shown(self):
        self.w.no_projects = None
        self.w.orch.st.update(session="S", status="starting", briefed=False)
        self.w.store.data["orchStall"] = {"session": "S", "kind": "error", "line": "API Error: 401 open https://login.example/device?code=FAKE", "at": "2026-12-18T10:00:00Z"}
        for instructions in (None, "Test desk rules."):  # its start failed on it, and later: said once
            self.w.store.data["instructions"] = instructions
            shown = json.dumps([self.view("build", "desk"), self.view(), self.w.payload(60000)], ensure_ascii=False)
            self.assertNotIn("login.example", shown)
            self.assertEqual("\n".join(self.texts("build", "desk")).count("API Error: 401 open …"), 1)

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
        self.w.orch.st["log"] = ["12:03:11 orchestrator failed (create_failed: The session could not be created.); 1 in a row"]
        self.assertEqual(self.press("build", "desk", "Remove the desk"), "ok")
        self.assertNotIn("build", self.host.registry)
        self.assertEqual(self.texts("build", "desk"), ["This item is not there any more."])
        self.assertIn("gone already", by_terminal(self.host, {"method": "desk.remove", "desk": "build"})["error"])
        self.assertIn("that desk is gone", by_terminal(self.host, {"method": "desk.set", "desk": "build", "enabled": True})["error"])
        self.assertEqual(self.press("manage", "manage", "Bring back the Build desk"), "ok")
        self.assertIn("build", self.host.workers)
        self.assertEqual(self.host.workers["build"].store.data["orch"]["log"], [])
        self.assertEqual(self.press("build", "desk", "Remove the desk"), "ok")
        self.assertEqual(self.press("manage", "manage", "Add the Build desk"), "ok")
        self.assertIn("build", self.host.workers)
        self.assertIn("remove the one that is there first", "".join(self.texts("manage", "manage", "Removed")))
        self.assertEqual(len(roster.removed(self.root, self.host.templates)), 1)

    def test_the_first_desks_are_ticked_and_started_by_one_button_and_listed_until_one_is_set_up(self):
        for did in ("build", "notes"):
            self.press(did, "desk", "Remove the desk")
        app, tick = App({}), lambda did: {"act": "tick", "desk": "manage", "key": "manage", "id": did}

        def look():
            app.reading, app.open = True, ("manage", "manage")
            app.took(app.open, self.view(), self.view("manage", "manage"), "")
            return "\n".join(app.draw(80, 60))
        self.assertIn("[ Start 2 desks ]", look())
        app.go(tick("notes"))
        self.assertIn("[ ] Notes desk", look())  # and a new look keeps it
        app.go(tick("build"))
        self.assertNotIn("[ Start", look())
        app.go(tick("build"))
        self.assertIn("[ Start the desk ]", look())
        app.go(tick("notes"))
        app.go(next(r["open"] for r in flat(self.view("manage", "manage")) if r["text"] == "Start"))
        self.assertEqual(app.box.params, {"method": "desk.add", "desk": "manage", "starters": ["build", "notes"], "agent": "", "model": ""})
        self.assertTrue(by_terminal(self.host, app.box.params)["ok"])
        for w in self.host.workers.values():
            w.store.data["instructions"] = None
        self.assertEqual(self.texts()[0], "2 desks added")
        card = self.texts(title="Build desk")
        self.assertEqual(card.index("[ Set up Build desk ]"), card.index(self.host.registry["build"].about) + 1)
        build = self.host.workers["build"].store
        self.assertIn(("Build desk", "Didn't start"), [(s.get("title"), s.get("note")) for s in self.view()["sections"]])
        self.assertIn("Its orchestrator didn't start: The desk has no project to start sessions in.", self.texts(title="Build desk"))
        self.host.workers["build"].disk = lambda: {"freeGB": 2, "floorGB": 10, "low": True}
        self.assertIn("Disk low: 2 GB free, no new work sessions", self.texts(title="Build desk"))
        build.data["orch"]["status"] = "waiting"
        self.host.workers["notes"].no_projects = None
        self.host.workers["notes"].store.data["paused"] = iso(datetime.now(timezone.utc))
        self.assertEqual([s["note"] for s in self.view()["sections"] if s.get("note")], ["Its session shows a prompt", "Paused"])
        build.items["w1"] = {"key": "w1", "title": "Fix the login", "state": "open", "sessions": []}
        self.assertIn("Fix the login", "\n".join(self.texts()))
        self.assertNotIn("questions", self.host.desk_row("build"))  # so the page shows its list too
        del build.items["w1"]
        self.host.workers["build"].store.data["instructions"] = self.w.store.data["instructions"]
        self.assertNotIn("2 desks added", self.texts())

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
        before = (list(self.host.registry.items()), self.w.store.data["paused"])
        for method, p in (("desk.pause", {"paused": True}), ("desk.remove", {}), ("desk.set", {"enabled": False}), ("desk.rename", {"name": "x"}), ("desk.move", {"to": "notes"}), ("desk.add", {"starters": ["review"]}),
                          ("notify.set", {"on": True}), ("orch.set", {"agent": "pi", "model": "aoe-free"}), ("instructions.restore", {"id": 1}), *((m, {"n": 1}) for m in DESIGN_ACTIONS)):
            self.host.handle(method, {"desk": "build", "origin": "token", **p})
        self.assertEqual((list(self.host.registry.items()), self.w.store.data["paused"]), before)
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
        sets = [r["open"]["value"] for r in flat(self.view("manage", "manage")) if (r.get("open") or {}).get("name") == "icon"]
        self.assertEqual(sets, list(ICONS))


del Designs  # its own tests run in test_designer
