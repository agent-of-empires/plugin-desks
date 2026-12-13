"""What the desk runs with. The only settings are the orchestrator session's (ORCH_SETTINGS and
ORCH_TITLE).

The maintainer is the login gh is signed in as. Which repositories to watch, who is an
insider, which PRs and issues deserve a look, how many sessions to run: all of that is the
orchestrator's call, from the desk instructions, free text the orchestrator writes with the
maintainer when the desk is set up (stored in desk.json, README "The desk instructions"). The session parameters below are
fixed: the orchestrator runs as Claude in a terminal session in auto mode, the review
sessions as Claude in auto mode in a sandbox, all in their own sidebar group.
"""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

INSTRUCTIONS_MAX = 32 * 1024  # bytes of UTF-8; the page refuses to save more, and so does the worker

AGENT = "claude"
MODE = "auto"  # the orchestrator: Claude Code's auto mode, which judges each action
REVIEW_MODE = "auto"  # review sessions: Claude Code's auto mode, which judges each action
GROUP = "Review desk"
# Sessions run in the host's container sandbox. Only the end-to-end rig (scripts/e2e), on a
# machine with no container runtime, turns it off; nothing a user sets reaches this.
SANDBOX = os.environ.get("REVIEW_DESK_E2E_NO_SANDBOX") != "1"


# The orchestrator's session settings (aoe-plugin.toml, "Orchestrator session"): setting key ->
# the field of the normalized dict a running session is compared with.
ORCH_SETTINGS = {"orchestrator_agent": "agent", "orchestrator_model": "model", "orchestrator_mode": "mode",
                 "orchestrator_dir": "dir"}
# the orchestrator session's title: read with the others, but not one of them, as a change to it
# replaces no session (the next session takes it)
ORCH_TITLE = "orchestrator_title"


def orch_settings(raw):
    """{agent, model, mode, dir} with blank and unset values left out, so a setting left blank
    compares equal to one never saved (config.get returns null for those)."""
    out = {}
    for key, field in ORCH_SETTINGS.items():
        v = (raw or {}).get(key)
        if isinstance(v, str) and v.strip():
            out[field] = v.strip()
    return out


class Config(dict):
    """repo and maintainer for one repository's reads, posts and prompts, plus the desk
    instructions. `for_repo` gives the view for one watched repository."""

    def __init__(self, values=None):
        super().__init__({"repo": "", "maintainer": "", "desk_instructions": "",
                          "worker_agent": AGENT, "worker_mode_id": MODE, "review_mode": REVIEW_MODE, "worker_group": GROUP,
                          "worker_sandbox": SANDBOX, "profile": ""})
        for k, v in (values or {}).items():
            if v is not None and k in self:
                self[k] = v

    def for_repo(self, repo):
        c = Config(self)
        c["repo"] = repo
        return c


REPO_RE = re.compile(r"^[A-Za-z0-9-]{1,39}/[A-Za-z0-9_.-]{1,100}$")


def repo_from_remote(url):
    """owner/name from a GitHub remote URL (https or ssh), or None."""
    m = re.match(r"^(?:https?://(?:[^@/]+@)?github\.com/|ssh://git@github\.com/|git@github\.com:)"
                 r"([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$", (url or "").strip())
    return f"{m.group(1)}/{m.group(2)}" if m else None


def aoe_profile(ppid=None, env=None):
    """The aoe profile the daemon serves, for the orchestrator's `aoe -p <profile>` commands:
    the daemon's own --profile argument (the worker's parent is the daemon; aoe 1.27.0's
    projects.list and sessions.list do not name it), else AGENT_OF_EMPIRES_PROFILE or
    AOE_PROFILE from the environment the daemon passed down, else "" (the default profile)."""
    env = os.environ if env is None else env
    try:
        args = subprocess.run(["ps", "-o", "args=", "-p", str(ppid or os.getppid())], capture_output=True,
                              text=True, timeout=5).stdout.split()
    except (OSError, subprocess.TimeoutExpired):
        args = []
    if any(a.endswith("aoe") or "/aoe" in a for a in args[:1]):
        for i, a in enumerate(args):
            if a in ("--profile", "-p") and i + 1 < len(args):
                return args[i + 1]
            if a.startswith("--profile="):
                return a.split("=", 1)[1]
    return env.get("AGENT_OF_EMPIRES_PROFILE") or env.get("AOE_PROFILE") or ""


# the disk floor: no new review below this many GB free on the volume of aoe's data folder (a
# sandboxed review builds in its container's layer, several GB each). Not a setting; the env var is
# for the test rigs only, whose disks are small.
DISK_FLOOR_GB = float(os.environ.get("REVIEW_DESK_DISK_FLOOR_GB", "40"))


def aoe_app_dir(env=None, home=None, macos=None):
    """aoe's own data folder, as aoe 1.28 resolves it (session/mod.rs get_app_dir_path): its
    sessions' artifact folders are under it."""
    env = os.environ if env is None else env
    if env.get("REVIEW_DESK_AOE_DIR"):
        return Path(env["REVIEW_DESK_AOE_DIR"])
    home = Path(home or Path.home())
    base = env.get("XDG_CONFIG_HOME", "")
    xdg = (Path(base) if base.startswith("/") else home / ".config") / "agent-of-empires"
    if not (sys.platform == "darwin" if macos is None else macos):
        return xdg
    legacy = home / ".agent-of-empires"
    return xdg if xdg.exists() or (not legacy.exists() and base.startswith("/")) else legacy


def aoe_bin(ppid=None, env=None):
    """The aoe CLI the desk creates the orchestrator with: AOE_BIN, else the daemon's own binary
    (the worker's parent), else the aoe on PATH."""
    env = os.environ if env is None else env
    if env.get("AOE_BIN"):
        return env["AOE_BIN"]
    try:
        args = subprocess.run(["ps", "-o", "args=", "-p", str(ppid or os.getppid())], capture_output=True,
                              text=True, timeout=5).stdout.split()
    except (OSError, subprocess.TimeoutExpired):
        args = []
    if args and args[0].startswith("/") and os.path.basename(args[0]) == "aoe" and os.access(args[0], os.X_OK):
        return args[0]
    return shutil.which("aoe") or "aoe"
