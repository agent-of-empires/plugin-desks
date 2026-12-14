"""Cards that write to GitHub, for any desk that declares them: a new issue, a comment on an
issue or PR, labels on one of the item's PRs, a review re-requested and a stale change request
dismissed. Each card shows what it posts; its effect re-checks what it guards, then posts what
the card showed (or the orchestrator's adjustment to the maintainer's note). When and why is the
desk instructions' call; code checks only the facts each write depends on."""
import re

from .desk import Button, Done, Effect, Kind, Refused, Retry, Shown
from .facts import latest_reviews, login, ts
from .flow import CommandError, shown_text
from .gh import GhError, short_reason
from . import prs

LOGIN = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
LABEL_MAX, LABELS_MAX, REVIEWERS_MAX = 50, 10, 10

# a card's other buttons: the maintainer's change goes back to the orchestrator (no steps)
CHANGE = Button("change_it", "Change it", note="required", group="send")


def kinds(extra=()):
    """The cards, each with its button, Change it and the desk's own (Not now, Set aside)."""
    return [
        Kind("new_issue", "New issue", [Button("post_issue", "File the issue", "go"), CHANGE, *extra],
             shown=[Shown("title", "Title", "plain"), Shown("body", "Body"),
                    Shown("labels", "Labels", "plain", optional=True), Shown("assignee", "Assignee", "plain", optional=True)]),
        Kind("comment", "Comment", [Button("post_comment", "Post comment", "go"), CHANGE, *extra],
             shown=[Shown("comment", "Comment")]),
        Kind("labels", "Labels", [Button("set_labels", "Change labels", "go"), CHANGE, *extra],
             shown=[Shown("change", "Labels", "plain", optional=True)]),
        Kind("rerequest", "Re-request review", [Button("rerequest", "Re-request review", "go"), CHANGE, *extra],
             shown=[Shown("reviewers", "Reviewers", "plain", optional=True)]),
        Kind("dismiss", "Dismiss review", [Button("dismiss_review", "Dismiss review", "stop"), CHANGE, *extra],
             shown=[Shown("message", "Dismissal message")]),
    ]


KINDS = ("new_issue", "comment", "labels", "rerequest", "dismiss")
PLANS = {"post_issue": ["post_issue"], "post_comment": ["post_comment"], "set_labels": ["labels"],
         "rerequest": ["rerequest"], "dismiss_review": ["dismiss_review"], "change_it": []}


def call(fn, *a):
    try:
        return fn(*a)
    except GhError as e:
        if e.status == 404:
            return None
        raise Retry(f"GitHub did not answer: {short_reason(e)}") from None


def named(w, repo):
    """The repository is one the desk instructions name (as owner/repo)."""
    text = w.cfg["desk_instructions"] or ""
    return bool(re.search(rf"(?<![\w./-]){re.escape(repo)}(?![\w-])", text, re.I))


def repo_of(w, p, it):
    repo = str(p.get("repo") or (it or {}).get("repo") or "").strip()
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        raise CommandError("repo: owner/repo")
    if not named(w, repo):
        raise CommandError(f"repo: the desk instructions do not name {repo}; a card posts only to a repository they "
                           "name (add it there first)")
    return repo


def names_of(v, what, pattern=None, n=LABELS_MAX):
    if v in (None, "", []):
        return []
    if isinstance(v, str):
        v = [v]
    if not isinstance(v, list) or not all(isinstance(x, str) and x.strip() for x in v):
        raise CommandError(f"{what}: a list of names")
    out = list(dict.fromkeys(" ".join(x.split())[:LABEL_MAX] for x in v))
    if len(out) > n:
        raise CommandError(f"{what}: at most {n}")
    if pattern and not all(pattern.match(x) for x in out):
        raise CommandError(f"{what}: GitHub logins")
    return out


def check_labels(w, repo, names):
    if not names:
        return
    have = {(x.get("name") or "").lower() for x in call(w.gh.get_all, f"repos/{repo}/labels", None, False) or []}
    missing = [n for n in names if n.lower() not in have]
    if missing:
        raise CommandError(f"labels: {repo} has no label {', '.join(missing)}; use labels it has")


def entry_card(w, it, card, p, what):
    e = prs.choose(it, p.get("pr"), lambda m: (_ for _ in ()).throw(CommandError(m)))
    if not e.get("pr"):
        raise CommandError(f"pr: {prs.ref_of(e)} has no open PR yet; a {what} card acts on an open one")
    try:
        pr_ = prs.owned(w, it, e, "No card")
    except Refused as x:
        raise CommandError(str(x)) from None
    card["pr"] = prs.target(e)
    return e, pr_


# ---- card checks (card.put) ----------------------------------------------------------------

def check(w, it, card, p):
    """The card's facts, read now; refused when what it would write could not be."""
    k = card["kind"]
    if k == "new_issue":
        repo = repo_of(w, p, it if it.get("key") else None)
        labels = names_of(p.get("labels"), "labels")
        check_labels(w, repo, labels)
        who = names_of(p.get("assignee"), "assignee", LOGIN, 1)
        for u in who:
            try:
                w.gh.get(f"repos/{repo}/assignees/{u}", etag=False)
            except GhError as e:
                if e.status == 404:
                    raise CommandError(f"assignee: {u} cannot be assigned in {repo}") from None
                raise Retry(f"GitHub did not answer: {short_reason(e)}") from None
        card.update({"repo": repo, "labels": labels, "assignees": who})
        card["shown"] = {**card["shown"], **({"labels": ", ".join(labels)} if labels else {}),
                         **({"assignee": who[0]} if who else {})}
        if not it.get("title"):
            it["title"] = card["shown"]["title"]
        if not it.get("repo"):
            it["repo"] = repo
    elif k == "comment":
        repo = repo_of(w, p, it if it.get("key") else None)
        try:
            n = int(str(p.get("number") or "").lstrip("#"))
        except ValueError:
            raise CommandError("number: the issue or PR to comment on") from None
        i = call(w.gh.get, f"repos/{repo}/issues/{n}", False)
        if not i:
            raise CommandError(f"{repo} has no issue or PR #{n}")
        if i.get("state") != "open":
            raise CommandError(f"{repo}#{n} is {i.get('state')}; no card")
        last = max((c.get("created_at") or "" for c in call(w.gh.get_all, f"repos/{repo}/issues/{n}/comments", None, False)
                    or []), default="")
        card.update({"repo": repo, "number": n, "last": last, "on": "pull request" if i.get("pull_request") else "issue",
                     "url": i.get("html_url") or f"https://github.com/{repo}/issues/{n}"})
        if not it.get("title"):
            it["title"] = f"Comment on {repo}#{n}: {i.get('title') or ''}"[:200]
    elif k == "labels":
        e, _ = entry_card(w, it, card, p, "labels")
        add, rem = names_of(p.get("add"), "add"), names_of(p.get("remove"), "remove")
        if not add and not rem:
            raise CommandError('add, remove: the labels to add and to take off (the same one in both takes it off '
                               'and puts it back)')
        check_labels(w, e["repo"], add + rem)
        card.update({"add": add, "remove": rem})
        card["shown"] = {"change": change_line(add, rem)}
    elif k == "rerequest":
        e, _ = entry_card(w, it, card, p, "re-request")
        who = names_of(p.get("reviewers"), "reviewers", LOGIN, REVIEWERS_MAX)
        if not who:
            raise CommandError("reviewers: the logins to ask again")
        before = reviewed(w, e)
        never = [u for u in who if u.lower() not in before]
        if never:
            raise CommandError(f"reviewers: {', '.join(never)} has not reviewed #{e['pr']}; re-request only asks a "
                               "reviewer again")
        card["reviewers"] = who
        card["shown"] = {"reviewers": ", ".join(who)}
    elif k == "dismiss":
        e, pr_ = entry_card(w, it, card, p, "dismissal")
        u = names_of(p.get("reviewer"), "reviewer", LOGIN, 1)
        if not u:
            raise CommandError("reviewer: whose change request to dismiss")
        head = (pr_.get("head") or {}).get("sha") or ""
        r = stale_request(w, e, u[0], head)
        if isinstance(r, str):
            raise CommandError(f"{r}; no card")
        card.update({"reviewer": u[0], "review": r.get("id"), "head": head, "reviewedAt": (r.get("commit_id") or "")[:7]})
    return card


def change_line(add, rem):
    both = [x for x in add if x in rem]
    parts = [f"Take off and put back: {', '.join(both)}"] if both else []
    if [x for x in rem if x not in both]:
        parts.append(f"Remove: {', '.join(x for x in rem if x not in both)}")
    if [x for x in add if x not in both]:
        parts.append(f"Add: {', '.join(x for x in add if x not in both)}")
    return ". ".join(parts) + "."


def reviewed(w, e):
    """Lower-case logins that reviewed the PR before (any review but a pending one)."""
    rs = prs.gh_call(w.gh.get_all, f"repos/{e['repo']}/pulls/{e['pr']}/reviews", None, False) or []
    return {login(r).lower() for r in rs if r.get("state") not in (None, "PENDING")}


def stale_request(w, e, who, head):
    """The reviewer's latest review, when it is a change request on a commit older than the head;
    else why not, in a line."""
    rs = prs.gh_call(w.gh.get_all, f"repos/{e['repo']}/pulls/{e['pr']}/reviews", None, False) or []
    latest = {k.lower(): v for k, v in latest_reviews(rs).items()}
    r = latest.get(who.lower())
    if not r:
        return f"{who} has no review standing on #{e['pr']}"
    if r.get("state") != "CHANGES_REQUESTED":
        return f"{who}'s latest review on #{e['pr']} is {r.get('state', '').lower().replace('_', ' ')}, not a change request"
    if r.get("commit_id") == head:
        return f"{who} requested changes on #{e['pr']} at its head {head[:7]}; that is not stale"
    return r


# ---- effects --------------------------------------------------------------------------------

def post_issue(w, item, d, p, dry):
    """A new issue, as the card showed it. Guards: the desk instructions still name the
    repository, its labels exist."""
    c = d.get("card") or {}
    repo = c.get("repo")
    if not repo or not named(w, repo):
        raise Refused(f"Not filed: the desk instructions no longer name {repo}.")
    prs.labels_exist(w, repo, c.get("labels"), "Not filed")
    title, tc = shown_text(d, "title", p.get("title"))
    body, bc = shown_text(d, "body", p.get("body"))
    if dry:
        return Done(f"Would file an issue in {repo}: {title}", text=f"{title}\n\n{body}")
    out = prs.gh_call(w.gh.write, "POST", f"repos/{repo}/issues",
                      {"title": title, "body": body, **({"labels": c["labels"]} if c.get("labels") else {}),
                       **({"assignees": c["assignees"]} if c.get("assignees") else {})}) or {}
    n, url = out.get("number"), out.get("html_url")
    return Done(f"Filed {repo}#{n}: {title}", text=f"{title}\n\n{body}", changed=tc or bc,
                answer={"issue": n, "repo": repo, "url": url,
                        "note": "make it an item with item.put {\"title\", \"repo\", \"issue\"} if the desk follows it"})


def post_comment(w, item, d, p, dry):
    """A comment on an issue or PR. Guards: still open, nobody wrote on it since the card, the
    repository still named."""
    c = d.get("card") or {}
    repo, n = c.get("repo"), c.get("number")
    if not repo or not named(w, repo):
        raise Refused(f"Not posted: the desk instructions no longer name {repo}.")
    i = prs.gh_call(w.gh.get, f"repos/{repo}/issues/{n}", False) or {}
    if i.get("state") != "open":
        raise Refused(f"Not posted: {repo}#{n} is {i.get('state') or 'gone'}.")
    last = max((x.get("created_at") or "" for x in prs.gh_call(w.gh.get_all, f"repos/{repo}/issues/{n}/comments", None,
                                                                False) or []), default="")
    if last and (not c.get("last") or ts(last) > ts(c["last"])):
        raise Refused(f"Not posted: someone commented on {repo}#{n} since the card; read it first.")
    text, changed = shown_text(d, "comment", p.get("comment"))
    if dry:
        return Done(f"Would comment on {repo}#{n}", text=text)
    prs.gh_call(w.gh.write, "POST", f"repos/{repo}/issues/{n}/comments", {"body": text})
    return Done(f"Commented on {repo}#{n}", text=text, changed=changed)


def labels(w, item, d, p, dry):
    """Labels on the item's PR: the ones the card takes off, then the ones it adds (the same one
    in both takes it off and puts it back, so a workflow keyed on it runs again). Guards: the PR
    is open and the item's, every label exists."""
    c = d.get("card") or {}
    e = prs.of_card(item, c)
    prs.owned(w, item, e, "Labels not changed")
    add, rem = c.get("add") or [], c.get("remove") or []
    prs.labels_exist(w, e["repo"], add + rem, "Labels not changed")
    on = {(x.get("name") or "").lower() for x in prs.gh_call(w.gh.get_all, f"repos/{e['repo']}/issues/{e['pr']}/labels",
                                                              None, False) or []}
    off = [x for x in rem if x.lower() in on]
    line = f"#{e['pr']}: {change_line(add, rem)}"
    if dry:
        return Done(f"Would change the labels on {line}")
    for x in off:
        prs.gh_call(w.gh.write, "DELETE", f"repos/{e['repo']}/issues/{e['pr']}/labels/{x}")
    if add:
        prs.gh_call(w.gh.write, "POST", f"repos/{e['repo']}/issues/{e['pr']}/labels", {"labels": add})
    gone = [x for x in rem if x not in off]
    return Done(f"Labels on {line}" + (f" ({', '.join(gone)} was not on it)" if gone else ""))


def rerequest(w, item, d, p, dry):
    """Ask the card's reviewers again; nothing else is posted. Guards: the PR is open and the
    item's, each reviewer has reviewed it before."""
    c = d.get("card") or {}
    e = prs.of_card(item, c)
    prs.owned(w, item, e, "Not re-requested")
    who = c.get("reviewers") or []
    before = reviewed(w, e)
    never = [u for u in who if u.lower() not in before]
    if never:
        raise Refused(f"Not re-requested: {', '.join(never)} has not reviewed #{e['pr']}.")
    if dry:
        return Done(f"Would re-request a review of #{e['pr']} from {', '.join(who)}")
    prs.gh_call(w.gh.write, "POST", f"repos/{e['repo']}/pulls/{e['pr']}/requested_reviewers", {"reviewers": who})
    return Done(f"Re-requested a review of #{e['pr']} from {', '.join(who)}")


def dismiss_review(w, item, d, p, dry):
    """Dismiss a stale change request with the card's message. Guards: the PR is open and the
    item's, at the card's head, and the reviewer's latest review is still the change request the
    card showed, on a commit older than that head."""
    c = d.get("card") or {}
    e = prs.of_card(item, c)
    pr_ = prs.owned(w, item, e, "Not dismissed")
    head = (pr_.get("head") or {}).get("sha") or ""
    if head != c.get("head"):
        raise Refused(f"Not dismissed: #{e['pr']} is at {head[:7]} now; the card showed {(c.get('head') or '')[:7]}.")
    r = stale_request(w, e, c.get("reviewer") or "", head)
    if isinstance(r, str):
        raise Refused(f"Not dismissed: {r}.")
    if r.get("id") != c.get("review"):
        raise Refused(f"Not dismissed: {c.get('reviewer')} reviewed #{e['pr']} again since the card; read it first.")
    text, changed = shown_text(d, "message", p.get("message"))
    if dry:
        return Done(f"Would dismiss {c['reviewer']}'s change request on #{e['pr']}", text=text)
    prs.gh_call(w.gh.write, "PUT", f"repos/{e['repo']}/pulls/{e['pr']}/reviews/{r['id']}/dismissals",
                {"message": text, "event": "DISMISS"})
    return Done(f"Dismissed {c['reviewer']}'s change request on #{e['pr']}", text=text, changed=changed)


def effects(prefix):
    return [Effect("post_issue", f"{prefix}.issue.file", post_issue),
            Effect("post_comment", f"{prefix}.issue.comment", post_comment),
            Effect("labels", f"{prefix}.pr.labels", labels),
            Effect("rerequest", f"{prefix}.review.request", rerequest),
            Effect("dismiss_review", f"{prefix}.review.dismiss", dismiss_review)]
