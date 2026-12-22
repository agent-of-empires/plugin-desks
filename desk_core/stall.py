"""Stall alerts (docs/framework.md "Stall alerts"): a session that stopped working may sit on an error
its harness printed, such as a billing or quota refusal or an API error, which aoe's status alone does
not tell. When a session the desk tracks (or the orchestrator) turns Idle, Waiting or Error, and at
each refresh for one that is not Running, the worker reads the bottom of its pane with
`aoe session capture` and looks for such a line among the last few: the harness's own, not one the agent
wrote about."""
import json
import re

CAPTURE_LINES = 30
BOTTOM = 15  # only the last lines that are not blank: an error the session went past is no stall
LINE_MAX = 200

# What a harness prints when it stops is a line of its own, so each pattern is matched from the start of
# one; an agent writing about limits and errors names them inside its sentences.
WINDOWS = r"(?:(?:5-hour|five-hour|session|daily|weekly|monthly|usage|opus|sonnet|haiku|fable) )"
# the notice ends there, or goes on with when it resets or what to do
ENDS = r"\s*(?:$|[·∙|].*|[.,;]\s*(?:resets|upgrade|try again|visit|purchase|to (?:get|continue))\b.*)"
FROM = r"(?:(?:(?:api|http|stream|provider|network|server) )?[a-z]*error\s*[:(]\s*)?"  # "Error: ", "API Error ("
STOP = r"\s*(?:$|[.:;,()·].*)"

# a refusal for billing, quota or rate: work stops until the maintainer acts or the limit resets
QUOTA = re.compile(
    rf"you['’]ve hit your {WINDOWS}*limit{ENDS}|(?:claude )?(?:ai )?{WINDOWS}+limit reached{ENDS}"
    rf"|you['’]re (?:now )?out of (?:extra usage|usage credits|credits){ENDS}|credit balance (?:is )?too low{STOP}"
    rf"|(?:you )?can['’]?t use your claude subscription\b.*"
    rf"|{FROM}(?:(?:429 )?too many requests|quota (?:exceeded|exhausted|reached)|insufficient_quota"
    rf"|you exceeded your current quota|rate[ _-]limit(?:ed|_error| exceeded| reached)){STOP}", re.I)
# aoe's AgentStartupError of an agent that is signed out: no turn can run until the maintainer signs in
AUTH = re.compile(r"authentication required", re.I)
# the same in a terminal session's pane
LOGIN = re.compile(r"\bnot logged in\b|\brun /login\b|\bselect login method\b|\bsign in with chatgpt\b", re.I)
# an error the harness stopped on
ERROR = re.compile(
    rf"api error\s*[:(].*|{FROM}(?:overloaded(?:_error)?|internal server error|request timed out|connection error"
    rf"|econnreset|etimedout|fetch failed|50[0-4] (?:internal server error|bad gateway|service unavailable|gateway time-?out)){STOP}"
    rf"|{FROM}(?:stream (?:error:|disconnected before)|unexpected status \d{{3}}\b).*", re.I)
LIMITED = re.compile(r"\b429\b|\brate[ _-]?limit|\bquota\b|insufficient_quota", re.I)  # an API error that is the quota's
WENT = re.compile(r"\[(?:agent|tool)\]")  # a structured session's history: the agent spoke or ran a tool
LABEL = re.compile(r"^\W*(?:notice|error|prompt failed|the agent rejected the prompt|internal error)\b\W*", re.I)  # what aoe and the agent put before an error in a notice
SAID = re.compile(r"[●⏺•] ")  # at the left edge: the agent said or did something


def scan(text):
    """{kind: quota | error, line} for the lowest such line among the pane's last BOTTOM lines, or None.
    Not one the agent went past (it spoke or ran a tool below it), nor one inside its message or a tool's
    output (indented under their first line)."""
    lines = [x.rstrip() for x in str(text or "").splitlines() if x.strip()]
    said = [i for i, x in enumerate(lines) if SAID.match(x)]
    lines = lines[max(said[-1] if said else 0, len(lines) - BOTTOM):]
    for x in reversed(lines):
        if said and re.match(r"\s+[^\s⎿■│]", x):
            continue
        s = bare(x)
        if QUOTA.fullmatch(s):
            return {"kind": "quota", "line": clip(x)}
        if ERROR.fullmatch(s):
            return {"kind": "quota" if LIMITED.search(s) else "error", "line": clip(x)}
    return None


def signed_out(text):
    """Whether the bottom of a pane asks for a sign-in."""
    return any(LOGIN.search(x) for x in [x for x in str(text or "").splitlines() if x.strip()][-BOTTOM:])


def bare(s):
    """The line without what a harness draws around it."""
    return " ".join(s.split()).strip("│╭╮╰╯─ ⎿").lstrip("●⏺•■✕✗✘×⚠[ ").rstrip("] ")


def clip(s):
    s = " ".join(s.split()).strip("│╭╮╰╯─ ⎿")
    return s if len(s) <= LINE_MAX else s[: LINE_MAX - 1] + "…"


def scan_acp(notices, recent):
    """A structured (ACP) session has no pane. `notices` is `aoe acp history --role notice` (errors and lifecycle
    notices, one entry per unindented line: `[notice] ...`), `recent` the last few entries of any role. A notice
    counts only when the same quota or error text as in scan() is the whole of it (or of what follows its labels and wrappers: `notice`, `error:`, `prompt failed:`, ...)
    and it is among the recent entries with no `[agent]` or `[tool]` entry after it, so one the session went past
    (it spoke or ran a tool below it) is no stall, as in scan(). The hit says `pos`: how many
    notices the history held up to it, which only grows, so the caller can tell a new notice from one it raised.
    A signed-out agent's startup notice ("Authentication required") is kind auth."""
    lines = lambda t: [" ".join(x.split()) for x in str(t or "").splitlines() if x.strip() and not x[0].isspace()]
    tail = lines(recent)
    entries = lines(notices)
    for pos in range(len(entries), 0, -1):
        x = entries[pos - 1]
        s = bare(x)
        if x not in tail or any(WENT.match(t) for t in tail[len(tail) - tail[::-1].index(x):]):
            continue
        cands = [s]
        while LABEL.match(cands[-1]) and LABEL.sub("", cands[-1], 1):
            cands.append(LABEL.sub("", cands[-1], 1))
        if AUTH.search(s):
            return {"kind": "auth", "line": clip(cands[-1]), "pos": pos}
        for c in cands:
            if QUOTA.fullmatch(c):
                return {"kind": "quota", "line": clip(c), "pos": pos}
            if ERROR.fullmatch(c):
                return {"kind": "quota" if LIMITED.search(c) else "error", "line": clip(c), "pos": pos}
    return None


def scan_rate_limit(history):
    """A quota stop in `aoe acp history --json` (one frame per line: {"seq", "event": {"RateLimit": {"info": {status,
    resets_at, kind}}}}). aoe lists it under no role, so the notice read never sees it. The latest RateLimit frame
    counts unless a RateLimitAutoResumed came after it. {kind: quota, line, rl: the frame's seq} or None; a line that
    is not JSON raises ValueError, so that the caller can tell a history it could not read from a clean one. Frames
    of a shape it does not know are skipped."""
    limit = resumed = 0
    info = {}
    for line in str(history or "").splitlines():
        if not line.strip():
            continue
        frame = json.loads(line)
        event = frame.get("event") if isinstance(frame, dict) else None
        seq = frame.get("seq") if isinstance(frame, dict) else None
        if not isinstance(event, dict) or not isinstance(seq, int):
            continue
        if "RateLimit" in event and seq > limit:
            body = event["RateLimit"]
            info, limit = (body.get("info") if isinstance(body, dict) else None) or {}, seq
        elif "RateLimitAutoResumed" in event:
            resumed = max(resumed, seq)
    if not limit or resumed > limit:
        return None
    info = info if isinstance(info, dict) else {}
    said = [str(info[k]) for k in ("status", "kind") if info.get(k)]
    line = (said[0] if said else "usage limit reached") + (f" ({said[1]})" if len(said) > 1 else "")
    if info.get("resets_at"):
        line += f"; resets {info['resets_at']}"
    return {"kind": "quota", "line": clip(line), "rl": limit}


def acp_status(history, whole=False):
    """A structured session's status as aoe's own words (Idle, Running, Error, Waiting), from the tail of
    `aoe acp history --json`: aoe stores no live status for it, only the event stream says. The latest meaningful
    frame counts. Waiting: a request nobody resolved since the last Stopped. Error: the last Stopped says
    prompt_rejected, or a runtime error or rejection came after the last prompt. Running: a prompt or a turn began
    after the last Stopped. Idle: any other Stopped, or, only when `whole` (the history was read from its first frame,
    so nothing of an earlier turn is missing), a fresh session that has a startup frame and no prompt, turn, stop or
    error, and so never stopped. None when it can not say (a startup error is the latest, or no such frame is in the tail). A line that is not JSON raises ValueError, as in scan_rate_limit."""
    at = {}  # the position of the latest frame of each kind we look at
    stopped, pending = "", set()
    startup = False
    for i, line in enumerate(str(history or "").splitlines()):
        if not line.strip():
            continue
        frame = json.loads(line)
        event = frame.get("event") if isinstance(frame, dict) else None
        if not isinstance(event, dict) or len(event) != 1:
            continue
        (kind, body), = event.items()
        body = body if isinstance(body, dict) else {}
        if kind in ("UserPromptSent", "TurnStarted", "Stopped", "PromptRuntimeError", "PromptRejected", "AgentStartupError"):
            at[kind] = i
        if kind in ("ConfigOptionsUpdated", "ModesAvailable", "AvailableCommandsUpdated"):
            startup = True
        if kind == "Stopped":
            stopped, pending = str(body.get("reason") or ""), set()
        elif kind in ("ApprovalRequested", "ElicitationRequested"):
            nonce = (body.get("approval") or body.get("elicitation") or {}).get("nonce")
            if nonce:
                pending.add(nonce)
        elif kind in ("ApprovalResolved", "ElicitationResolved"):
            pending.discard(body.get("nonce"))
    start = max(at.get("UserPromptSent", -1), at.get("TurnStarted", -1))
    err = max(at.get("PromptRuntimeError", -1), at.get("PromptRejected", -1))
    stop = at.get("Stopped", -1)
    if at.get("AgentStartupError", -1) > max(start, err, stop):
        return None
    if pending:
        return "Waiting"
    if start > max(stop, err):
        return "Running"
    if err > at.get("UserPromptSent", -1) or (stop > start and stopped == "prompt_rejected"):
        return "Error"
    return "Idle" if stop >= 0 or whole and startup else None
