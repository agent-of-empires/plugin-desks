"""Which `desks.act` calls come from the terminal view. aoe does not say who makes a provider call, and the dashboard's access
link is enough to make one. So the view signs each call with a key from a file that only the user can read, new with each
worker. The key is never sent: aoe takes a call's parameters on its command line, which ps shows to everyone on the machine.
A signature is good once, for a minute."""
import hmac
import json
import secrets
import stat
import time

from .rpc import log
from .store import write_text

FILE = "terminal.key"  # in the plugin's data folder; desk_terminal/aoe.py reads it
GOOD_FOR = 60  # seconds
REFUSED = "Nothing sent: this call has no valid signature of the terminal view. Send it there again."


class Seal:
    def __init__(self, root):
        self.path, self.key, self.used, self.unwritten = root / FILE, None, {}, False

    def ready(self):
        """A key to sign with: a new one for a new worker, and when its file is gone or others may read it."""
        try:
            if self.key and self.path.lstat().st_mode == stat.S_IFREG | 0o600:
                return
        except OSError:
            pass
        key = secrets.token_hex(32)
        try:
            write_text(self.path, key)
        except OSError as e:
            if not self.unwritten:
                log(f"{FILE} not written, so the terminal view can send nothing: {type(e).__name__}")
            self.key, self.unwritten = None, True
            return
        self.key, self.unwritten = key, False

    def opened(self, params):
        """What was signed, or None: not signed with this key, too old, or here before."""
        p = params if isinstance(params, dict) else {}
        call, sign = p.get("call"), p.get("sign")
        if not (self.key and isinstance(call, str) and isinstance(sign, str)):
            return None
        want = hmac.new(self.key.encode(), call.encode(errors="replace"), "sha256").hexdigest()
        if not hmac.compare_digest(want.encode(), sign.encode(errors="replace")):
            return None
        got, now = json.loads(call), time.time()
        self.used = {s: at for s, at in self.used.items() if abs(now - at) <= GOOD_FOR}
        if abs(now - got["at"]) > GOOD_FOR or sign in self.used:
            return None
        self.used[sign] = got["at"]
        return got["params"]
