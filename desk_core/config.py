"""What a desk runs with. The only settings are the orchestrator sessions' (ORCH_SETTINGS); everything else about how the maintainer works is in the desk instructions,
which the orchestrator writes with them."""
import os
import re
import shutil
import subprocess
from pathlib import Path

PLUGIN_ID = "agent-of-empires.desks"  # the one plugin that holds every desk
INSTRUCTIONS_MAX = 32 * 1024  # bytes of UTF-8; the page refuses to save more, and so does the worker

AGENT = "claude"
MODE = "auto"  # the orchestrator: Claude Code's auto mode, which judges each action
# Sessions run in the host's container sandbox. Only the end-to-end rig, on a machine with no
# container runtime, turns it off; nothing a user sets reaches this.
SANDBOX = os.environ.get("DESK_E2E_NO_SANDBOX") != "1"

# The orchestrator's session settings (the manifest's "Orchestrator session"): setting key -> the
# field of the normalized dict a running session is compared with.
ORCH_SETTINGS = {"orchestrator_agent": "agent", "orchestrator_model": "model", "orchestrator_acp": "acp"}
# The fields of an orchestrator session each desk may override in its own store ("orchestrator" in desk.json).
DESK_ORCH_FIELDS = ("agent", "model")
ORCH_VALUE_MAX = 80
ORCH_VALUE = re.compile(rf"^[^\s\x00-\x1f\x7f-][^\s\x00-\x1f\x7f]{{0,{ORCH_VALUE_MAX - 1}}}$")
ORCH_AGENT = re.compile(rf"^[^\s\x00-\x1f\x7f-](?:[^\s\x00-\x1f\x7f]| ){{0,{ORCH_VALUE_MAX - 1}}}$")  # aoe's custom agents may have spaces in their names

# no new work session below this many GB free on the volume of aoe's data folder (a sandboxed session
# builds in its container's layer, several GB each). Not a setting; the env var is for test rigs.
DISK_FLOOR_GB = float(os.environ.get("DESK_DISK_FLOOR_GB", "40"))
# and no new sandboxed one below this many on the disk its container writes to, where that is another one
# (sandbox_disk.py); 0 measures nothing
SANDBOX_DISK_FLOOR_GB = float(os.environ.get("DESK_SANDBOX_DISK_FLOOR_GB", "15"))
# below this many core requests left no session starts, and of the PRs only those with an open card are read (the
# account's other tools share the requests); below the last ones nothing is read
QUOTA_FLOOR = 1500
QUOTA_LAST = 300


def orch_settings(raw):
    """{agent, model, acp} with blank, unset and false values left out, so a setting left blank
    or off compares equal to one never saved (config.get returns null for those)."""
    out = {}
    for key, fld in ORCH_SETTINGS.items():
        v = (raw or {}).get(key)
        if fld == "acp":
            if v is True:
                out[fld] = True
        elif isinstance(v, str) and v.strip():
            out[fld] = v.strip()
    return out


def orch_overrides(raw):
    """{agent?, model?}: a desk's own orchestrator overrides, with blank and unknown values left out."""
    out = {}
    if isinstance(raw, dict):
        for fld in DESK_ORCH_FIELDS:
            v = raw.get(fld)
            if isinstance(v, str) and v.strip():
                out[fld] = v.strip()
    return out


def orch_chosen(p):
    """What a form sent as `agent` and `model`: {agent?, model?}, or a ValueError with why not."""
    for fld in DESK_ORCH_FIELDS:
        if p.get(fld) and not orch_value_ok(fld, p[fld]):
            raise ValueError(f"The {fld} must be one value of at most {ORCH_VALUE_MAX} characters, {'' if fld == 'agent' else 'with no spaces and '}"
                             'not starting with "-".')
    return orch_overrides(p)


def orch_effective(raw, override=None):
    """The normalized orchestrator settings for one desk: the global settings with its per-desk agent/model
    overrides on top. A desk agent without a desk model does not inherit the global model, which goes with the
    global agent; a desk model alone uses the resolved (global or default) agent."""
    out = orch_settings(raw)
    own = orch_overrides(override)
    if "agent" in own:
        out["agent"] = own["agent"]
        if "model" in own:
            out["model"] = own["model"]
        else:
            out.pop("model", None)
    elif "model" in own:
        out["model"] = own["model"]
    return out


def orch_value_ok(fld, v):
    """One agent or model name, trimmed: no control characters, not starting with "-", and spaces only inside an agent's."""
    return isinstance(v, str) and (ORCH_AGENT if fld == "agent" else ORCH_VALUE).fullmatch(v.strip()) is not None


class Config(dict):
    """The maintainer (the login gh is signed in as), the instructions, the aoe profile and CLI."""

    def __init__(self, values=None):
        super().__init__({"maintainer": "", "desk_instructions": "", "agent": AGENT, "mode": MODE,
                          "group": "", "sandbox": SANDBOX, "profile": "", "aoe": ""})
        for k, v in (values or {}).items():
            if v is not None and k in self:
                self[k] = v


REPO_RE = re.compile(r"^[A-Za-z0-9-]{1,39}/[A-Za-z0-9_.-]{1,100}$")


def repo_from_remote(url):
    """owner/name from a GitHub remote URL (https or ssh), or None."""
    m = re.match(r"^(?:https?://(?:[^@/]+@)?github\.com/|ssh://git@github\.com/|git@github\.com:)"
                 r"([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$", (url or "").strip())
    return f"{m.group(1)}/{m.group(2)}" if m else None


def parent_args(ppid=None):
    try:
        return subprocess.run(["ps", "-o", "args=", "-p", str(ppid or os.getppid())], capture_output=True,
                              text=True, timeout=5).stdout.split()
    except (OSError, subprocess.TimeoutExpired):
        return []


def aoe_profile(ppid=None, env=None):
    """The aoe profile the daemon serves: its own --profile argument (the worker's parent is the
    daemon), else AGENT_OF_EMPIRES_PROFILE or AOE_PROFILE, else "" (the default profile)."""
    env = os.environ if env is None else env
    args = parent_args(ppid)
    if any(a.endswith("aoe") or "/aoe" in a for a in args[:1]):
        for i, a in enumerate(args):
            if a in ("--profile", "-p") and i + 1 < len(args):
                return args[i + 1]
            if a.startswith("--profile="):
                return a.split("=", 1)[1]
    return env.get("AGENT_OF_EMPIRES_PROFILE") or env.get("AOE_PROFILE") or ""


def aoe_app_dir():
    """aoe's own data folder: its sessions' artifact folders are under it. aoe starts the worker from
    <that folder>/plugins/<plugin>, so this is the one it chose, whatever its rule, for as long as the worker runs."""
    return Path(os.environ.get("DESK_AOE_DIR") or Path(__file__).absolute().parents[3])


def aoe_bin(ppid=None, env=None):
    """The aoe CLI, by its absolute path: AOE_BIN, else the daemon's own binary (the worker's parent), else the one on PATH.
    The daemon can know itself by the folder of its version, which an update deletes: when PATH finds the same program, its path there."""
    env = os.environ if env is None else env
    if env.get("AOE_BIN"):
        found = shutil.which(env["AOE_BIN"])
        return os.path.abspath(found) if found else env["AOE_BIN"]
    args, found = parent_args(ppid), shutil.which("aoe")
    found = found and os.path.abspath(found)
    if args and args[0].startswith("/") and os.path.basename(args[0]) == "aoe" and os.access(args[0], os.X_OK) \
            and not (found and os.path.samefile(found, args[0])):
        return args[0]
    return found or "aoe"


def is_repo(path):
    return os.path.exists(os.path.join(path, ".git")) or os.path.isfile(os.path.join(path, "HEAD"))  # HEAD: a bare one


def plain_folder(path):
    """Whether it is a folder without git: aoe refuses -w there, and its sessions work in the folder itself."""
    return os.path.isdir(path) and not is_repo(path)
