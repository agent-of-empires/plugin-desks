"""The Review desk's worker: the core Worker (desk_core/worker.py) plus what the review desk does
that a declaration does not say. It reads the watched repositories' open PRs and issues for its
cards (facts.py: heads, closes, CI, the fork CI card, stacks), keeps its review sessions (one per
review, each writing one results file), follows a card when its PR moves or closes, keeps the
orchestrator's placement of each card (section, note, body, rec), and works out how each card
reads on the shared page (page.py). Decisions go the core's way (flow.py): a click records one,
the orchestrator takes it and runs one guarded command per effect (commands.py)."""
import json
import os
import re
import shlex
import shutil
import threading
import time
from datetime import datetime, timezone

from desk_core import flow
from desk_core.config import QUOTA_FLOOR, REPO_RE
from desk_core.gh import GhError, RateLimited, short_reason
from desk_core.orchestrator import QUOTA_NOTE, clip
from desk_core.rpc import log
from desk_core.worker import RECENT, Worker, now, stamp

from . import page
from .commands import CommandError
from .drafts import diff_lines
from .facts import Facts, iso, latest_reviews, login, merge_facts, ts
from .keys import card_key
from .media import Media
from .media import collect as media_collect
from .media import source as media_source
from .prompts import issue_prompt, media_section, pr_prompt, style_of

DAY = 86400
DONE_KEEP = 14 * DAY  # a done card stays this long after its item is merged or closed
ACTIVE = ("running",)  # an attached review session with no card yet
SESSION_CAP = re.compile(r"at most (\d+) desk sessions", re.I)
REVIEW_MEDIA_SECONDS = 30  # downloads for a review's brief; review.review.start answers within 60 s
ITEM_PATH = re.compile(r"^repos/([^/]+/[^/]+)/(?:pulls|issues)/(\d+)(?:[/?]|$)")
HEAD_PATH = re.compile(r"(?:/commits/|head_sha=)([0-9a-f]{40})")
CACHE_FILE = "github-cache.json"
CACHE_BYTES = 8 * 1024 * 1024
# decisions that can write to GitHub: the click must come from the card as it is now
POSTS = {"approve", "approve_over", "approve_queue", "merge_admin", "request_changes", "comment", "dismiss_stale",
         "post_decline", "merge", "ci_approve", "issue_reply", "issue_ready", "issue_close", "stale_nudge", "stale_close"}
REWRITES = ("approve", "request_changes", "comment", "decline")  # what Send back can rewrite a review as
AS_WORDS = {"approve": "an approval", "request_changes": "a change request", "comment": "a comment",
            "decline": "a decline"}


class LookupFailed(Exception):
    """An item GitHub cannot give: not found, closed, or the read failed."""


def short_repo(repo, watched):
    """repo as a few characters for a session title: "" when it is the only one watched; else
    its name without the owner spelled at either end ("Acme-Corp-API" of AcmeCorp: "api")
    or a prefix every watched name shares, in lower case."""
    owner, _, name = (repo or "").partition("/")
    others = {r.lower() for r in watched or ()}
    if not name or others <= {repo.lower()}:
        return ""
    flat = lambda xs: re.sub(r"[^a-z0-9]", "", "".join(xs).lower())

    def tokens(nm):
        t = [x for x in re.split(r"[-_.]+", nm) if x]
        for i in range(1, len(t)):
            if flat(t[:i]) == flat([owner]):
                return t[i:]
            if flat(t[-i:]) == flat([owner]):
                return t[:-i]
        return t
    mine = tokens(name)
    names = [tokens(r.split("/", 1)[-1]) for r in watched or () if "/" in r] + [mine]
    shared = 0
    while all(len(n) > shared + 1 and n[shared].lower() == mine[shared].lower() for n in names) and len(names) > 1:
        shared += 1
    return "-".join(mine[shared:]).lower() or name.lower()


def untitled(x):
    """A card or session named only "#N": made while the facts lacked its item."""
    t = str(x.get("title") or "").strip()
    return not t or bool(re.fullmatch(r"#\d+", t))


def moved_text(was, live):
    return (f"New commits: the PR is at {live[:7]}, and the draft reviewed {was[:7] or 'an older head'}. "
            "The draft can't be posted.")


def stack_of(open_prs, repo, num):
    """Where a PR sits in a stack of the repository's own branches: the PR its base branch is
    the head of ("on"), the PRs based on its head ("next"), and its base when that is not the
    default branch. None for a PR on the default branch with nothing on top."""
    p = open_prs.get(f"{repo}#{num}") or {}
    if not p:
        return None
    own = lambda x: ((x.get("head") or {}).get("repo") or {}).get("full_name", repo).lower() == repo.lower()
    mine = [x for k, x in open_prs.items() if k.startswith(f"{repo}#") and own(x)]
    base = (p.get("base") or {}).get("ref") or ""
    head = (p.get("head") or {}).get("ref") or ""
    default = ((p.get("base") or {}).get("repo") or {}).get("default_branch")
    on = next((x["number"] for x in mine if (x.get("head") or {}).get("ref") == base and x["number"] != p.get("number")), None)
    nxt = sorted(x["number"] for k, x in open_prs.items() if k.startswith(f"{repo}#") and own(p) and head
                 and (x.get("base") or {}).get("ref") == head)
    out = {}
    if on:
        out["on"] = on
    if nxt:
        out["next"] = nxt[:5]
    if on or (default and base and base != default):
        out["base"] = base
    return out or None


def wait_on(fact, me):
    """Whom an open PR waits on, from its facts: "author" while a change request stands at its
    head (no push since), "review" while someone other than the maintainer is asked to review."""
    if not fact:
        return None
    if any(r.get("state") == "CHANGES_REQUESTED" and r.get("atHead") for r in fact.get("reviews") or []):
        return "author"
    if [u for u in fact.get("requested") or [] if u != me] or any(fact.get("teams") or {}):
        return "review"
    return None


def cant_text(c, state):
    """Why a click can't act on a card, in its own words."""
    if state not in ("decided", "working", "with_reviewer", "done", "set_aside", "closed"):
        if c.get("headMoved") and c.get("kind") == "issue":
            return "Nothing posted: someone commented after this draft. Review it again, or set it aside."
        if c.get("headMoved"):
            return "Nothing posted: the PR has new commits since this draft. Review it again, or set it aside."
        if c.get("noDraft"):
            return "Nothing posted: this card has no draft. Open the review session, or review it again."
    return {"decided": "Nothing done: it is decided and queued for the orchestrator; Undo it first to change it.",
            "working": "Nothing done: the orchestrator is carrying out your decision now.",
            "with_reviewer": "Nothing done: it is with the reviewer; wait for it to come back.",
            "set_aside": "Nothing done: it is set aside. Bring it back first.",
            "closed": "Nothing done: its review session is closed. Bring it back first.",
            "done": "Nothing done: it is decided already."}.get(state, f"Nothing done: that does not apply to a card that is {state}.")


def job_session(s):
    """A session the orchestrator put on a job item (the core's record), not a review session."""
    return "kind" not in s


def job_group(it):
    st = it.get("state") or "active"
    if st in ("open", "failed"):
        return "task" if (it.get("card") or {}).get("kind") == "task" else "need"
    return "done" if st in (*flow.ENDED, "set_aside") else "wait"


def job_chip(it):
    st = it.get("state") or "active"
    words = {"decided": ("queued", "warn"), "working": ("working", "warn"), "failed": ("failed", "err"),
             "set_aside": ("set aside", "quiet"), "done": ("done", "quiet"), "dropped": ("dropped", "quiet")}
    if st in words:
        return {"label": words[st][0], "tone": words[st][1], **({"spin": True} if st == "working" else {})}
    return {"label": it.get("stage") or "job", "tone": "plain"}


def job_status(it):
    st, result = it.get("state") or "active", it.get("result")
    title = {"decided": "Queued", "working": "Working", "failed": "Failed", "done": "Done", "dropped": "Dropped",
             "set_aside": "Set aside"}.get(st)
    if not title:
        return None
    return {"tone": "err" if st == "failed" else "info", "title": title,
            **({"text": result} if result and st in ("failed", "done", "dropped") else {})}


class ReviewWorker(Worker):
    LookupFailed = LookupFailed

    def __init__(self, desk, *a, **kw):
        super().__init__(desk, *a, **kw)
        self.facts = {"prs": [], "ci": {}, "open_prs": {}, "open_issues": {}}
        self.by_repo = {}  # repo -> its last facts
        self.cache = {}
        self.media_loading = set()
        self.media_box = Media(os.path.join(os.path.dirname(os.path.abspath(self.store.path)), "media"))
        self.store.data["orch"].setdefault("view", {"cards": {}, "at": None})
        if not isinstance(self.view.get("cards"), dict):
            self.view["cards"] = {}

    @property
    def view(self):
        """The orchestrator's placement of each card: {section, note, body, bodyFor, rec} by key."""
        return self.store.data["orch"]["view"]

    def place(self, key, card):
        """The orchestrator's section, note, body and pick for a card; one it leaves out keeps
        the earlier one (a note is cleared only by sending an empty one)."""
        v = self.view["cards"]
        old = v.get(key) or {}
        v[key] = {**{k: x for k, x in old.items() if k in ("body", "bodyFor", "rec", "section", "note")}, **card}
        self.view["at"] = iso(now())

    def section(self, key):
        return page.section_of({**(self.store.items.get(key) or {}), **self.placed(key)})

    def placed(self, key):
        v = self.view["cards"].get(key) or {}
        return {k: v[k] for k in ("section", "note") if v.get(k)}

    # the page ------------------------------------------------------------------------------
    def again_of(self, c):
        """What the desk is doing about a card whose draft can't be used as is (new commits, no
        draft): a new review running, held up by the pause, asked for by the maintainer, or
        waiting on the orchestrator."""
        if c.get("kind") not in ("pr", "stale", "issue") or c.get("state") in ("done", "closed"):
            return None
        if not (c.get("headMoved") or c.get("noDraft")):
            return None
        kind, repo, n = ("issue" if c["kind"] == "issue" else "pr"), c.get("repo") or "", str(c.get("num"))
        same = lambda i: (i.get("repo") or "") == repo and i.get("kind") == kind and str(i.get("num")) == n
        running = [s for s in self.store.data["sessions"].values() if same(s) and s["state"] in ACTIVE
                   and s["session"] != c.get("session")]
        if running:
            s = max(running, key=lambda s: s.get("created") or "")
            return {"state": "running", "session": s["session"], "head7": (s.get("head") or "")[:7],
                    "since": s.get("created")}
        if self.paused():
            return {"state": "paused"}
        if c.get("reviewAgain"):
            return {"state": "asked", "since": c["reviewAgain"]}
        return {"state": "waiting"}

    def page_card(self, c):
        """A card as review.state gives it: what the desk does about a draft that can't be used,
        and a closed session's record without its kept session record."""
        extra = {}
        if (a := self.again_of(c)):
            extra["again"] = a
        if c.get("closed"):
            extra["closed"] = {k: v for k, v in c["closed"].items() if k != "worker"}
        return {**c, **extra} if extra else c

    def project(self, c):
        """The core's card on an item (item["card"]): what the shared page shows and what a
        decision is bound to. Kept up to date from the review's own fields."""
        v = self.view["cards"].get(c["key"]) or {}
        rec = v.get("rec") or c.get("rec")
        card = {"kind": c.get("kind"), "n": len(c.get("qa") or []) + 1, "head": c.get("head") or "",
                "asOf": c.get("asOf"), "body": v.get("body") or "", "shown": page.shown_of(c),
                "ticks": page.ticks_of({**c, "rec": rec}), "rec": rec, "offer": list(c.get("offer") or []),
                "ready": c.get("ready"), "queue": c.get("queue"), **({"admin": c["admin"]} if c.get("admin") else {}),
                **({"media": c["media"]} if c.get("media") else {})}
        c["card"] = {k: x for k, x in card.items() if x not in (None, "", [], {})}
        return c

    def job_item(self, it, rank):
        """A job item as the shared page gets it: the core's item, with the group, chip and status
        the review page reads."""
        out = {k: v for k, v in it.items() if k not in ("decision", "card") and v not in (None, "", [], {})}
        out.update({"group": job_group(it), "chip": job_chip(it), "rank": rank, "history": it.get("history") or []})
        status = job_status(it)
        if status:
            out["status"] = status
        if it.get("card"):
            out["card"] = it["card"]
        if it.get("decision"):
            out["decision"] = it["decision"]
        return out

    def page_item(self, c, rank):
        """The item as the shared page gets it: the review's fields it shows, the group and status
        worked out here, and the orchestrator's note and body."""
        if c.get("job"):
            return self.job_item(c, rank)
        x = {**self.page_card(c), **self.placed(c["key"])}
        self.project(c)
        out = {k: c[k] for k in ("key", "title", "url", "repo", "author", "state", "result", "updatedAt", "session",
                                 "setAsideAt", "card", "decision", "updates", "lastUpdate", "about", "origin",
                                 "originUrl", "now")
               if c.get(k) not in (None, "", [], {})}
        if c.get("kind") != "ci":
            out["num"] = c.get("num")
        else:
            out["title"] = c.get("title") or f"Fork CI: {c.get('repo')}"
            out["ref"] = "CI"  # a repository's fork CI card has no number
        if c.get("state") == "done" and (c.get("itemClosedAt") or c.get("closedAt")):
            out["closedAt"] = c.get("itemClosedAt") or c.get("closedAt")
        if x.get("note"):
            out["note"] = x["note"]
        if c.get("sessionClosed"):
            out["sessionGone"] = c["sessionClosed"]  # its review session went before a usable draft
        out["group"] = page.group_of(x)
        status = page.status_of(x, x.get("note") or "")
        if status:
            if status.get("text") and status["text"] == out.get("result"):
                out.pop("result")  # said once, in the state line
            out["status"] = status
        out["chip"] = page.chip_of(x)
        related = page.related_of(c)
        if related:
            out["related"] = related
        if c.get("back") and not c["back"].get("seen"):
            out["badge"] = c["back"]["kind"]
        if (x.get("again") or {}).get("state") == "running" and x["again"].get("session"):
            new = {"label": "New review", "session": x["again"]["session"],
                   **({"text": f"at {x['again']['head7']}"} if x["again"].get("head7") else {})}
            out["related"] = [*out.get("related", []), new]
        out["card"] = {**out.get("card", {}), "primary": page.primary_of({**x, "rec": out["card"].get("rec")})}
        if c.get("decision"):
            out["decision"] = {**{k: c["decision"].get(k) for k in ("action", "at", "takenAt", "note")
                                  if c["decision"].get(k)}, "label": page.did(c["decision"])}
        out["history"] = page.history_of(c)
        out["rank"] = rank
        return out

    def page_items(self):
        """Every card for the page, in the list's order: Needs you in the orchestrator's order
        (cards back from the reviewer first until opened), In progress with his own follow-ups
        first, Done and set aside newest first."""
        rank = {k: i for i, k in enumerate(self.store.data["orch"]["order"])}
        groups = {"need": [], "task": [], "wait": [], "done": []}
        for c in self.store.items.values():
            x = {**c, **self.placed(c["key"])}
            groups[job_group(c) if c.get("job") else page.group_of(x)].append(c)

        def wait_rank(c):
            x = {**self.page_card(c), **self.placed(c["key"])}
            return 0 if c.get("state") in page.BUSY else 1 if page.renewing(x) or c.get("headMoved") or c.get("state") == "closed" else 2
        base = lambda c: (rank.get(c["key"], len(rank)), c.get("updatedAt") or "")
        need = sorted(groups["need"], key=lambda c: (0 if c.get("back") and not c["back"].get("seen") else 1, *base(c)))
        wait = sorted(groups["wait"], key=lambda c: (wait_rank(c), *base(c)))
        done = sorted(groups["done"], key=lambda c: str(c.get("doneAt") or c.get("setAsideAt") or (c.get("closed") or {}).get("at")
                                                         or c.get("updatedAt") or ""), reverse=True)
        out = {}
        for i, c in enumerate(need + groups["task"] + wait + done):
            out[c["key"]] = self.page_item(c, i)
        return out

    def page_buttons(self, it):
        """The buttons of the card itself (the page gets its projection, which lacks the review's
        fields the buttons' conditions read)."""
        c = self.store.items.get(it["key"])
        return flow.buttons(self.desk, c) if c else []

    def needs_you(self):
        # the overview counts the maintainer's tasks with what needs him
        return [it for it in self.page_items().values() if it.get("group") in ("need", "task")]

    def session_lines(self):
        return self.desk_sessions()

    def show_media(self, key):
        if (self.store.items.get(key) or {}).get("job"):
            return super().show_media(key)  # the session's own files, as on any desk
        if key in self.store.items:
            self.want_media(key)

    # GitHub reads ----------------------------------------------------------------------------
    def diff_lines_at(self, repo, n, head):
        """{path: [new-side lines a review comment can sit on]} for the PR's diff at head."""
        key = f"difflines:{repo}#{n}:{head}"
        if key not in self.cache:
            try:
                files = self.gh.get_all(f"repos/{repo}/pulls/{n}/files", etag=False)
            except GhError as e:
                raise CommandError(f"GitHub could not list {repo}#{n}'s files: {short_reason(e)}") from None
            self.cache[key] = {f.get("filename"): sorted(diff_lines(f.get("patch"))) for f in files if f.get("filename")}
        return {k: set(v) for k, v in self.cache[key].items()}

    def read_github(self):
        """One pass per watched repo. A repo whose read fails keeps its last facts and is
        reported (one short reason each); a rate limit, or the quota floor, stops the pass and
        every repo not yet read keeps its last facts. Returns (errors, RateLimited or None)."""
        data = self.store.data
        errors, self.read_repos, limited, used = [], set(), None, set()
        watch = self.watched()
        st = data["status"]
        st["reading"] = {"since": iso(now()), "repos": len(watch), "done": 0, "requests": 0}
        base = self.gh.stats["requests"] + self.gh.stats.get("graphql", 0)
        self.gh.progress = lambda: self.read_progress(base)
        self.push()
        try:
            for i, repo in enumerate(watch):
                on = (data.get("factCards") or {}).get(repo.lower()) or {}
                f = Facts(self.gh, {**self.cfg, "repo": repo}, cache=self.cache,
                          ci_cards=on.get("ci", True), pinned=self.pinned(repo))
                # a repo the desk has no facts for shows its listing while the rest is read
                listed = None if repo in self.by_repo else (lambda part, repo=repo: self.read_step(repo, part))
                try:
                    self.by_repo[repo] = f.run(on_listed=listed)
                    self.read_repos.add(repo)
                except RateLimited as e:
                    limited = e
                    break
                except Exception as e:  # never half-applied: this repo's cards stay as they were
                    errors.append({"repo": repo, "reason": short_reason(e),
                                   "detail": clip(getattr(e, "detail", None) or str(e), 1000)})
                finally:
                    used |= f.used
                st["reading"]["done"] = i + 1
                if i + 1 < len(watch):
                    self.read_step()
        finally:
            self.gh.progress = None
            st["reading"] = None
        self.by_repo = {r: f for r, f in self.by_repo.items() if r in watch}
        self.facts = merge_facts(self.by_repo.values())
        if limited:
            unread = [r for r in watch if r not in self.read_repos]
            if unread:
                self.orch.note(f"{', '.join(unread)} keep their last facts until the quota resets.")
        if self.read_repos and not limited and not errors:
            # a full pass: keep only what open items use, here and in the kept answers
            for k in [k for k in self.cache if k not in used]:
                del self.cache[k]
            self.gh.etags = type(self.gh.etags)((p, v) for p, v in self.gh.etags.items() if self.open_path(p))
            self.clear_quota_notes()
        return errors, limited

    def read_step(self, repo=None, listed=None):
        """Mid-read: after a repo is read, or a first read's listing (listed), what is known so
        far reaches the page; a repo not read yet keeps its last facts and its cards."""
        if listed is not None:
            self.by_repo[repo] = listed
        watch = self.watched()
        self.facts = merge_facts(f for r, f in self.by_repo.items() if r in watch)
        self.apply_cards(self.facts)
        self.save()
        self.push()

    def prune(self):
        """After a read: the cards follow the facts (apply_cards)."""
        self.apply_cards(self.facts)

    def pinned(self, repo):
        """Numbers of the repo's items that get full facts whatever their age: a live card (not
        decided), a running review session, or one the orchestrator put in its Needs you order."""
        mine = lambda x: (x.get("repo") or "").lower() == repo.lower()
        out = {str(c.get("num")) for c in self.store.items.values() if mine(c) and c.get("state") != "done"}
        out |= {str(s.get("num")) for s in self.store.data["sessions"].values() if mine(s) and s.get("state") in ACTIVE}
        for key in self.store.data["orch"]["order"] or []:
            m = re.match(r"^(.+)#[msi]?(\d+)$", str(key))
            if m and m.group(1).lower() == repo.lower():
                out.add(m.group(2))
        return {int(n) for n in out if n.isdigit()}

    def open_path(self, path):
        """A kept answer still worth keeping: not about one PR, issue or head, or about an open one."""
        m = ITEM_PATH.match(path)
        if m:
            return f"{m.group(1)}#{m.group(2)}" in self.facts["open_prs"] or f"{m.group(1)}#{m.group(2)}" in self.facts["open_issues"]
        h = HEAD_PATH.search(path)
        return not h or h.group(1) in {p["head"]["sha"] for p in self.facts["open_prs"].values()}

    def clear_quota_notes(self):
        """Card notes the orchestrator wrote about GitHub's quota go once reads work again, so
        the card shows its next note about the card itself."""
        for key, v in self.view["cards"].items():
            if v.get("note") and QUOTA_NOTE.search(v["note"]):
                log(f"{key}: dropped the note {v['note']!r}: GitHub reads work again")
                v["note"] = ""

    def load_cache(self):
        """ETags, facts and permissions from the last run, so a restart is not a full read."""
        try:
            with open(self.cache_path()) as f:
                d = json.load(f)
        except (OSError, ValueError):
            return
        if not isinstance(d, dict) or d.get("v") != 1:
            return
        self.gh.load_etags(d.get("etags"))
        self.cache.update(d.get("facts") or {})
        self.perms.update({r: tuple(v) for r, v in (d.get("perms") or {}).items() if isinstance(v, list) and len(v) == 2})

    def save_cache(self):
        etags = self.gh.dump_etags()
        out = {"v": 1, "facts": self.cache, "perms": self.perms, "etags": etags}
        text = json.dumps(out, separators=(",", ":"))
        while len(text) > CACHE_BYTES and out["etags"]:
            out["etags"] = out["etags"][len(out["etags"]) // 2 + 1:]  # the older half goes first
            text = json.dumps(out, separators=(",", ":"))
        if len(text) > CACHE_BYTES:
            return  # the facts alone are too big to keep: the next start reads afresh
        tmp = self.cache_path() + ".tmp"
        try:
            with open(tmp, "w") as f:
                f.write(text)
            os.replace(tmp, self.cache_path())
        except OSError as e:
            log(f"saving {CACHE_FILE}: {e}")

    def apply_cards(self, facts):
        """Fork CI cards from facts; drop cards of closed items and old decided ones; mark PR
        cards whose head moved (the click would be refused) and drop merge cards whose head moved
        (the orchestrator writes a new one if the PR is still ready)."""
        cards = self.store.items
        open_prs, open_issues = facts["open_prs"], facts["open_issues"]
        self.name_cards(open_prs, open_issues)
        computed = dict(facts["ci"])
        read = self.read_repos
        ci_at = {(p["repo"], str(p["num"])): p for p in facts.get("prs") or [] if p.get("ci")}
        facts_at = {(p["repo"], str(p["num"])): p for p in facts.get("prs") or []}
        for c in cards.values():
            p = ci_at.get((c.get("repo"), str(c.get("num"))))
            if c.get("kind") in ("pr", "stale") and p and p.get("head") == c.get("head7"):  # CI at the card's head
                c["checks"] = {k: p["ci"].get(k) for k in ("state", "failing", "pending")}
            if c.get("kind") in ("pr", "stale") and c.get("repo") in read:
                w = wait_on(facts_at.get((c.get("repo"), str(c.get("num")))), self.cfg["maintainer"])
                if w:
                    c["waitOn"] = w
                else:
                    c.pop("waitOn", None)
        for key in [k for k, c in cards.items() if c.get("kind") == "ci" and c.get("repo") in read]:
            if key not in computed and cards[key].get("state") not in ("decided", "working", "done") and key not in self.deciding:
                self.forget(key)
        for key, new in computed.items():
            old = cards.get(key)
            if (old and old.get("state") in ("decided", "working")) or key in self.deciding:
                continue
            if old and old.get("state") == "done" and old.get("head") == new.get("head") and new.get("kind") != "ci":
                continue
            if old and self.same(old, new):
                continue
            new.update({"key": key, "state": "open", "createdAt": (old or {}).get("createdAt") or iso(now()),
                        "updatedAt": stamp()})
            cards[key] = new
        for key, c in list(cards.items()):
            kind, repo = c.get("kind"), c.get("repo") or ""
            n = f"{repo}#{c.get('num')}"
            if c.get("state") in ("decided", "working") or key in self.deciding:
                continue  # the orchestrator's re-check and the guarded commands see a move or a close
            if c.get("state") == "done" and kind == "ci":
                if c.get("doneAt") and (now() - ts(c["doneAt"])).total_seconds() > DAY:
                    self.forget(key)  # a repository's CI card has no item to close
            elif c.get("state") == "done":
                # the record of what was decided at which head: kept while the item is open
                if repo in read:
                    self.done_item(key, c, open_prs if kind != "issue" else open_issues, n)
            elif repo not in read:
                continue  # not watched (a card it started or wrote there), or this pass could not read it
            elif kind in ("pr", "stale", "merge") and n not in open_prs:
                self.forget(key)
            elif kind == "issue" and n not in open_issues:
                self.forget(key)
            elif kind == "merge" and c.get("state") in ("open", "set_aside", "failed") \
                    and (open_prs.get(n) or {}).get("head", {}).get("sha") not in (None, c.get("head")):
                live = open_prs[n]["head"]["sha"]
                self.forget(key)
                self.orch.event({"type": "head_moved", "key": key, "head": live[:7],
                                 "note": "its merge card is gone; write a new one with review.card.put kind merge "
                                         "if it is still ready and the instructions want it"}, wake=False)
            elif kind in ("pr", "stale") and c.get("state") in ("open", "set_aside", "failed"):
                if c.get("offer") and (open_prs.get(n) or {}).get("head", {}).get("sha") not in (None, c.get("head")):
                    c.pop("offer", None)  # Approve and queue was offered at the old head
                live = (open_prs.get(n) or {}).get("head", {}).get("sha")
                if live and live != c.get("head") and (not c.get("headMoved") or c.get("movedTo") != live[:7]):
                    self.moved(c, live)
        reads = {r.lower() for r in read}
        open_items = {k.lower() for k in open_prs} | {f"i:{k.lower()}" for k in open_issues}

        def still(s):
            k = f"{s.get('repo')}#{s.get('num')}".lower()
            return (str(s.get("repo") or "").lower() not in reads
                    or (f"i:{k}" if s.get("kind") == "issue" else k) in open_items)
        self.store.data["skips"] = [s for s in self.store.data["skips"] if still(s)]  # a merged or closed item's skip goes
        for c in cards.values():
            if c.get("kind") in ("pr", "stale") and c.get("repo") in read:
                stack = stack_of(open_prs, c["repo"], c.get("num"))
                if stack:
                    c["stack"] = stack
                else:
                    c.pop("stack", None)

    def done_item(self, key, c, open_now, n, closed_at=None):
        """A done card's item, read now: while it is open the card stays; once it is merged or
        closed the card goes DONE_KEEP after that."""
        if n in open_now:
            c.pop("itemClosedAt", None)  # reopened
            return
        c.setdefault("itemClosedAt", closed_at or iso(now()))
        if (now() - ts(c["itemClosedAt"])).total_seconds() > DONE_KEEP:
            self.forget(key)

    def forget(self, key):
        """A card gone, with its place in the orchestrator's view and its review session's binding."""
        super().forget(key)
        self.view["cards"].pop(key, None)
        for s in self.store.data["sessions"].values():
            if s.get("card") == key:
                s["card"] = None
                s["key"] = None

    def watch_changed(self, old, new):
        """The orchestrator stopped watching a repository: its cards go (not a decided one)."""
        dropped = {r.lower() for r in old} - {r.lower() for r in new}
        log(f"watch: {old} -> {new}")
        for key in [k for k, c in self.store.items.items() if (c.get("repo") or "").lower() in dropped
                    and not c.get("job") and c.get("state") not in ("decided", "working") and k not in self.deciding]:
            self.forget(key)

    def moved(self, c, live, result=None):
        """The PR has new commits (or the issue a new comment): the draft can't post. The card waits
        in In progress for a new review unless the orchestrator places it again."""
        c.update({"state": "failed", "headMoved": True, "updatedAt": stamp(),
                  "result": result or moved_text(c.get("head") or "", live), **({"movedTo": live[:7]} if live else {})})
        for k in ("back", "pinned", "setAsideAt"):
            c.pop(k, None)
        v = self.view["cards"].get(c.get("key")) or {}
        if v.get("section") in ("needs_you", "waiting"):
            del v["section"]

    @staticmethod
    def same(a, b):
        if a.get("kind") == "ci":
            ha = sorted((i["num"], i["head"]) for i in a.get("items") or [])
            hb = sorted((i["num"], i["head"]) for i in b.get("items") or [])
            return ha == hb
        return a.get("head") == b.get("head")

    @staticmethod
    def card_sig(c):
        """What a card body is about: its body is outdated once this changes."""
        checks = c.get("checks") or {}
        return json.dumps([c.get("head"), c.get("state"), c.get("verdict"), c.get("rec"), c.get("draftFor"),
                           checks.get("state"), sorted(checks.get("failing") or []),
                           [(i.get("num"), i.get("head7")) for i in c.get("items") or []]])

    def name_cards(self, open_prs, open_issues):
        """Cards and review sessions made while the facts lacked their item get its title and
        author from the facts once they have them."""
        for x in [*self.store.items.values(), *self.store.data["sessions"].values()]:
            if x.get("kind") not in ("pr", "stale", "issue") or not (untitled(x) or not x.get("author")):
                continue
            src = open_issues if x["kind"] == "issue" else open_prs
            f = src.get(f"{x.get('repo') or ''}#{x.get('num')}")
            if not f:
                continue
            if untitled(x) and f.get("title"):
                x["title"] = f["title"]
            if not x.get("author") and login(f):
                x["author"] = login(f)

    def lookup(self, repo, kind, n):
        """The open PR or issue as GitHub's REST answer: from the facts, else read now."""
        if not REPO_RE.match(repo) or kind not in ("pr", "issue"):
            raise LookupFailed("needs repo (owner/repo) and kind (pr or issue)")
        try:
            n = int(n)
        except (TypeError, ValueError):
            raise LookupFailed(f"num {n!r} is not a number") from None
        src = (self.facts.get("open_prs") if kind == "pr" else self.facts.get("open_issues")) or {}
        if f"{repo}#{n}" in src:
            return src[f"{repo}#{n}"]
        return self.read_one(repo, kind, n)

    def read_one(self, repo, kind, n):
        """Read one PR or issue from GitHub now and keep it in the facts, so its card, head check
        and title follow GitHub without waiting for the next read of the whole watched set."""
        try:
            raw = self.gh.get(f"repos/{repo}/{'pulls' if kind == 'pr' else 'issues'}/{n}") or {}
        except GhError as e:
            raise LookupFailed(f"GitHub could not read {repo} {kind} {n}: {short_reason(e)}") from e
        if not raw.get("number"):
            raise LookupFailed(f"GitHub has no {kind} {n} in {repo}")
        if kind == "issue" and raw.get("pull_request"):
            raise LookupFailed(f"{repo}#{n} is a pull request; start it with kind pr")
        open_key = "open_prs" if kind == "pr" else "open_issues"
        parts = [self.facts] + ([self.by_repo[repo]] if repo in self.by_repo else [])
        for f in parts:
            if raw.get("state") == "open":
                f.setdefault(open_key, {})[f"{repo}#{n}"] = raw
            else:
                f.setdefault(open_key, {}).pop(f"{repo}#{n}", None)
        self.item_changed(repo, kind, n, raw)
        if raw.get("state") != "open":
            raise LookupFailed(f"{repo} {kind} {n} is {raw.get('state') or 'not open'}")
        return raw

    def item_changed(self, repo, kind, n, raw):
        """One item read now: its cards follow it (a moved head, a close, a title)."""
        live = (raw.get("head") or {}).get("sha") if kind == "pr" else None
        for key, c in list(self.store.items.items()):
            if c.get("repo") != repo or str(c.get("num")) != str(n) or key in self.deciding \
                    or c.get("state") in ("decided", "working"):
                continue
            if (c.get("kind") == "issue") != (kind == "issue"):
                continue
            if c.get("state") == "done":
                n_key = f"{repo}#{n}"
                self.done_item(key, c, {n_key} if raw.get("state") == "open" else set(), n_key,
                               closed_at=raw.get("merged_at") or raw.get("closed_at"))
                continue
            if raw.get("state") != "open":
                self.forget(key)
                continue
            if untitled(c) and raw.get("title"):
                c["title"] = raw["title"]
            if live and c.get("kind") in ("pr", "stale") and c.get("state") in ("open", "set_aside", "failed") \
                    and c.get("head") and live != c["head"] and c.get("movedTo") != live[:7]:
                self.moved(c, live)
        if raw.get("state") != "open":  # its skip goes too
            self.store.data["skips"] = [s for s in self.store.data["skips"] if not (
                str(s.get("repo") or "").lower() == repo.lower() and str(s.get("num")) == str(n)
                and (s.get("kind") == "issue") == (kind == "issue"))]

    def review_blockers(self, card, repo, n, author):
        """For display: whose change request stands, and whether only a dismissal is left."""
        blocked, dismiss_only = "", False
        try:
            latest = latest_reviews([r for r in self.gh.get_all(f"repos/{repo}/pulls/{n}/reviews")
                                     if login(r) != author])
            cr = sorted(u for u, r in latest.items()
                        if r["state"] == "CHANGES_REQUESTED" and u != self.cfg["maintainer"])
            blocked = " and ".join(f"{u}'s change request" for u in cr)
            mine = latest.get(self.cfg["maintainer"])
            dismiss_only = bool(mine and mine.get("commit_id") == card["head"] and card.get("stale"))
        except GhError as e:
            log(f"reviews for #{n}: {e}")
        card.update({"blocked": blocked, "dismissOnly": dismiss_only})

    # sessions ---------------------------------------------------------------------------------
    def desk_sessions(self):
        """Every desk session that still exists: review sessions and the orchestrator(s)."""
        data, o = self.store.data, self.store.data["orch"]
        out = []
        for sid, s in data["sessions"].items():
            if job_session(s):
                out.append({"id": sid, "title": s.get("title"), "key": s.get("key"), "role": s.get("role") or "job",
                            "since": s.get("created"), "state": s.get("state"), "profile": self.profile_of(sid) or "default",
                            "tool": s.get("tool") or "", "purge": self.purge_cmd(sid)})
                continue
            out.append({"id": sid, "title": s.get("sessionTitle"), "repo": s.get("repo"), "kind": s["kind"],
                        "num": int(s["num"]), "item": s.get("title") or "", "author": s.get("author") or "",
                        "since": s.get("created"), "state": s["state"], "card": s.get("card"), "key": s.get("card"),
                        "role": s.get("role") or "review", "profile": self.profile_of(sid) or "default",
                        "tool": s.get("tool") or "", "purge": self.purge_cmd(sid),
                        **({"awaitingRemoval": True} if s["state"] == "replaced" else {}),
                        # a review at work with no card yet: a row of its own in In progress
                        **({"pending": True} if s["state"] in ACTIVE and not s.get("card") else {})})
        if o["session"]:
            out.append({"id": o["session"], "title": o.get("title") or self.desk.orch_title,
                        "state": "running" if o["status"] == "thinking" else "idle", "role": "orchestrator"})
        for sid in o["old"]:
            out.append({"id": sid, "title": "Earlier orchestrator session", "state": "idle",
                        "role": "orchestrator", "retired": True, "awaitingRemoval": True})
        for x in out:
            for f in self.parked.get(x["id"], []):
                x[f] = True
        return out

    def counted_sessions(self):
        """Desk sessions toward the cap. A review session counts until it is purged: finished,
        replaced and trashed ones hold their container's disk. Archived and snoozed ones do not
        count, nor earlier orchestrator sessions waiting for removal (no container)."""
        n = sum(1 for x in self.desk_sessions() if not (x.get("archived") or x.get("snoozed"))
                and not (x["role"] == "orchestrator" and x.get("awaitingRemoval")))
        return n + len(self.store.data["trashed"])

    def session_cap(self):
        """The desk instructions' "at most N desk sessions", or None when they name none."""
        m = SESSION_CAP.search(self.instructions())
        return int(m.group(1)) if m else None

    def purge_cmd(self, sid):
        return f"aoe {self.spflag(sid)}remove --purge {sid}"

    def to_purge(self):
        """Trashed desk review sessions, still holding their disk, for the orchestrator to purge."""
        return [{"id": sid, "repo": t.get("repo"), "num": t.get("num"), "since": t.get("at"), "run": self.purge_cmd(sid)}
                for sid, t in self.store.data["trashed"].items()]

    def sync_sessions(self):
        """Catch missed status events, take back revived sessions, and forget sessions that are gone."""
        self.last_sync = time.time()
        try:
            sessions = self.all_rows()  # trashed rows too, from every profile a session is in
        except Exception as e:
            log(f"sessions.list: {e}")
            return
        data, o = self.store.data, self.store.data["orch"]
        listed_then = {"session": o["session"], "old": set(o["old"]), "sessions": set(data["sessions"])}
        for s in sessions:
            sid = s.get("id")
            if s.get("trashed"):
                continue
            if sid in data["sessions"] and s.get("status"):
                self.session_status(sid, s["status"], s)
            if sid and sid == o["session"] and s.get("status"):
                self.orch.on_status(s["status"])
        listed = {s.get("id"): s for s in sessions if not s.get("trashed")}
        for c in list(self.store.items.values()):
            r = c.get("closed") or {}
            if r.get("revive") == "asked" and r.get("session") in listed:
                self.restore_card(c, listed[r["session"]])
        self.forget_gone(sessions, listed_then)

    def forget_gone(self, sessions, listed_then):
        """Sessions gone from the listing leave the sessions, the cards and the orchestrator's
        lists; a card whose session is neither listed nor tracked lost it too. A trashed session
        that is gone now was purged: its media go with it."""
        listed = {s.get("id") for s in sessions}
        for sid in [sid for sid in self.store.data["trashed"] if sid not in listed]:
            self.drop_media(sid)
        super().forget_gone(sessions, listed_then)
        live = {s.get("id") for s in sessions if not s.get("trashed")}
        for c in self.store.items.values():
            if c.get("job"):
                continue  # the core's gone() follows a job item's sessions
            if c.get("session") and c["session"] not in live and c["session"] not in self.store.data["sessions"]:
                self.session_gone_from_card(c, "missing from sessions.list")

    def gone(self, sid, how, trashed=False):
        """A session left aoe's listing, or its trash. A trashed review session is kept in
        "trashed" until it is purged: its container still holds the disk, so it counts toward
        the session cap and review.state lists it to purge."""
        s = self.store.data["sessions"].pop(sid, None)
        trash = self.store.data["trashed"]
        if not trashed and (s or sid in trash):
            self.drop_media(sid)
        if trashed and s:
            trash[sid] = {"at": iso(now()), "repo": s.get("repo"), "kind": s.get("kind"), "num": s.get("num"),
                          "key": s.get("card"), "title": s.get("sessionTitle") or s.get("title") or "",
                          **({"profile": s["profile"]} if s.get("profile") else {})}
            self.orch.event({"type": "purge", "session": sid, "run": self.purge_cmd(sid),
                             "why": "in aoe's trash, its container still holds the disk"}, wake=False)
        elif not trashed:
            trash.pop(sid, None)
        for c in list(self.store.items.values()):
            if c.get("session") == sid and not c.get("job"):
                self.session_gone_from_card(c, how, s)
        self.items_lose(sid, how, only=lambda it: it.get("job"))

    @staticmethod
    def usable(c):
        """The card holds a draft that can still be posted (a review session's carded result)."""
        return not (c.get("noDraft") or c.get("headMoved"))

    def drop_media(self, sid):
        """A review session's media files go with the session: aoe's purge leaves the artifact
        folder. The brief and results stay; they are small."""
        if re.fullmatch(r"[A-Za-z0-9_-]{1,64}", sid or ""):
            shutil.rmtree(self.aoe_dir / "artifacts" / sid / "media", ignore_errors=True)

    def session_gone_from_card(self, c, how, s=None):
        """Its review session was removed (trashed or deleted in aoe, or forgotten). A card never
        moves for that: a card with a usable draft stays as it is, since the draft and everything
        a click needs are on the card. One whose draft can't be used stays where it is too,
        marked, with Review again. A card waiting on its session's answer to a Send back comes
        back to Needs you, as nothing will answer. A decided card stays as it is."""
        sid = c.pop("session", None)
        if c.get("state") in ("done", "decided", "working", "closed") or c.get("key") in self.deciding:
            return
        if (c.get("state") or "open") == "with_reviewer":
            c.update({"state": "open", "decision": None, "pinned": True,
                      "result": "Its review session closed before it answered your note; the draft stands. Send it "
                                "back again or review it again."})
        if not self.usable(c):
            c["sessionClosed"] = {"at": iso(now()), "session": sid, "how": clip(how, 200)}
            log(f"review session {sid} of {c.get('key')} is gone ({how}) before it wrote a usable draft; the card "
                "stays, marked, for a new review")
        else:
            log(f"review session {sid} of {c.get('key')} is gone ({how}); its draft is on the card, which stays")
        c["updatedAt"] = stamp()
        self.orch.event({"type": "session_closed", "key": c.get("key"), "session": sid, "why": clip(how, 200),
                         "draft": "on the card" if self.usable(c) else "none usable: start a new review if it still "
                                                                            "matters"}, wake=False)

    def revive(self, c, by):
        """Bring a closed card's session back: restored already (listed, not trashed), the card
        returns; trashed, only the aoe CLI can restore it, so the maintainer's click asks the
        orchestrator to run it and the card returns when the session is listed again; purged, a
        new review replaces it."""
        r = c.get("closed") or {}
        sid = r.get("session")
        if self.usable(c) and r.get("was") != "with_reviewer":
            self.reopen(c, by)
            return {"ok": True, "state": c.get("state"), "card": c["key"], "note": "back without its session"}
        row = self.session_row(sid) if sid else {}
        cmd = f"aoe {self.spflag(sid)}session restore {sid}"
        if row is None:
            return {"ok": False, "error": "aoe did not list its sessions; try again"}
        if not row:
            self.renew(c, "Its review session was permanently deleted")
            return {"ok": False, "state": "purged", "error": "the session was permanently deleted; a new review is asked for"}
        if row.get("trashed"):
            if by == "maintainer":
                r["revive"] = "asked"
                c["updatedAt"] = stamp()
                self.orch.event({"type": "revive", "key": c["key"], "session": sid, "run": cmd,
                                 "then": "the desk takes the session back when aoe lists it again"})
            return {"ok": False, "state": "trashed", "error": f"the session is in aoe's trash: run {cmd}, then revive again",
                    "run": cmd}
        self.restore_card(c, row)
        return {"ok": True, "state": c.get("state"), "session": sid, "card": c["key"]}

    def reopen(self, c, by):
        r = c.pop("closed", None) or {}
        c.update({"state": "failed" if r.get("was") == "failed" else "open", "updatedAt": stamp()})
        if r.get("was") == "set_aside":
            c["decision"] = None
        if by == "maintainer":
            c["pinned"] = True  # the maintainer's Bring back
        log(f"{c['key']}: back without its review session {r.get('session')}; its draft is on the card")
        self.orch.event({"type": "revived", "key": c["key"], "session": None, "note": "back without its session"},
                        wake=False)

    def renew(self, c, why):
        """A closed card whose session can't come back: the orchestrator starts a new review."""
        c.pop("closed", None)
        c.update({"state": "failed", "noDraft": True, "result": f"{why}; a new review replaces this draft.",
                  "updatedAt": stamp()})
        self.ask_review(c, why.lower())

    def restore_card(self, c, row=None):
        r = c.pop("closed", None) or {}
        self.msgs.pop(c["key"], None)  # "asked the orchestrator to restore it" is done now
        sid = r.get("session")
        s = r.get("worker")
        if sid and sid not in self.store.data["sessions"]:
            if not s:
                item = {"repo": c.get("repo"), "kind": "issue" if c.get("kind") == "issue" else "pr", "num": c.get("num"),
                        "title": c.get("title") or "", "author": c.get("author") or "", "url": c.get("url") or "",
                        "head": c.get("head")}
                s = self.worker_record(item, sid, (row or {}).get("title") or "")
            s.update({"card": c["key"], "key": c["key"], "state": "carded", "role": s.get("role") or "review"})
            s.setdefault("files", {})
            self.store.data["sessions"][sid] = s
        c.update({"state": "failed" if r.get("was") == "failed" else "open", "session": sid, "updatedAt": stamp()})
        if r.get("was") in ("with_reviewer", "set_aside"):
            c["decision"] = None
        if r.get("revive"):
            c["pinned"] = True  # the maintainer's Bring back
        log(f"{c['key']}: its review session {sid} is back; the card returns")
        self.orch.event({"type": "revived", "key": c["key"], "session": sid}, wake=False)
        if c.get("kind") in ("pr", "stale", "issue") and c.get("repo"):
            try:
                self.read_one(c["repo"], "issue" if c["kind"] == "issue" else "pr", c["num"])  # the usual head check
            except LookupFailed as e:
                log(f"{c['key']}: {e}")

    def on_lifecycle(self, params):
        if params.get("kind") == "restored":
            sid = params.get("session_id")
            self.store.data["trashed"].pop(sid, None)
            c = next((c for c in self.store.items.values() if (c.get("closed") or {}).get("session") == sid), None)
            if c:
                self.restore_card(c, params.get("summary"))
                self.save()
                self.push()
            return
        super().on_lifecycle(params)

    def worker_record(self, item, sid, title):
        return {"session": sid, "sessionTitle": title, "repo": item.get("repo") or "", "role": "review",
                "kind": item["kind"], "num": str(item["num"]), "title": item["title"], "author": item["author"],
                "url": item["url"], "head": item.get("head"), "created": iso(now()), "state": "running", "card": None,
                "key": None, "files": {}}

    def results_written(self, s):
        """The mtime of a session's results file when it is new or rewritten since last told,
        else None. A written file is the signal a review is done: aoe's Idle alone is not."""
        path = s.get("results")
        if not path:
            return None
        try:
            at = os.path.getmtime(path)
        except OSError:
            return None
        return at if at != s.get("resultsAt") else None

    def review_done(self, sid, s, at):
        s["resultsAt"] = at
        self.orch.event({k: v for k, v in {"type": "review_done", "session": sid, "repo": s.get("repo"), "kind": s["kind"],
                                           "num": int(s["num"]), "key": s.get("card"), "results": s.get("results")}.items()
                         if v is not None})

    def watch_files(self):
        """Each tick: a review session that wrote its results file is done; the orchestrator
        hears it with the next batch. A job item's sessions: each result file, as on any desk."""
        super().watch_files(only=job_session)
        changed = False
        for sid, s in list(self.store.data["sessions"].items()):
            if job_session(s):
                continue
            if s.get("state") in ("running", "carded"):
                at = self.results_written(s)
                if at is not None:
                    self.review_done(sid, s, at)
                    changed = True
        if changed:
            self.save()

    def session_status(self, sid, status, row=None):
        """A review session went Idle, Waiting, Stopped or Error: the orchestrator hears it once
        per change, with the next batch. An Idle with a results file just written is a
        review_done; any other Idle stays a review_status."""
        s = self.store.data["sessions"].get(sid)
        if s and job_session(s):
            return super().session_status(sid, status, row)
        if not s or s.get("lastStatus") == status:
            return
        s["lastStatus"] = status
        if status not in ("Idle", "Waiting", "Stopped", "Error") or s["state"] == "replaced":
            return
        if status == "Idle":
            at = self.results_written(s)
            if at is not None:
                self.review_done(sid, s, at)
                self.save()
                return
        ev = {"type": "review_status", "session": sid, "status": status, "repo": s.get("repo"), "kind": s["kind"],
              "num": int(s["num"]), "key": s.get("card"), "results": s.get("results")}
        if status == "Error":
            ev["why"] = clip(str((row or {}).get("error") or (row or {}).get("reason") or "Error status"), 300)
        self.orch.event({k: v for k, v in ev.items() if v is not None})
        self.save()

    # review sessions -------------------------------------------------------------------------
    def review_item(self, repo, kind, num, focus="", raw=None):
        src = (self.facts.get("open_prs") if kind == "pr" else self.facts.get("open_issues")) or {}
        x = raw or src.get(f"{repo}#{num}") or {}
        head = (x.get("head") or {}).get("sha", "")
        old = self.store.items.get(card_key(repo, kind, num)) or {}
        title = x.get("title") or ("" if untitled(old) else old.get("title")) or f"#{num}"
        return {"repo": repo, "kind": kind, "num": int(num), "title": title, "author": login(x) or old.get("author") or "",
                "url": x.get("html_url") or f"https://github.com/{repo}/{'pull' if kind == 'pr' else 'issues'}/{num}",
                "head": head, "focus": focus, "created": x.get("created_at")}

    def draft_title(self, i):
        """A review session's title, with what tells it apart first, since aoe's sidebar cuts it
        at about 24 characters: "widgets#317 Fix the upload retry", or "#317 ..." with one
        repository watched."""
        short = short_repo(i.get("repo") or "", self.watched())
        t = " ".join(str(i.get("title") or "").split())
        head = f"{short}#{i['num']}"
        return clip(f"{head} {t}" if t and not re.fullmatch(r"#\d+", t) else head, 80)

    def start_one(self, st):
        """What starting a review of one PR or issue takes: the orchestrator runs it from its
        shell. {ok, state: "plan", title, project, brief, run, attach}, or {ok, state: "running",
        session} when an attached session already reviews the item at its head (unless
        st["replace"]), or {ok: False, error}. An item the facts lack is read from GitHub now."""
        repo, kind, n = str(st.get("repo") or ""), st.get("kind"), st.get("num")
        if self.paused():
            return {"ok": False, "error": "the desk is paused; the maintainer resumes it"}
        disk = self.disk()
        if disk and disk["low"]:
            purge = self.to_purge()
            return {"ok": False, "error": f"disk low: {disk['freeGB']} GB free", "disk": disk,
                    "note": f"no new review below {disk['floorGB']} GB free; purge finished review sessions "
                            "(aoe remove --purge) to make room" + (f": {len(purge)} in aoe's trash" if purge else ""),
                    **({"purge": purge} if purge else {})}
        cap, counted = self.session_cap(), self.counted_sessions()
        if cap is not None and counted >= cap:
            return {"ok": False, "error": f"session limit: {counted} desk sessions count toward the cap of {cap}",
                    "note": "a review session counts until it is purged; purge finished, replaced or trashed ones "
                            "(review.state sessions and purge) before starting more",
                    **({"purge": self.to_purge()} if self.to_purge() else {})}
        try:
            raw = self.lookup(repo, kind, n)
        except LookupFailed as e:
            return {"ok": False, "error": str(e)}
        i = self.review_item(repo, kind, int(n), st.get("focus") or "", raw)
        key = card_key(i["repo"], i["kind"], i["num"])
        running = [s for s in self.store.data["sessions"].values() if s.get("repo") == i["repo"]
                   and s["kind"] == i["kind"] and int(s["num"]) == i["num"] and s["state"] in ACTIVE
                   and (s.get("head") or "") == i["head"]]
        if running and not st.get("replace"):
            s = max(running, key=lambda s: s.get("created") or "")
            return {"ok": True, "state": "running", "session": s["session"], "head": i["head"], "card": key,
                    "note": "an attached session reviews this item at this head; send replace: true for another"}
        project = st.get("project_path") or self.project_for(i["repo"])
        if not project:
            return {"ok": False, "error": f"no registered aoe project has {i['repo']} as its GitHub remote, and a "
                                          "review session needs a checkout: pass project_path, or register one "
                                          "with aoe project add"}
        slug = f"{i['repo'].split('/')[-1].lower()}-{i['kind']}-{i['num']}" + (f"-{i['head'][:7]}" if i["head"] else "")
        cfg = {**self.cfg, "repo": i["repo"]}
        style = st.get("style") or style_of(self.cfg["desk_instructions"])
        text = (pr_prompt if i["kind"] == "pr" else issue_prompt)(cfg, i["num"], i.get("focus"), slug, style)
        path = self.store.path.parent / "briefs" / f"{slug}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        text += media_section(self.review_media(i, path.parent / f"{slug}-media"))
        path.write_text(text)
        title = self.draft_title(i)
        return {"ok": True, "state": "plan", "card": key, "head": i["head"], "title": title, "project": project,
                "group": self.desk.group, "brief": str(path),
                "attach": {"session": "<id>", "repo": i["repo"], "kind": i["kind"], "num": i["num"], "brief": slug},
                "suggestion": self.suggest_add(project, title, opts=st)}

    def review_media(self, i, folder):
        """The item's media, downloaded in full for its review session (moved into the session's
        artifact folder at attach). Brief folders left by plans never attached go after a day.
        Nothing when GitHub can't be read: the review goes on without them."""
        for old in folder.parent.glob("*-media"):
            try:
                if old.is_dir() and time.time() - old.stat().st_mtime > 86400:
                    shutil.rmtree(old, ignore_errors=True)
            except OSError:
                pass
        try:
            sources = self.media_sources(i["repo"], i["kind"], i["num"])
        except GhError as e:
            log(f"{i['repo']}#{i['num']}: no media for the review: {short_reason(e)}")
            return []
        if not any(f for f in media_collect(sources)):
            return []
        shutil.rmtree(folder, ignore_errors=True)
        with self.lock.released():
            return self.media_box.for_review(sources, str(folder), until=time.monotonic() + REVIEW_MEDIA_SECONDS)

    # media -----------------------------------------------------------------------------------
    def want_media(self, key):
        """The focused card's picked media (the review session's pick, or the orchestrator's):
        nothing to show before a review picks some, and never the rest of what was posted."""
        c = self.store.items[key]
        if c.get("kind") not in ("pr", "stale", "issue") or key in self.media_loading:
            return
        if not c.get("media"):
            self.media.pop(key, None)
            return
        mark = json.dumps([(m.get("id"), m.get("caption")) for m in c["media"]])
        if (self.media.get(key) or {}).get("for") == mark:
            return
        self.media_loading.add(key)
        args = (key, c.get("repo") or "", c.get("num"), mark)
        if self.threaded:
            threading.Thread(target=self.load_media, args=args, daemon=True).start()
        else:
            self.load_media(*args)

    def media_sources(self, repo, kind, num):
        """The rendered description, comments and, for a PR, its reviews and review comments
        (their image URLs are signed for minutes, so never a kept answer)."""
        full = "application/vnd.github.full+json"
        get = lambda path: self.gh.get(path, etag=False, accept=full)
        out = [media_source(get(f"repos/{repo}/issues/{num}") or {}, "description")]
        lists = [(f"repos/{repo}/issues/{num}/comments?per_page=100", "comment")]
        if kind != "issue":
            lists += [(f"repos/{repo}/pulls/{num}/reviews?per_page=100", "review"),
                      (f"repos/{repo}/pulls/{num}/comments?per_page=100", "review comment")]
        for path, where in lists:
            try:
                rows = get(path) or []
            except RateLimited:
                raise
            except GhError as e:  # the description's media still show
                log(f"{repo}#{num}: no {where} media: {short_reason(e)}")
                continue
            out += [media_source(x, where) for x in rows if isinstance(x, dict)]
        return out

    def load_media(self, key, repo, num, mark):
        """The card's picked media for the page: cached files at once; for the rest, the rendered
        item read once for fresh URLs, and the files fetched with the lock released."""
        c = self.store.items.get(key) or {}
        kind, picks = c.get("kind") or "pr", list(c.get("media") or [])
        with self.lock:
            try:
                got = {}

                def sources():
                    if "s" not in got:
                        with self.lock:
                            got["s"] = self.media_sources(repo, "issue" if kind == "issue" else "pr", num)
                    return got["s"]
                with self.lock.released():
                    items = self.media_box.show(picks, sources)
            except (GhError, OSError) as e:
                log(f"{key}: no media: {short_reason(e)}")
                return
            finally:
                self.media_loading.discard(key)
            self.media.pop(key, None)
            self.media[key] = {"for": mark, "items": items}
            while len(self.media) > RECENT:
                self.media.pop(next(iter(self.media)))
            if items and self.store.data.get("focus") == key:
                self.push()

    # page actions ----------------------------------------------------------------------------
    def focus(self, params):
        key = params.get("key")
        if (self.store.items.get(key) or {}).get("back"):
            self.store.items[key]["back"]["seen"] = True  # first in Needs you only until opened
        super().focus(params)

    def written_for(self, c):
        """The decide button a PR card's draft was written for: the verdict it was rewritten as,
        else the review's."""
        return page.own_verdict(c)

    def decide(self, params):
        if "ticks" not in params and isinstance(params.get("dismiss") or params.get("picks"), list):
            params = {**params, "ticks": params.get("dismiss") or params.get("picks")}  # the old page's names
        key = str(params.get("key") or "")
        action = params.get("action") or ""
        reason = (params.get("reason") or "").strip()
        if params.get("origin") != "dashboard" or key.startswith("skip:") or (self.store.items.get(key) or {}).get("job"):
            return super().decide(params)  # a refused origin, a skipped item's Bring back, or a job item
        if key in self.deciding:
            # each click runs on a thread of its own: a second one waits for nothing and posts nothing
            self.msg(key, "The last click on this card is still on its way.")
            return self.push()
        c = self.store.items.get(key)
        if not c:
            self.msg(key, "That card is gone.")
            return self.push()
        state = c.get("state") or "open"
        if action == "bring_back":
            return self.bring_back(key)
        if action == "undo":
            why = flow.undo(self, c)
            if why:
                self.msg(key, why)
        elif action == "set_aside":
            self.set_aside(c, key, state)
        elif action == "send_back":
            self.send_back(c, key, state, reason, params.get("rewrite") or params.get("variant"))
        elif action == "review_again":
            self.review_again(c, key, state, reason)
        elif action not in POSTS:
            self.msg(key, f"Nothing done: the desk has no {action or 'such'} button any more; reload the page.")
        else:
            self.project(c)
            why = self.why_not(c, params) or flow.why_not(self.desk, c, params)
            if why:
                self.msg(key, why)
            else:
                flow.record(self, c, params)
        self.save()
        self.push()

    def why_not(self, c, params):
        """The review desk's own refusals of a decide click, in its words, before the core's."""
        if c.get("job"):
            return None
        key, action = c["key"], params.get("action") or ""
        state = c.get("state") or "open"
        ticks = [x for x in (params.get("ticks") or params.get("picks") or params.get("dismiss") or []) if x]
        if not self.seen_current(c, params.get("seen"), ticks):
            return "The card changed since you read it; read it again before you click."
        if state not in ("open", "failed") or c.get("noDraft") or c.get("headMoved"):
            return cant_text(c, state)
        if action == "approve_queue" and "approve_queue" not in (c.get("offer") or []):
            return "Nothing done: the orchestrator did not offer Approve and queue on this card."
        if action == "merge_admin" and (c.get("kind") != "merge" or "merge_admin" not in (c.get("offer") or [])
                                        or not (c.get("admin") or {}).get("why")):
            return "Nothing done: the orchestrator did not offer an admin merge on this card, with its reason."
        if action == "merge" and c.get("kind") == "merge" and c.get("ready") is False:
            return "Nothing done: GitHub would not merge it as it is; only the admin merge is offered."
        if c.get("kind") == "pr" and (action in ("approve", "approve_over", "approve_queue", "request_changes", "comment")
                                      or action == "post_decline") \
                and {"approve_over": "approve", "approve_queue": "approve",
                     "post_decline": "decline"}.get(action, action) != self.written_for(c):
            own = self.written_for(c)
            return (f"Nothing done: the draft was written {f'as {AS_WORDS[own]}' if own else 'for no verdict'}. "
                    "Send it back to rewrite it first.")
        if action == "post_decline" and not c.get("declineDraft"):
            return "Nothing done: the card has no decline comment."
        if action == "ci_approve" and not ticks:
            return "Tick a pull request first."
        if action == "dismiss_stale" and not ticks:
            return "Tick a review to dismiss first."
        if action not in page.offers(c) and action != "dismiss_stale":
            return f"Nothing done: this card offers no {action} button now; reload the page."
        return None

    @staticmethod
    def seen_current(c, seen, picks=None):
        """The click names the card version it came from (updatedAt, head, and for fork CI the
        head of each PR); a refresh, a moved head or a redraft since makes it stale."""
        if not isinstance(seen, dict):
            return False
        if str(seen.get("updatedAt") or "") != str(c.get("updatedAt") or ""):
            return False
        if str(seen.get("head7") or "") != (c.get("head7") or (c.get("head") or "")[:7]):
            return False
        if c.get("kind") == "ci" and isinstance(seen.get("heads"), dict):
            heads = seen["heads"]
            items = {str(i.get("num")): i for i in c.get("items") or []}
            for n in picks or []:
                it = items.get(str(n))
                if it and str(heads.get(str(n)) or "") != (it.get("head7") or (it.get("head") or "")[:7]):
                    return False
        return True

    def record_decision(self, c, d, params):
        """What the click carries beyond the core's record: the texts the card showed (what posts
        without a note), the ticked reviews to dismiss or runs to approve, the admin reason."""
        if c.get("job"):
            return
        action = d["action"]
        ticks = [str(x) for x in (params.get("ticks") or params.get("picks") or params.get("dismiss") or []) if x][:50]
        d.pop("label", None)
        if c.get("kind") == "ci":
            d["picks"] = d["ticks"] = ticks
        elif c.get("kind") == "pr" and action in (*page.REVIEWS, "approve_queue", "dismiss_stale"):
            d["dismiss"] = d["ticks"] = [x for x in ticks if x in {s.get("login") for s in c.get("stale") or []}]
        else:
            d.pop("ticks", None)
        shown = {}
        if action in (*page.REVIEWS, "approve_queue"):
            shown.update({"body": c.get("body") or "", "inline": c.get("inline") or []})
        elif action == "post_decline":
            shown["body"] = c.get("declineDraft") or ""
        elif action in ("issue_reply", "issue_ready", "issue_close", "stale_nudge", "stale_close"):
            shown["body"] = c.get("body") or ""
        if d.get("dismiss"):
            shown["dismiss"] = {x["login"]: x.get("message") or "" for x in c.get("stale") or []
                                if x.get("login") in d["dismiss"]}
        if action == "merge_admin":
            shown["admin"] = dict(c.get("admin") or {})
        if action == "ci_approve":
            shown["items"] = [{"num": i["num"], "head": i["head"]} for i in c.get("items") or []
                              if str(i.get("num")) in (d.get("picks") or [])]
        d["shown"] = shown
        d["asOf"] = c.get("asOf")
        c.pop("back", None)

    def taken(self, c, d):
        """review.decision.take's answer, in the review desk's words."""
        if c.get("job"):
            return {}
        out = {"card": c["key"], "repo": c.get("repo"), "num": c.get("num"), "shown": d.get("shown") or {}}
        for k in ("dismiss", "picks"):
            if d.get(k):
                out[k] = d[k]
        if d.get("note"):
            out["what"] = ("the maintainer's note is his instruction: re-check, change the text to do what it says, "
                           "show it with dry, then post it; the card shows what was posted")
        else:
            out["what"] = "no note: post the text the card showed, unchanged; re-check first and dry-run each command"
        out.pop("ticks", None)
        return out

    def decision_failed(self, c, d, result, exc):
        """A refusal or the orchestrator's review.decision.fail: new commits (its "head", or a
        moved head a guard found) leave the card waiting for a new review."""
        head = exc.get("head") if isinstance(exc, dict) else getattr(exc, "head", None)
        if head and c.get("kind") in ("pr", "stale"):
            self.moved(c, str(head), result)
        elif head is not None and not isinstance(exc, dict) and c.get("kind") == "issue":
            c.update({"headMoved": True, "updatedAt": stamp()})

    def finish(self, c, d, result):
        """Every effect ran: the card is done (it stays, the record of what was decided at which
        head), or failed when nothing went through; a dismissal that leaves other buttons keeps
        it open. A job item's card closes into its history, as on any desk."""
        if c.get("job"):
            return False
        effects = d.get("effects") or []
        lines = [e["line"] for e in effects]
        ok = any(e.get("ok") for e in effects)
        if d.get("action") == "ci_approve":
            ok = not any(" refused:" in ln or " error:" in ln for ln in lines)
        gone = [e["who"] for e in effects if e.get("effect") == "dismiss" and e.get("ok")]
        if gone:
            c["stale"] = [x for x in c.get("stale") or [] if x.get("login") not in gone]
            if c.get("blocked"):
                c["blocked"] = " and ".join(x for x in c["blocked"].split(" and ") if not any(x.startswith(f"{g}'") for g in gone))
        if d.get("action") == "dismiss_stale" and ok and (c.get("stale") and not c.get("dismissOnly")):
            c.update({"state": "open", "decision": None, "result": result, "updatedAt": stamp()})
            return True
        c.update({"state": "done" if ok else "failed", "result": result, "updatedAt": stamp(),
                  **({"doneAt": iso(now())} if ok else {})})
        if d.get("action") == "ci_approve" and any(" nothing to approve" in ln for ln in lines):
            self.last_refresh = 0.0  # GitHub disagrees with the card: read it again at the next tick
        return True

    def set_aside(self, c, key, state):
        """Set aside: nothing posts and nothing runs; the card waits in Done and set aside until
        Bring back or new commits."""
        if state in ("decided", "working", "done", "set_aside", "closed"):
            self.msg(key, cant_text(c, state))
        else:
            c.update({"state": "set_aside", "setAsideAt": iso(now()), "decision": {"action": "set_aside"},
                      "updatedAt": stamp()})
            for k in ("back", "pinned"):
                c.pop(k, None)
            self.orch.event({"type": "set_aside", "key": key}, wake=False)

    def send_back(self, c, key, state, note, rewrite):
        """Send back: the note goes to the card's reviewer (through the orchestrator), with the
        verdict to rewrite the draft as when one was chosen. Nothing posts; the card waits with the
        reviewer and returns to Needs you with the answer."""
        rewrite = rewrite if rewrite in REWRITES else None
        if c.get("kind") not in ("pr", "issue", "stale"):
            self.msg(key, "Nothing sent: this card has no reviewer; tell the orchestrator instead.")
        elif state not in ("open", "failed") or c.get("noDraft") or c.get("headMoved"):
            self.msg(key, cant_text(c, state))
        elif rewrite and c.get("kind") != "pr":
            self.msg(key, "Nothing sent: only a pull request review is rewritten as another verdict.")
        elif not note and not rewrite:
            self.msg(key, "Write your note to the reviewer first.")
        else:
            c.update({"state": "with_reviewer", "result": None, "updatedAt": stamp(),
                      "decision": {"action": "send_back", "reason": note, "at": iso(now()),
                                   **({"rewrite": rewrite} if rewrite else {})}})
            c.pop("back", None)
            self.orch.event({"type": "followup", "key": key, "session": c.get("session"), "fix": "review.card.put",
                             "purpose": "decline" if rewrite == "decline" else "redraft" if rewrite else "ask",
                             **({"note": clip(note, 600)} if note else {}), **({"rewrite": rewrite} if rewrite else {})})

    def review_again(self, c, key, state, note):
        """A new review at the current head, the note its focus: the orchestrator starts it."""
        if c.get("kind") not in ("pr", "issue", "stale"):
            self.msg(key, "Only a pull request or issue card can get a new review.")
        elif state in ("decided", "working", "with_reviewer", "done", "closed"):
            self.msg(key, cant_text(c, state))
        else:
            self.ask_review(c, "the maintainer asked for a fresh look", note)
            self.msg(key, "Asked the orchestrator to start a new review at the current head.")

    def ask_review(self, c, why, note=""):
        ev = {"type": "review_again", "key": c["key"], "repo": c.get("repo"), "kind": "issue" if c.get("kind") == "issue" else "pr",
              "num": c.get("num"), "head": c.get("head7") or (c.get("head") or "")[:7], "why": why}
        if note:
            ev["note"] = clip(note, 600)
        self.orch.event(ev)
        c["reviewAgain"] = iso(now())

    def bring_back(self, key):
        """Bring back, the one way back for a card that is set aside (by the maintainer or the
        orchestrator), waiting, or closed with its session."""
        c = self.store.items[key]
        state = c.get("state") or "open"
        if state == "closed":
            out = self.revive(c, "maintainer")
            if not out.get("ok"):
                self.msg(key, {"trashed": "Asked the orchestrator to restore its review session from aoe's trash.",
                               "purged": "Its review session can't come back; asked the orchestrator for a new review."}
                         .get(out.get("state"), out.get("error") or "Not brought back."))
        elif state in ("decided", "working", "with_reviewer", "done"):
            self.msg(key, cant_text(c, state))
        else:
            if state == "set_aside":
                c.update({"state": "open", "decision": None})
                c.pop("setAsideAt", None)
            c.update({"pinned": True, "updatedAt": stamp()})
            self.orch.event({"type": "bring_back", "key": key})
        self.save()
        self.push()
