// What the page knows about the desk, from the payload alone: groups, rows, the selection, the
// buttons a card offers and the params of a click. No desk's own words live here; they come in
// payload.desk and on each card.
import type { CardAction, Decision, DeskIndex, DeskRow, DeskSession, HomeItem, Item, MediaItem, Payload, PayloadCtx, RulesVersion, Skip, Tone } from "./types";

/** The Desks page's entry id: the index (desks, choice, combined Home). Each desk's own
 *  payload rides under its desk id. */
export const PAGE = "desk";
export const INSTRUCTIONS = "instructions";
/** The desk home: what the right pane shows when no card is open. */
export const HOME = "home";

export const arr = <T>(v: T[] | null | undefined): T[] => (Array.isArray(v) ? v : []);

export const repoName = (repo?: string) => String(repo || "").split("/").pop() || "";
export const repos = (p: Payload | null) => arr(p?.ctx?.repos);
export const multiRepo = (p: Payload | null) => repos(p).length > 1;

/** An item's deep link: its key with "/" and "#" as "~" (desk_core/slots.py link_value), so
 *  "acme/widgets#17" links as "acme~widgets~17" and w12 as itself. */
export const linkOf = (key: string) => key.replace(/[/#]/g, "~");
export const keyOfLink = (link: string) => link;
/** A row's key matches the selection by its key or by its link. */
export const sameKey = (key: string, cur: string) => key === cur || linkOf(key) === cur;

/** Every `page` entry of this plugin in a plugins.uiState body, by page id. */
export function pageEntries(v: unknown, pid: string | null, out: Record<string, unknown> = {}, depth = 0): Record<string, unknown> {
  if (!v || depth > 4) return out;
  if (Array.isArray(v)) {
    for (const x of v) pageEntries(x, pid, out, depth + 1);
    return out;
  }
  if (typeof v === "object") {
    const o = v as Record<string, unknown>;
    if (o.slot === "page" && typeof o.id === "string" && (!pid || o.plugin_id === pid)) {
      if (o.payload && typeof o.payload === "object" && !(o.id in out)) out[o.id] = o.payload;
      return out;
    }
    for (const x of Object.values(o)) pageEntries(x, pid, out, depth + 1);
  }
  return out;
}

/** One page entry's payload: a desk's (by its id), or the Desks index (PAGE). */
export function findEntry(v: unknown, pid: string | null, id = PAGE): Payload | null {
  return (pageEntries(v, pid)[id] as Payload | undefined) || null;
}

/** The Desks index: the PAGE entry, when it lists the desks. */
export function findIndex(v: unknown, pid: string | null): DeskIndex | null {
  const x = pageEntries(v, pid)[PAGE] as DeskIndex | undefined;
  return x && Array.isArray(x.desks) ? x : null;
}

/** The desks' own entries, by desk id (every entry but the index). */
export function deskBodies(v: unknown, pid: string | null): Record<string, Payload> {
  const all = pageEntries(v, pid);
  delete all[PAGE];
  return all as Record<string, Payload>;
}

// ---- the desks -------------------------------------------------------------------------------

export const desksOn = (ix: DeskIndex | null): DeskRow[] => arr(ix?.desks).filter((d) => d && d.on);
export const deskRow = (ix: DeskIndex | null, id: string) => arr(ix?.desks).find((d) => d.id === id) || null;
/** No desk on: the chooser fills the page. */
export const noDeskOn = (ix: DeskIndex | null) => !!ix && !desksOn(ix).length;
/** The combined Needs you count. */
export const needAll = (ix: DeskIndex | null) => desksOn(ix).reduce((n, d) => n + (d.setup ? 0 : d.need || 0), 0);

/** A desk's line in the switcher and on Home: what it needs of you. */
export function deskLine(d: DeskRow) {
  if (d.setup) return "Set up";
  if (d.orch === "blocked") return "Stopped";
  const need = d.need || 0;
  return need ? `${need} need${need === 1 ? "s" : ""} you` : d.paused ? "Paused" : "All clear";
}

export interface HomeRow {
  desk: DeskRow;
  item: HomeItem;
}

/** The combined Home's rows: what needs you, in the index's order (desk order, then each
 *  desk's), each with its desk. Rows of a desk that is off or unknown are left out. */
export function homeRows(ix: DeskIndex | null): HomeRow[] {
  const on = new Map(desksOn(ix).map((d) => [d.id, d]));
  return arr(ix?.home?.items)
    .filter((it) => it && it.key && on.has(it.desk))
    .map((it) => ({ desk: on.get(it.desk)!, item: it }));
}

/** The chooser's state: what is ticked to start with, and whether the page may change it. */
export function chooserOf(ix: DeskIndex | null, readOnly: boolean) {
  const c = ix?.choice;
  const fromSetting = c?.from === "setting";
  const on = desksOn(ix).map((d) => d.id);
  return {
    desks: arr(ix?.desks),
    ticked: on.length ? on : arr(c?.enabled),
    fromSetting,
    unknown: arr(c?.unknown),
    locked: fromSetting || readOnly,
    first: !on.length,
  };
}

/** Which view fills the page: the chooser (no desk on yet, or Choose desks), the Desks Home, a
 *  desk that is off, or the desk shown (also before the index arrives). */
export function modeOf(s: { index: DeskIndex | null; desk: string; choosing: boolean }): "choose" | "home" | "off" | "desk" {
  const ix = s.index;
  if (!ix) return "desk";
  if (noDeskOn(ix) || s.choosing) return "choose";
  if (!s.desk) return "home";
  return deskRow(ix, s.desk)?.on === false ? "off" : "desk";
}

/** A deep link on the Desks page names its desk: "build.w12" opens w12 in the build desk. */
export function splitLink(link: string, desks: string[] = []): { desk: string; key: string } | null {
  const at = link.indexOf(".");
  if (at <= 0) return null;
  const desk = link.slice(0, at);
  if (desks.length && !desks.includes(desk)) return null;
  return { desk, key: link.slice(at + 1) };
}

export const when = (iso?: string | null) => {
  const d = new Date(iso || "");
  return isNaN(d.getTime()) ? "" : d.toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
};

/** "14:05": the local clock time of an ISO time. */
export const clock = (iso?: string | null) => {
  const d = new Date(iso || "");
  return isNaN(d.getTime()) ? "" : d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
};

/** "3h", "2d": how long ago. */
export function age(iso: string | null | undefined, now = Date.now()) {
  const t = new Date(iso || "").getTime();
  if (isNaN(t)) return "";
  const m = Math.max(0, Math.round((now - t) / 60000));
  return m < 60 ? `${m}m` : m < 48 * 60 ? `${Math.round(m / 60)}h` : `${Math.round(m / 1440)}d`;
}

const n = (k: number, one: string, many = one + "s") => `${k} ${k === 1 ? one : many}`;

// ---- the desk's words ------------------------------------------------------------------------

export const deskTitle = (p: Payload | null) => p?.desk?.title || "Desk";
export const stagesOf = (p: Payload | null) => arr(p?.desk?.stages);
export const stageLabel = (p: Payload | null, id?: string) =>
  (id && stagesOf(p).find((s) => s.id === id)?.label) || id || "";
export const kindLabel = (p: Payload | null, kind?: string) => (kind && p?.desk?.kinds?.[kind]?.label) || kind || "";

/** Which card of its kind this is on the item: a plan sent back and written again is round 2. */
export const roundOf = (history: { kind?: string }[] | undefined, kind?: string, upto?: number) =>
  arr(history).slice(0, upto).filter((h) => h.kind === kind).length + 1;

/** A card kind's label with its round from the second on ("Plan 2"). */
export const kindRound = (p: Payload | null, kind: string | undefined, round: number) =>
  `${kindLabel(p, kind)}${round > 1 ? ` ${round}` : ""}`;

/** The header's stage words: the stage once, then the card's kind only when it says something
 *  else ("Build · Decision"); the round goes on whichever names the card. */
export function stageWords(p: Payload | null, item: Item): { stage: string; kind: string } {
  const stage = stageLabel(p, item.stage);
  const k = item.card?.kind;
  if (!k) return { stage, kind: "" };
  const kind = kindRound(p, k, roundOf(item.history, k));
  return kindLabel(p, k) === stage || !stage ? { stage: kind, kind: "" } : { stage, kind };
}

/** An action id as words, for a decision whose button the payload no longer lists. */
export const humanize = (a?: string) => {
  const t = String(a || "").replace(/_/g, " ").trim();
  return t ? t[0].toUpperCase() + t.slice(1) : "";
};

/** What a decision did, in the card's own button words when it still lists them. */
export function did(d: Decision | undefined, actions: CardAction[] = []) {
  if (!d?.action) return "";
  const b = actions.find((x) => x.action === d.action && !x.choice) || actions.find((x) => x.action === d.action);
  const label = d.label || (b && !b.choice ? b.label : humanize(d.action));
  return d.choice ? `${label}: ${d.choice}` : label;
}

/** The item's title, or its key when it has none. */
export const titleOf = (it: Item) => String(it.title || "").trim() || it.key;

/** "widgets#17", "#17", the desk's own word (ref) or the key: how a row names its item. */
export function refOf(it: Item) {
  if (it.ref) return it.ref;
  if (it.num === undefined || it.num === null || it.num === "") return it.key;
  const r = repoName(it.repo);
  return `${r}#${it.num}`;
}

// ---- groups --------------------------------------------------------------------------------

export type GroupName = "need" | "wait" | "done";
export const GROUPS: { name: GroupName; label: string }[] = [
  { name: "need", label: "Needs you" },
  { name: "wait", label: "In progress" },
  { name: "done", label: "Done" },
];
export const DEFAULT_FOLDS: Partial<Record<GroupName, boolean>> = { done: true };

export const NEED_STATES = ["open", "failed"];
export const ENDED = ["done", "dropped"];
export const BUSY = ["decided", "working"];
export const SET_ASIDE = "set_aside";

export function groupOf(it: Item): GroupName {
  if (it.group === "need" || it.group === "wait" || it.group === "done") return it.group;
  const st = it.state || "open";
  if (NEED_STATES.includes(st)) return "need";
  if (ENDED.includes(st)) return "done";
  return "wait";
}

/** One row: an item, its group, and in In progress its subgroup (a stage id, or set_aside). A
 *  session at work with no card yet (run) and an item the orchestrator skipped (skip) get rows
 *  too, made into items here. */
export interface Entry {
  key: string;
  group: GroupName;
  sub?: string;
  item: Item;
  run?: DeskSession;
  skip?: Skip;
}

export const runKey = (x: DeskSession) => `run:${x.id}`;

/** Sessions at work whose item has no card on the list yet. */
export function runsOf(p: Payload | null): DeskSession[] {
  const live = new Set(arr(p?.items).filter((it) => !ENDED.includes(it.state || "open")).map((it) => it.key));
  return arr(p?.sessions).filter((x) => x && x.pending && !x.retired && !x.awaitingRemoval && !(x.key && live.has(x.key)));
}

const runItem = (x: DeskSession): Item => ({
  key: runKey(x),
  title: (x.item && !/^#\d+$/.test(x.item) ? x.item : "") || x.title || "Session",
  repo: x.repo,
  num: x.num,
  author: x.author,
  state: "active",
  session: x.id,
  note: `${x.since ? `Started ${clock(x.since)}. ` : ""}No card yet.`,
  chip: { label: "at work", tone: "warn", spin: true },
  status: { tone: "info", title: "At work", text: `${x.since ? `Started ${clock(x.since)}. ` : ""}No card yet.` },
});

const skipItem = (p: Payload | null, k: Skip): Item => ({
  key: k.key,
  title: `${p?.desk?.skips?.[k.kind] || humanize(k.kind)} not looked at`,
  repo: k.repo,
  num: k.num,
  url: k.kind === "issue" ? `https://github.com/${k.repo}/issues/${k.num}` : `https://github.com/${k.repo}/pull/${k.num}`,
  state: "done",
  note: k.reason || "",
  chip: { label: "not looked at", tone: "quiet" },
  status: { tone: "info", title: "Not looked at", text: k.reason || undefined },
});

/** In progress subgroups in the desk's stage order, then any stage it did not list, set aside last. */
export function subgroups(p: Payload | null): { id: string; label: string }[] {
  const wait = arr(p?.items).filter((it) => groupOf(it) === "wait");
  const used = new Set(wait.map((it) => (it.state === SET_ASIDE ? SET_ASIDE : it.stage || "")));
  const out = stagesOf(p).filter((s) => used.has(s.id));
  const known = new Set(out.map((s) => s.id));
  if (runsOf(p).length) used.add("");
  for (const id of used) if (id !== SET_ASIDE && !known.has(id)) out.push({ id, label: id || "" });
  if (used.has(SET_ASIDE)) out.push({ id: SET_ASIDE, label: "Set aside" });
  return out;
}

/** Every row in list order (the payload's, which is the orchestrator's); with `folded`, only
 *  the rows of open groups. */
export function entries(p: Payload | null, folded?: Partial<Record<GroupName, boolean>>): Entry[] {
  const items = arr(p?.items).filter((it) => it && it.key);
  const out: Entry[] = [];
  for (const { name } of GROUPS) {
    if (folded?.[name]) continue;
    const mine = items.filter((it) => groupOf(it) === name);
    if (name === "done") {
      out.push(...mine.map((item) => ({ key: item.key, group: name, item })));
      for (const k of arr(p?.skips)) if (k && k.key) out.push({ key: k.key, group: name, item: skipItem(p, k), skip: k });
      continue;
    }
    if (name !== "wait") {
      out.push(...mine.map((item) => ({ key: item.key, group: name, item })));
      continue;
    }
    for (const x of runsOf(p)) out.push({ key: runKey(x), group: name, sub: "", item: runItem(x), run: x });
    for (const sg of subgroups(p)) {
      for (const item of mine) {
        const sub = item.state === SET_ASIDE ? SET_ASIDE : item.stage || "";
        if (sub === sg.id) out.push({ key: item.key, group: name, sub, item });
      }
    }
  }
  return out;
}

export interface Groups {
  need: Item[];
  wait: Item[];
  done: Item[];
}

export function groups(p: Payload | null): Groups {
  const e = entries(p);
  const of = (g: GroupName) => e.filter((x) => x.group === g).map((x) => x.item);
  return { need: of("need"), wait: of("wait"), done: of("done") };
}

export interface Sel {
  key: string;
  idx: number;
  entry: Entry | null;
}

/** The shown row. An item picked from Needs you is the queue's: once it leaves Needs you (a
 *  decision moves it on), the item at the same position there is shown. One picked from another
 *  group stays shown wherever it moves. With nothing picked, the first that needs you; with
 *  nothing that needs you, the home. */
export function resolveSel(list: Entry[], cur: string, idx: number, fromNeed = true): Sel {
  const home = { key: HOME, idx: 0, entry: null };
  if (cur === HOME) return home;
  const need = list.filter((e) => e.group === "need");
  const e = cur ? list.find((x) => sameKey(x.key, cur)) : undefined;
  if (e && (!fromNeed || e.group === "need"))
    return { key: e.key, idx: e.group === "need" ? need.indexOf(e) : idx, entry: e };
  if (need.length) {
    const i = Math.max(0, Math.min(need.length - 1, cur ? idx : 0));
    return { key: need[i].key, idx: i, entry: need[i] };
  }
  return home;
}

// ---- a card's buttons --------------------------------------------------------------------------

export type Intent = Tone;

/** A button's id: its action, and its choice or variant when it has one. */
export const btnId = (b: { action: string; choice?: string; variant?: string }) =>
  b.choice ? `${b.action}:${b.choice}` : b.variant ? `${b.action}~${b.variant}` : b.action;

/** The recommended button: the rec action (for a choice action, the button of the picked
 *  choice), filled and first. null when the card recommends none it offers. */
export function primaryOf(it: Item | null): CardAction | null {
  // a card offers buttons only in the states its desk offers them in; queued and ended ones none
  if (!it || ENDED.includes(it.state || "open") || BUSY.includes(it.state || "open")) return null;
  const acts = arr(it.card?.actions);
  const rec = it.rec;
  if (!rec) return null;
  const same = acts.filter((a) => a.action === rec && !a.variant);
  if (!same.length) return null;
  const picked = arr(it.card?.choices).find((c) => c.pick);
  return same.find((a) => a.choice && a.choice === picked?.id) || same[0];
}

/** The card's buttons, the recommended one first. */
export function ordered(it: Item | null): CardAction[] {
  const acts = arr(it?.card?.actions);
  const p = primaryOf(it);
  return p ? [p, ...acts.filter((a) => a !== p)] : acts;
}

/** Which version of the card the click came from: the worker refuses it if the card changed. */
export const seenOf = (it: Item) => ({ updatedAt: it.updatedAt || "", head7: it.head7 || "" });

/** The ticked rows: what the maintainer set, else the card's own `on`. */
export function tickedOf(it: Item, ticks: Record<string, string[]>): string[] {
  const all = arr(it.card?.ticks);
  const set = ticks[it.key];
  return all.filter((t) => (set ? set.includes(t.id) : !!t.on)).map((t) => t.id);
}

/** "a", "a and b", "a, b and c". */
export const names = (l: string[]) => (l.length < 2 ? l.join("") : `${l.slice(0, -1).join(", ")} and ${l[l.length - 1]}`);

/** A button as the ticks stand: its label filled in ("Approve and dismiss bob's review"), and
 *  whether it shows and acts. */
export function tickedButton(it: Item, b: CardAction, ticks: Record<string, string[]>): { label: string; show: boolean; ok: boolean } {
  if (!b.ticks) return { label: b.label, show: true, ok: true };
  const on = tickedOf(it, ticks);
  const all = arr(it.card?.ticks);
  const nm = on.map((id) => all.find((t) => t.id === id)?.name || id);
  const fill = (t: string) =>
    t.replace(/\{label\}/g, b.label).replace(/\{names\}/g, names(nm)).replace(/\{n\}/g, String(on.length)).replace(/\{s\}/g, on.length === 1 ? "" : "s");
  const w = b.ticked || {};
  if (!on.length) {
    if (w.hide) return { label: b.label, show: false, ok: false };
    return { label: w.none ? fill(w.none) : b.label, show: true, ok: b.ticks !== "required" };
  }
  return { label: w.some ? fill(w.some) : b.label, show: true, ok: true };
}

export const CUT_MSG = "The card was cut to fit the page; open the session to read it.";

/** The `decide` params for a button, or the message to show instead. */
export function decideParams(
  it: Item,
  b: CardAction,
  note: string,
  ticks: Record<string, string[]>,
  switches: Record<string, boolean>,
): { params: Record<string, unknown> } | { msg: string; note?: true } {
  note = note.trim();
  if (it.cut || it.card?.cut) return { msg: CUT_MSG };
  if (b.note === "required" && !note) return { msg: "Write your note first.", note: true };
  if (b.switch && !switches[b.action]) return { msg: "Turn the switch on first." };
  const params: Record<string, unknown> = {
    key: it.key,
    action: b.action,
    reason: b.note === "none" ? "" : note,
    seen: seenOf(it),
  };
  if (b.ticks === "required" && !tickedOf(it, ticks).length) return { msg: "Tick one first." };
  if (b.choice) params.choice = b.choice;
  if (b.variant) params.variant = b.variant;
  if (arr(it.card?.ticks).length) params.ticks = tickedOf(it, ticks);
  if (b.switch) params.switches = { [b.action]: true };
  return { params };
}

/** Undo and Bring back: no note, no card fields. */
export const UNDO = "undo";
export const BRING_BACK = "bring_back";

// ---- UI state ----------------------------------------------------------------------------

export interface Busy {
  state?: string;
  updatedAt?: string;
  at: number;
  /** the button pressed (btnId): it spins while the others wait */
  action?: string;
  /** pressed before the full card was here: ignored; its button says the card is loading */
  loading?: boolean;
}

export interface DeskState {
  /** the Desks index: which desks there are, which are on, the combined Home */
  index: DeskIndex | null;
  /** every desk's latest entry, by desk id */
  bodies: Record<string, Payload>;
  /** the desk shown: "" is the Desks Home */
  desk: string;
  /** the other desks' page state (selection, notes, folds), kept while another is shown */
  stash: Record<string, DeskUi>;
  /** the chooser, opened from Home while some desk is on */
  choosing: boolean;
  /** the current desk's payload */
  payload: Payload | null;
  ctx: import("./types").Context;
  err: string;
  connected: boolean;
  lastRev: number;
  busy: Record<string, Busy>;
  msgs: Record<string, string>;
  notes: Record<string, string>;
  /** ticked rows per item */
  ticks: Record<string, string[]>;
  /** switches turned on per item, by action */
  switches: Record<string, Record<string, boolean>>;
  /** folds opened on a card: `<key>:<fold>` */
  open: Record<string, boolean>;
  cur: string;
  idx: number;
  fromNeed: boolean;
  folded: Partial<Record<GroupName, boolean>>;
  /** below 720px the list and the card are two views */
  view: "list" | "card";
  page: "desk" | "instructions";
  /** full items from earlier pushes, oldest first (fullOf uses them only while current) */
  cache: Item[];
  /** an item the selection moved to on its own, and when */
  armed?: { key: string; at: number };
}

export const initialState: DeskState = {
  index: null,
  bodies: {},
  desk: "",
  stash: {},
  choosing: false,
  payload: null,
  ctx: { readOnly: false, cityhall: false, pluginId: null, link: null },
  err: "",
  connected: false,
  lastRev: -1,
  busy: {},
  msgs: {},
  notes: {},
  ticks: {},
  switches: {},
  open: {},
  cur: "",
  idx: 0,
  fromNeed: true,
  folded: DEFAULT_FOLDS,
  view: "list",
  page: "desk",
  cache: [],
};

/** The page state that belongs to one desk, kept aside while another desk is shown. */
const DESK_UI = ["lastRev", "busy", "msgs", "notes", "ticks", "switches", "open", "cur", "idx", "fromNeed", "folded", "view", "page", "cache", "armed"] as const;
export type DeskUi = Partial<Pick<DeskState, (typeof DESK_UI)[number]>>;

function uiOf(s: DeskState): DeskUi {
  const o: Record<string, unknown> = {};
  for (const k of DESK_UI) o[k] = s[k];
  return o as DeskUi;
}

const freshUi = (): DeskUi => {
  const o: Record<string, unknown> = {};
  for (const k of DESK_UI) o[k] = initialState[k];
  return o as DeskUi;
};

/** Show desk `id` ("" for the Desks Home): this desk's page state goes aside, the other's
 *  comes back, and its latest entry becomes the payload. */
function toDesk(s: DeskState, id: string, now: number): DeskState {
  if (id === s.desk) return s;
  const stash = s.desk ? { ...s.stash, [s.desk]: uiOf(s) } : s.stash;
  const back = stash[id] || freshUi();
  const x: DeskState = { ...s, ...freshUi(), ...back, stash, desk: id, payload: null, choosing: false };
  const body = id && deskRow(s.index, id)?.on !== false ? s.bodies[id] : undefined;
  return body ? reducer(x, { type: "payload", payload: body, err: "", now }) : x;
}

/** A deep link: on a desk's page it names an item of that desk; on the Desks page it names
 *  the desk too ("build.w12"). */
function linkTo(s: DeskState, link: string | null | undefined, now: number): DeskState {
  if (!link) return s;
  if (!s.desk) {
    const at = splitLink(String(link));
    if (!at) return s;
    return jump(toDesk(s, at.desk, now), at.key);
  }
  return jump(s, link);
}

/** How long an item that slid into place after a decision keeps its buttons inert. */
export const ARM_MS = 900;
export const CACHE_MAX = 8;

const summaryOf = (p: Payload | null, key: string) => arr(p?.items).find((c) => c.key === key);

/** The full item for key: the focused one, one the worker sent along, or one from an earlier
 *  push while it has not changed since (its updatedAt and state match the summary). */
export function fullOf(s: DeskState, key: string): Item | null {
  const p = s.payload;
  if (!p) return null;
  if (p.focus?.key === key) return p.focus;
  const sum = summaryOf(p, key);
  const fresh = (c?: Item | null) => (c && sum && c.updatedAt === sum.updatedAt && c.state === sum.state ? c : null);
  return fresh(p.details?.[key]) || fresh(s.cache.find((c) => c.key === key));
}

function remember(cache: Item[], p: Payload): Item[] {
  const got = [...Object.values(p.details || {}), ...(p.focus ? [p.focus] : [])].filter(
    (c) => c && c.key && !c.cut && !c.card?.cut,
  );
  if (!got.length) return cache;
  const keys = new Set(got.map((c) => c.key));
  return [...cache.filter((c) => !keys.has(c.key)), ...got].slice(-CACHE_MAX);
}

export type Action =
  | { type: "connected" }
  | { type: "uistate"; index: DeskIndex | null; bodies: Record<string, Payload>; err: string; now: number }
  | { type: "desk"; desk: string; key?: string; now?: number }
  | { type: "choosing"; open: boolean }
  | { type: "context"; ctx: Partial<import("./types").Context> }
  | { type: "link"; link: string | null }
  | { type: "payload"; payload: Payload | null; err: string; now: number }
  | { type: "error"; err: string }
  | { type: "go"; to: "prev" | "next" }
  | { type: "select"; key: string; view?: boolean }
  | { type: "fold"; group: GroupName; folded: boolean }
  | { type: "view"; view: "list" | "card" }
  | { type: "page"; page: "desk" | "instructions" }
  | { type: "note"; key: string; text: string }
  | { type: "tick"; key: string; value: string[] }
  | { type: "switch"; key: string; action: string; on: boolean }
  | { type: "toggle"; key: string; open: boolean }
  | { type: "msg"; key: string; text: string | null }
  | { type: "busy"; key: string; busy: Busy | null }
  | { type: "sent"; key: string; action: string };

const without = <T>(o: Record<string, T>, ...keys: string[]) => {
  const x = { ...o };
  for (const k of keys) delete x[k];
  return x;
};

/** Show one row: its group opens, and the queue position follows a Needs you pick. */
function pick(s: DeskState, key: string): DeskState {
  const e = entries(s.payload).find((x) => sameKey(x.key, key));
  if (!e) return { ...s, cur: key, fromNeed: false };
  key = e.key;
  const need = groups(s.payload).need;
  const fromNeed = e.group === "need";
  return {
    ...s,
    cur: key,
    fromNeed,
    idx: fromNeed ? need.findIndex((c) => c.key === key) : s.idx,
    folded: s.folded[e.group] ? { ...s.folded, [e.group]: false } : s.folded,
  };
}

function jump(s: DeskState, link: string | null | undefined): DeskState {
  if (!link) return s;
  if (link === INSTRUCTIONS) return { ...s, page: "instructions" };
  return { ...pick(s, keyOfLink(String(link))), view: "card", page: "desk" };
}

export const selOf = (s: DeskState) => resolveSel(entries(s.payload), s.cur, s.idx, s.fromNeed);

export function reducer(s: DeskState, a: Action): DeskState {
  switch (a.type) {
    case "connected":
      return { ...s, connected: true };
    case "context": {
      let x = { ...s, ctx: { ...s.ctx, ...a.ctx } };
      // opened as a desk's own page entry: that desk; as the Desks page: its Home
      const pid = a.ctx.pageId;
      if (pid && pid !== PAGE && pid !== s.ctx.pageId) x = toDesk(x, pid, Date.now());
      return "link" in a.ctx ? linkTo(x, a.ctx.link, Date.now()) : x;
    }
    case "link":
      return linkTo(s, a.link, Date.now());
    case "uistate": {
      let x: DeskState = { ...s, index: a.index ?? s.index, bodies: a.bodies, err: a.err };
      // a desk the index does not list (or no longer has on): back to the Desks Home
      if (x.desk && a.index && !deskRow(a.index, x.desk)) x = toDesk(x, "", a.now);
      const row = x.desk ? deskRow(x.index, x.desk) : null;
      const body = row?.on ? a.bodies[x.desk] : undefined;
      if (body) return reducer(x, { type: "payload", payload: body, err: a.err, now: a.now });
      return row && !row.on ? { ...x, payload: null } : x;
    }
    case "desk": {
      const x = toDesk(s, a.desk, a.now ?? Date.now());
      return a.key ? { ...pick(x, a.key), view: "card", page: "desk" } : x;
    }
    case "choosing":
      return s.choosing === a.open ? s : { ...s, choosing: a.open };
    case "error":
      return { ...s, err: a.err };
    case "payload": {
      if (!a.payload) return { ...s, err: a.err };
      const p = a.payload;
      const rev = p.ctx?.rev || 0;
      // the saved folds: on the first payload, and when they change on the worker
      const saved = JSON.stringify(p.ctx?.folds || {});
      if (!s.payload || saved !== JSON.stringify(s.payload.ctx?.folds || {}))
        s = { ...s, folded: { ...DEFAULT_FOLDS, ...(p.ctx?.folds as Partial<Record<GroupName, boolean>>) } };
      let { busy, lastRev } = s;
      if (rev !== lastRev) {
        lastRev = rev;
        busy = { ...busy };
        // a message the worker wrote since the last revision (a refusal) answers the click too
        const said = (k: string) => (p.ctx?.msgAt?.[k] ?? 0) !== (s.payload?.ctx?.msgAt?.[k] ?? 0);
        for (const [k, b] of Object.entries(busy)) {
          const old = a.now - b.at > 15000;
          if (k === "retry") {
            if (said(k) || old || p.orch?.status !== "blocked") delete busy[k];
          } else if (k === "pause") {
            if (said(k) || old || (b.state !== undefined && String(!!p.ctx?.paused) === b.state)) delete busy[k];
          } else if (k === "intake") {
            if (said(k) || old) delete busy[k];
          } else {
            const c = summaryOf(p, k);
            if (!c || c.state !== b.state || c.updatedAt !== b.updatedAt || said(k) || old) delete busy[k];
          }
        }
      }
      let x: DeskState = { ...s, payload: p, err: a.err, busy, lastRev, cache: remember(s.cache, p) };
      // a deep link that arrived before its item: show it once it is here
      if (x.cur && !s.payload && entries(p).some((e) => e.key === x.cur)) x = pick(x, x.cur);
      const sel = selOf(x);
      if (s.payload && s.cur && sel.key && sel.key !== s.cur) x = { ...x, armed: { key: sel.key, at: a.now } };
      return { ...x, cur: sel.key, idx: sel.idx, fromNeed: sel.entry ? sel.entry.group === "need" || x.fromNeed : x.fromNeed };
    }
    case "go": {
      const list = entries(s.payload, s.folded);
      if (!list.length) return s;
      const at = list.findIndex((e) => e.key === selOf(s).key);
      const i = Math.max(0, Math.min(list.length - 1, at < 0 ? 0 : at + (a.to === "prev" ? -1 : 1)));
      return list[i].key === s.cur ? s : pick(s, list[i].key);
    }
    case "select":
      return { ...pick(s, a.key), view: a.view ? "card" : s.view };
    case "fold":
      return { ...s, folded: { ...s.folded, [a.group]: a.folded } };
    case "view":
      return s.view === a.view ? s : { ...s, view: a.view };
    case "page":
      return s.page === a.page ? s : { ...s, page: a.page };
    case "note":
      return { ...s, notes: { ...s.notes, [a.key]: a.text } };
    case "tick":
      return { ...s, ticks: { ...s.ticks, [a.key]: a.value } };
    case "switch":
      return { ...s, switches: { ...s.switches, [a.key]: { ...(s.switches[a.key] || {}), [a.action]: a.on } } };
    case "toggle":
      return { ...s, open: a.open ? { ...s.open, [a.key]: true } : without(s.open, a.key) };
    case "msg":
      return { ...s, msgs: a.text === null ? without(s.msgs, a.key) : { ...s.msgs, [a.key]: a.text } };
    case "busy":
      return { ...s, busy: a.busy ? { ...s.busy, [a.key]: a.busy } : without(s.busy, a.key) };
    case "sent":
      // a decision takes the note, ticks and switches with it; Undo and Bring back keep them
      return a.action === UNDO || a.action === BRING_BACK
        ? s
        : { ...s, notes: without(s.notes, a.key), ticks: without(s.ticks, a.key), switches: without(s.switches, a.key) };
  }
}

// ---- words about the desk ----------------------------------------------------------------

export function readingLine(r: { repos: number; done: number; requests: number; since: string }) {
  const rs = `${n(r.repos, "repo")}${r.done && r.done < r.repos ? ` (${r.done} read)` : ""}`;
  return `Reading GitHub · ${rs} · ${n(r.requests, "request")}, started ${age(r.since)} ago`;
}

/** A card body's characters shown before its "more" fold. */
export const BODY_SHOWN = 600;

/** [shown, rest]: text cut at the last line break before n; rest is "" when it all fits. */
export function cutAtLine(text: string, max: number): [string, string] {
  if (text.length <= max) return [text, ""];
  const head = text.slice(0, max);
  const at = head.lastIndexOf("\n");
  const cut = at > 0 ? at : max;
  return [text.slice(0, cut).trimEnd(), text.slice(cut).trimStart()];
}

export interface CardStatus {
  tone: "err" | "warn" | "info";
  title: string;
  text?: string;
}

/** An item's state, and its result or refusal verbatim. null for an open card with none. */
export function cardStatus(it: Item, actions: CardAction[] = []): CardStatus | null {
  // a desk that words its states itself sends the line (or none)
  if (it.status !== undefined || it.group) return it.status ? { ...it.status } : null;
  const st = it.state || "open";
  const result = it.result || undefined;
  const d = did(it.decision, actions);
  if (st === "decided") return { tone: "info", title: d ? `Queued: ${d}` : "Queued", text: it.decision?.note };
  if (st === "working") return { tone: "info", title: d ? `Working: ${d}` : "Working", text: result };
  if (st === "failed") return { tone: "err", title: d ? `Failed: ${d}` : "Failed", text: result };
  if (st === "done") return { tone: "info", title: "Done", text: result };
  if (st === "dropped") return { tone: "info", title: "Dropped", text: result };
  if (st === "set_aside") return { tone: "info", title: "Set aside", text: result };
  if (st === "active") return { tone: "info", title: "No card now", text: result };
  if (result) return { tone: "info", title: "Last result", text: result };
  return null;
}

export interface DeskStatus {
  tone: "ok" | "warn" | "err" | "busy" | "none";
  label: string;
  sub: string;
}

export function deskStatus(p: Payload | null): DeskStatus {
  if (!p) return { tone: "none", label: "Connecting", sub: "" };
  const o = p.orch || {};
  const paused = p.ctx?.paused;
  if (o.status === "blocked") return { tone: "err", label: "Stopped", sub: "needs Retry" };
  if (paused) return { tone: "warn", label: "Paused", sub: `since ${clock(paused)}` };
  if (o.status === "no_projects") return { tone: "warn", label: "No projects", sub: "nothing to watch" };
  if (o.status === "unavailable") return { tone: "err", label: "Orchestrator unavailable", sub: "retrying" };
  if (o.status === "waiting") return { tone: "warn", label: "Orchestrator waits", sub: "open its session" };
  const r = p.status?.reading;
  if (r)
    return {
      tone: "busy",
      label: "Reading GitHub",
      sub: r.repos > 1 ? `${Math.min(r.done + 1, r.repos)} of ${r.repos} repos` : n(r.requests, "request"),
    };
  const q = p.status?.github;
  if (q) return { tone: "warn", label: q.state === "low" ? "GitHub quota low" : "GitHub quota used up", sub: `next read ${clock(q.resetAt)}` };
  if (o.status === "starting") return { tone: "busy", label: "Starting", sub: "the orchestrator" };
  if (o.status === "thinking") return { tone: "busy", label: "Orchestrator thinking", sub: o.queued ? "more queued" : "" };
  const last = [o.at, p.status?.lastPass].filter(Boolean).sort().pop();
  return { tone: "ok", label: "Idle", sub: last ? `since ${clock(last)}` : "" };
}

/** "Changed Dec 10, 2:05 PM by the orchestrator: Only widgets." */
export function lastChange(v: RulesVersion | undefined, custom: boolean | undefined) {
  if (!v) return custom ? "Changed before the desk kept a history." : "No instructions yet.";
  const who = v.by === "orchestrator" ? "the orchestrator" : "you";
  const why = v.why || (v.kind === "reset" ? "Reset to defaults" : v.kind === "edit" ? "Edited by hand" : "");
  return `Changed ${when(v.at)} by ${who}${why ? `: ${why.replace(/\.$/, "")}` : ""}.`;
}

export interface HomeData {
  need: Item[];
  /** decided or working: the orchestrator's now */
  busy: Item[];
  /** no card now, by stage */
  stages: { id: string; label: string; items: Item[] }[];
  aside: Item[];
  done: Item[];
  title: string;
  line: string;
}

export function homeOf(p: Payload | null): HomeData {
  const g = groups(p);
  const busy = g.wait.filter((it) => BUSY.includes(it.state || ""));
  const aside = g.wait.filter((it) => it.state === SET_ASIDE);
  const rest = g.wait.filter((it) => !busy.includes(it) && !aside.includes(it));
  const stages = subgroups(p)
    .filter((sg) => sg.id !== SET_ASIDE)
    .map((sg) => ({ ...sg, items: rest.filter((it) => (it.stage || "") === sg.id) }))
    .filter((sg) => sg.items.length);
  const parts = [
    busy.length ? `${busy.length} with the orchestrator` : "",
    rest.length ? `${rest.length} in progress` : "",
    aside.length ? `${aside.length} set aside` : "",
  ].filter(Boolean);
  const line = parts.length ? parts.join(", ").replace(/^./, (x) => x.toUpperCase()) + "." : "Nothing in progress.";
  return {
    need: g.need,
    busy,
    stages,
    aside,
    done: g.done.slice(0, 5),
    title: g.need.length ? `${n(g.need.length, "card")} need${g.need.length === 1 ? "s" : ""} you.` : "Nothing needs you.",
    line,
  };
}

/** "GitHub read at 14:05; the next read is at 14:20." */
export function readLine(p: Payload | null) {
  const st = p?.status;
  if (st?.reading) return "Reading GitHub now.";
  const last = st?.lastPass ? `GitHub read at ${clock(st.lastPass)}` : "GitHub not read yet";
  if (p?.ctx?.paused) return `${last}; no reads while paused.`;
  return st?.nextPass ? `${last}; the next read is at ${clock(st.nextPass)}.` : `${last}.`;
}

/** The worker's message for a key (a refusal), or the page's own. */
export const msgOf = (s: { msgs: Record<string, string>; payload: Payload | null }, key: string) =>
  s.msgs[key] || (s.payload?.ctx as PayloadCtx | undefined)?.msgs?.[key] || "";

// ---- media ---------------------------------------------------------------------------------

/** The focused item's media: only while the payload's media names that item. */
export const mediaOf = (p: Payload | null, key: string): MediaItem[] =>
  p?.media?.key === key ? arr(p.media.items).filter((m) => m && m.kind) : [];

/** Shown only as data: images: the frame's CSP blocks every other source. */
export const shownImage = (m: MediaItem) => m.kind === "image" && /^data:image\//.test(m.src || "");
export const posterOf = (m: MediaItem) => (m.kind === "video" && /^data:image\//.test(m.poster || "") ? m.poster! : "");

/** A media item's name: its file name, else the link's, else its kind. */
export function mediaName(m: MediaItem) {
  if (m.name?.trim()) return m.name.trim();
  const raw = String(m.link || "").split(/[?#]/)[0].split("/").pop() || "";
  let last = raw;
  try {
    last = decodeURIComponent(raw);
  } catch {
    // a malformed escape: the raw segment reads well enough
  }
  if (/\.[a-z0-9]{2,5}$/i.test(last)) return last;
  return m.kind === "video" ? "Video" : m.kind === "image" ? "Image" : "File";
}
