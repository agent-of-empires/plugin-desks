"""JSON-RPC 2.0 over newline-delimited stdio: the transport and the host's error type.

A reader thread owns stdin: it answers host requests (`h-<n>` ids), routes replies to the
worker's own requests (`w-<n>` ids), and queues notifications as jobs.
"""
import json
import os
import sys
import threading

CALL_TIMEOUT = float(os.environ.get("DESK_CALL_TIMEOUT", "60"))
NAME = ["desk"]  # the log prefix: the desk's name, set at start


def log(*a):
    print(NAME[0] + ":", *a, file=sys.stderr, flush=True)


class HostError(Exception):
    def __init__(self, error):
        if not isinstance(error, dict):  # a host that answers with a bare string or number
            error = {"message": str(error)}
        self.code = error.get("code")
        self.message = str(error.get("message") or "")
        self.data = error.get("data") if isinstance(error.get("data"), dict) else {}
        self.kind = self.data.get("kind")
        super().__init__(f"{error.get('message')} ({self.kind or self.code})")


class Transport:
    def __init__(self, inp, out, on_notify, on_request=None):
        self.inp, self.out, self.on_notify = inp, out, on_notify
        self.on_request = on_request  # (method, params) -> result, for the host's provider.* calls
        self.lock = threading.Lock()
        self.pending = {}
        self.next = 0
        self.closed = threading.Event()

    def send(self, obj):
        # half a character of two (json.loads takes "\ud800") has no UTF-8: it goes as "?", and the rest goes on
        line = json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8", "replace").decode()
        with self.lock:
            self.out.write(line + "\n")
            self.out.flush()

    def call(self, method, params=None, timeout=CALL_TIMEOUT):
        if self.closed.is_set():
            raise HostError({"code": -32006, "message": "host closed"})
        with self.lock:
            self.next += 1
            rid = f"w-{self.next}"
            slot = {"event": threading.Event()}
            self.pending[rid] = slot
        self.send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}})
        if not slot["event"].wait(timeout):
            self.pending.pop(rid, None)
            # the request may still have been carried out: callers that care treat it as unknown
            raise HostError({"code": -32603, "message": f"{method} timed out", "data": {"kind": "timeout"}})
        msg = slot["msg"]
        if msg.get("error"):
            raise HostError(msg["error"])
        return msg.get("result")

    def serve(self, rid, method, params):
        try:
            result = self.on_request(method, params)
        except LookupError:
            self.send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": f"method not found: {method}"}})
            return
        except Exception as e:  # never leave the host waiting for its timeout
            log(f"{method} failed: {type(e).__name__}: {e}")
            result = {"ok": False, "error": f"the desk failed on this command ({type(e).__name__}: {e})"}
        self.send({"jsonrpc": "2.0", "id": rid, "result": result})

    def reader(self):
        for line in self.inp:
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                log("unparsable line from host")
                continue
            if not isinstance(msg, dict):
                continue
            method, rid = msg.get("method"), msg.get("id")
            if method and rid is not None:
                if self.on_request and method.startswith("provider."):
                    # off the reader: a command waits on gh and the host, which answer on this thread
                    threading.Thread(target=self.serve, args=(rid, method, msg.get("params") or {}),
                                     daemon=True).start()
                else:
                    self.send({"jsonrpc": "2.0", "id": rid,
                               "error": {"code": -32601, "message": f"method not found: {method}"}})
            elif method:
                self.on_notify(method, msg.get("params") or {})
            elif rid is not None:
                slot = self.pending.pop(rid, None)
                if slot:
                    slot["msg"] = msg
                    slot["event"].set()
        self.closed.set()
        for slot in list(self.pending.values()):
            slot["msg"] = {"error": {"code": -32006, "message": "host closed"}}
            slot["event"].set()
        self.on_notify("__eof__", {})
