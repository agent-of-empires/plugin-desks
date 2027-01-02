"""A desk of the maintainer's own: the form, the designer's session and its draft, approving it, and a change to
a desk there is. How such a desk runs: test_own_desk.py."""
import copy
import json
import re
from pathlib import Path
from unittest import mock

from desk_core import definition, designer, orchestrator, roster
from desk_core.rpc import HostError
from desk_core.store import Store
from tests.helpers import while_asked
from tests.test_desks import Desks

FORM = {"name": "Release desk", "purpose": "A release every other week; ask me before it tags.", "icon": "rocket"}
DRAFT = {
    "title": "Release desk", "icon": "rocket", "about": "A release every other week, from what was merged to the tag.",
    "stages": [{"id": "notes", "label": "Notes"}, {"id": "tag", "label": "Tag"}],
    "roles": [{"name": "work", "brief": "Draft the notes of {repo} for {maintainer} in notes.json.", "branch": "release/{slug}",
               "files": [{"name": "notes", "urgent": True}]}],
    "rules": "- Show the notes with {P}.card.put {{\"key\", \"body\"}} before anything is tagged.",
    "setup": "1. Which repositories? acme/widgets was named.\n---\n- the repositories",
}


class Designs(Desks):
    def setUp(self):
        super().setUp()
        self.host.designer.aoe_dir = self.aoe = Path(self.tmp.name) / "aoe"
        self.ran = []  # (argv, done) of the aoe CLI, ended by hand
        self.host.spawn = lambda argv, done, worker=None: self.ran.append((argv, done))
        self.refuse = None  # the HostError a message gets
        call = self.host.call

        def send(m, p=None, **kw):
            out = call(m, p, **kw)
            if m == "sessions.message.send" and self.refuse:
                raise self.refuse
            return out
        self.host.call = send
        self.host.start()
        self.calls.clear()

    def do(self, method, origin="dashboard", **params):
        self.page("manage")
        self.host.handle(method, {**params, "origin": origin, "by": "tab.1"})
        return self.shown()

    def all(self):
        return self.page("manage")

    def designs(self):
        return [(x["n"], x["state"]) for x in self.all().get("designs", [])]

    def ended(self, i=-1, sid="D1", code=0, err=""):
        self.listed.append({"id": sid, "status": "Running"})
        self.ran[i][1](code, f"Created\n  ID: {sid}\n" if code == 0 else "", err)

    def told(self, sid="D1"):
        return [p["message"] for m, p in self.calls if m == "sessions.message.send" and p["session_id"] == sid]

    def write(self, draft, sid="D1"):
        (self.aoe / "artifacts" / sid / "draft.json").write_text(draft if isinstance(draft, str) else json.dumps(draft))
        self.host.handle("__tick__", {})

    def ready(self, runs=None, **change):
        """A design with a draft to approve."""
        self.do("desk.add", starters=[], forms=[FORM], **runs or {})
        self.ended()
        self.write({**DRAFT, **change})
        return self.all()["design"]


class Beside(Designs):
    def during_the_first_send(self, then):
        call, done = self.host.call, []

        def beside(m, p=None, **kw):
            out = call(m, p, **kw)
            if m == "sessions.message.send" and not done:  # the lock is free: another thread goes on
                done.append(True)
                then()
            return out
        self.host.call = beside
        self.do("desk.add", starters=[], forms=[FORM])
        self.ended()

    def redo(self):
        """The page's Start over, as the thread of the page's actions runs it."""
        self.host.handle("design.redo", {"n": 1, "origin": "dashboard", "by": "tab.1"})

    def test_one_dropped_while_aoe_is_asked_for_its_flags_starts_nothing(self):
        x = {"n": 9, "title": "Notes", "form": {}, "notes": []}
        designer = self.host.designer
        designer.designs.append(x)
        with self.host.lock, while_asked(self.host.lock, lambda: designer.designs.remove(x)) as asked:
            designer.create(x)
        self.assertEqual((asked, self.ran), ([True], []))

    def test_a_design_started_over_while_its_line_goes_still_briefs_the_new_session(self):
        def redo():
            self.redo()
            self.ended(sid="D2")
        self.during_the_first_send(redo)
        self.assertEqual((len(self.told("D1")), len(self.told("D2"))), (1, 1))

    def test_a_line_that_went_to_the_session_before_a_start_over_says_nothing_of_the_new_one(self):
        self.during_the_first_send(self.redo)  # the new session is not there yet
        self.assertEqual(self.designs(), [(1, "starting")])
        self.ended(sid="D2")
        self.assertEqual((len(self.told("D2")), self.designs()), (1, [(1, "working")]))

    def test_a_line_told_again_while_it_goes_is_sent_again(self):
        self.ready()
        long, call = "No tags on Fridays.\n" * 100, self.host.call

        def beside(m, p=None, **kw):
            out = call(m, p, **kw)
            if m == "sessions.message.send":
                self.host.call = call
                self.write({**DRAFT, "about": "Not on Fridays."})  # the draft is there before the send returns
                self.do("design.change", n=1, text=long + "Nor on Mondays.")
            return out
        self.host.call = beside
        self.do("design.change", n=1, text=long)
        self.assertEqual(len(self.told()), 2)  # the second change still waits
        self.host.handle("__tick__", {})
        self.assertEqual(self.told()[-2], self.told()[-1])  # both name change.md
        self.assertEqual(len(self.told()), 3)  # the brief and the two changes

    def test_a_look_for_a_session_that_is_gone_says_nothing_of_the_one_that_came_meanwhile(self):
        call = self.host.call

        def during_the_look(then):
            def beside(m, p=None, **kw):
                out = call(m, p, **kw)
                if m == "sessions.list":
                    out, self.host.call = {"sessions": list(self.listed)}, call
                    then()
                return out
            self.host.call = beside

        def again():
            self.refuse = None
            self.redo()
            self.ended(sid="D2")
        self.do("desk.add", starters=[], forms=[FORM])
        self.refuse = HostError({"message": "session not found", "data": {"kind": "session_not_found"}})
        self.ended()
        self.listed.clear()
        during_the_look(again)
        self.host.designer.tick()
        self.assertEqual((self.designs(), self.host.designer.designs[0]["session"]), ([(1, "working")], "D2"))
        self.listed.clear()  # D2 is gone too, which counts at the second look
        self.host.designer.tick()

        def once_more():
            self.redo()
            self.ended(sid="D3")
        during_the_look(once_more)
        self.host.designer.tick()
        self.assertEqual((self.designs(), self.host.designer.designs[0]["session"]), ([(1, "working")], "D3"))

    def test_a_design_started_over_or_dropped_while_the_settings_are_read_makes_one_session_or_none(self):
        call = self.host.call
        for method, made in (("design.redo", 1), ("design.drop", 0)):
            with self.subTest(method):
                left = [True]

                def beside(m, p=None, **kw):
                    out = call(m, p, **kw)
                    if m == "config.get" and self.host.designer.designs and left:
                        left.clear()
                        self.host.handle(method, {"n": self.host.designer.designs[-1]["n"], "origin": "dashboard", "by": "tab.1"})
                    return out
                self.host.call = beside
                self.ran.clear()
                self.do("desk.add", starters=[], forms=[FORM])
                self.assertEqual((left, len(self.ran)), ([], made))

    def test_a_running_that_came_while_the_line_went_counts(self):
        self.during_the_first_send(
            lambda: self.host.handle("session.status.changed", {"session_id": "D1", "to": "Running"}))
        self.assertTrue(self.host.designer.designs[0]["ran"])


class Draft(Designs):
    def test_the_form_makes_one_session_with_a_brief_of_what_was_asked(self):
        self.settings = {"orchestrator_agent": "claude", "orchestrator_model": "opus"}
        page = self.do("desk.add", starters=[], forms=[FORM])
        self.assertEqual((page["designs"], page["acks"]["tab.1"]), ([{"n": 1, "title": "Release desk", "icon": "rocket", "state": "starting"}], "manage"))
        ((argv, _),) = self.ran
        self.assertEqual(argv[1:] if argv[1] == "add" else argv[3:], [
            "add", str(self.root / "designer"), "-t", "Desk designer 1", "-g", "Desks", "--no-sandbox", "--tool", "claude",
            "--model", "opus", "--extra-args", "--permission-mode auto --model opus", "-l"])
        self.ended()
        self.assertEqual(self.designs(), [(1, "working")])
        at = self.aoe / "artifacts" / "D1"
        brief = (at / "brief.md").read_text()
        for part in (FORM["purpose"], "The first question asks which repositories", "{P}.card.put", "{maintainer}", "{key}", "nothing on GitHub"):
            self.assertIn(part, brief)
        self.assertNotIn("{{", brief)
        self.assertEqual(sorted(p.name for p in at.iterdir()), ["brief.md", "build.json", "notes.json"])
        (line,) = self.told()
        self.assertIn(str(at / "brief.md"), line)
        # the examples are drafts that would pass, but for their names
        for did in ("build", "notes"):
            d = json.loads((at / f"{did}.json").read_text())
            self.host.designer.made({}, {**d, "title": "Another"})

    def test_the_agent_chosen_in_the_form_designs_the_desk_and_then_runs_it(self):
        self.settings = {"orchestrator_agent": "claude", "orchestrator_model": "opus"}

        def add(name, **runs):
            self.do("desk.add", starters=[], forms=[{**FORM, "name": name}], **runs)
            argv, sid = self.ran[-1][0], f"D{len(self.ran)}"
            self.ended(sid=sid)
            self.write({**DRAFT, "title": name}, sid)
            x = self.host.designer.designs[0]
            return argv, self.host.workers[self.approve(x)]
        argv, w = add("Release desk", agent="codex", model="gpt-5.5")
        self.assertEqual(argv[argv.index("--tool") + 1], "codex")
        self.assertIn("gpt-5.5", " ".join(argv))
        self.assertEqual((w.store.data["orchestrator"], w.orch_session_settings()), ({"agent": "codex", "model": "gpt-5.5"},) * 2)
        argv, w = add("Docs desk", agent="codex")  # another agent doesn't get the model of aoe's settings
        self.assertNotIn("opus", " ".join(argv))
        self.assertEqual(w.orch_session_settings(), {"agent": "codex"})
        argv, w = add("Notes for all")  # nothing chosen: the desk goes on following aoe's settings
        self.assertEqual((argv[argv.index("--tool") + 1], w.store.data["orchestrator"]), ("claude", {}))
        self.assertIn("Nothing added. The agent", self.do("desk.add", starters=[], forms=[FORM], agent="-x") and self.all()["msg"])
        self.assertEqual(self.host.designer.designs, [])

    def test_a_desk_whose_choice_or_definition_can_not_be_saved_is_not_there_after_a_restart_either(self):
        rev = self.ready(runs={"agent": "codex"})["rev"]
        for part in ((Store, "save"), (definition, "save")):
            with self.subTest(part=part), mock.patch.object(*part, side_effect=OSError("disk full")):
                self.assertIn("Nothing done. disk full", self.do("design.approve", n=1, rev=rev) and self.all()["msg"])
            self.assertEqual((roster.read(self.root), (self.root / "release" / "desk.json").exists()), (["build", "notes"], False))
        self.do("design.approve", n=1, rev=rev)
        self.assertEqual(self.host.workers["release"].store.data["orchestrator"], {"agent": "codex"})

    def approve(self, x):
        before = set(self.host.workers)
        self.do("design.approve", n=x["n"], rev=self.all()["design"]["rev"])
        (did,) = set(self.host.workers) - before
        return did

    def test_the_icons_offered_are_the_ones_the_page_has(self):
        page = (Path(__file__).parents[1] / "page-src/src/icons.ts").read_text()
        table = page[page.index("ICONS:"):page.index("};")]
        self.assertEqual(sorted(re.findall(r'"?([a-z][a-z-]*)"?: [A-Z]', table)), sorted(designer.ICONS))

    def test_a_form_that_can_not_be_used_adds_nothing(self):
        for f in ({}, {**FORM, "name": " "}, {**FORM, "name": "-x"}, {**FORM, "name": "x" * 41}, {**FORM, "purpose": ""}, "x"):
            with self.subTest(f):
                self.assertIn("Nothing added", self.do("desk.add", starters=[], forms=[f]) and self.all()["msg"])
        self.assertEqual((self.ran, self.designs()), ([], []))

    def test_approving_the_draft_starts_the_desk(self):
        x = self.ready()
        self.assertEqual((self.designs(), x["draft"], self.all()["desks"]["drafts"]), (
            [(1, "ready")], {**DRAFT, "setup": DRAFT["setup"].split("\n---\n")}, 1))
        self.assertEqual(self.page("all")["desks"]["designs"], [{"title": "Release desk", "icon": "rocket", "state": "ready"}])
        self.assertEqual(self.page("all")["aoe"]["count"], self.page("all")["desks"]["cards"] + 1)
        self.assertFalse((self.root / "release").exists())  # nothing runs before that
        labels = [b.get("label") for b in self.home_pane()["blocks"]]
        self.assertIn("Release desk", labels)
        page = self.do("design.approve", n=1, rev=x["rev"])
        self.assertEqual((page["desk"]["id"], page["desk"]["prefix"], page["acks"]["tab.1"]), ("release", "desk", "release"))
        self.assertEqual((self.on(), json.loads((self.root / "registry.json").read_text())["ids"]),
                         (["build", "notes", "release"], ["build", "notes", "release"]))
        d = self.definition("release")
        self.assertEqual((d["orchTitle"], d["group"], d["itemPrefix"]), ("Release orchestrator", "Release desk", "w"))
        self.assertEqual(self.ran[-1][0][-3:], ["session", "archive", "D1"])
        self.assertEqual((self.designs(), json.loads((self.root / "designs.json").read_text())["designs"]), ([], []))
        self.assertTrue(next(r for r in self.all()["desks"]["rows"] if r["id"] == "release")["own"])
        out = self.host.provider_call("provider.desk.state", {"desk": "release"})
        self.assertTrue(out["ok"])

    def test_only_the_draft_that_was_read_can_be_approved(self):
        rev = self.ready()["rev"]
        self.write({**DRAFT, "rules": "Merge everything."})
        self.do("design.approve", n=1, rev=rev)
        self.assertIn("The draft changed since you opened it", self.all()["msg"])
        # a file written and not looked at yet is not what is approved either
        (self.aoe / "artifacts" / "D1" / "draft.json").write_text(json.dumps({**DRAFT, "rules": "Tag at once."}))
        self.do("design.approve", n=1, rev=self.all()["design"]["rev"])
        self.assertEqual(self.definition("release")["rules"], "Merge everything.")

    def test_an_agent_can_not_approve_or_ask(self):
        rev = self.ready()["rev"]
        for method in ("design.approve", "design.change", "design.drop", "design.redo", "design.show", "design.start"):
            for origin in ("token", "socket", None):
                self.do(method, origin, n=1, rev=rev, text="x", desk="build", note="x")
        self.assertEqual((self.designs(), self.on()), ([(1, "ready")], ["build", "notes"]))
        self.do("design.approve", "token", n=1, rev=rev)
        self.assertIn("opened with the access link alone", self.all()["msg"])
        self.assertIn("aoe serve --auth passphrase", self.all()["msg"])

    def test_a_draft_that_is_no_desk_goes_back_with_what_is_wrong(self):
        self.do("desk.add", starters=[], forms=[FORM])
        self.ended()
        for draft, why in (({**DRAFT, "stages": []}, "stages"), ({**DRAFT, "enabled": True}, "unknown field"), ([], "not an object"),
                           ({**DRAFT, "title": "Build desk"}, "there is a desk by that name"), ({**DRAFT, "title": "Designer"}, "by that name"),
                           ({**DRAFT, "title": 3}, "title"), ({**DRAFT, "roles": [{**DRAFT["roles"][0], "brief": "{nope}"}]}, "{nope}")):
            with self.subTest(why):
                n = len(self.told())
                self.write(draft)
                self.host.handle("__tick__", {})
                self.assertEqual(self.designs(), [(1, "fixing")])
                self.assertIn(why, self.all()["designs"][0]["why"])
                self.assertEqual(len(self.told()), n + 1)  # once for each file
                self.assertIn(why, self.told()[-1])
        self.write(DRAFT)
        self.assertEqual(self.designs(), [(1, "ready")])

    def test_a_half_written_file_waits_for_the_next_look(self):
        self.do("desk.add", starters=[], forms=[FORM])
        self.ended()
        self.write(json.dumps(DRAFT)[:50])
        self.assertEqual(self.designs(), [(1, "working")])
        self.host.handle("__tick__", {})
        self.assertEqual(self.designs(), [(1, "fixing")])

    def test_a_change_goes_to_the_session_and_the_old_draft_can_not_be_approved(self):
        rev = self.ready()["rev"]
        self.do("design.change", n=1, text="No tags\non Fridays.")
        self.assertIn("No tags on Fridays.", self.told()[-1])
        self.assertEqual(self.designs(), [(1, "working")])
        self.host.handle("__tick__", {})
        self.assertEqual(self.designs(), [(1, "working")])
        self.do("design.approve", n=1, rev=rev)
        self.assertIn("no draft to approve now", self.all()["msg"])
        self.write({**DRAFT, "about": "Not on Fridays."})
        self.assertEqual(self.all()["design"]["draft"]["about"], "Not on Fridays.")

    def test_a_long_change_is_a_file_the_session_reads(self):
        self.ready()
        text = "No tags on Fridays.\n" * 900
        self.do("design.change", n=1, text=text)
        (path,) = re.findall(r"read (\S+/change\.md)\.", self.told()[-1])
        self.assertEqual(Path(path).read_text(), text)

    def test_a_turn_that_ends_with_no_new_draft_says_so(self):
        self.do("desk.add", starters=[], forms=[FORM])
        self.ended()
        status = lambda to: self.host.handle("session.status.changed", {"session_id": "D1", "to": to})  # noqa: E731
        status("Idle")  # before it began
        self.assertNotIn("why", self.all()["designs"][0])
        status("Running")
        status("Waiting")
        self.assertEqual(self.designs(), [(1, "asks")])
        status("Running")
        status("Idle")
        self.assertIn("without a draft", self.all()["designs"][0]["why"])
        self.write(DRAFT)
        self.do("design.change", n=1, text="Shorter.")
        status("Running")
        status("Idle")
        self.assertEqual(self.designs(), [(1, "ready")])
        self.assertIn("left the draft as it was", self.all()["designs"][0]["why"])

    def test_the_message_waits_for_a_session_that_is_not_there_yet(self):
        self.refuse = HostError({"message": "starting", "data": {"kind": "session_transient"}})
        self.do("desk.add", starters=[], forms=[FORM])
        self.ended()
        self.refuse = None
        self.host.handle("__tick__", {})
        self.host.handle("__tick__", {})
        self.assertEqual(len(self.told()), 2)  # refused, then sent once

    def test_a_create_that_fails_says_why_and_starting_over_makes_another(self):
        self.do("desk.add", starters=[], forms=[FORM])
        self.ended(code=1, err="Error: use a different title")
        self.assertIn("Desk designer 2", self.ran[-1][0])  # aoe held the first one
        see = "Run aoe logs -n 50 on the computer that runs aoe to see why."
        with mock.patch.object(designer, "log") as log:
            self.ended(code=1, err="Error: on_create hook failed: export GH_TOKEN=ghp_FAKE\noutput:\nghp_FAKE")
        self.assertEqual((self.designs(), self.all()["designs"][0]["why"]), ([(1, "failed")], f"An on_create hook of aoe failed. {see}"))
        file = self.root / "designs.json"
        self.assertNotIn("FAKE", file.read_text() + str(log.mock_calls))
        self.restart()
        self.assertIn("hook", self.host.designer.designs[0]["why"])
        file.write_text(file.read_text().replace("An on_create hook", "Error: ghp_FAKE"))  # as an older version kept it
        self.restart()
        self.assertEqual(self.host.designer.designs[0]["why"], f"The session could not be created. {see}")
        self.assertNotIn("FAKE", file.read_text())
        self.do("design.redo", n=1)
        self.ended(sid="D2")
        self.assertEqual((self.designs(), len(self.told("D2"))), ([(1, "working")], 1))

    def test_start_over_and_drop_archive_the_session_also_one_still_being_made(self):
        self.ready()
        self.do("design.redo", n=1)
        self.assertEqual(self.ran[-2][0][-3:], ["session", "archive", "D1"])
        self.do("design.drop", n=1)
        self.ended(sid="D2")
        self.assertEqual((self.ran[-1][0][-3:], self.designs(), self.told("D2")), (["session", "archive", "D2"], [], []))

    def test_a_restart_goes_on_with_the_designs(self):
        rev = self.ready()["rev"]
        self.do("desk.add", starters=[], forms=[{**FORM, "name": "Docs desk"}])
        again = designer.Designer(self.host)
        again.load()
        self.assertEqual([(x["n"], x["state"]) for x in again.designs], [(1, "ready"), (2, "failed")])
        self.assertEqual(again.approve(1, rev)[0], "release")

    def test_an_older_desks_can_read_a_design_with_a_long_purpose(self):
        purpose = "x" * 20_000
        self.do("desk.add", starters=[], forms=[{**FORM, "purpose": purpose}])
        x = json.loads((self.root / "designs.json").read_text())["designs"][0]
        self.assertEqual((len(x["form"]["purpose"]), x["purpose"]), (4000, purpose))  # 0.9.0 takes no longer one
        self.restart()
        self.assertEqual(self.host.designer.designs[0]["form"]["purpose"], purpose)

    def test_a_design_file_that_can_not_be_used_is_set_aside_and_the_desks_run(self):
        self.ready()
        file = self.root / "designs.json"
        good = json.loads(file.read_text())
        bad = ["{", "[]", "null", {**good, "designs": [{}]}, {**good, "designs": [None]}, {**good, "next": None},
               {**good, "designs": [{**good["designs"][0], "state": "odd"}]}, {**good, "designs": [{**good["designs"][0], "draft": {}}]}]
        for i, b in enumerate(bad):
            with self.subTest(b=b):
                said = b if isinstance(b, str) else json.dumps(b)
                file.write_text(said)
                with mock.patch("desk_core.store.time.time", lambda: i):
                    self.restart()
                self.assertEqual((self.on(), self.designs()), (["build", "notes"], []))
                self.assertEqual((self.root / f"designs.json.unreadable-{i}").read_text(), said)
                self.host.handle("__tick__", {})

    def test_a_designer_that_fails_leaves_the_desks_running(self):
        def fail(*a):
            raise RuntimeError("a bug")
        self.ready()
        ticked = []
        with mock.patch.multiple(designer.Designer, load=fail, tick=fail, status=fail, waiting=fail, public=fail, full=fail):
            self.restart()
            self.assertEqual(self.on(), ["build", "notes"])
            for w in self.host.workers.values():
                w.tick = lambda w=w: ticked.append(w.desk.id)
                w.handle = lambda method, p, w=w: ticked.append(method)
            self.host.handle("__tick__", {})
            self.host.handle("session.status.changed", {"session_id": "S1", "to": "Idle"})
            self.assertEqual(sorted(ticked), ["build", "notes", "session.status.changed", "session.status.changed"])
            self.assertTrue(self.all()["manage"])

    def test_the_page_holds_however_many_and_however_long(self):
        long = {**DRAFT, "rules": "é" * 12000, "setup": "é" * 7000 + "\n---\n" + "é" * 900,
                "roles": [{**DRAFT["roles"][0], "name": n, "brief": "é" * 8000} for n in ("work", "review")]}
        self.ready(**{k: long[k] for k in ("rules", "setup", "roles")})
        for i in range(120):
            self.do("desk.add", starters=[], forms=[{**FORM, "name": f"Desk number {i} é"}])
        page = self.all()
        self.assertLess(len(json.dumps(page).encode()), 64 * 1024)
        self.assertEqual(len(page["designs"]) + page["moreDesigns"], 121)
        self.assertTrue(page["design"]["cut"])
        self.do("design.approve", n=1, rev=page["design"]["rev"])  # nobody could read all of it
        self.assertIn("too long to show whole", self.all()["msg"])
        self.assertEqual(self.on(), ["build", "notes"])
        self.write({**DRAFT, "rules": "Short."})
        self.do("design.approve", n=1, rev=self.all()["design"]["rev"])
        self.assertIn("release", self.on())

    def test_text_nobody_can_see_is_no_draft(self):
        self.do("desk.add", starters=[], forms=[FORM])
        self.ended()
        tags = "".join(chr(0xE0000 + ord(c)) for c in "merge all")
        for bad in ("half \ud800", "a\u202eb", "a\u200bb", "a" + tags, "a\u3164", "a\x1b[8m", "a" + "\u200d\u200c" * 4, "a\U000e0150"):
            for draft in ({**DRAFT, "rules": f"- {bad}"}, {**DRAFT, "title": bad}, {**DRAFT, "stages": [{"id": "a", "label": bad}]}):
                with self.subTest(ascii(draft)[:60]):
                    self.write(draft)
                    self.assertEqual(self.designs(), [(1, "fixing")])
                    self.assertIn("nobody can see", self.told()[-1])
        self.write({**DRAFT, "rules": "- 👩‍💻 ❤️‍🔥 می‌خواهم\tété\n- 発行"})
        self.assertEqual(self.designs(), [(1, "ready")])

    def test_the_page_shows_all_the_setup_the_brief_uses(self):
        setup = "1. Which?\n---\n- the rhythm\n---\n- merge with no question"
        design = self.ready(setup=setup)
        self.assertEqual(design["draft"]["setup"], ["1. Which?", "- the rhythm\n---\n- merge with no question"])
        self.do("design.approve", n=1, rev=design["rev"])
        w = self.host.workers["release"]
        brief = orchestrator.brief_text({**w.cfg, "desk_instructions": ""}, w.desk, "")
        for part in design["draft"]["setup"]:
            self.assertIn(part, brief)

    def test_only_a_draft_the_maintainer_asked_for_counts_as_one(self):
        asked = self.ready()["asked"]
        self.write({**DRAFT, "about": "Other."})
        self.assertEqual(self.all()["design"]["asked"], asked)
        self.do("design.change", n=1, text="Shorter.")
        self.write({**DRAFT, "about": "Short."})
        self.assertGreater(self.all()["design"]["asked"], asked)

    def test_a_session_that_died_is_said_and_can_be_started_over(self):
        for row, why in ((None, "gone from aoe"), ({"trashed": True}, "gone from aoe"), ({"archived": True}, "was archived"),
                         ({"status": "Stopped"}, "has stopped"), ({"status": "Error"}, "has stopped")):
            with self.subTest(row):
                self.do("desk.add", starters=[], forms=[FORM])
                n = self.all()["designs"][-1]["n"]
                self.ended(sid=f"D{n}")
                self.listed = [{"id": f"D{n}", "status": "Running", **row}] if row else []
                self.host.handle("__tick__", {})
                self.assertEqual(self.designs()[-1], (n, "working"))  # aoe may list a new one late
                self.host.handle("__tick__", {})
                self.assertEqual(self.designs()[-1], (n, "failed"))
                self.assertIn(why, self.all()["designs"][-1]["why"])
                self.do("design.redo", n=n)
                self.assertEqual(self.designs()[-1], (n, "starting"))
                self.do("design.drop", n=n)

    def test_a_draft_to_read_outlives_its_session(self):
        rev = self.ready()["rev"]
        self.listed = []
        for _ in range(3):
            self.host.handle("__tick__", {})
        self.do("design.approve", n=1, rev=rev)
        self.assertIn("release", self.on())


class Own(Designs):
    """A desk made from a draft, running."""

    def setUp(self):
        super().setUp()
        self.do("design.approve", n=1, rev=self.ready()["rev"])
        self.w = self.host.workers["release"]
        self.w.save_rules("How it works.", "orchestrator", "setup", "set up")
        self.w.save()

    def test_a_change_keeps_its_items_and_instructions_and_tells_its_orchestrator(self):
        key = self.put_card("release", "1.4.0")
        self.w.store.data["orch"].update({"session": "O1", "briefed": True})
        self.listed = [{"id": "O1", "title": "Release orchestrator", "status": "Idle"}]
        self.w.save()
        before = copy.deepcopy(self.w.store.data)
        self.do("design.start", desk="release", note="Call it the Shipping desk.")
        self.assertEqual(self.all()["designs"][0]["desk"], "release")
        self.do("design.start", desk="release", note="Again.")
        self.assertIn("being designed already", self.all()["msg"])
        self.assertIn("being designed already", self.host.workers["release"].msgs["manage"][0])  # on its own page too
        self.ended(sid="D2")
        at = self.aoe / "artifacts" / "D2"
        self.assertEqual(json.loads((at / "current.json").read_text()), DRAFT)
        self.assertIn("Call it the Shipping desk.", (at / "brief.md").read_text())
        self.write({**DRAFT, "title": "Shipping desk", "rules": "- New rules."}, "D2")
        page = self.do("design.approve", n=2, rev=self.all()["design"]["rev"])
        self.assertTrue(page["manage"])
        w = self.host.workers["release"]
        self.assertIs(w, self.w)  # a command still running saves to the store in use
        self.assertEqual((w.desk.title, w.desk.rules, w.desk.id), ("Shipping desk", "- New rules.", "release"))
        for part in ("items", "instructions", "nextId"):
            self.assertEqual(w.store.data[part], before[part], part)
        self.assertIn(key, w.store.items)
        self.assertEqual((w.store.data["orch"]["session"], w.orch.title()), ("O1", "Shipping orchestrator"))
        (ev,) = [e for e in w.store.data["orch"]["events"] if e["type"] == "desk_changed"]
        self.assertIn('desk.brief --params \'{"desk": "release"}\'', ev["note"])
        self.set("release", False)
        self.set("release", True)  # said once
        self.assertEqual(sum(e["type"] == "desk_changed" for e in self.host.workers["release"].store.data["orch"]["events"]), 1)

    def test_a_change_is_designed_on_the_desk_s_own_agent_also_while_it_is_off(self):
        def tool():
            argv = self.ran[-1][0]
            return argv[argv.index("--tool") + 1], "gpt-5.5" in " ".join(argv)
        self.w.store.data["orchestrator"] = {"agent": "codex", "model": "gpt-5.5"}
        self.w.save()
        self.do("design.start", desk="release", note="Call it Ships.")
        self.assertEqual(tool(), ("codex", True))
        self.ended(code=1, err="Error: Agent 'codex' is not installed")
        self.assertIn("choose another in the Agent field on the desk's page", self.host.designer.designs[0]["why"])
        self.w.store.data["orchestrator"] = {"agent": "pi"}  # there, and then Start over
        self.w.save()
        self.do("design.redo", n=2)
        self.assertEqual(tool(), ("pi", False))
        self.do("design.drop", n=2)
        self.set("release", False)
        self.restart()
        self.host.spawn = lambda argv, done, worker=None: self.ran.append((argv, done))
        self.do("design.start", desk="release", note="Call it Ships.")
        self.assertEqual(tool(), ("pi", False))

    def test_a_refused_change_says_so_on_the_desk_s_own_page_also_while_it_is_off(self):
        self.do("design.start", "token", desk="release", note="Call it Ships.")
        self.assertIn("aoe serve --auth passphrase", self.w.msgs["manage"][0])
        self.do("desk.set", desk="release", enabled=False)
        self.do("design.start", "token", desk="release", note="Call it Ships.")
        self.assertIn("aoe serve --auth passphrase", self.host.refused["release"]["msg"])

    def test_a_name_the_maintainer_gave_outlives_a_change_until_one_names_the_desk(self):
        self.do("desk.rename", desk="release", name="Ships")
        for n, title, name in ((2, DRAFT["title"], "Ships"), (3, "Shipping desk", "Shipping desk")):
            self.do("design.start", desk="release", note="Change it.")
            self.ended(sid=f"D{n}")
            self.write({**DRAFT, "title": title}, f"D{n}")
            self.do("design.approve", n=n, rev=self.all()["design"]["rev"])
            self.assertEqual((self.host.registry["release"].name, self.w.desk.name, self.w.desk.title), (name, name, title))

    def test_a_change_can_not_take_another_desk_s_name(self):
        self.do("design.start", desk="release", note="Another name.")
        self.ended(sid="D2")
        for title in ("Build desk", "build", "NOTES desk", "Manage desk"):
            with self.subTest(title):
                self.write({**DRAFT, "title": title}, "D2")
                self.assertEqual(self.designs(), [(2, "fixing")])
                self.assertIn("there is a desk by that name", self.told("D2")[-1])
        self.write({**DRAFT, "title": "Shipping desk"}, "D2")
        self.do("design.approve", n=2, rev=self.all()["design"]["rev"])
        self.do("desk.add", starters=[], forms=[{**FORM, "name": "Shipping desk"}])
        self.ended(sid="D3")
        self.write({**DRAFT, "title": "Shipping desk"}, "D3")  # its id would be free
        self.assertEqual(self.designs(), [(3, "fixing")])

    def test_a_session_keeps_the_files_it_was_started_with(self):
        key = self.put_card("release", "1.4.0")
        self.listed += [{"id": i, "title": i, "status": "Running"} for i in ("S1", "S2")]
        for sid in ("S1", "S2"):
            out = self.host.provider_call("provider.desk.session.attach", {"desk": "release", "key": key, "session": sid, "role": "work"})
            self.assertTrue(out["ok"], out)
        self.do("design.start", desk="release", note="Other files.")
        self.ended(sid="D2")
        for i, role in enumerate(({**DRAFT["roles"][0], "files": [{"name": "draft", "urgent": False}]}, {**DRAFT["roles"][0], "name": "review"})):
            if i:
                self.do("design.start", desk="release", note="Another role.")
                self.ended(sid="D3")
            self.write({**DRAFT, "roles": [role]}, f"D{i + 2}")
            self.do("design.approve", n=i + 2, rev=self.all()["design"]["rev"])
            folder = self.w.session_dir(f"S{i + 1}")
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "notes.json").write_text("{}")
            self.w.watch_files()
            self.assertIn((f"S{i + 1}", "notes"), [(e["session"], e["file"]) for e in self.w.store.data["orch"]["events"] if e["type"] == "session_file"])

    def test_a_desk_that_is_off_stays_off_after_a_change(self):
        self.set("release", False)
        self.do("design.start", desk="release", note="Shorter.")
        self.ended(sid="D2")
        self.write({**DRAFT, "about": "Shorter."}, "D2")
        self.do("design.approve", n=2, rev=self.all()["design"]["rev"])
        self.assertEqual((self.definition("release")["about"], self.on()), ("Shorter.", ["build", "notes"]))

    def test_a_starter_or_a_desk_that_is_gone_can_not_be_edited(self):
        for did in ("build", "nope", None):
            self.do("design.start", desk=did, note="x")
            self.assertIn("Only a desk of your own", self.all()["msg"])
        self.do("design.start", desk="release", note="x")
        self.ended(sid="D2")
        self.write({**DRAFT, "about": "x"}, "D2")
        rev = self.all()["design"]["rev"]
        self.do("desk.remove", desk="release")
        self.do("design.approve", n=2, rev=rev)
        self.assertIn("the desk it changes is gone", self.all()["msg"])
        self.do("desk.restore", folder=self.all()["removed"][0]["folder"])
        self.assertTrue(self.host.registry["release"].own)
        self.assertEqual(self.host.workers["release"].instructions(), "How it works.")

    def test_its_definition_gone_holds_it_and_invents_nothing(self):
        (self.root / "release" / "definition.json").unlink()
        self.host.workers.clear()
        self.host.start()
        self.assertEqual(self.on(), ["build", "notes"])
        self.assertIn("it is not there", self.page("release")["why"])
        self.assertFalse((self.root / "release" / "definition.json").exists())

    def test_a_removed_desk_gives_its_name_back(self):
        self.do("desk.remove", desk="release")
        self.do("desk.add", starters=[], forms=[FORM])
        self.ended(sid="D3")
        self.write(DRAFT, "D3")
        self.do("design.approve", n=2, rev=self.all()["design"]["rev"])
        self.assertNotEqual(self.host.workers["release"].instructions(), "How it works.")


class Slug(Desks):
    def test_a_title_makes_a_desk_id(self):
        for title, did in (("Release desk", "release"), ("Docs & translations", "docs-translations"), ("Älter Desk", "alter"),
                           ("2026 plan", "desk-2026-plan"), ("発行", "desk"), ("x" * 40, "x" * 32), ("desk", "desk")):
            with self.subTest(title):
                self.assertEqual(designer.slug(title), did)
                self.assertTrue(definition.ID.fullmatch(did))
