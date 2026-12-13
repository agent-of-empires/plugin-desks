"""Review session briefs: the PR and issue task templates. The session writes its draft as a
JSON file (and a readable copy) next to the brief, in its aoe artifact folder outside every
checkout, where the orchestrator reads it and writes the card with desk.card.put. The orchestrator's `focus` for the look is passed through;
a PR look may draft a stale nudge or close note instead of a review."""
import json
import re


def result_note(base):
    return (f"End your run by writing the draft as one JSON object with the keys listed below to "
            f"{base}.json in the folder that holds this brief, and the same draft as readable markdown "
            f"to {base}.md there. Never write result files into a checkout. Then say in one line that both "
            "files are written. The desk orchestrator reads the JSON file; if it does not parse, it asks you again.")

PR_KEYS = {
    "kind": "pr_review",
    "pr": "<number>",
    "head": "<the full 40-character head sha you reviewed: git rev-parse HEAD in your checkout, or the PR's head.sha; never a short sha>",
    "verdict": "APPROVE | REQUEST_CHANGES | COMMENT (APPROVE only with no P2+ left)",
    "what": "what the PR does, one line, at most 15 words",
    "impact": "the User impact section, concrete",
    "fit": "fits | questionable | unwanted",
    "fitNote": "the Product fit section in two or three sentences",
    "findings": [{"sev": "P1 | P2 | P3", "text": "file:line, the failure scenario"}],
    "rec": "approve | request_changes | comment | decline | dismiss_stale",
    "recNote": "why, at most 15 words",
    "body": "the drafted review body",
    "inline": [{"path": "file", "line": 1, "text": "comment on a line inside the diff"}],
    "stale": [{"login": "reviewer", "reviewId": 0, "head7": "sha7 of their review",
               "why": "one plain sentence: what they asked and where it is fixed",
               "allFixed": True, "message": "dismissal text or empty"}],
    "media": "the screenshots or videos that show the change, as the Media section asks; [] when there are none",
}

STALE_KEYS = {
    "kind": "stale",
    "pr": "<number>",
    "head": "<the full 40-character head sha you read: git rev-parse HEAD in your checkout, or the PR's head.sha; never a short sha>",
    "stage": "nudge | close",
    "what": "who asked for what, or which check fails, one line, at most 15 words",
    "waitingSince": "UTC ISO time the PR started waiting on its author",
    "stageNote": "one sentence on how long it has waited",
    "recNote": "why nudge or close now, at most 15 words",
    "body": "the comment",
}

ISSUE_KEYS = {
    "kind": "issue_triage",
    "issue": "<number>",
    "asOf": "UTC ISO time you read the issue",
    "decision": "REPLY | READY_FOR_AGENT | CLOSE | NO_REPLY",
    "type": "bug | feature request | question | other",
    "what": "what they ask, one line, at most 15 words",
    "checked": "What I checked, short",
    "findings": ["each checked point with file:line or an issue/PR number"],
    "related": "duplicates, open PRs, earlier decisions",
    "fit": "fits | questionable | unwanted",
    "fitNote": "Product fit, two or three sentences",
    "options": "the two or three ways to answer, with costs",
    "rec": "issue_reply | issue_ready | issue_close | issue_skip",
    "recNote": "which option and why, at most 15 words",
    "body": "the drafted reply; empty for NO_REPLY",
    "media": "the screenshots or videos that show the problem or the change, as the Media section asks; [] when there are none",
}

# Product fit is judged against the repository's own stated direction, whatever repo it is.
DIRECTION = ("the project's stated direction (its README, roadmap, CONTEXT.md, docs/adr/ or "
             "contributing guide, whichever it has)")
# every build fills the sandbox container's layer, which stays on the maintainer's disk until the
# session is purged, so a review builds and tests only what its diff touches
BUILD = ("build and test only what the diff touches, as the disk and the sandbox's 12 GB are shared: "
         "a web-only change gets the web checks and no cargo, a docs-only change no build at all; for a Rust "
         "change run targeted tests (the crates and tests the diff touches, never the whole workspace) with "
         "CARGO_BUILD_JOBS=4 CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0 set")

STYLE_HEAD = re.compile(r"^#{1,6}\s*posting style\b.*$", re.I | re.M)


def style_of(instructions):
    """The desk instructions' posting style section (its heading names it), or ""."""
    m = STYLE_HEAD.search(instructions or "")
    if not m:
        return ""
    rest = instructions[m.end():]
    nxt = re.search(r"^#{1,6}\s", rest, re.M)
    return rest[: nxt.start() if nxt else len(rest)].strip()


def style_section(style):
    """The maintainer's posting style, as the orchestrator passed it in the brief (else the desk
    instructions' own section): length, wording and anything else every text to post follows."""
    style = (style or "").strip()
    if not style:
        return ("Posting style: the desk instructions give none; write every text to post plainly, and follow "
                "your own setup's rules for posted text.\n\n")
    return ("Posting style: every text to post (the review body, inline comments, dismissal messages, the reply, "
            "nudge or close note) follows the maintainer's posting style, from the desk instructions, along "
            "with your own setup's rules for posted text:\n" + style + "\n\n")


def isolation(kind, number):
    """Every worker prompt starts with this: the session starts in the maintainer's own
    checkout, and /rpr checks out PR branches, so all work happens in a private worktree."""
    path = f"/tmp/{'rv' if kind == 'pr' else 'is'}-{number}"
    setup = (f"git fetch origin pull/{number}/head && git worktree add --detach {path} FETCH_HEAD"
             if kind == "pr" else f"git fetch origin main && git worktree add --detach {path} origin/main")
    return (
        "FIRST, before anything else: never change the starting checkout's branch or files (no "
        "checkout, switch, reset, stash, commit or edit there; it is the maintainer's own working "
        f"tree and other workers share it). Create a private worktree and work only in it: {setup} "
        f"(if {path} already exists, run git worktree remove --force {path} first). cd into {path} and "
        "do all reading, building and testing there; where a skill or step would check out the "
        f"branch, use {path} instead. At the end, before writing the result files described below, cd back "
        f"to the starting checkout and remove the worktree and its build output: git worktree remove --force "
        f"{path}, then rm -rf {path} and any CARGO_TARGET_DIR you set (no target dir may stay behind).\n\n")


MEDIA_PICK = 4


def media_section(rows):
    """The brief's list of the PR's or issue's media (people's only), downloaded into media/
    next to it, and the ask to pick the few that show the change."""
    if not rows:
        return ""
    lines = []
    for r in rows:
        who = " ".join(x for x in (f"by @{r['by']}" if r.get("by") else "", f"in the {r['where']}" if r.get("where") else "",
                                   (r.get("at") or "")[:10]) if x)
        what = f"{r['kind']} {who}".strip() + (f' ("{r["alt"]}")' if r.get("alt") else "") + f", url {r.get('url') or r.get('link')}"
        if r.get("file"):
            lines.append(f"- media/{r['file']}: {what}" + (f"; a frame of it: media/{r['frame']}" if r.get("frame") else ""))
        else:
            lines.append(f"- not downloaded ({r.get('why') or 'no file'}): {what}")
    return ("Media: the screenshots and videos people posted on it (description, comments, reviews; bots' left "
            "out), oldest first, are in the media folder next to this brief. Look at the images, and a video's "
            "frame, when you judge user impact and product fit, and say so when they show something the diff "
            "does not. Then pick the ones that show the change working, such as before and after screenshots or "
            "a demo video, normally uploaded by the author, and list them in your results as \"media\": "
            f"[{{\"url\": <its url below>, \"caption\": \"one line: what it shows\"}}], at most {MEDIA_PICK}, in the "
            "order to show them; leave out bot images, badges, diagrams of unrelated things and decorative "
            "images. The card shows only what you pick; an empty list when none shows the change.\n"
            + "\n".join(lines) + "\n\n")


def focus_line(focus):
    focus = (focus or "").strip()
    return f"The desk orchestrator asks this look to focus on: {focus}\n\n" if focus else ""


def pr_prompt(cfg, number, focus, result, style=""):
    repo, me = cfg["repo"], cfg["maintainer"]
    return isolation("pr", number) + focus_line(focus) + style_section(style) + (
        f"Review PR {number} of {repo} (with the /rpr skill if you have it). Run the relevant tests "
        f"and the repository's own lint and format checks; {BUILD}. Use P1/P2/P3 severities, each with file:line "
        "evidence and a concrete failure scenario. Read every existing reviewer's latest review "
        "and the author's replies, and re-verify each of your findings against them and the "
        f"current head. Then prepare the draft for the maintainer {me}: the code verdict "
        "and the head sha you reviewed; what someone using the project will notice (UI, CLI, API, "
        "defaults, new settings, changed behaviour, performance, new prompts or friction); "
        f"product fit: does it fit {DIRECTION}, and does it add a feature we may not want, "
        "extra surface, or UX degradation even when the code is sound; the drafted review "
        "body in the posting style; inline "
        "comments as path, line, text, only on lines inside the diff; and stale reviews: for "
        "every person whose latest review is CHANGES_REQUESTED on a commit older than the head, "
        "check each blocking point in the source at the head (file:line, fixing commit), not "
        "from the author's reply, and read everything that reviewer wrote after it (later "
        "reviews, inline replies, PR comments); list the review only if every point is fixed, "
        "with a dismissal message in the posting style that names the fixing commit per point. "
        f"{result_note(result)}\nKeys:\n{json.dumps(PR_KEYS, indent=1)}\n"
        "If the focus asks for a stale look (the PR waits on its author), skip /rpr and the tests: "
        "read the open change requests, failing checks and the author's last push and comment, and "
        "draft a nudge (what still blocks, one line per point; that the PR will be closed after 7 more "
        "quiet days; that a new push is welcome) or, when a nudge already went unanswered, a short close "
        "note, in the posting style. Then write that draft "
        f"instead, with these keys:\n{json.dumps(STALE_KEYS, indent=1)}\n"
        "Do not post anything to GitHub, do not merge, do not approve workflow runs, and do not "
        "push to the PR branch.")


def issue_prompt(cfg, number, focus, result, style=""):
    repo, me = cfg["repo"], cfg["maintainer"]
    return isolation("issue", number) + focus_line(focus) + style_section(style) + (
        f"Triage GitHub issue {number} of {repo} for the maintainer {me}, who has to decide how "
        f"to answer it. Read the issue and every comment (gh issue view {number} -R {repo} --json "
        "number,title,body,labels,comments,author,createdAt). Search open and closed issues and "
        "PRs for duplicates or work already in flight. Check the claim against the code at main: "
        f"for a bug, find the code path and reproduce it if that is cheap ({BUILD}); for a feature "
        "request, find what exists today and what the change would touch. Read the project's "
        "design docs (CONTEXT.md, docs/adr/ or similar) and any tracking issues a request touches. "
        "Say plainly what was reproduced and what was only read from "
        f"source. Judge product fit against {DIRECTION}. Give the two or three ways {me} could "
        "answer, with what each costs, and which you recommend. Draft the reply for the "
        "recommended option, in the posting style. For READY_FOR_AGENT the reply must state the accepted "
        "scope so an agent "
        "can pick it up. For NO_REPLY write no reply and say why none is needed. "
        f"{result_note(result)}\nKeys:\n"
        f"{json.dumps(ISSUE_KEYS, indent=1)}\n"
        "Do not post anything to GitHub, do not edit labels, do not open a PR, and do not push.")
