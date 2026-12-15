"""Stall alerts (docs/framework.md "Stall alerts"): a session that stopped working may sit on an error
its harness printed, such as a billing or quota refusal or an API error, which aoe's status alone does
not tell. When a session the desk tracks (or the orchestrator) turns Idle, Waiting or Error, and at
each refresh for one that is not Running, the worker reads the bottom of its pane with
`aoe session capture` and looks for such a line among the last few: the harness's own, not one the agent
wrote about."""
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
# an error the harness stopped on
ERROR = re.compile(
    rf"api error\s*[:(].*|{FROM}(?:overloaded(?:_error)?|internal server error|request timed out|connection error"
    rf"|econnreset|etimedout|fetch failed|50[0-4] (?:internal server error|bad gateway|service unavailable|gateway time-?out)){STOP}"
    rf"|{FROM}(?:stream (?:error:|disconnected before)|unexpected status \d{{3}}\b).*", re.I)
LIMITED = re.compile(r"\b429\b|\brate[ _-]?limit|\bquota\b|insufficient_quota", re.I)  # an API error that is the quota's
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


def bare(s):
    """The line without what a harness draws around it."""
    return " ".join(s.split()).strip("│╭╮╰╯─ ⎿").lstrip("●⏺•■✕✗✘×⚠[ ").rstrip("] ")


def clip(s):
    s = " ".join(s.split()).strip("│╭╮╰╯─ ⎿")
    return s if len(s) <= LINE_MAX else s[: LINE_MAX - 1] + "…"
