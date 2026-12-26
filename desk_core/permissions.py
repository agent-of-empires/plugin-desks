"""Session approvals (ACP permission requests) surfaced as buttons on a desk card.

This is a different thing from PR merge approvals in approvals.py: those are about
merging a pull request; these are permission requests a structured session raises
while it works. The desk never answers for the maintainer; it only shows the
request and routes the maintainer's click back through aoe's own approval path.
"""
import json
import random
import re
import unicodedata
from datetime import datetime, timezone

from .errors import CommandError
from . import requests as _requests


def clip(s, n=10_000):
    s = "" if s is None else str(s)
    return s if len(s) <= n else s[:max(0, n - 1)] + "…"

CANCEL_OPTION = "__desk_cancel__"


def clean(s, n=300):
    s = _requests.clean(s)
    if len(s) <= n:
        return s
    return s[:max(0, n - 1)] + "…"


def _json_obj(v):
    if isinstance(v, dict):
        return v
    if isinstance(v, str):
        try:
            o = json.loads(v)
            return o if isinstance(o, dict) else {}
        except (ValueError, TypeError):
            return {}
    return {}


def _control_char(c):
    """Whether c is a control or format character other than newline and tab."""
    return unicodedata.category(c) in ("Cc", "Cf") and c not in ("\n", "\t")


def _has_control(s):
    return any(_control_char(c) for c in (s if isinstance(s, str) else str(s)))


def _target_info(tool_call):
    """Return (text, parsed, truncated, dirty) for the approval's target.

    parsed is False when args_preview was present but did not parse as a JSON
    object (or aoe cut it with ...[truncated]). truncated is True when the
    value itself was clipped to 300 characters. dirty is True when the raw
    value holds a control or format character other than newline and tab.
    """
    tc = tool_call if isinstance(tool_call, dict) else {}
    args_raw = tc.get("args_preview")
    parsed = True
    if isinstance(args_raw, str):
        try:
            obj = json.loads(args_raw)
        except (ValueError, TypeError):
            parsed = False
            obj = {}
        if not isinstance(obj, dict):
            parsed = False
            obj = {}
        if "[truncated]" in args_raw or args_raw.rstrip().endswith("…"):
            parsed = False
    elif isinstance(args_raw, dict):
        obj = args_raw
    elif args_raw is None:
        obj = {}
    else:
        parsed = False
        obj = {}
    args = obj if isinstance(obj, dict) else {}
    for key in ("path", "file_path", "filePath", "filename"):
        v = args.get(key)
        if v not in (None, ""):
            s = str(v)
            return clean(s, 300), parsed, len(s) > 300, _has_control(s)
    for key in ("command", "cmd", "args"):
        v = args.get(key)
        if v not in (None, ""):
            if isinstance(v, (list, tuple)):
                v = " ".join(str(x) for x in v)
            s = str(v)
            return clean(s, 300), parsed, len(s) > 300, _has_control(s)
    return "", parsed, False, False


def target(tool_call):
    text, *_ = _target_info(tool_call)
    return text


def grantable(tool_call):
    text, parsed, truncated, dirty = _target_info(tool_call)
    return bool(text) and parsed and not truncated and not dirty


def _plan_text(plan):
    if plan is None:
        return None
    if isinstance(plan, str):
        lines = [clean(x, 300) for x in plan.splitlines()]
        lines = [x for x in lines if x]
        return "\n".join(lines[:40]) if lines else clean(plan, 2000)
    try:
        return clean(json.dumps(plan), 2000)
    except (TypeError, ValueError):
        return clean(str(plan), 2000)


def _plan_raw_text(plan):
    if plan is None:
        return ""
    if isinstance(plan, str):
        return plan
    try:
        return json.dumps(plan)
    except (TypeError, ValueError):
        return str(plan)


def _plan_uncut(plan):
    if plan is None:
        return False
    if isinstance(plan, str):
        lines = [clean(x, 300) for x in plan.splitlines()]
        lines = [x for x in lines if x]
        if not lines:
            return len(plan) <= 2000 and not clean(plan, 2000).endswith("…")
        if len(lines) > 40:
            return False
        for x in plan.splitlines():
            cx = clean(x, 300)
            if cx and cx.endswith("…"):
                return False
        return True
    try:
        raw = json.dumps(plan)
    except (TypeError, ValueError):
        raw = str(plan)
    return len(raw) <= 300


def shape(approval):
    if not isinstance(approval, dict):
        return None
    nonce = approval.get("nonce")
    if not isinstance(nonce, str) or not nonce.strip():
        return None
    tc = approval.get("tool_call") or {}
    if not isinstance(tc, dict):
        tc = {}
    # aoe may carry the plan inside the tool call's args instead of on the approval
    tc_args = {}
    args_raw = tc.get("args_preview") if isinstance(tc, dict) else None
    if isinstance(args_raw, str):
        try:
            o = json.loads(args_raw)
            if isinstance(o, dict):
                tc_args = o
        except (ValueError, TypeError):
            tc_args = {}
    elif isinstance(args_raw, dict):
        tc_args = args_raw
    tool = tc.get("name")
    if tool is None:
        tool = approval.get("tool") or approval.get("name") or ""
    tool = clean(str(tool), 120)
    destructive = bool(approval.get("destructive"))
    choice = bool(approval.get("choice"))
    options_raw = approval.get("options") or []
    options = []
    if isinstance(options_raw, list):
        for o in options_raw:
            if not isinstance(o, dict):
                continue
            oid = o.get("option_id")
            if oid is None:
                oid = o.get("id")
            if not isinstance(oid, str) or not oid.strip():
                continue
            name = o.get("name")
            if name is None:
                name = o.get("label") or oid
            opt = {"id": oid, "name": clean(str(name), 120),
                   "kind": clean(str(o.get("kind") or ""), 40)}
            if o.get("preview") is not None:
                opt["preview"] = clean(str(o.get("preview")), 300)
            options.append(opt)
    at = approval.get("requested_at")
    if at is None:
        at = approval.get("at")
    at = "" if at is None else str(at)
    g = grantable(tc)
    raw_plan = approval.get("plan")
    if raw_plan is None and isinstance(tc_args, dict) and "plan" in tc_args:
        raw_plan = tc_args.get("plan")
    plan = _plan_text(raw_plan) if raw_plan is not None else None
    # a plan approval is grantable when the plan is shown uncut and neither the
    # plan nor the target carries a hidden control or format character
    if plan not in (None, "") and _plan_uncut(raw_plan) and not _has_control(_plan_raw_text(raw_plan)):
        _text, _parsed, _truncated, target_dirty = _target_info(tc)
        if not target_dirty:
            g = True
    a = {"nonce": nonce, "tool": tool, "target": target(tc), "destructive": destructive,
         "choice": choice, "options": options, "at": at, "grant": g, "grants": g,
         "allow_grant": g, "target_ok": g}
    if plan not in (None, ""):
        a["plan"] = plan
    a["buttons"] = answers(a)
    return a


def answers(a):
    a = a or {}
    choice = bool(a.get("choice"))
    options = a.get("options") or []
    if choice and options:
        btns = [{"label": (o.get("name") or o.get("id")), "option": o.get("id"),
                 "kind": o.get("kind")} for o in options]
        btns.append({"label": "Dismiss", "cancel": True})
        return btns
    grant = a.get("grant")
    if grant is None:
        for k in ("grants", "allow_grant", "target_ok"):
            if k in a:
                grant = a.get(k)
                break
    if grant is None:
        t = str(a.get("target") or "")
        grant = bool(t) and not t.endswith("…")
    btns = []
    if grant:
        btns.append({"label": "Allow", "decision": "allow"})
        allow_always = (not options) or any((o.get("kind") == "allow_always") for o in options)
        if allow_always:
            btns.append({"label": "Allow Always", "decision": "always"})
    btns.append({"label": "Deny", "decision": "deny"})
    return btns


def public(a):
    # stored shape with buttons added; cap names
    if not isinstance(a, dict):
        return a
    out = dict(a)
    out["tool"] = clean(str(out.get("tool") or ""), 120)
    out["target"] = clean(str(out.get("target") or ""), 300)
    opts = []
    for o in (out.get("options") or []):
        if not isinstance(o, dict):
            continue
        oo = dict(o)
        oo["name"] = clean(str(oo.get("name") or ""), 120)
        if oo.get("preview") is not None:
            oo["preview"] = clean(str(oo.get("preview")), 300)
        opts.append(oo)
    out["options"] = opts
    if out.get("plan") is not None:
        out["plan"] = _plan_text(out.get("plan"))
    out["buttons"] = answers(out)
    return out


def fold(old, frames):
    old = [dict(x) for x in (old or []) if isinstance(x, dict)]
    # index by nonce for replace
    result = list(old)
    if not isinstance(frames, (list, tuple)):
        frames = [frames] if frames is not None else []
    for frame in frames:
        if isinstance(frame, str):
            if "SessionCleared" in frame or "SessionContextReset" in frame:
                result = []
            continue
        if not isinstance(frame, dict):
            continue
        ev = frame.get("event")
        if ev is None:
            ev = frame
        if isinstance(ev, str):
            if ev in ("SessionCleared", "SessionContextReset") or "SessionCleared" in ev or "SessionContextReset" in ev:
                result = []
            continue
        if not isinstance(ev, dict):
            # a frame may carry the event name as a top-level key
            if "SessionCleared" in frame or "SessionContextReset" in frame:
                result = []
            continue
        if "ApprovalRequested" in ev:
            payload = ev["ApprovalRequested"]
            approval = payload.get("approval") if isinstance(payload, dict) else None
            if approval is None and isinstance(payload, dict):
                approval = payload
            a = shape(approval)
            if not a:
                continue
            idx = next((i for i, x in enumerate(result) if x.get("nonce") == a["nonce"]), None)
            if idx is None:
                result.append(a)
            else:
                result[idx] = a
        elif "ApprovalResolved" in ev:
            payload = ev["ApprovalResolved"]
            nonce = None
            if isinstance(payload, dict):
                nonce = payload.get("nonce")
                if nonce is None:
                    ap = payload.get("approval")
                    if isinstance(ap, dict):
                        nonce = ap.get("nonce")
            if isinstance(nonce, str) and nonce:
                result = [x for x in result if x.get("nonce") != nonce]
        elif (isinstance(ev, dict) and ("SessionCleared" in ev or "SessionContextReset" in ev)) or \
              "SessionCleared" in frame or "SessionContextReset" in frame:
            result = []
    return result


def _flags(prof):
    return [*([ "-p", prof] if prof else [])]


def _parse_history(out):
    frames = []
    for line in (out or "").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except (ValueError, TypeError):
            continue
        if isinstance(obj, (dict, str)):
            frames.append(obj)
    return frames


def fetch(w, sid):
    rec = (w.store.data.get("sessions") or {}).get(sid)
    if not isinstance(rec, dict):
        return None
    prof = w.profile_of(sid)
    flags = _flags(prof)
    # status
    try:
        code, out, err = w.run_aoe([*flags, "acp", "status", sid, "--no-autostart", "--json"], timeout=20)
    except Exception:
        return None
    if code != 0:
        return None
    try:
        status = json.loads(out)
    except (ValueError, TypeError):
        return None
    if not isinstance(status, dict):
        return None
    highest = status.get("highest_seq")
    if not isinstance(highest, int):
        try:
            highest = int(highest)
        except (TypeError, ValueError):
            highest = 0
    stored = rec.get("acpApprovalSeq")
    stored_int = stored if isinstance(stored, int) else None
    acp = bool(rec.get("acp"))
    # nothing to read?
    if not acp and highest <= 0:
        return ([], highest, False)
    if stored_int is not None and highest <= stored_int:
        return ([], highest if highest is not None else stored_int, False)
    since = 0 if stored_int is None else stored_int
    try:
        code, out, err = w.run_aoe([*flags, "acp", "history", sid, "--no-autostart", "--json", "--since", str(since)],
                                   timeout=20)
    except Exception:
        return None
    if code != 0:
        return None
    frames = _parse_history(out)
    lost = False
    if isinstance(err, str) and err.strip():
        low = err.lower()
        if "lost" in low or "warning" in low:
            lost = True
    seqs = [f.get("seq") for f in frames if isinstance(f, dict) and isinstance(f.get("seq"), int)]
    if seqs:
        highest = max(highest or 0, max(seqs))
    # missing seq -> lost
    if frames and not seqs and stored_int is None:
        lost = True
    return (frames, highest, lost)


def refresh(w, sid):
    rec = (w.store.data.get("sessions") or {}).get(sid)
    if not isinstance(rec, dict):
        return False
    before = [dict(x) for x in (rec.get("approvals") or []) if isinstance(x, dict)]
    fetched = fetch(w, sid)
    if fetched is None:
        return False
    frames, highest, lost = fetched
    if lost:
        # re-read from 0 once
        prof = w.profile_of(sid)
        flags = _flags(prof)
        try:
            code, out, err = w.run_aoe([*flags, "acp", "history", sid, "--no-autostart", "--json", "--since", "0"],
                                       timeout=20)
        except Exception:
            code = 1
        if code == 0:
            frames2 = _parse_history(out)
            approvals = fold([], frames2)
            seqs = [f.get("seq") for f in frames2 if isinstance(f, dict) and isinstance(f.get("seq"), int)]
            if seqs:
                highest = max(highest or 0, max(seqs))
            rec["approvals"] = approvals
            rec["acpApprovalSeq"] = highest if isinstance(highest, int) else (rec.get("acpApprovalSeq") or 0)
            return approvals != before
        # keep last known
        return False
    approvals = fold(list(rec.get("approvals") or []), frames)
    rec["approvals"] = approvals
    rec["acpApprovalSeq"] = highest if isinstance(highest, int) else (rec.get("acpApprovalSeq") or 0)
    if (isinstance(highest, int) and highest > 0) or approvals:
        rec["acp"] = True
    return approvals != before


def changed(w, sid, to):
    rec = (w.store.data.get("sessions") or {}).get(sid)
    if not isinstance(rec, dict):
        return
    item = (w.store.items or {}).get(rec.get("key") or "")
    if not item or (item.get("state") or "open") in ("done", "dropped"):
        return
    status = str(to or "")
    try:
        if status == "Waiting":
            refresh(w, sid)
        elif status in ("Stopped", "Error"):
            # keep approvals
            pass
        elif status in ("Running", "Idle"):
            refresh(w, sid)
    except Exception as e:
        from .rpc import log
        log(f"permissions.changed {sid}: {e}")
    try:
        w.save()
    except Exception as e:
        from .rpc import log
        log(f"permissions.changed {sid}: save failed: {e}")
    try:
        w.push()
    except Exception as e:
        from .rpc import log
        log(f"permissions.changed {sid}: push failed: {e}")


def poll(w):
    changed_any = False
    sessions = w.store.data.get("sessions") or {}
    items = w.store.items or {}
    for sid, rec in list(sessions.items()):
        if not isinstance(rec, dict):
            continue
        item = items.get(rec.get("key") or "")
        if not item or (item.get("state") or "open") in ("done", "dropped"):
            continue
        cond = bool(rec.get("approvals")) or (bool(rec.get("acp")) and rec.get("lastStatus") in ("Waiting", "Running")) or rec.get("lastStatus") == "Waiting"
        if not cond:
            continue
        try:
            if refresh(w, sid):
                changed_any = True
        except Exception as e:
            from .rpc import log
            log(f"permissions.poll {sid}: {e}")
    return changed_any


def prune(w):
    sessions = w.store.data.get("sessions") or {}
    items = w.store.items or {}
    for sid, rec in list(sessions.items()):
        if not isinstance(rec, dict):
            continue
        item = items.get(rec.get("key") or "")
        if (not item or (item.get("state") or "open") in ("done", "dropped")
                or (item is not None and rec.get("key") != item.get("key"))):
            rec.pop("approvals", None)
            rec.pop("acpApprovalSeq", None)


def session_gone(w, sid):
    rec = (w.store.data.get("sessions") or {}).get(sid)
    if isinstance(rec, dict):
        rec.pop("approvals", None)
        rec.pop("acpApprovalSeq", None)


def cli_args(a, action):
    a = a or {}
    action = action or {}
    options = a.get("options") or []
    option_ids = [o.get("id") for o in options if isinstance(o, dict)]
    choice = bool(a.get("choice"))
    if "option" in action:
        if not choice:
            raise CommandError("That approval is not a choice list.")
        oid = action.get("option")
        if oid not in option_ids:
            raise CommandError("That answer is not one of this approval's choices.")
        return ["--option", oid]
    if action.get("cancel") is True:
        if not choice:
            raise CommandError("That approval is not a choice list.")
        cancel = CANCEL_OPTION
        while cancel in option_ids:
            cancel = CANCEL_OPTION + "_" + str(random.randrange(100000))
        return ["--option", cancel]
    if "decision" in action:
        if choice:
            raise CommandError("That approval needs a choice, not allow or deny.")
        decision = action.get("decision")
        offered = answers(a)
        offered_always = any(b.get("decision") == "always" for b in offered)
        if decision == "allow":
            if not any(b.get("decision") == "allow" for b in offered):
                raise CommandError("This approval does not offer \"Allow\".")
            return []
        if decision == "always":
            if not offered_always:
                raise CommandError("This approval does not offer \"Allow always\".")
            return ["--always"]
        if decision == "deny":
            return ["--deny"]
    raise CommandError("That is not a valid answer to this approval.")


def answer(w, params):
    params = params or {}
    if not __import__("desk_core.worker", fromlist=["by_hand"]).by_hand(params):
        why = __import__("desk_core.worker", fromlist=["not_signed_in"]).not_signed_in(params, "Approvals")
        key = str(params.get("key") or "")
        w.msg(key, why)
        w.push()
        return
    key = str(params.get("key") or "")
    try:
        it = w.item({"key": key})
    except CommandError as e:
        w.msg(key, str(e))
        w.push()
        return
    if (it.get("state") or "open") in ("done", "dropped"):
        w.msg(key, "That item has ended.")
        w.push()
        return
    sid = params.get("session")
    if not isinstance(sid, str) or not sid:
        w.msg(key, "No session named.")
        w.push()
        return
    rec = (w.store.data.get("sessions") or {}).get(sid)
    if not isinstance(rec, dict) or rec.get("key") != it.get("key"):
        w.msg(key, "That session is not on this item.")
        w.push()
        return
    approvals = rec.get("approvals") or []
    nonce = params.get("nonce")
    a = next((x for x in approvals if isinstance(x, dict) and x.get("nonce") == nonce), None)
    if a is None:
        refresh(w, sid)
        rec = (w.store.data.get("sessions") or {}).get(sid) or {}
        approvals = rec.get("approvals") or []
        a = next((x for x in approvals if isinstance(x, dict) and x.get("nonce") == nonce), None)
    if a is None:
        w.msg(key, "That approval is already answered or is gone.")
        w.push()
        return
    # build action from params
    action = {}
    if "decision" in params:
        action["decision"] = params.get("decision")
    if "option" in params:
        action["option"] = params.get("option")
    if params.get("cancel") is True:
        action["cancel"] = True
    try:
        args = cli_args(a, action)
    except CommandError as e:
        w.msg(key, str(e))
        w.push()
        return
    prof = w.profile_of(sid)
    flags = _flags(prof)
    label = params.get("label")
    if not isinstance(label, str):
        # derive from a/buttons
        label = params.get("decision") or params.get("option") or ("cancel" if params.get("cancel") else "approval")
    try:
        code, out, err = w.run_aoe([*flags, "acp", "approve", sid, str(nonce), *args], timeout=20)
    except Exception as e:
        code, out, err = -1, "", str(e)
    if code != 0:
        err_text = " ".join((err or out or "").split())
        if re.search(r"404|no pending approval|UnknownNonce|not found", err_text, re.I):
            refresh(w, sid)
            w.msg(key, "That approval is already answered or is gone.")
        else:
            w.msg(key, clip(err_text or f"exit {code}", 200))
        w.push()
        return
    # success
    rec = (w.store.data.get("sessions") or {}).get(sid) or {}
    rec["approvals"] = [x for x in (rec.get("approvals") or []) if not (isinstance(x, dict) and x.get("nonce") == nonce)]
    from .commands import add_feed
    from .times import iso
    now = datetime.now(timezone.utc)
    it2 = w.store.items.get(key)
    if it2 is not None:
        add_feed(it2.setdefault("feed", []), {"at": iso(now), "by": "you",
                 "text": f"Answered an approval of {sid}: {label}"})
        it2["lastFeed"] = iso(now)
    w.msgs.pop(key, None)
    w.save()
    w.push()

