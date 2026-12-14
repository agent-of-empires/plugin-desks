"""Stall alerts (docs/framework.md "Stall alerts"): a session that stopped working may sit on an error
its harness printed, such as a billing or quota refusal or an API error, which aoe's status alone does
not tell. When a session the desk tracks (or the orchestrator) turns Idle, Waiting or Error, and at
each refresh for one that is not Running, the worker reads the bottom of its pane with
`aoe session capture` and looks for such a line among the last few."""
import re

CAPTURE_LINES = 30
BOTTOM = 15  # only the last lines that are not blank: an error the session went past is no stall
LINE_MAX = 200

# a refusal for billing, quota or rate: work stops until the maintainer acts or the limit resets
QUOTA = re.compile(
    r"can[’']?t use your Claude subscription|usage limit|hit your (?:usage )?limit|credit balance is too low"
    r"|out of (?:credits|extra usage)|rate[ _-]?limit(?:ed)?(?:_error|\b.{0,40}\b(?:exceeded|reached|try again|error))"
    r"|too many requests|quota (?:exceeded|exhausted|reached)|insufficient_quota", re.I)
# an error the harness stopped on
ERROR = re.compile(
    r"API Error|overloaded_error|\bOverloaded\b|Internal server error|\b50[0-4]\b.{0,30}error|request timed out"
    r"|Connection error|ECONNRESET|ETIMEDOUT|fetch failed|stream (?:error|disconnected)|unexpected status", re.I)


def scan(text):
    """{kind: quota | error, line} for the lowest such line among the pane's last BOTTOM lines, or None."""
    lines = [x.strip() for x in str(text or "").splitlines() if x.strip()][-BOTTOM:]
    for x in reversed(lines):
        if QUOTA.search(x):
            return {"kind": "quota", "line": clip(x)}
        if ERROR.search(x):  # an API error answering 429 or naming a rate is the quota's
            return {"kind": "quota" if re.search(r"\b429\b|rate", x, re.I) else "error", "line": clip(x)}
    return None


def clip(s):
    s = " ".join(s.split()).strip("│╭╮╰╯─ ⎿")
    return s if len(s) <= LINE_MAX else s[: LINE_MAX - 1] + "…"
