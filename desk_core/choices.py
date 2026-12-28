"""What can be chosen in a desk's settings: the agents aoe can start here, and their models. aoe is asked while the lists are open, so
no name of an agent or a model stands in this plugin."""
import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from . import config
from .rpc import log
from .sandbox_disk import Unknown, run

FRESH = 60  # seconds a list counts
PROBED = 60 * 60  # and what an agent itself said of its models: asking it starts it once, without a prompt
SILENT = 3 * 60  # and that it named none or could not be asked: it may have started all the same, so nothing asks sooner
RETRY = 10  # seconds until what failed is asked again by itself
LINE = re.compile(r"^\s+([✓✗]) (\S+)\s+(.*)$")
READING, FAILED, LATER, UNASKED = "reading", "failed", "later", "unasked"  # in place of a list
TRY = "Choose another agent if the orchestrator doesn't start."
GONE = {"Not installed": "{} is not installed. Choose another agent.", "Not in the list": "{} is not in aoe's list. " + TRY,
        "No structured view": "{} has no structured view. " + TRY}  # the mark of an agent in use that is not offered -> its sentence


def parse(out):
    """`aoe agents`, which has no JSON: [(name, installed, deprecated)], without the Desks' own program."""
    rows = []
    for x in re.sub(r"\x1b\[[0-9;]*m", "", out).splitlines():
        if m := LINE.match(x):
            rows.append([m[2], m[1] == "✓", False, m[3]])
        elif rows and "deprecated since" in x:
            rows[-1][2] = True
    if not rows:
        raise Unknown("`aoe agents` listed nothing that could be read")
    return [(name, on, old) for name, on, old, rest in rows if config.PLUGIN_ID not in rest]


class Choices:
    def __init__(self, aoe, call):
        self.aoe, self.call = aoe, call  # the aoe CLI's path; a request to aoe
        self.lock = threading.Lock()
        self.kept = {}  # what -> (what was read last, why the last reading failed, when)
        self.running = {}  # what -> an Event while it is read

    def look(self, agent, named=(), profile="", acp=False, probe=False, again=False, wait=0):
        """{agents, models, gone, reading}. agents: [{id, custom?, deprecated?}]; models: `agent`'s [{id, name}], or None while nothing
        is known of them; or "reading", "failed", "later": aoe learns them when the agent first runs in the structured view; or
        "unasked": the probe failed. gone: of `named`, those that are not offered: {name: {mark, why}}. probe: ask the agent itself
        for its models, when that is long ago. again: read a list that failed at once; no agent is started sooner for it. wait: how many seconds to wait for it all."""
        until, about = time.monotonic() + wait, ("agents", profile)
        runs = [self.start(about, lambda: self.read_agents(profile), FRESH, again),
                self.start("models", lambda: self.call("acp.capabilities.get"), FRESH, again)]
        for x in filter(None, runs):
            x.wait(max(0, until - time.monotonic()))
        agents, offered = self.last(about), self.last("models")
        known = agents if isinstance(agents, dict) else {}
        models = offered
        if isinstance(offered, dict):
            row = self.row(offered, agent, known)
            if row and probe and agent not in known.get("missing", ()):
                about = ("probe", row["id"])
                runs.append(self.start(about, lambda: self.probe(row["id"]), PROBED if self.last(about) is True else SILENT, retry=SILENT))
                if runs[-1]:
                    runs[-1].wait(max(0, until - time.monotonic()))
                row = self.row(self.last("models"), agent, known)
            models = [{"id": m["id"], "name": m.get("display_name") or m["id"]} for m in (row or {}).get("models") or []
                      if m["id"] != "default" and config.orch_value_ok("model", m["id"])]
            if not models and row and row.get("catalog_status") == "undiscovered":
                models = READING if runs[-1] and not runs[-1].is_set() else None if not probe else UNASKED if self.last(about) == FAILED else LATER
        marks = {}
        if known:
            ids = {x["id"] for x in offered["agents"]} if acp and isinstance(offered, dict) else None  # which have a structured view
            agents = [{"id": x, **marks} for x, marks in known["agents"].items() if ids is None or x in ids or known["base"].get(x) in ids]
            on = {x["id"] for x in agents}
            marks = {x: "No structured view" if x in known["agents"] else "Not installed" if x in known["missing"] else "Not in the list"
                     for x in named if x and x not in on}
        gone = {x: {"mark": mark, "why": GONE[mark].format(x)} for x, mark in marks.items()}
        return {"agents": agents, "models": models, "gone": gone, "reading": any(x and not x.is_set() for x in runs)}

    def row(self, offered, agent, known):
        """aoe's entry with the agent's models: a custom agent has those of the one it starts, until it has run itself."""
        rows = {x["id"]: x for x in offered.get("agents") or []}
        own = rows.get(agent)
        return own if own and own.get("models") else rows.get((known.get("base") or {}).get(agent)) or own

    def probe(self, agent):
        got = self.call("acp.capabilities.probe", {"agent_id": agent})
        with self.lock:
            self.kept["models"] = got, "", time.monotonic()
        return any(x["id"] == agent and x.get("catalog_status") != "undiscovered" for x in got.get("agents") or [])

    def read_agents(self, profile):
        """{agents: {name: its marks}, missing: the ones not installed, base: {a custom agent: the one it starts}}. aoe 1.31 gives
        the custom agents of its global config whatever -p says: one that only the profile has is typed."""
        cli = [self.aoe(), *(["-p", profile] if profile else [])]
        with ThreadPoolExecutor(3) as pool:
            listed = pool.submit(run, [*cli, "agents"])
            custom, detect = pool.map(lambda key: self.setting(cli, key), ("session.custom_agents", "session.agent_detect_as"))
            code, out, err = listed.result()
        if code:
            raise Unknown(f"aoe agents: {err.strip()[:200] or f'exit {code}'}")
        rows = parse(out)
        custom = {k: v for k, v in custom.items() if isinstance(v, str) and v.strip() and config.orch_value_ok("agent", k)}
        agents = {**{x: {"deprecated": True} if old else {} for x, on, old in rows if on}, **{k: {"custom": True} for k in custom}}
        return {"agents": agents, "missing": [x for x, on, _ in rows if not on and x not in custom],
                "base": {k: detect.get(k) or os.path.basename(v.split()[0]) for k, v in custom.items()}}

    @staticmethod
    def setting(cli, key):
        code, out, err = run([*cli, "settings", "explain", key])
        line = next((x for x in out.splitlines() if x.startswith(f"{key} = ")), None)
        if code or not line:
            raise Unknown(f"aoe settings explain {key}: {err.strip()[:200] or f'exit {code}'}")
        return json.loads(line.split(" = ", 1)[1]) or {}

    # readings ------------------------------------------------------------------------------
    def last(self, what):
        with self.lock:
            value, why, _ = self.kept.get(what, (None, "", 0))
        return value if value is not None else FAILED if why else READING

    def start(self, what, read, fresh, again=False, retry=RETRY):
        """An Event while it is read, beside everything else; None while the last reading counts."""
        with self.lock:
            if what in self.running:
                return self.running[what]
            _, why, at = self.kept.get(what, (None, "", None))
            if at is not None and time.monotonic() - at < (retry if why else fresh) and not (why and again):
                return None
            done = self.running[what] = threading.Event()
        threading.Thread(target=self.read, args=(what, read, done), daemon=True).start()
        return done

    def read(self, what, read, done):
        value, why = None, ""
        try:
            value = read()
        except Exception as e:  # whatever went wrong, the page says that the list can't be read
            why = f"{type(e).__name__}: {e}"
            log(f"{what}: {why}")
        with self.lock:
            if why:
                value = self.kept.get(what, (None,))[0]  # what was read before that stays
            self.kept[what] = value, why, time.monotonic()
            del self.running[what]
        done.set()
