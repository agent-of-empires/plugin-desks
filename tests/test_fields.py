"""What a command is sent: a field it does not know or a wrong type is refused by name, a refused card.put
changes nothing, a brief that is cut says so, and every call the brief documents works on both live desks."""
import copy
import re

from desk_core import changes, commands, fields
from desk_core.orchestrator import LAZY, brief_part, brief_text
from tests.base import CONTEXT, REPO, Case, ask
from tests.live import BUILD, REVIEW, live

# every field of every command, as the brief documents it, in an order that works on a live desk
Q = [{"header": "Push", "question": "Push it?", "options": [{"label": "Yes", "description": "Now"}, {"label": "No"}],
      "rec": "Yes", "multi": True}]
CALLS = [
    ("brief", {}), ("brief", {"part": "watch"}), ("state", {}), ("state", {"states": ["done"]}), ("state", {"key": "KEY"}), ("state", {"limit": 20}), ("events", {"ack": 0}), ("events", {}),
    ("item.put", {"title": "A job", "repo": REPO, "issue": 7, "pr": 8, "branch": "b", "link": "https://example.com/x", "stage": "plan",
                  "parked": True, "note": "Waits.", **CONTEXT, "now": "n"}),
    ("item.put", {"key": "KEY", "pr": "#12", "parked": False, "origin": {"text": "An issue", "url": "https://example.com/7"}}),
    ("state", {"key": "KEY", "concise": True}),
    ("session.plan", {"key": "KEY", "role": "review", "repo": REPO, "branch": "c", "base": "main", "title": "T", "brief": "Look.",
                      "tool": "claude", "sandbox": True}),
    ("session.plan", {"key": "KEY", "role": "review", "project": "/p", "brief": "Look."}),
    ("session.attach", {"PLAN": True, "session": "N1", "profile": "", "sandbox": True, "tool": "claude"}),
    ("session.attach", {"title": "Taken on", "role": "job", "session": "N2", "sandbox": False, "tool": "claude"}),
    ("card.put", {"key": "KEY", "body": "Push?", "questions": Q, "session": "N1", "media": [{"file": "a.png", "caption": "c",
                  "link": "https://example.com/v"}], "head": "a" * 40, "stage": "pr", "note": "Asks."}),
    ("card.put", {"key": "KEY", "body": "Can you?", "buttons": ["Done", "Can't do it"], "rec": "Done"}),
    ("card.put", {"key": "KEY", "body": "Post?", "buttons": ["Post all", "Hold"], "replies": True, "session": "N1"}),
    ("card.put", {"key": "KEY", "body": "Post?", "buttons": ["Comment", "Hold"], "review": True, "session": "N1"}),
    ("card.put", {"title": "New", "body": "Start?", "buttons": ["Start", "Not now"], **CONTEXT}),
    ("item.update", {"key": "KEY", "card": 1, "text": "Asked."}), ("card.drop", {"key": "KEY", "card": 4}),
    ("view.set", {"order": ["KEY"], "memory": "m"}), ("session.forget", {"session": "N2"}),
    ("session.forget", {"key": "KEY", "session": "N1"}), ("session.forget", {"key": "KEY", "session": "N1"}),  # again, once it is gone
    ("item.end", {"key": "KEY", "as": "done", "why": "Merged."}),
    ("instructions.put", {"text": "It's \"new\".", "why": "w"}),
]


def documented(text, prefix):
    """{command: the field names in the {...} after it} as a brief or a note writes them."""
    out = {}
    for m in re.finditer(rf"\b{prefix}\.([a-z]+(?:\.[a-z]+)?) \{{", text):
        depth, own = 0, ""
        for ch in text[m.end() - 1:]:
            depth += ch in "{["
            own += ch if depth == 1 else ""
            depth -= ch in "}]"
            if not depth:
                break
        names = re.findall(r'(?:[{,]|or) ?"([a-z]+)"\??(?=[,:}]| or)', own)
        out.setdefault(m.group(1), set()).update(n for n in names if n not in ("done", "dropped"))
    return out


class Documented(Case):
    def test_every_field_the_brief_and_the_notes_name_is_taken(self):
        for desk in (BUILD, REVIEW):
            cfg = {**self.w.cfg, "desk_instructions": "Rules.", "profile": ""}
            notes = "\n".join(c["text"] for c in changes.since(1, desk.id)).replace("{P}", desk.prefix).replace("{{", "{").replace("}}", "}")
            parts = [brief_part(cfg, desk, "", name) for name in LAZY]
            for text in (brief_text(cfg, desk, ""), brief_text({**cfg, "desk_instructions": ""}, desk, ""), notes, *parts):
                for cmd, names in documented(text, desk.prefix).items():
                    self.assertLessEqual(names - {"attach"}, set(fields.COMMANDS[cmd]), cmd)
        found = documented(brief_text({**self.w.cfg, "desk_instructions": "Rules."}, BUILD, ""), "build")
        self.assertIn("parked", found["item.put"])  # the reading finds them
        self.assertLessEqual({"key", "body", "questions", "buttons", "replies", "head"}, found["card.put"])
        self.assertEqual(set(fields.COMMANDS), set(commands.CORE))

    def test_every_documented_call_works_on_both_live_desks(self):
        rows = [{"id": s, "title": s, "tool": "claude", "status": "Idle"} for s in ("S1", "S2", "S3", "R1", "orch-1", "N1", "N2")]
        for desk in (BUILD, REVIEW):
            w, run = live(self, desk, rows=rows, settings={f"cap_{desk.id}": 9})
            w.projects = [{"name": "widgets", "path": "/p", "repo": REPO}]
            key = plan = None
            for cmd, p in CALLS:
                p = {k: key if v == "KEY" else [key] if v == ["KEY"] else v for k, v in p.items() if k != "PLAN"}
                if cmd == "session.attach" and "title" not in p:
                    p = {**plan, **p}
                out = run(cmd, **p)
                self.assertTrue(out["ok"], (desk.id, cmd, p, out))
                key = key or (out["key"] if cmd == "item.put" else None)
                plan = out["plan"]["attach"] if cmd == "session.plan" else plan
                if cmd == "session.attach" and p["session"] == "N1":
                    for name, body in (("replies", [{"pr": 12, "body": "b"}]), ("result", {"draft": "d", "inline": [], "head": "a" * 40})):
                        self.write_file(name, body, sid="N1")


class Refused(Case):
    def test_an_unknown_field_and_a_wrong_type_are_named_with_what_it_takes(self):
        self.started()
        before = copy.deepcopy(self.w.store.data)
        for cmd, p, says in (
                ("item.put", {"title": "t", "desc": "x", "PR": 4}, 'no field "desc", "PR"; it takes key, title, repo'),
                ("card.put", {"key": "w1", "body": "b", "button": ["A"]}, 'no field "button"; it takes key, body'),
                ("session.attach", {"key": "w1", "session": "S2", "sandbox": "true"}, '"sandbox" is true or false, not "true"; it takes key, session'),
                ("session.plan", {"key": "w1", "sandbox": 1}, '"sandbox" is true or false, not 1'),
                ("item.end", {"key": "w1", "as": "done", "reason": "x"}, 'no field "reason"; it takes key, as, why'),
                ("item.put", {"key": "w1", "title": 5}, '"title" is a string, not 5'),
                ("item.put", {"key": "w1", "origin": {"text": "t", "link": "l"}}, 'origin: no field "link"; it takes text, url'),
                ("view.set", {"order": ["w1"], "memory": ["x"]}, '"memory" is a string'),
                ("view.set", {"order": [1]}, "order: a list of item keys"),
                ("card.drop", {"key": "w1", "why": "x"}, 'no field "why"; it takes key, card'),
                ("brief", {"memory": "x"}, 'no field "memory"; it takes part'),
                ("state", {"limit": [3]}, '"limit" is a number, not [3]'),
                ("state", {"cursor": 5}, '"cursor" is a string, not 5'),
                ("state", {"key": "w1", "concise": "yes"}, '"concise" is true or false, not "yes"'),
                ("brief", {"part": 5}, '"part" is a string, not 5'),
                ("card.put", {"key": "w1", "body": "b", "questions": [{**ask("H", "q", "a", "b"), "multi": "true"}]},
                 'questions[1]: "multi" is true or false, not "true"; it takes header, question'),
                ("card.put", {"key": "w1", "body": "b", "questions": [ask("H", "q", {"label": "a", "desc": "x"}, "b")]},
                 'questions[1].options[1]: no field "desc"; it takes label, description'),
                ("card.put", {"key": "w1", "body": "b", "buttons": [{"label": "Go", "rec": True}]}, 'buttons[1]: no field "rec"'),
                ("card.put", {"key": "w1", "body": "b", "media": [{"path": "a.png"}]}, 'media[1]: no field "path"; it takes file')):
            out = self.run_(cmd, **p)
            self.assertFalse(out["ok"], (cmd, p))
            self.assertIn(says, out["error"])
            self.assertEqual(self.w.store.data, before, (cmd, p))
        self.assertIn("a JSON object, not [1]", self.w.provider_call("provider.build.state", [1])["error"])
        self.assertTrue(self.w.provider_call("provider.build.state", None)["ok"])

    def test_a_branch_that_git_would_read_as_an_option_is_refused(self):
        for branch, ok in (("build/w1-x", True), ("-x", False), ("--upload-pack=x", False), ("/x", False)):
            self.assertEqual(self.run_("item.put", title="A job", branch=branch).get("ok", False), ok, branch)

    def test_a_refused_card_changes_nothing(self):
        self.started()
        self.run_("card.put", key="w1", body="The plan?", buttons=["Yes"])
        self.write_file("replies", [{"pr": 1, "body": ""}])
        before = copy.deepcopy(self.w.store.data)
        news = {"stage": "merge", "now": "NEW", "note": "New.", "body": "b"}
        for wrong in ({"session": "nope"}, {"replies": True, "review": True, "session": "S1"}, {"replies": True},
                      {"replies": True, "session": "S1"}, {"review": True, "session": "S1", "pr": 3}, {"media": "a.png"},
                      {"pr": "x"}, {"origin": ""}, {"stage": "s" * 41}):
            for item in ({"key": "w1"}, {"title": "Another"}):
                out = self.run_("card.put", **{**news, **item, **wrong})
                self.assertFalse(out["ok"], (item, wrong))
                self.assertEqual(self.w.store.data, before, (item, wrong, out))
        self.assertTrue(self.run_("card.put", key="w1", **news)["ok"])
        self.assertEqual((self.item()["stage"], self.item()["now"], self.item()["card"]["n"]), ("merge", "NEW", 2))


class Named(Case):
    """What a call names beside what it acts on must match it."""

    def test_forget_takes_the_item_and_refuses_the_wrong_one(self):
        self.started()
        self.started(sid="S2", key=self.run_("item.put", title="Another", repo=REPO)["key"])
        for where in ("sessions", "trashed"):
            before = copy.deepcopy(self.w.store.data)
            out = self.run_("session.forget", key="w2", session="S1")
            self.assertIn("S1 is a session of w1, not w2", out["error"], where)
            self.assertEqual(self.w.store.data, before)
            if where == "sessions":
                self.w.gone("S1", "in aoe's trash", trashed=True)
        self.assertTrue(self.run_("session.forget", key="w2", session="S2")["ok"])
        self.assertNotIn("S2", self.w.store.data["sessions"])
        # no longer tracked, as right after a purge: whatever item it names
        for key in ("w2", "w1", "w99"):
            self.assertEqual(self.run_("session.forget", key=key, session="S2")["note"], "the desk did not track it")

    def test_drop_takes_the_open_cards_number_and_refuses_another(self):
        self.work_item()
        for body in ("One?", "Two?"):
            self.run_("card.put", key="w1", body=body)
        before = copy.deepcopy(self.w.store.data)
        self.assertIn("w1's open card is 2, not 1", self.run_("card.drop", key="w1", card=1)["error"])
        self.assertEqual(self.w.store.data, before)
        self.assertTrue(self.run_("card.drop", key="w1", card=2)["ok"])
        self.assertIsNone(self.item()["card"])


class Warned(Case):
    def test_a_brief_that_is_cut_says_so(self):
        self.work_item()
        out = self.run_("session.plan", key="w1", brief="z" * 9000 + "END")
        self.assertIn("cut to its first 8000 characters, 9003 sent", out["warnings"][0])
        self.assertNotIn("warnings", self.run_("session.plan", key="w1", brief="z" * 8000))

    def test_an_attach_to_an_item_says_which_of_its_fields_it_left(self):
        self.started()
        self.listed.append({"id": "S2", "title": "x", "tool": "claude", "status": "Running"})
        out = self.run_("session.attach", key="w1", session="S2", title="Other", about="x")
        self.assertEqual((out["ok"], self.item()["title"]), (True, "Add a thing"))
        self.assertIn("title, about: not used, w1 has its own", out["warnings"][0])
