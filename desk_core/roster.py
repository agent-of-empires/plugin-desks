"""Which desks there are: <data dir>/registry.json, {"v": 1, "ids": [...]} in the page's order, and the desks
the maintainer removed, kept whole under <data dir>/removed/ (docs/framework.md "The set of desks").

Each desk is a folder with its definition.json, so a registry that is lost or can't be read costs the order
alone: the folders are read in its place."""
import json
import os
import re
from datetime import datetime
from pathlib import Path

from . import definition
from .rpc import log
from .store import write_json

VERSION = 1
REMOVED = "removed"
FOLDER = re.compile(rf"({definition.ID.pattern})-\d{{8}}-\d{{6}}(?:-\d+)?")


def path(root):
    return Path(root) / "registry.json"


def read(root):
    """The desks' ids, or None on an install that never chose any (or is older than the choice)."""
    try:
        data = json.loads(path(root).read_text(encoding="utf-8"))
        ids = data["ids"] if data["v"] == VERSION else []
    except FileNotFoundError:
        return None
    except (OSError, ValueError, RecursionError, KeyError, TypeError):
        ids = []
    ids = [i for i in ids if isinstance(i, str) and usable(i) and (Path(root) / i).is_dir()] if isinstance(ids, list) else []
    return list(dict.fromkeys([*ids, *found(root)]))


def found(root):
    """Every folder with a definition: also one an older version of the plugin made while it ran in between."""
    try:
        return sorted(p.name for p in Path(root).iterdir() if usable(p.name) and (p / "definition.json").is_file())
    except OSError:
        return []


def usable(did):
    return bool(definition.ID.fullmatch(did)) and did not in definition.RESERVED


def save(root, ids):
    write_json(path(root), {"v": VERSION, "ids": list(ids)})


def has_data(root, did):
    return any((Path(root) / did / name).exists() for name in ("desk.json", "definition.json"))


# removed desks ----------------------------------------------------------------------------

def put_away(root, did, suffix=""):
    """The desk's folder under removed/, whole; its new name."""
    base = f"{did}-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    away = Path(root) / REMOVED
    away.mkdir(parents=True, exist_ok=True)
    name = next(n for n in (f"{base}{suffix}", *(f"{base}-{i}{suffix}" for i in range(2, 1000))) if not (away / n).exists())
    os.rename(Path(root) / did, away / name)
    return name


def bring_back(root, name):
    """The folder in its place again. What was written there since the desk went (by its orchestrator before it was
    archived) is no desk: it is set aside under removed/, under a name that is none of a removed desk."""
    did = desk_id(name)
    kept, place = Path(root) / REMOVED / name, Path(root) / did
    if not kept.is_dir():
        raise FileNotFoundError(f"{kept} is not there")
    if place.exists():
        if has_data(root, did):
            raise FileExistsError(f"{place} holds a desk's data")
        late = put_away(root, did, ".late")
        log(f"{did}: files written after it was removed are in {Path(root) / REMOVED / late}")
    os.rename(kept, place)
    return did


def desk_id(name):
    """The id of the desk in a folder of removed/, or None for a name that is none of them."""
    m = FOLDER.fullmatch(name) if isinstance(name, str) else None
    return m.group(1) if m and usable(m.group(1)) else None


def removed(root, templates):
    """The removed desks, the last one first: [{folder, id, title, icon, at}]."""
    out = []
    try:
        names = [p.name for p in (Path(root) / REMOVED).iterdir() if p.is_dir() and desk_id(p.name)]
    except OSError:
        return []
    for name in names:
        did = desk_id(name)
        when = name[len(did) + 1:][:15]
        out.append({"folder": name, "id": did, "at": when, **label(root, name, did, templates)})
    return sorted(out, key=lambda r: (r["at"], r["folder"]), reverse=True)


def label(root, name, did, templates):
    """A removed desk's title and icon, as far as its definition can be read."""
    try:
        d = json.loads((Path(root) / REMOVED / name / "definition.json").read_text(encoding="utf-8"))
        title, icon = (d["title"], d["icon"]) if "title" in d else (None, None)
    except (OSError, ValueError, RecursionError, KeyError, TypeError):
        title = icon = None
    if not isinstance(title, str) or not isinstance(icon, str):
        desk = templates.get(did)
        title, icon = (desk.title, desk.icon) if desk else (did, "layout-grid")
    title = definition.name_in(Path(root) / REMOVED / name) or title
    return {"title": title[:definition.LABEL_MAX], "icon": icon[:40]}


# a desk's store, read without its worker ---------------------------------------------------

def store(root, did):
    try:
        d = json.loads((Path(root) / did / "desk.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    return d if isinstance(d, dict) else None


def unread(d, kind):
    """The ids of the events of this kind its orchestrator has not been given; None when the store does not say."""
    try:
        return [e.get("id") for e in d["orch"]["events"] if e.get("type") == kind]
    except (KeyError, TypeError, AttributeError):
        return None


def counts(d):
    """What a store holds: the sessions that take disk, the cards that are open, the sessions not purged, and the
    maintainer's messages to the desks that were not read."""
    def part(k):
        return d[k] if isinstance(d.get(k), dict) else {}
    cards = sum(isinstance(it, dict) and it.get("state") == "open" for it in part("items").values())
    return {"disk": len(part("sessions")) + len(part("trashed")), "cards": cards, "sessions": len(part("sessions")),
            "broadcast": unread(d, "broadcast")}


def retire(root, did):
    """The store of a desk that goes: with no orchestrator session of its own, so the desk gets a new one, with
    the brief and the memory the last one left, when it is brought back. The sessions it had."""
    d = store(root, did)
    o = (d or {}).get("orch")
    if not isinstance(o, dict):
        return []
    sids = [s for s in [o.get("session"), *(o.get("archiving") or []), *(o.get("old") or [])] if isinstance(s, str) and s]
    o.update({"session": None, "old": [], "archiving": [], "briefed": False, "nudged": None, "blocked": None, "status": "starting",
              "reason": "", "log": []})
    write_json(Path(root) / did / "desk.json", d)
    return sids
