"""What the program asks of aoe, through its command line. Nothing here returns an access token."""
import base64
import errno
import hmac
import json
import os
import re
import secrets
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
from urllib.parse import urlsplit

from .text import clean

PLUGIN = "agent-of-empires.desks"


class Failed(Exception):
    """A line for the maintainer."""


class TooLong(Failed):
    """More than a command line takes: nothing was started."""


def run(*argv, text=None):
    """text: what it reads."""
    try:
        # a look every few seconds must not start the Daemon again that someone stopped
        p = subprocess.run(argv, capture_output=True, text=True, errors="replace", timeout=20, **({"stdin": subprocess.DEVNULL} if text is None else {"input": text}),
                           env={**os.environ, "AOE_NO_AUTOSTART": "1"})
    except FileNotFoundError:
        raise Failed(f"{argv[0]} was not found") from None
    except (OSError, subprocess.TimeoutExpired) as e:
        if getattr(e, "errno", None) == errno.E2BIG:
            raise TooLong("that is too long") from None
        raise Failed(f"{os.path.basename(argv[0])} did not answer") from None
    if p.returncode:
        lines = [x for x in (p.stderr or p.stdout).splitlines() if x.strip()]
        # an address in it may carry the access token
        raise Failed(re.sub(r"(https?://[^\s?#]*)[?#]\S*", r"\1", clean(lines[0]).removeprefix("Error: ")) if lines else "aoe failed")
    return p.stdout


def aoe(*args):
    return run(os.environ.get("AOE_BIN") or "aoe", *args)


def called(name, params):
    out = aoe("plugin", "call", PLUGIN, name, "--params", json.dumps(params, ensure_ascii=False))
    try:
        got = json.loads(out)
    except ValueError:
        got = None
    if not isinstance(got, dict):
        raise Failed("the answer could not be read")
    return got


def view(desk=None, key=None, order=None, tab=None, own=False, **chosen):
    """own: this is the page's terminal view, which aoe can open on a card."""
    more = {**({"order": order} if order else {}), **({"tab": tab} if tab else {}), **({"view": True} if own else {})}
    got = called("desks.view", {"desk": desk, "key": key, **chosen} if key else {**chosen, **more})
    if not got.get("ok"):
        raise Failed(clean(got.get("error")) or "the answer could not be read")
    return got


def signed(params):
    """The call as the worker takes it (desk_core/seal.py). The key stays here: ps shows a command line to everyone on the machine."""
    folder = os.environ.get("DESK_DATA_DIR") or os.path.expanduser(f"~/.agent-of-empires/plugin-data/{PLUGIN}")
    with open(os.path.join(folder, "terminal.key"), encoding="ascii") as f:
        key = f.read()
    call = json.dumps({"params": params, "at": time.time(), "once": secrets.token_hex(8)}, ensure_ascii=False)
    return {"call": call, "sign": hmac.new(key.encode(), call.encode(), "sha256").hexdigest()}


def act(params):
    """What the maintainer sends (Host.act): (why the worker refused it or "", what it says when it took it). Failed: nobody knows."""
    try:
        params = signed(params)
    except (OSError, ValueError):
        return ("Nothing sent: the terminal view's key can't be read. Try again in a few seconds.", "")
    try:
        got = called("desks.act", params)
    except TooLong:
        return ("Nothing sent: this is too long for the terminal view. Shorten it, or send it on the page.", "")
    if got.get("lost"):
        raise Failed(clean(got.get("error")))
    return ("", clean(got.get("note"))) if got.get("ok") else (clean(got.get("error")) or "The desk refused it.", "")


def theme():
    """The colours of aoe's theme by name, and whether it wants the nearest of 256. None when aoe does not say: the terminal's own do."""
    def setting(key):
        m = re.match(rf'{re.escape(key)} = "(.*)"', aoe("settings", "explain", key))
        return m[1] if m else ""
    try:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "theme.toml")  # without -o, aoe adds a theme to the maintainer's
            aoe("theme", "export", setting("theme.name") or "zinc", "-o", path)
            with open(path, "rb") as f:
                return tomllib.load(f), setting("theme.color_mode") == "palette"
    except (Failed, OSError, ValueError):
        return {}, False


def page_url(path):
    """A dashboard address without what `aoe url` adds: its query holds the access token."""
    out = aoe("url")
    try:
        u = urlsplit(out.strip().splitlines()[0])
    except (IndexError, ValueError):
        u = None
    if not u or u.scheme not in ("http", "https"):
        raise Failed("aoe gave no address")
    return f"{u.scheme}://{u.netloc.rpartition('@')[2]}{u.path.rstrip('/')}{path}"


def over_ssh():
    """Whether the maintainer sits at another machine. tmux has it from the last attach, this program from its start."""
    if os.environ.get("TMUX_PANE"):
        try:
            return run("tmux", "show-environment", "-t", os.environ["TMUX_PANE"], "SSH_CONNECTION").startswith("SSH_CONNECTION=")
        except Failed:
            pass
    return bool(os.environ.get("SSH_CONNECTION") or os.environ.get("SSH_TTY"))


def browse(url):
    """Open an address in the browser; the line to show."""
    if not re.fullmatch(r"https?://[!-~]+", url, re.I):
        return "This address is not a web link"
    mac = sys.platform == "darwin"
    opener = "open" if mac else "xdg-open"
    seen = not over_ssh() if mac else os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")
    if not seen or not shutil.which(opener):
        return f"No browser here. Click the address, or copy it: {url}"
    subprocess.Popen([opener, url], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return f"Opened {url}"


def copy(text):
    """Text into the clipboard where the maintainer sits; the line to show. The terminal does it (OSC 52), and nothing tells whether it did."""
    refused = "Not copied: {} does not pass it on here. Hold Shift while you drag."
    pane = os.environ.get("TMUX_PANE")
    if pane:
        try:
            piped, attached, how = run("tmux", "display-message", "-p", "-t", pane, "#{pane_pipe} #{session_attached} #{set-clipboard}").split()
        except (Failed, ValueError):
            piped, attached, how = "1", "1", "on"
        if attached == "0" and piped == "0":  # aoe's preview and dashboard read along through a pipe, but not in pinned Live Send
            return refused.format("aoe")
        if attached != "0" and how != "on":
            return "Copied." if how == "external" and loaded(pane, text) else refused.format("tmux")
    sys.stdout.write(f"\x1b]52;c;{base64.b64encode(text.encode()).decode()}\x07")
    sys.stdout.flush()
    return "Copied."


def loaded(pane, text):
    """Whether tmux took it for the terminal that was used last: with `set-clipboard external`, its default, it passes on its own copies, not a program's."""
    try:
        clients = [x.split(" ", 1) for x in run("tmux", "list-clients", "-t", pane, "-F", "#{client_activity} #{client_name}").splitlines()]
        run("tmux", "load-buffer", "-w", "-t", max(clients, key=lambda x: int(x[0]))[1], "-", text=text)  # -w: from tmux 3.2 on
    except (Failed, ValueError, IndexError):
        return False
    return True


def attach(session, profile=None):
    """Switch this terminal to a session; the line to show."""
    pane = os.environ.get("TMUX_PANE")
    if not pane:
        return "Sessions open only from aoe"
    # with no terminal attached (aoe's preview) the session would open inside this pane
    if run("tmux", "display-message", "-p", "-t", pane, "#{session_attached}").strip() == "0":
        return "Press Ctrl+Q and then Tab for full screen first"
    for name in run("tmux", "list-sessions", "-F", "#{session_name}").splitlines():
        if name.endswith(f"_{session[:8]}"):  # aoe's preview leaves the window at the preview's size
            run("tmux", "set-window-option", "-t", f"={name}:", "window-size", "latest")
    flag = ["-p", profile] if profile else []
    try:
        aoe(*flag, "session", "attach", session)
    except Failed as e:
        if "structured view" not in str(e):  # aoe refuses it only for a structured session
            raise
        # `acp attach` is a full-screen TUI, and run() gives it no terminal: it gets a tmux window of its own
        run("tmux", "new-window", "-n", f"acp-{session[:8]}", shlex.join([os.environ.get("AOE_BIN") or "aoe", *flag, "acp", "attach", session]))
    return ""
