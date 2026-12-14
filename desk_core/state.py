"""The page state pushed with ui.state.set: every item's summary in the orchestrator's order,
the focused item in full (its card with the buttons its kind offers now, and its history), and
the desk's schema, kept under the host's 64 KiB payload cap (docs/framework.md "The page schema")."""
import json

from . import prs
from .flow import ENDED

LIMIT = 64 * 1024
MARGIN = 1024  # headroom for the host's own framing of the payload

SUMMARY = ("key", "ref", "title", "url", "num", "repo", "author", "stage", "state", "note", "result", "updatedAt",
           "session", "setAsideAt", "closedAt", "sessionGone", "by",
           # what a desk's own worker says of an item for the page (docs/framework.md "The page schema"):
           # its group and status when the state alone does not say them, related items, a badge
           "group", "status", "chip", "related", "badge", "lastUpdate")
SHORT = {"result": 400, "title": 200, "note": 300}
DECISION = ("action", "label", "note", "at", "takenAt")
DETAILS_MAX = 6
NEED = ("open", "failed", "decided", "working")


def size(obj):
    """Bytes of the payload as JSON with non-ASCII escaped: an upper bound on any compact
    serialization the host does."""
    return len(json.dumps(obj).encode())


def clip(s, n):
    s = "" if s is None else str(s)
    return s if len(s) <= n else s[: max(0, n - 1)] + "…"


def summary(it, short=SHORT):
    out = {k: it[k] for k in SUMMARY if it.get(k) not in (None, "", [], {})}
    for k, n in short.items():
        if k in out:
            out[k] = clip(out[k], n)
    if isinstance(out.get("status"), dict) and out["status"].get("text") and short:
        out["status"] = {**out["status"], "text": clip(out["status"]["text"], short.get("note", 300))}
    c = it.get("card") or {}
    if c:
        out["card"] = {"kind": c.get("kind"), "n": c.get("n")}
        out["head7"] = (c.get("head") or "")[:7]
        if c.get("rec"):
            out["rec"] = c["rec"]
        if "primary" in c:  # the desk's filled button, which may be none
            out["rec"] = c["primary"]
    d = it.get("decision") or {}
    if d:
        out["decision"] = {k: d[k] for k in DECISION if d.get(k)}
        if d.get("choice"):
            out["decision"]["choice"] = d["choice"]["label"]
    return {k: v for k, v in out.items() if v not in (None, "")}


def targets(it, c):
    """What a card acts on, for the page: the PR (or branch) it names when the item has several,
    each PR of a stack bottom first, the issue a comment goes on, the repository an issue goes in."""
    def one(e, base=None, head=None):
        url = e.get("url") or (f"https://github.com/{e['repo']}/pull/{e['pr']}" if e.get("pr") else "")
        text = " into ".join(x for x in (e.get("branch") if e.get("pr") else "", base or e.get("base")) if x)
        return {"label": f"#{e['pr']}" if e.get("pr") else str(e.get("branch") or ""), **({"url": url} if url else {}),
                **({"text": text} if text else {}), **({"head7": head[:7]} if head else {})}
    if c.get("stack"):
        return [one({**(prs.find(it, r["branch"] if not r.get("pr") else str(r["pr"])) or {}), **r},
                    r.get("base"), r.get("head")) for r in c["stack"]]
    if c.get("kind") == "comment" and c.get("number"):
        return [{"label": f"{c['repo']}#{c['number']}", "url": c.get("url") or "", "text": f"a comment on the {c.get('on') or 'issue'}"}]
    if c.get("kind") == "new_issue" and c.get("repo"):
        return [{"label": c["repo"], "url": f"https://github.com/{c['repo']}/issues", "text": "a new issue"}]
    if isinstance(c.get("pr"), dict) and len(prs.entries(it)) > 1:
        e = prs.of_card(it, c)
        return [one(e or c["pr"], c.get("base"))] if (e or c["pr"]) else None
    return None


def context(it, sessions=None):
    """The item's context for the top of its card: about, origin (and its link), now, and the
    aoe status of each of its sessions. None for an item from before that has none."""
    ctx = {k: it[k] for k in ("about", "origin", "originUrl", "now") if it.get(k)}
    if not ctx:
        return None
    rows = [{"id": sid, **{k: v for k, v in (("role", s.get("role")), ("status", s.get("lastStatus"))) if v}}
            for sid, s in (sessions or {}).items()
            if isinstance(s, dict) and s.get("key") == it.get("key")]
    if rows:
        ctx["sessions"] = rows[-3:]
    return ctx


def full(desk, it, buttons, sessions=None):
    """The item as the card view shows it: its context, the card's body, shown texts, choices and buttons."""
    out = summary(it, {})
    ctx = context(it, sessions)
    if ctx:
        out["context"] = ctx
    c = it.get("card") or {}
    if c:
        k = desk.kind(c.get("kind"))
        shown = [{"field": s.field, "label": s.label, "format": s.format, "text": (c.get("shown") or {}).get(s.field, "")}
                 for s in (k.shown_for(c) if k else []) if not s.optional or (c.get("shown") or {}).get(s.field)]
        out["card"] = {"kind": c.get("kind"), "n": c.get("n"), "body": c.get("body") or "",
                       **({"shown": shown} if shown else {}),
                       **({"choices": c["choices"]} if c.get("choices") else {}),
                       **({"questions": c["questions"]} if c.get("questions") else {}),
                       **({"steps": c["steps"]} if c.get("steps") else {}),
                       **({"ticks": c["ticks"]} if c.get("ticks") else {}),
                       **({"targets": targets(it, c)} if targets(it, c) else {}),
                       **({"cut": True} if c.get("cut") else {}),
                       "actions": buttons(it)}
    if it.get("idea"):
        out["idea"] = it["idea"]
    if prs.page(it):
        out["prs"] = prs.page(it)
    if it.get("updates"):
        out["updates"] = it["updates"][-30:]
    out["history"] = [{k: h.get(k) for k in ("kind", "n", "action", "label", "choice", "note", "result", "at")
                       if h.get(k)}
                      for h in (it.get("history") or [])][-12:]
    return out


def ordered(items, order):
    """The orchestrator's order first, then the rest, oldest change first; ended items last. Items
    a desk ranked itself ("rank") go by it."""
    if items and all("rank" in it for it in items.values()):
        return sorted(items.values(), key=lambda it: it["rank"])
    rank = {k: i for i, k in enumerate(order or [])}
    return sorted(items.values(), key=lambda it: (it.get("state") in ENDED, rank.get(it["key"], len(rank)),
                                                  it.get("updatedAt") or ""))


def build(desk, data, focus_key=None, ctx=None, limit=LIMIT - MARGIN, extra=None, recent=(), media=None,
          buttons=lambda it: []):
    """The payload for the page. Trims, in order: summary text, ended items, other summaries, and
    last the focused card's body (the page then refuses a click on it), until it fits."""
    items = data["items"]
    order = ordered(items, data["orch"].get("order"))
    payload = {"v": 1, "status": data.get("status") or {}, "items": [summary(it) for it in order],
               "focus": None, "omitted": 0}
    if ctx:
        payload["ctx"] = ctx
    for k, v in (extra or {}).items():
        payload[k] = v[:50] if isinstance(v, list) else v
    if focus_key in items:
        payload["focus"] = full(desk, items[focus_key], buttons, data.get("sessions"))
    if size(payload) <= limit:
        add_media(payload, media, limit)
        add_details(desk, payload, order, focus_key, recent, limit, buttons)
        return payload

    payload["items"] = [summary(it, {k: 80 for k in SHORT}) for it in order]
    if size(payload) <= limit:
        return payload
    keep = [s for s in payload["items"] if s.get("state") not in ENDED or s["key"] == focus_key]
    payload["omitted"] += len(payload["items"]) - len(keep)
    payload["items"] = keep
    while size(payload) > limit and len(payload["items"]) > 1:
        drop = next((i for i in range(len(payload["items"]) - 1, -1, -1)
                     if payload["items"][i]["key"] != focus_key and payload["items"][i].get("state") not in NEED), None)
        if drop is None:
            drop = next((i for i in range(len(payload["items"]) - 1, -1, -1)
                         if payload["items"][i]["key"] != focus_key), None)
        if drop is None:
            break
        payload["items"].pop(drop)
        payload["omitted"] += 1
    f = payload["focus"]
    if f and size(payload) > limit:
        f["history"] = f["history"][-3:]
        if f.get("updates"):
            f["updates"] = f["updates"][-5:]
    if f and f.get("card") and size(payload) > limit:
        c = f["card"]
        c["body"] = clip(c["body"], 1500)
        for s in c.get("shown") or []:
            s["text"] = clip(s["text"], 3000) if isinstance(s["text"], str) else s["text"][:10]
        c["cut"] = True
    if f and size(payload) > limit:
        payload["focus"] = {k: f[k] for k in ("key", "title", "stage", "state") if k in f}
        payload["focus"]["cut"] = True
    add_media(payload, media, limit)
    return payload


def add_media(payload, media, limit):
    """The focused card's media, in order, while it fits; one that does not fit goes as its caption."""
    if not media or not media.get("items"):
        return
    out = []
    payload["media"] = {"key": media["key"], "items": out}
    for m in media["items"]:
        out.append(m)
        if (m.get("src") or m.get("poster")) and size(payload) > limit:
            out[-1] = {**{k: v for k, v in m.items() if k not in ("src", "poster")},
                       "why": m.get("why") or "too large to show with this card"}
        if size(payload) > limit:
            out.pop()
            break
    if not out:
        del payload["media"]


def add_details(desk, payload, order, focus_key, recent, limit, buttons):
    """Full items beyond the focused one, so the page opens them with no wait: the focused item's
    neighbours in Needs you, then the ones opened most recently, each whole and only while it fits."""
    need = [it["key"] for it in order if (it.get("group") == "need" if "group" in it else it.get("state") in NEED)]
    want = []
    if focus_key in need:
        i = need.index(focus_key)
        want += need[i + 1:i + 2] + need[max(0, i - 1):i]
    by_key = {it["key"]: it for it in order}
    want += [k for k in reversed(list(recent or ())) if k in by_key]
    details = {}
    for k in want:
        if k == focus_key or k in details or len(details) >= DETAILS_MAX:
            continue
        details[k] = full(desk, by_key[k], buttons)
        payload["details"] = details
        if size(payload) > limit:
            del details[k]
    if not details:
        payload.pop("details", None)
