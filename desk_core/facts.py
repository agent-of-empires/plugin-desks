"""Where an item's hand-written words contradict what the desk knows (docs/framework.md "Notes against facts"). At each
refresh, for every live item: what its note and "now" name that merged or closed since they were written, its PRs all
over while it goes on, and a stage that its sessions do not bear out. It reports; the orchestrator corrects."""
import re
import time

from .commands import ENDED
from .times import ts
from .watch import follows, iso_at, watch_of

GRACE = 30 * 60  # seconds a thing may be so before it counts: the orchestrator is often about to write it down
# "#41", "widgets#41", "acme/widgets#41" or a PR's link
REF = re.compile(r"(?:https://github\.com/)?((?:[\w.-]+/)?[\w.-]+)?(?:#|/pull/)(\d{1,9})\b")


def known_prs(w):
    """{(repo, number): (state, when)} of the PRs the desks follow, None for one not known to be over. A merge is final;
    else the newest read counts, for an item that ended keeps a "closed" from before the PR was opened again."""
    out, read = {}, {}
    for d in {w, *w.host.workers.values()}:
        for it in d.store.items.values():
            for repo, n in follows(it):
                key, st = (repo.lower(), n), watch_of(it, repo, n)
                out.setdefault(key, None)
                state, rank = st.get("state"), (st.get("state") == "merged", st.get("t") or 0)
                if state and rank >= read.get(key, rank):
                    at = st.get("endedAt") or iso_at(st.get("t"))  # one read before the end was kept: its last read found it
                    read[key] = rank
                    out[key] = (state, at) if state in ("merged", "closed") and at else None
    return out


def named(text, repo, prs):
    """What a text names, in its words, each with its value in `prs`, or None. A name without an owner is `repo` when
    the names match, and else the only owner's in `prs`: with several, it could be any of them."""
    own = (repo or "").lower()
    for m in REF.finditer(text or ""):
        name, n = (m[1] or own).lower(), int(m[2])
        name = own if name == own.split("/")[-1] else name
        found = [x for (r, i), x in prs.items() if i == n and (r == name or ("/" not in name and r.endswith("/" + name)))]
        yield m[0], found[0] if len(found) == 1 else None


def wrong(w, it, over, now):
    """What contradicts the facts on one item, a short line each; the same line while it stays so."""
    def old(at):
        return bool(at) and now - ts(at).timestamp() >= GRACE
    out = []
    waits = it.get("waits") or {}
    for k, text, written in (("note", it.get("note"), it.get("noteAt")), ("now", it.get("now"), it.get("nowAt")),
                             ("waits", waits.get("for"), waits.get("since"))):
        for ref, (state, at) in ((r, x) for r, x in named(text, it.get("repo"), over) if x) if written else ():
            if at > written and old(at):
                out.append(f'"{k}" names {ref}, which {"" if state == "merged" else "was "}{state} after it was written')
    prs = follows(it)
    about = [st for _, st in named(waits.get("for"), it.get("repo"), {(r.lower(), n): watch_of(it, r, n) for r, n in prs})]
    if (waits.get("on") == "checks" and old(waits["since"]) and about  # a wait that names no PR of it may be for other checks
            and all(st and st.get("state") == "open" and st.get("ci") in ("success", "failure", "cancelled", "none") and old(st.get("ciStill")) for st in about)):
        out.append(f'it waits for {waits["for"]}, and no check runs')
    if prs and all(over.get((r.lower(), n)) and old(over[r.lower(), n][1]) for r, n in prs) and not it.get("card"):
        out.append("every PR of it has merged or closed, and it is still open")
    live = [s for s in w.item_sessions(it) if s.get("state") == "running" and s.get("lastStatus")]
    group, stage = w.desk.stage_group(it.get("stage")), it.get("stage")
    if live and it.get("state") == "active" and not it.get("parked") and (not it.get("stageAt") or old(it["stageAt"])) and all(old(s.get("statusAt")) for s in live):
        runs = [s for s in live if s["lastStatus"] == "Running"]
        if not group and not runs:
            out.append(f'stage "{stage}", but none of its sessions runs, since {max(s["statusAt"] for s in live)}')
        if group and runs:
            out.append(f'stage "{stage}", but its session {runs[0]["session"]} runs, since {runs[0]["statusAt"]}')
    return list(dict.fromkeys(out))


def contradictions(w):
    over, now = known_prs(w), time.time()
    rows = ((it["key"], wrong(w, it, over, now)) for it in w.store.items.values() if it.get("state") not in ENDED)
    return [{"key": k, "what": what} for k, what in rows if what]


def check(w):
    """At a refresh: the contradictions that were not there at the last one are an event."""
    for s in w.store.data["sessions"].values():
        s.setdefault("statusAt", w.iso_now())  # one from before this was kept
    rows, told = contradictions(w), w.store.data["look"].get("wrong") or {}
    new = [{"key": r["key"], "what": what} for r in rows if (what := [x for x in r["what"] if x not in told.get(r["key"], [])])]
    w.store.data["look"]["wrong"] = {r["key"]: r["what"] for r in rows}
    if new:
        w.event({"type": "contradictions", "items": new}, wake=False)
