"""A desk's definition: <data dir>/<desk id>/definition.json, next to its desk.json (docs/framework.md
"The definition"). It says whether the desk is on and what it is, in one of two forms:

- a starter's, {"version": 1, "starter": "build", "enabled": true}: its words, stages and roles always
  come from desks/build, so a plugin update reaches it;
- a full one, which carries every Desk field itself.

Reading never writes: a file that is no definition is refused in words (Bad) and left alone."""
import json
import re
import string
import unicodedata
from dataclasses import replace
from pathlib import Path

from .desk import SHARED, STAGE_GROUPS, Desk, File, Role, stage_fields
from .fields import shown
from .store import write_json

VERSION = 1
ID = re.compile(r"[a-z][a-z0-9-]{0,31}")
RESERVED = ("desks", "all", "manage", "designer", "job", "removed")
ICON = re.compile(r"(?=.{1,40}$)[a-z0-9]+(-[a-z0-9]+)*")
FILE = re.compile(r"[a-z][a-z0-9-]{0,20}")
URL = re.compile(r"https://[^\s]{1,190}")
LINE = re.compile(r"(?![\s-])[^\x00-\x1f\x7f]*(?<!\s)")  # no leading "-": aoe add would read a flag
# white space and marks that draw nothing (the page's BLANK in sanitize.ts, and what Unicode says to ignore), and a run of joiners
BLANK = re.compile("[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180f\u2065\u2800\u3164\ufe00-\ufe0d\uffa0\ufff0-\ufff8\U000e0000-\U000e0fff]"
                   "|[\u200c\u200d\ufe0e\ufe0f]{3}")
LABEL_MAX, ABOUT_MAX = 40, 200
STAGES_MAX, FILES_MAX = 12, 8
BRIEF_MAX, RULES_MAX, SETUP_MAX = 8000, 12000, 8000
ROLES = ("work", "review")
# what session.plan fills in a role's brief, and in its branch
BRIEF_FIELDS = ("title", "maintainer", "key", "item", "repo", "branch", "base", "folder", "files", "extra")
BRANCH_FIELDS = ("key", "slug")

STARTER = ("version", "starter", "enabled")
FULL = ("version", "enabled", "id", "title", "prefix", "icon", "about", "orchTitle", "group", "issuesUrl",
        "itemPrefix", "convert", "stages", "roles", "rules", "setup")


class Bad(ValueError):
    """What is wrong with a definition, for the desk's page and the log."""


def path(root, did):
    return Path(root) / did / "definition.json"


def name_path(root, did):
    """Beside the definition, so that a plugin update and a change to the desk leave the name alone, and a removed desk keeps it."""
    return Path(root) / did / "name.json"


def name_in(folder):
    """The name the maintainer gave the desk of this folder, or ""."""
    try:
        name = json.loads((Path(folder) / "name.json").read_text(encoding="utf-8"))["name"]
        return name if named(name) else ""
    except (OSError, ValueError, RecursionError, KeyError, TypeError):
        return ""


def named(name):
    """Whether a desk can have this name."""
    try:
        line("name", name, LABEL_MAX)
        return True
    except Bad:
        return False


def names(templates, registry, did=None):
    """Every name a desk has or had from the start, but for the desk `did`: another can't take it."""
    return {n.casefold() for i, d in [*templates.items(), *registry.items()] if i != did for n in (d.title, d.name)}


def rename(root, desk, name):
    """The desk by this name; its own title takes the name away again."""
    if name == desk.title:
        name_path(root, desk.id).unlink(missing_ok=True)
        name = ""
    else:
        write_json(name_path(root, desk.id), {"v": VERSION, "name": name})
    return replace(desk, renamed=name)


def load(root, did, templates):
    """(the Desk, the file's content), or None when the desk has no definition."""
    try:
        data = json.loads(path(root, did).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError, RecursionError) as e:
        raise Bad(f"it can't be read ({e})") from None
    desk, name = desk_of(data, did, templates), name_in(Path(root) / did)
    return replace(desk, renamed=name) if name else desk, data


def save(root, did, data):
    write_json(path(root, did), data)


def blank(did):
    """A desk whose definition can't be read, as far as its page and the list show it."""
    return Desk(id=did, title=did, prefix=SHARED, icon="layout-grid", orch_title=did, group=did, issues_url="", stages=[],
                roles=[], rules="", setup="")


def starter(did, enabled):
    return {"version": VERSION, "starter": did, "enabled": enabled}


def full(desk, enabled, templates):
    """A Desk as a full definition; its conversion is named by the starter it belongs to."""
    return {
        "version": VERSION, "enabled": enabled, "id": desk.id, "title": desk.title, "prefix": desk.prefix,
        "icon": desk.icon, "about": desk.about, "orchTitle": desk.orch_title, "group": desk.group,
        "issuesUrl": desk.issues_url, "itemPrefix": desk.item_prefix,
        "convert": next(n for n, t in templates.items() if t.convert is desk.convert) if desk.convert else None,
        "stages": [stage_fields(s) for s in desk.stages],
        "roles": [{"name": r.name, "brief": r.brief, "branch": r.branch,
                   "files": [{"name": f.name, "urgent": f.urgent} for f in r.files]} for r in desk.roles],
        "rules": desk.rules, "setup": desk.setup}


def desk_of(d, did, templates):
    """The Desk a definition in the folder `did` declares; Bad says the first thing wrong with it."""
    if not isinstance(d, dict):
        raise Bad(f"it holds {shown(d)}, not an object")
    if type(d.get("version")) is not int or d["version"] != VERSION:
        raise Bad(f'"version" is {shown(d.get("version"))}, and this version of the plugin reads {VERSION}')
    has(d, "it", STARTER if "starter" in d else FULL)
    if not isinstance(d["enabled"], bool):
        raise Bad(f'"enabled" is {shown(d["enabled"])}, not true or false')
    if "starter" in d:
        if d["starter"] != did or did not in templates:
            raise Bad(f'"starter" is {shown(d["starter"])}, not the starter of the folder {did}')
        return templates[did]
    matches("id", d["id"], ID, "a lower case name of at most 32 letters, digits and hyphens")
    if d["id"] != did or did in RESERVED:
        raise Bad(f'"id" is {shown(d["id"])}, in the folder {did}' + (", a reserved name" if did in RESERVED else ""))
    prefix = templates[did].prefix if did in templates else SHARED
    if d["prefix"] != prefix:
        raise Bad(f'"prefix" is {shown(d["prefix"])}, not "{prefix}"')
    for k in ("title", "orchTitle", "group"):
        line(k, d[k], LABEL_MAX)
    if d["about"] != "":
        line("about", d["about"], ABOUT_MAX)
    matches("icon", d["icon"], ICON, "a lucide icon's name")
    matches("issuesUrl", d["issuesUrl"], URL, "an https link")
    matches("itemPrefix", d["itemPrefix"], re.compile("[a-z]"), "one lower case letter")
    if d["convert"] is not None and not (isinstance(d["convert"], str) and d["convert"] in templates):
        raise Bad(f'"convert" is {shown(d["convert"])}, not {", ".join(json.dumps(n) for n in templates)} or null')
    text("rules", d["rules"], RULES_MAX)
    text("setup", d["setup"], SETUP_MAX)
    if "\n---\n" not in d["setup"]:
        raise Bad('"setup" has no line "---" between the questions and what the instructions hold')
    stages = [stage(s, f"stages[{i}]") for i, s in enumerate(rows("stages", d["stages"], STAGES_MAX))]
    unique("stages", [s[0] for s in stages])
    roles = [role(r, f"roles[{i}]") for i, r in enumerate(rows("roles", d["roles"], len(ROLES)))]
    unique("roles", [r.name for r in roles])
    return Desk(id=did, title=d["title"], prefix=prefix, icon=d["icon"], orch_title=d["orchTitle"], group=d["group"],
                issues_url=d["issuesUrl"], stages=stages, roles=roles, rules=d["rules"], setup=d["setup"],
                about=d["about"], item_prefix=d["itemPrefix"],
                convert=templates[d["convert"]].convert if d["convert"] else None)


def stage(s, what):
    grouped = isinstance(s, dict) and "group" in s
    has(s, what, ("id", "label", *(["group"] if grouped else [])))
    matches(f"{what}.id", s["id"], ID, "a lower case name")
    line(f"{what}.label", s["label"], LABEL_MAX)
    if not grouped:
        return s["id"], s["label"]
    if s["group"] not in STAGE_GROUPS:
        raise Bad(f'"{what}.group" is {shown(s["group"])}, not {" or ".join(json.dumps(g) for g in STAGE_GROUPS)}')
    return s["id"], s["label"], s["group"]


def role(r, what):
    has(r, what, ("name", "brief", "branch", "files"))
    if r["name"] not in ROLES:
        raise Bad(f'"{what}.name" is {shown(r["name"])}, not {" or ".join(json.dumps(n) for n in ROLES)}')
    if r["brief"] != "":
        text(f"{what}.brief", r["brief"], BRIEF_MAX)
        fills(f"{what}.brief", r["brief"], BRIEF_FIELDS)
    if r["branch"] != "":
        line(f"{what}.branch", r["branch"], LABEL_MAX)
        fills(f"{what}.branch", r["branch"], BRANCH_FIELDS)
    files = []
    for i, f in enumerate(rows(f"{what}.files", r["files"], FILES_MAX)):
        at = f"{what}.files[{i}]"
        has(f, at, ("name", "urgent"))
        matches(f"{at}.name", f["name"], FILE, "a lower case file name without its .json")
        if not isinstance(f["urgent"], bool):
            raise Bad(f'"{at}.urgent" is {shown(f["urgent"])}, not true or false')
        files.append(File(f["name"], f["urgent"]))
    unique(f"{what}.files", [f.name for f in files])
    return Role(r["name"], files, r["brief"], r["branch"])


def has(d, what, keys):
    if not isinstance(d, dict):
        raise Bad(f'"{what}" is {shown(d)}, not an object')
    for problem, names in (("an unknown field", [k for k in d if k not in keys]), ("no field", [k for k in keys if k not in d])):
        if names:
            raise Bad(f"{what} has {problem} {', '.join(shown(k) for k in names[:5])}")


def matches(what, v, pattern, kind):
    if not isinstance(v, str) or not pattern.fullmatch(v):
        raise Bad(f'"{what}" is {shown(v)}, not {kind}')


def text(what, v, most):
    if not isinstance(v, str) or not v.strip():
        raise Bad(f'"{what}" is {shown(v)}, not a text')
    if len(v) > most:
        raise Bad(f'"{what}" has {len(v)} characters, more than {most}')
    at = unseen(v)
    if at is not None:
        raise Bad(f'"{what}" has the character U+{ord(v[at]):04X} at {at}, which nobody can see or which turns the text around it; leave it out')


def unseen(v):
    """Where a text first holds something its reader can't see, or that turns its direction; None: nowhere. The
    joiners that emoji and some scripts need are fine, one or two at a time."""
    m = BLANK.search(v)
    return m.start() if m else next((i for i, c in enumerate(v) if c not in "\n\t\u200c\u200d"
                                     and unicodedata.category(c) in ("Cc", "Cf", "Cs", "Zl", "Zp")), None)


def line(what, v, most):
    text(what, v, most)
    matches(what, v, LINE, 'one line that starts with no space or "-"')


def rows(what, v, most):
    if not isinstance(v, list) or not 1 <= len(v) <= most:
        raise Bad(f'"{what}" is {shown(v)}, not a list of 1 to {most}')
    return v


def unique(what, names):
    twice = [n for n in names if names.count(n) > 1]
    if twice:
        raise Bad(f'"{what}" has "{twice[0]}" twice')


def fills(what, v, takes):
    """Every {field} of a template is one session.plan fills, so a plan never fails on it."""
    try:
        found = [(f, spec or conv) for _, f, spec, conv in string.Formatter().parse(v) if f is not None]
    except ValueError as e:
        raise Bad(f'"{what}": {e} (a brace of the text itself is written twice)') from None
    for f, more in found:
        if f not in takes or more:
            raise Bad(f'"{what}" has {{{f}}}, and it fills {", ".join("{" + t + "}" for t in takes)} '
                      "(a brace of the text itself is written twice)")
