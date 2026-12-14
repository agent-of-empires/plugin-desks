"""An item's pull requests: one or several (a change split in parts, a stack), each with its
repository, its number once open, its branch and base, and the head the desk last saw.

An item from before the list keeps its one PR in its own fields (repo, pr, branch, base, head,
prDraft, prUrl) and loads unchanged. Once the orchestrator lists PRs (item.put "prs"), "prs" is
the list and its first entry is mirrored into those fields, so whatever reads one PR still does.
A card that acts on a PR names it ("pr": a number or a branch); the guards check that one."""
import re

from .config import REPO_RE
from .desk import Refused, Retry
from .gh import GhError, short_reason

MAX = 20
BRANCH = re.compile(r"^(?!/|.*(\.\.|//|@\{|\.lock$|/$))[A-Za-z0-9._/-]{1,200}$")
ENDED = ("merged", "closed")


def listed(it):
    return bool(it.get("prs"))


def entries(it):
    """The item's PRs, first the one it was made for. An item from before: its one PR's fields
    as an entry (a copy: save() writes it back)."""
    if listed(it):
        return it["prs"]
    if not (it.get("pr") or it.get("branch")):
        return []
    e = {"repo": it.get("repo")}
    for k, f in (("pr", "pr"), ("branch", "branch"), ("base", "base"), ("head", "head"), ("draft", "prDraft"),
                 ("url", "prUrl"), ("state", "prState")):
        if it.get(f) not in (None, ""):
            e[k] = it[f]
    return [e]


def mirror(it, e):
    """The item's own PR fields from an entry: what code and the page that read one PR use."""
    for k, f in (("pr", "pr"), ("branch", "branch"), ("base", "base"), ("head", "head"), ("draft", "prDraft"),
                 ("url", "prUrl"), ("state", "prState")):
        if e.get(k) not in (None, ""):
            it[f] = e[k]


def save(it, e):
    """An entry changed: a listed item's first entry is mirrored, an older item's one entry is its fields."""
    if listed(it):
        mirror(it, it["prs"][0])
    else:
        mirror(it, e)


def ref_of(e):
    """How the orchestrator and the page name an entry: #12, or its branch before it has a PR."""
    return f"#{e['pr']}" if e.get("pr") else str(e.get("branch") or "?")


def name_of(e, it=None):
    """#12 (build/w4-a), with the repository when it is not the item's."""
    own = it is None or (e.get("repo") or "").lower() == (it.get("repo") or "").lower()
    where = "" if own else f"{e.get('repo')}"
    if e.get("pr"):
        return f"{where}#{e['pr']}" + (f" ({e['branch']})" if e.get("branch") else "")
    return f"{e.get('branch')}" + (f" in {e.get('repo')}" if not own else "")


def refs(it):
    return ", ".join(ref_of(e) for e in entries(it)) or "none"


def same(a, b):
    """Two entries name one PR (or one branch before it has a PR)."""
    if not a or not b or (a.get("repo") or "").lower() != (b.get("repo") or "").lower():
        return False
    if a.get("pr") and b.get("pr"):
        return a["pr"] == b["pr"]
    return bool(a.get("branch")) and a.get("branch") == b.get("branch")


def find(it, ref):
    """The entry a card or a command names: 12, "#12", "owner/repo#12", or a branch."""
    s = str(ref).strip()
    m = re.fullmatch(r"(?:([\w.-]+/[\w.-]+))?#?(\d+)", s)
    for e in entries(it):
        if m and e.get("pr") == int(m.group(2)) and (not m.group(1) or (e.get("repo") or "").lower() == m.group(1).lower()):
            return e
        if not m and e.get("branch") == s:
            return e
    return None


def choose(it, ref, error):
    """The entry a card names; with none named, the item's only one. error(text) raises."""
    es = entries(it)
    if ref in (None, ""):
        if len(es) == 1:
            return es[0]
        if not es:
            error(f"{it['key']} has no pull request or branch yet")
        error(f"pr: which of {it['key']}'s pull requests ({refs(it)})")
    e = find(it, ref)
    if not e:
        error(f"pr: {ref} is not one of {it['key']}'s pull requests ({refs(it)}); add it with item.put \"prs\"")
    return e


def target(e):
    """What a card keeps of the entry it acts on, to find it again at the click."""
    return {"repo": e.get("repo"), **({"pr": e["pr"]} if e.get("pr") else {}),
            **({"branch": e["branch"]} if e.get("branch") else {})}


def of_card(it, card=None):
    """The entry a card acts on: the one it names, else (a card from before) the item's only one."""
    c = card if card is not None else (it.get("card") or {})
    t = c.get("pr")
    if isinstance(t, dict):
        return next((e for e in entries(it) if (t.get("pr") and e.get("pr") == t["pr"]
                                                and (e.get("repo") or "").lower() == (t.get("repo") or "").lower())
                     or (not t.get("pr") and t.get("branch") and e.get("branch") == t["branch"])), None)
    es = entries(it)
    return es[0] if len(es) == 1 else None


def put(it, rows, error):
    """item.put "prs": add the PRs and branches listed, fill in what an entry lacks (its number
    once open, its base). An entry an item has keeps its number and branch: cards are bound to
    them. The first entry stays the one the item was made for."""
    if not isinstance(rows, list) or not rows:
        error('prs: a list of {"pr"?: number, "branch"?, "base"?, "repo"?}, each with a number or a branch')
    have = [dict(e) for e in entries(it)]
    for x in rows:
        if not isinstance(x, dict):
            error('prs: each a {"pr"?: number, "branch"?, "base"?, "repo"?}')
        repo = str(x.get("repo") or it.get("repo") or "").strip()
        if not REPO_RE.match(repo):
            error("prs: each needs its repo (owner/repo), or the item's")
        n = None
        if x.get("pr") not in (None, ""):
            try:
                n = int(str(x["pr"]).lstrip("#"))
            except ValueError:
                error(f"prs: {x['pr']!r} is not a PR number")
            if n <= 0:
                error(f"prs: {n} is not a PR number")
        b = str(x.get("branch") or "").strip()
        base = str(x.get("base") or "").strip()
        for v, what in ((b, "branch"), (base, "base")):
            if v and not BRANCH.match(v):
                error(f"prs: {v!r} is not a {what} name")
        if not n and not b:
            error("prs: each needs a PR number or a branch")
        same = lambda e: (e.get("repo") or "").lower() == repo.lower() and (  # noqa: E731
            (n and e.get("pr") == n) or (b and e.get("branch") == b))
        e = next((e for e in have if same(e)), None)
        if e is None:
            have.append({"repo": repo, **({"pr": n} if n else {}), **({"branch": b} if b else {}),
                         **({"base": base} if base else {})})
            continue
        if n and e.get("pr") and e["pr"] != n:
            error(f"prs: {b} is #{e['pr']} already")
        if b and e.get("branch") and e["branch"] != b:
            error(f"prs: #{n} is on {e['branch']} already")
        e.update({**({"pr": n} if n else {}), **({"branch": b} if b else {}), **({"base": base} if base else {})})
    if len(have) > MAX:
        error(f"prs: at most {MAX} per item")
    it["prs"] = have
    if not it.get("repo"):
        it["repo"] = have[0]["repo"]
    mirror(it, have[0])
    if have[0].get("pr") and not it.get("num"):
        it.update({"num": have[0]["pr"], "url": it.get("url") or f"https://github.com/{have[0]['repo']}/pull/{have[0]['pr']}"})
    return have


def page(it):
    """The item's PRs for the page, when it has more than its one."""
    es = entries(it)
    if len(es) < 2:
        return None
    return [{"label": name_of(e, it), **({"url": e.get("url") or f"https://github.com/{e['repo']}/pull/{e['pr']}"}
                                         if e.get("pr") else {}),
             **({"base": e["base"]} if e.get("base") else {}), **({"state": e["state"]} if e.get("state") else {}),
             **({"draft": True} if e.get("draft") else {})} for e in es]


# ---- the guard's reads ---------------------------------------------------------------------

def gh_call(fn, *a):
    try:
        return fn(*a)
    except GhError as e:
        if e.status in (403, 404, 409, 422):
            raise Refused(f"GitHub refused it: {short_reason(e)}") from None
        raise Retry(f"GitHub did not answer: {short_reason(e)}") from None


def owned(w, it, e, what):
    """The entry's PR, read now: open, from the entry's own branch in its own repository (not a
    fork). An entry named by number learns its branch here. Refused otherwise, with `what` first
    ("Not merged")."""
    if not e or not e.get("pr"):
        raise Refused(f"{what}: the card names no open pull request of the item.")
    p = gh_call(w.gh.get, f"repos/{e['repo']}/pulls/{e['pr']}", False) or {}
    if p.get("state") != "open":
        raise Refused(f"{what}: PR #{e['pr']} is {'merged' if p.get('merged') or p.get('merged_at') else p.get('state') or 'gone'}.")
    head = p.get("head") or {}
    ref, src = head.get("ref") or "", ((head.get("repo") or {}).get("full_name") or "")
    if src and src.lower() != (e.get("repo") or "").lower():
        raise Refused(f"{what}: PR #{e['pr']} comes from {src}; the desk acts only on branches of {e['repo']}.")
    if e.get("branch") and ref and ref != e["branch"]:
        raise Refused(f"{what}: PR #{e['pr']} is from {ref}, not {e['branch']}, the item's branch.")
    if ref and not e.get("branch"):
        e["branch"] = ref
        save(it, e)
    return p


def labels_exist(w, repo, names, what):
    """Refused unless every label is one the repository has."""
    if not names:
        return
    have = {(x.get("name") or "").lower() for x in gh_call(w.gh.get_all, f"repos/{repo}/labels", None, False) or []}
    missing = [n for n in names if n.lower() not in have]
    if missing:
        raise Refused(f"{what}: {repo} has no label {', '.join(missing)}.")
