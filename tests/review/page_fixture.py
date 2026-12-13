"""The Review desk's page payloads for the page's own tests (page-src), made by the review worker
from made-up cards, so the page is tested on the shape the worker sends. Write them with
`python3 -m tests.review.page_fixture`; test_page_fixture checks the file is current."""
import io
import json
import sys
import tempfile
from pathlib import Path

from desk_core.store import Store
from tests.review.compat import Worker
from tests.review.helpers import FakeGh

OUT = Path(__file__).resolve().parents[2] / "page-src" / "harness" / "review-desk.json"
REPO = "acme/widgets"
U = f"https://github.com/{REPO}"
AT = "2026-12-10T12:00:00.000Z"
SHA = {n: (c * 40) for n, c in zip(range(10, 30), "0123456789abcdef0123")}


def pr(n, title, author, **kw):
    return {"key": f"{REPO}#{n}", "kind": "pr", "repo": REPO, "num": str(n), "title": title, "author": author,
            "url": f"{U}/pull/{n}", "head": SHA[n], "head7": SHA[n][:7], "updatedAt": AT, "asOf": AT, "state": "open",
            **kw}


CARDS = [
    pr(17, "Add a --dry-run flag", "grace", verdict="APPROVE", rec="approve",
       body="Approve.\n\nThe flag is read once and every write checks it.",
       inline=[{"path": "src/cli.rs", "line": 42, "text": "This `unwrap` panics on an empty value."}],
       stale=[{"login": "bob", "state": "CHANGES_REQUESTED", "message": "needs a test", "head7": "9999999"}],
       stack={"on": 16, "base": "main"}),
    pr(18, "Rework the session list", "erin", verdict="REQUEST_CHANGES", rec="request_changes",
       body="Requesting changes: the list loses its scroll position on every push."),
    {**pr(19, "Release prep", "dave"), "key": f"{REPO}#m19", "kind": "merge", "rec": "merge",
     "admin": {"why": "the e2e check is stuck on a runner", "bypasses": "required check e2e"},
     "methods": ["squash"], "queue": False, "ready": True},
    {"key": f"{REPO}#ci", "kind": "ci", "repo": REPO, "num": "ci", "title": "Fork CI waiting for approval",
     "url": f"{U}/actions", "updatedAt": AT, "asOf": AT, "state": "open", "rec": "ci_approve",
     "items": [{"num": 21, "title": "Fix a typo", "author": "zoe", "head": SHA[21], "url": f"{U}/pull/21"},
               {"num": 22, "title": "Touch the workflow", "author": "yan", "head": SHA[22], "url": f"{U}/pull/22",
                "risk": [".github/workflows"], "first": True}]},
    {"key": f"{REPO}#i23", "kind": "issue", "repo": REPO, "num": "23", "title": "Crash on start with no config",
     "author": "eve", "url": f"{U}/issues/23", "updatedAt": AT, "asOf": AT, "state": "open", "rec": "issue_reply",
     "body": "Thanks for the report: a fix is in #17."},
    {"key": f"{REPO}#s24", "kind": "stale", "repo": REPO, "num": "24", "title": "Quiet refactor", "author": "zed",
     "url": f"{U}/pull/24", "updatedAt": AT, "asOf": AT, "state": "open", "rec": "stale_nudge",
     "body": "Still on this? It has been three weeks since the last push."},
    pr(25, "Fix the resize flicker", "carol", verdict="APPROVE", rec="approve", body="Approve.", state="decided",
       decision={"action": "approve", "at": AT, "head": SHA[25], "note": "ship it"}),
    pr(26, "Old work", "grace", verdict="APPROVE", rec="approve", body="Approve.", state="done",
       doneAt="2026-12-10T11:00:00Z", result="Approved at 6666666.",
       decision={"action": "approve", "at": AT, "head": SHA[26]}),
    pr(27, "Bump a dep", "dependabot[bot]", verdict="APPROVE", rec="approve", body="Approve.", state="set_aside",
       setAsideAt=AT),
    pr(28, "Tidy the docs", "ada", verdict="COMMENT", rec="comment", body="A note on the wording.", state="with_reviewer",
       decision={"action": "send_back", "reason": "Shorter, please.", "at": AT}),
]

PLACED = {
    f"{REPO}#17": {"section": "needs_you", "note": "small and tested", "body": "Adds `--dry-run`. **One change**, tested."},
    f"{REPO}#18": {"section": "needs_you", "body": "The rework drops the scroll fix from #12."},
    f"{REPO}#m19": {"section": "needs_you", "body": "Two approvals at the head; one required check is stuck."},
    f"{REPO}#ci": {"section": "needs_you", "body": "Two fork PRs wait for CI; #22 touches the workflows."},
    f"{REPO}#i23": {"section": "needs_you"},
    f"{REPO}#s24": {"section": "needs_you"},
    f"{REPO}#27": {"section": "set_aside", "note": "left to its reviewers"},
}
ORDER = [f"{REPO}#17", f"{REPO}#18", f"{REPO}#m19", f"{REPO}#ci", f"{REPO}#i23", f"{REPO}#s24"]
SKIPS = [{"repo": REPO, "kind": "pr", "num": 30, "reason": "a bot's PR"},
         {"repo": REPO, "kind": "issue", "num": 31, "reason": "a duplicate of #23"}]
PENDING = {"sess-29": {"session": "sess-29", "sessionTitle": "#29 Add a theme", "repo": REPO, "kind": "pr", "num": "29",
                       "title": "Add a theme", "author": "fay", "created": "2026-12-10T11:30:00Z", "state": "running"}}
FOCUS = [None, *ORDER, f"{REPO}#25", f"{REPO}#26", f"{REPO}#27", f"{REPO}#28"]


def payloads():
    """{focus key or "": the page payload with that card in full}."""
    with tempfile.TemporaryDirectory() as tmp:
        w = Worker(io.StringIO(), io.StringIO(), gh=FakeGh(), store=Store(tmp + "/d.json"))
        sent = {}
        w.send_state = lambda slot, sid, payload: slot == "page" and sid == "review" and sent.update(last=payload)
        w.call = lambda m, p=None, **kw: {}
        w.disk_free_gb = lambda: 300.0  # not this machine's
        w.cfg["maintainer"] = "alice"
        w.orch = w.make_orch()
        d = w.store.data
        d["instructions"] = "Fixture rules.\n- Keep at most 4 desk sessions at a time, yourself included."
        d["watch"] = [REPO]
        d["items"] = {c["key"]: json.loads(json.dumps(c)) for c in CARDS}
        d["orch"].update({"order": list(ORDER), "status": "idle", "session": "orch-r1", "gen": 1,
                          "genStarted": "2026-12-10T10:00:00Z"})
        d["orch"]["view"]["cards"] = json.loads(json.dumps(PLACED))
        d["skips"] = list(SKIPS)
        d["sessions"] = json.loads(json.dumps(PENDING))
        d["status"] = {"lastPass": "2026-12-10T12:00:00Z"}
        out = {}
        for key in FOCUS:
            d["focus"], d["recent"] = key, []
            w.push()
            p = sent["last"]
            p["ctx"] = {**p["ctx"], "rev": 1, "msgAt": {}}
            p["orch"] = {k: v for k, v in p["orch"].items() if k not in ("at",)}
            p.pop("details", None)  # the page's tests send the cards they focus
            out[key or ""] = p
        return out


def text():
    return json.dumps(payloads(), indent=1, sort_keys=True) + "\n"


if __name__ == "__main__":
    OUT.write_text(text())
    sys.stdout.write(f"wrote {OUT}\n")
