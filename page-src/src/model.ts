// Pure desk logic: grouping, selection, tick defaults, decide params and the UI state reducer.
import type { Card, CiItem, Context, Decision, MediaItem, Payload, RulesVersion, Skip, StaleBlock } from "./types";

export const PAGE = "desk";

export const LABEL: Record<string, string> = {
  approve: "Approve",
  approve_over: "Approve",
  request_changes: "Request changes",
  comment: "Comment",
  post_decline: "Post the decline",
  dismiss_stale: "Dismiss the stale review",
  issue_reply: "Post reply",
  issue_ready: "Post reply, mark ready for an agent",
  issue_close: "Post reply, close as not planned",
  merge: "Merge",
  approve_queue: "Approve and queue",
  merge_admin: "Admin merge",
  stale_nudge: "Post nudge",
  stale_close: "Post note and close the PR",
  ci_approve: "Approve CI runs",
  send_back: "Send back with note",
  set_aside: "Set aside",
  bring_back: "Bring back",
  review_again: "Review again",
  undo: "Undo",
};

/** "Rewrite as change request": Send back's other verdicts for a pull request review. */
export const AS: Record<string, string> = {
  approve: "approval",
  request_changes: "change request",
  comment: "comment",
  decline: "decline",
};

/** The decisions: each queues the card as shown, at the head shown, for the orchestrator to carry
 *  out through the desk's guarded commands; nothing reaches GitHub from the click. */
export const POSTS = [
  "approve", "approve_over", "request_changes", "comment", "dismiss_stale", "post_decline", "merge", "ci_approve",
  "issue_reply", "issue_ready", "issue_close", "stale_nudge", "stale_close", "approve_queue", "merge_admin",
];

export const arr = <T>(v: T[] | null | undefined): T[] => (Array.isArray(v) ? v : []);

export const isCi = (c: Card) => c.kind === "ci";
export const tag = (c: { kind?: string }) =>
  c.kind === "issue" ? "Issue " : c.kind === "merge" ? "Merge " : c.kind === "stale" ? "Stale " : "";
export const jumpLabel = (c: Card) => (isCi(c) ? "Fork CI" : `${tag(c)}#${c.num}`);

/** The repository's name without its owner: `widgets` for `acme/widgets`. */
export const repoName = (repo?: string) => String(repo || "").split("/").pop() || "";

/** The watched repositories; the page names a card's repository only when there are several. */
export const repos = (p: Payload | null) => arr(p?.ctx?.repos);
export const multiRepo = (p: Payload | null) => repos(p).length > 1;

/** The deep link page value that opens the Instructions view. */
export const INSTRUCTIONS = "instructions";

/** A card key's deep link value: the host allows only [A-Za-z0-9._~-], and owner and repository
 *  names never hold "~", so "/" and "#" become "~" (review_desk/keys.py link_of). */
export const linkOf = (key: string) => key.replace("/", "~").replace("#", "~");

/** The card key a deep link names. A link from before keys named the repository ("17", "m40")
 *  opens the one card with that number, when there is one. */
export function keyOfLink(link: string, keys: string[] = []): string {
  const p = link.split("~");
  if (p.length === 3) return `${p[0]}/${p[1]}#${p[2]}`;
  const m = keys.filter((k) => k.endsWith("#" + link));
  return m.length === 1 ? m[0] : link;
}

/** The page entry in a plugins.uiState body: this plugin's `page` slot for the desk. */
export function findEntry(v: unknown, pid: string | null, depth = 0): Payload | null {
  if (!v || depth > 4) return null;
  if (Array.isArray(v)) {
    for (const x of v) {
      const f = findEntry(x, pid, depth + 1);
      if (f) return f;
    }
    return null;
  }
  if (typeof v === "object") {
    const o = v as Record<string, unknown>;
    if (o.slot === "page" && o.id === PAGE && (!pid || o.plugin_id === pid) && o.payload) return o.payload as Payload;
    for (const x of Object.values(o)) {
      const f = findEntry(x, pid, depth + 1);
      if (f) return f;
    }
  }
  return null;
}

export const when = (iso?: string) => {
  const d = new Date(iso || "");
  return isNaN(d.getTime()) ? "" : d.toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
};

/** "14:05": the local clock time of an ISO time. */
export const clock = (iso?: string | null) => {
  const d = new Date(iso || "");
  return isNaN(d.getTime()) ? "" : d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
};

export const names = (l: string[]) => (l.length > 1 ? l.slice(0, -1).join(", ") + " and " + l[l.length - 1] : l[0] || "");

export function did(d: Decision = {}) {
  const l = arr(d.dismiss);
  if (d.action === "ci_approve") return "Approve CI runs for " + names(arr(d.picks).map((n) => "#" + n));
  if (d.action === "dismiss_stale") return "Dismiss the stale review" + (l.length > 1 ? "s" : "") + " from " + names(l);
  if (d.action === "send_back") return d.rewrite ? `Rewrite as ${AS[d.rewrite] || d.rewrite}` : "Send back";
  return (
    (LABEL[d.action || ""] || d.action || "") +
    (l.length ? ", and dismiss the stale review" + (l.length > 1 ? "s" : "") + " from " + names(l) : "")
  );
}

export interface Groups {
  need: Card[];
  wait: Card[];
  done: Card[];
}

export const BUSY = ["decided", "working", "with_reviewer"];

/** Where the orchestrator put a card (review_desk/state.py section_of). */
export const sectionOf = (c: Card) => (c.pinned ? "needs_you" : c.section || (c.headMoved ? "" : "needs_you"));

export type GroupName = keyof Groups;

/** Needs you: only cards whose next step is his click. In progress: what moves without him.
 *  Done and set aside: decided, parked, or with its review session closed. */
export function groupOf(c: Card): GroupName {
  const st = c.state || "open";
  if (st === "done" || st === "set_aside") return "done";
  if (st === "closed") return c.closed?.revive === "asked" ? "wait" : "done";
  if (BUSY.includes(st)) return "wait";
  const sec = sectionOf(c);
  if (sec === "set_aside") return "done";
  if (renewing(c) || sec === "waiting" || sec === "") return "wait";
  return "need";
}

const newest = (c: Card) => String(c.doneAt || c.setAsideAt || c.closed?.at || c.updatedAt || "");
/** In progress: his own follow-ups, then new reviews, then what waits on others. */
const waitRank = (c: Card) => (BUSY.includes(c.state || "") ? 0 : renewing(c) || c.headMoved || c.state === "closed" ? 1 : 2);

/** Cards by group. Needs you keeps the payload's order (the orchestrator's), with cards back from
 *  the reviewer first until opened. */
export function groups(p: Payload | null): Groups {
  const g: Groups = { need: [], wait: [], done: [] };
  for (const c of arr(p?.cards)) g[groupOf(c)].push(c);
  const fresh = (c: Card) => (c.back && !c.back.seen ? 0 : 1);
  g.need = g.need.map((c, i) => [c, i] as const).sort((a, b) => fresh(a[0]) - fresh(b[0]) || a[1] - b[1]).map(([c]) => c);
  g.wait = g.wait.map((c, i) => [c, i] as const).sort((a, b) => waitRank(a[0]) - waitRank(b[0]) || a[1] - b[1]).map(([c]) => c);
  g.done.sort((a, b) => newest(b).localeCompare(newest(a)));
  return g;
}

/** "3h", "2d": how long ago, for the orchestrator session's age. */
export function age(iso: string | null | undefined, now = Date.now()) {
  const t = new Date(iso || "").getTime();
  if (isNaN(t)) return "";
  const m = Math.max(0, Math.round((now - t) / 60000));
  return m < 60 ? `${m}m` : m < 48 * 60 ? `${Math.round(m / 60)}h` : `${Math.round(m / 1440)}d`;
}

/** The list's groups, in order. Done and set aside starts folded; a fold the maintainer sets is
 *  kept per desk (ctx.folds). */
export const GROUPS: { name: GroupName; label: string }[] = [
  { name: "need", label: "Needs you" },
  { name: "wait", label: "In progress" },
  { name: "done", label: "Done and set aside" },
];

/** A review session at work with no card yet: a row in In progress. */
export interface Run {
  id: string;
  num?: number;
  repo?: string;
  title: string;
  author: string;
  since?: string;
}

/** One row of the list: a card, a running review with no card yet (In progress), or an item the
 *  orchestrator skipped (Done and set aside). */
export interface Entry {
  key: string;
  group: GroupName;
  card?: Card;
  skip?: Skip;
  run?: Run;
}

export const DEFAULT_FOLDS: Partial<Record<GroupName, boolean>> = { done: true };

export const skipKey = (k: Skip) => `${k.repo ? k.repo + ":" : ""}${k.kind}:${k.num}`;

/** Running review sessions whose item has no live card. */
export function runsOf(p: Payload | null): Run[] {
  const live = new Set(arr(p?.cards).filter((c) => c.state !== "done").map((c) => c.key));
  return arr(p?.sessions)
    .filter((x) => x.role === "review" && x.state === "running" && !x.retired && !x.awaitingRemoval && !(x.card && live.has(x.card)))
    .map((x) => ({
      id: x.id,
      num: x.num,
      repo: x.repo,
      title: (x.item && !/^#\d+$/.test(x.item) ? x.item : "") || x.title || "Review",
      author: x.author || "",
      since: x.since,
    }));
}

export const runKey = (r: Run) => `run:${r.id}`;

/** Every row in list order; with `folded`, only the rows of open groups. */
export function entries(p: Payload | null, folded?: Partial<Record<GroupName, boolean>>): Entry[] {
  const g = groups(p);
  const out: Entry[] = [];
  for (const { name } of GROUPS) {
    if (folded?.[name]) continue;
    const cards = g[name].map((c): Entry => ({ key: c.key, group: name, card: c }));
    if (name === "wait") {
      const split = g.wait.findIndex((c) => waitRank(c) === 2);
      const runs = runsOf(p).map((r): Entry => ({ key: runKey(r), group: name, run: r }));
      cards.splice(split < 0 ? cards.length : split, 0, ...runs);
    }
    out.push(...cards);
    if (name === "done") for (const k of arr(p?.skips)) out.push({ key: skipKey(k), group: name, skip: k });
  }
  return out;
}

export interface Sel {
  key: string;
  idx: number;
  entry: Entry | null;
}

/** The desk home: what the right pane shows when no card is open. */
export const HOME = "home";

/** The shown row. A card picked from Needs you is the queue's: once it leaves Needs you (a
 *  decision moves it on), the card at the same position there is shown. A card picked from
 *  another group stays shown wherever it moves. With nothing picked, the first that needs you;
 *  with nothing that needs you, the home. */
export function resolveSel(list: Entry[], cur: string, idx: number, fromNeed = true): Sel {
  const home = { key: HOME, idx: 0, entry: null };
  if (cur === HOME) return home;
  const need = list.filter((e) => e.group === "need");
  const e = cur ? list.find((x) => x.key === cur) : undefined;
  if (e && (!fromNeed || e.group === "need"))
    return { key: e.key, idx: e.group === "need" ? need.indexOf(e) : idx, entry: e };
  if (need.length) {
    const i = Math.max(0, Math.min(need.length - 1, cur ? idx : 0));
    return { key: need[i].key, idx: i, entry: need[i] };
  }
  return home;
}

export const staleOf = (c: Card): StaleBlock[] => arr(c.stale).filter((s) => s && s.login);
export const ciItems = (c: Card): CiItem[] => arr(c.items).filter((i) => i && i.num);

/** Stale reviews ticked for dismissal; by default all of them when the recommendation dismisses. */
export function picked(c: Card, picks: Record<string, string[]>) {
  const all = staleOf(c).map((s) => String(s.login));
  const p = picks[c.key] ?? (c.dismissOnly || c.rec === "approve" || c.rec === "dismiss_stale" ? all : []);
  return all.filter((l) => p.includes(l));
}

/** Fork PRs ticked for a CI approval; by default every one that touches no risky path. */
export function ciPicked(c: Card, picks: Record<string, string[]>) {
  const all = ciItems(c).map((i) => String(i.num));
  const p = picks["ci:" + c.key] ?? ciItems(c).filter((i) => !i.risk).map((i) => String(i.num));
  return all.filter((n) => p.includes(n));
}

/** Actions that never carry the note: parking and Undo send nothing. A decision carries it: the
 *  orchestrator changes the text to do what it says. */
export const NO_REASON = ["set_aside", "bring_back", "undo"];

const h7 = (x: { head7?: string }) => x.head7 || "";

/** Which version of the card the click came from: the worker refuses the click if the card
 * changed since (a refresh replaced it, its head moved, its draft was redone), so what posts
 * is what was on the screen. */
export function seenOf(c: Card) {
  return {
    updatedAt: c.updatedAt || "",
    head7: h7(c),
    ...(c.kind === "ci" ? { heads: Object.fromEntries(ciItems(c).map((i) => [String(i.num), h7(i)])) } : {}),
  };
}

/** How long a card that slid into place after a decision (auto-advance) keeps its buttons
 * inert, so a second click meant for the card before never lands on it. */
export const ARM_MS = 900;

/** The review verdicts a pull request card posts; ticked stale reviews are dismissed with any. */
export const REVIEWS = ["approve", "approve_over", "request_changes", "comment"];

/** How a filled button is coloured, by what it does: "go" approves, merges or brings back (the
 *  theme's brand fill), "stop" asks for changes or closes (the error fill), "say" posts a comment
 *  or sends back (the accent fill). Each fill has its own text colour from the theme. */
export type Intent = "go" | "stop" | "say";
export interface Primary {
  action: string;
  tone: Intent;
}

const TONE: Record<string, Intent> = {
  review_again: "go",
  bring_back: "go",
  approve: "go",
  approve_over: "go",
  approve_queue: "go",
  dismiss_stale: "go",
  merge: "go",
  ci_approve: "go",
  request_changes: "stop",
  merge_admin: "stop",
  issue_close: "stop",
  stale_close: "stop",
};
const VERDICT: Record<string, string> = { APPROVE: "approve", REQUEST_CHANGES: "request_changes", COMMENT: "comment" };
/** "Read #58's workflow change before ticking it": the orchestrator wants a read first. */
const READ_FIRST = /\bread\b[^.]*\b(first|before)\b/i;

/** The verdict a pull request card's draft was written as: the one it was rewritten as, else the
 *  review's. Only it is a decide button; the others are Send back's rewrites. */
export const ownVerdict = (c: Card) => c.draftFor || VERDICT[c.verdict || ""] || "";

/** The card's decide buttons, the recommended first: each posts what the card shows. */
export function decideOf(c: Card): string[] {
  const rec = c.rec || "";
  const first = (l: string[]) => (l.includes(rec) ? [rec, ...l.filter((x) => x !== rec)] : l);
  if (c.kind === "ci") return ["ci_approve"];
  if (c.kind === "merge") {
    // Admin merge only when the orchestrator offers it with its reason; never in place of Merge
    const admin = arr(c.offer).includes("merge_admin") && !!c.admin?.why ? ["merge_admin"] : [];
    return first([...(c.ready === false ? [] : ["merge"]), ...admin]);
  }
  if (c.kind === "stale") return first(["stale_nudge", "stale_close"]);
  if (c.kind === "issue") return rec === "issue_skip" ? [] : first(["issue_reply", "issue_ready", "issue_close"]);
  if (c.noDraft) return [];
  if (c.dismissOnly) return ["dismiss_stale"];
  const own = ownVerdict(c);
  if (own === "decline") return ["post_decline"];
  if (!own) return [];
  if (own === "approve" && c.blocked) return ["approve_over"];
  // Approve and queue only when the orchestrator offers it; plain Approve stays first
  return own === "approve" && arr(c.offer).includes("approve_queue") ? ["approve", "approve_queue"] : [own];
}

/** Send back's "Rewrite as" verdicts: a pull request review's other verdicts, the review's
 *  recommendation first. */
export function rewritesOf(c: Card): string[] {
  if (c.kind !== "pr" || c.dismissOnly || c.noDraft) return [];
  const all = Object.keys(AS).filter((v) => v !== ownVerdict(c));
  return c.rec && all.includes(c.rec) ? [c.rec, ...all.filter((v) => v !== c.rec)] : all;
}

/** A card whose next step is a review session's: Send back and Review again. */
export const reviewed = (c: Card) => ["pr", "issue", "stale"].includes(String(c.kind));

/** Only Bring back acts on it: set aside, waiting on others, or closed with its session. */
export function parked(c: Card) {
  const st = c.state || "open";
  if (st === "set_aside" || st === "closed") return true;
  if (st !== "open" && st !== "failed") return false;
  const sec = sectionOf(c);
  return sec === "set_aside" || (sec === "waiting" && !unusable(c));
}

/** The card's primary (filled) button, or null when nothing is recommended to press. With a note
 *  typed, Send back: a decide button still works, and takes the note along as the orchestrator's
 *  instruction for the text. One rule for the desktop row, the phone bar's lead button and the
 *  Ctrl/Cmd+Enter shortcut. */
export function primaryOf(c: Card, note = ""): Primary | null {
  const st = c.state || "open";
  const p = (action: string): Primary => ({ action, tone: TONE[action] || "say" });
  if (parked(c)) return c.closed?.revive === "asked" ? null : p("bring_back");
  if (st !== "open" && st !== "failed") return null;
  if (reviewed(c) && unusable(c)) return newReviewDue(c) ? p("review_again") : null;
  if (note.trim() && reviewed(c)) return p("send_back");
  if (c.kind === "ci" && READ_FIRST.test(`${c.note || ""} ${c.recNote || ""}`)) return null;
  const a = decideOf(c)[0];
  return a ? p(a) : c.rec === "issue_skip" ? p("set_aside") : null;
}

/** The `decide` params for a click, or the message to show instead. */
export function decideParams(
  c: Card,
  a: string,
  note: string,
  picks: Record<string, string[]>,
  rewrite?: string,
): { params: Record<string, unknown> } | { msg: string } {
  note = note.trim();
  if (a === "send_back" && !note && !rewrite) return { msg: "Write your note to the reviewer first." };
  const dl = REVIEWS.includes(a) || a === "dismiss_stale" ? picked(c, picks) : [];
  if (a === "dismiss_stale" && !dl.length) return { msg: "Tick a review to dismiss first." };
  const cp = a === "ci_approve" ? ciPicked(c, picks) : [];
  if (a === "ci_approve" && !cp.length) return { msg: "Tick a pull request first." };
  const params: Record<string, unknown> = { key: c.key, action: a, reason: NO_REASON.includes(a) ? "" : note, seen: seenOf(c) };
  if (rewrite) params.rewrite = rewrite;
  if (dl.length) params.dismiss = dl;
  if (cp.length) params.picks = cp;
  return { params };
}

// ---- UI state ----------------------------------------------------------------------------

export interface Busy {
  state?: string;
  updatedAt?: string;
  at: number;
  /** the action that was pressed: its button spins while the others wait */
  action?: string;
  /** pressed before the full card was here: ignored (nothing posts unseen); the button says the
   *  card is loading until it is here (store.clearLoaded) */
  loading?: boolean;
}

export interface DeskState {
  payload: Payload | null;
  ctx: Context;
  err: string;
  connected: boolean;
  lastRev: number;
  busy: Record<string, Busy>;
  msgs: Record<string, string>;
  notes: Record<string, string>;
  picks: Record<string, string[]>;
  /** folds opened on a card: `<card key>:<fold>`; every fold starts closed */
  open: Record<string, boolean>;
  cur: string;
  idx: number;
  /** the shown card was picked from Needs you (see resolveSel) */
  fromNeed: boolean;
  folded: Partial<Record<GroupName, boolean>>;
  /** below 720px the list and the card are two views */
  view: "list" | "card";
  /** the desk, or the Instructions view in its place */
  page: "desk" | "instructions";
  /** Full cards from earlier pushes, oldest first (fullOf uses them only while current). */
  cache: Card[];
  /** A card the selection moved to on its own (a decision moved the last one on), and when. */
  armed?: { key: string; at: number };
}

export const initialState: DeskState = {
  payload: null,
  ctx: { readOnly: false, cityhall: false, pluginId: null, link: null },
  err: "",
  connected: false,
  lastRev: -1,
  busy: {},
  msgs: {},
  notes: {},
  picks: {},
  open: {},
  cur: "",
  idx: 0,
  fromNeed: true,
  folded: DEFAULT_FOLDS,
  view: "list",
  page: "desk",
  cache: [],
};

/** How many full cards the page keeps from earlier pushes. */
export const CACHE_MAX = 8;

/** The full card for key: the focused one, one the worker sent along, or one from an earlier
 * push, but only while the card has not changed since (its updatedAt matches the summary), so
 * the page never shows, and never lets you post, a draft older than the worker's. */
export function fullOf(s: DeskState, key: string): Card | null {
  const p = s.payload;
  if (!p) return null;
  if (p.focus?.key === key) return p.focus;
  const sum = arr(p.cards).find((c) => c.key === key);
  const fresh = (c?: Card | null) => (c && sum && c.updatedAt === sum.updatedAt && c.state === sum.state ? c : null);
  return fresh(p.details?.[key]) || fresh(s.cache.find((c) => c.key === key));
}

function remember(cache: Card[], p: Payload): Card[] {
  const got = [...Object.values(p.details || {}), ...(p.focus && !p.focus.bodyCut ? [p.focus] : [])].filter(
    (c) => c && c.key && !c.bodyCut,
  );
  if (!got.length) return cache;
  const keys = new Set(got.map((c) => c.key));
  return [...cache.filter((c) => !keys.has(c.key)), ...got].slice(-CACHE_MAX);
}

export type Action =
  | { type: "connected" }
  | { type: "context"; ctx: Partial<Context> }
  | { type: "link"; link: string | null }
  | { type: "payload"; payload: Payload | null; err: string; now: number }
  | { type: "error"; err: string }
  | { type: "go"; to: "prev" | "next" }
  | { type: "select"; key: string; view?: boolean }
  | { type: "fold"; group: GroupName; folded: boolean }
  | { type: "view"; view: "list" | "card" }
  | { type: "page"; page: "desk" | "instructions" }
  | { type: "note"; key: string; text: string }
  | { type: "pick"; key: string; value: string[] }
  | { type: "toggle"; key: string; open: boolean }
  | { type: "msg"; key: string; text: string | null }
  | { type: "busy"; key: string; busy: Busy | null }
  | { type: "sent"; key: string; action: string };

const without = <T>(o: Record<string, T>, ...keys: string[]) => {
  const n = { ...o };
  for (const k of keys) delete n[k];
  return n;
};

/** Show one row: its group opens, and the queue position follows a Needs you pick. */
function pick(s: DeskState, key: string): DeskState {
  const e = entries(s.payload).find((x) => x.key === key);
  if (!e) return { ...s, cur: key, fromNeed: false };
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
  const key = keyOfLink(String(link), entries(s.payload).map((e) => e.key));
  return { ...pick(s, key), view: "card", page: "desk" };
}

export const selOf = (s: DeskState) => resolveSel(entries(s.payload), s.cur, s.idx, s.fromNeed);

export function reducer(s: DeskState, a: Action): DeskState {
  switch (a.type) {
    case "connected":
      return { ...s, connected: true };
    case "context": {
      const n = { ...s, ctx: { ...s.ctx, ...a.ctx } };
      return "link" in a.ctx ? jump(n, a.ctx.link) : n;
    }
    case "link":
      return jump(s, a.link);
    case "error":
      return { ...s, err: a.err };
    case "payload": {
      if (!a.payload) return { ...s, err: a.err };
      const p = a.payload;
      const rev = p.ctx?.rev || 0;
      // the saved folds: on the first payload, and when they change on the worker (a click's own
      // change is on screen already)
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
          if (k === "retry") {
            if (said(k) || a.now - b.at > 15000 || p.orch?.status !== "blocked") delete busy[k];
            continue;
          }
          if (k === "pause") {
            if (said(k) || a.now - b.at > 15000 || (b.state !== undefined && String(!!p.ctx?.paused) === b.state)) delete busy[k];
            continue;
          }
          const c = arr(p.cards).find((x) => x.key === k);
          if (!c || c.state !== b.state || c.updatedAt !== b.updatedAt || said(k) || a.now - b.at > 15000) {
            delete busy[k];
          }
        }
      }
      let n: DeskState = { ...s, payload: p, err: a.err, busy, lastRev, cache: remember(s.cache, p) };
      // a deep link that arrived before its card: show it once it is here
      if (n.cur && !s.payload) {
        const keys = entries(p).map((e) => e.key);
        const k = keyOfLink(n.cur, keys);
        if (keys.includes(k)) n = pick(n, k);
      }
      // keep the shown card's key in step, as the selection moves when a card leaves
      const sel = selOf(n);
      if (s.payload && s.cur && sel.key && sel.key !== s.cur) n = { ...n, armed: { key: sel.key, at: a.now } };
      return { ...n, cur: sel.key, idx: sel.idx, fromNeed: sel.entry ? sel.entry.group === "need" || n.fromNeed : n.fromNeed };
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
    case "pick":
      return { ...s, picks: { ...s.picks, [a.key]: a.value } };
    case "toggle":
      return { ...s, open: a.open ? { ...s.open, [a.key]: true } : without(s.open, a.key) };
    case "msg":
      return { ...s, msgs: a.text === null ? without(s.msgs, a.key) : { ...s.msgs, [a.key]: a.text } };
    case "busy":
      return { ...s, busy: a.busy ? { ...s.busy, [a.key]: a.busy } : without(s.busy, a.key) };
    case "sent":
      return a.action === "set_aside" || a.action === "bring_back"
        ? s
        : { ...s, notes: without(s.notes, a.key), picks: without(s.picks, a.key, "ci:" + a.key) };
  }
}

/** "Reading GitHub · 2 repos · 245 requests": a read in progress, for the status details. */
export function readingLine(r: { repos: number; done: number; requests: number; since: string }) {
  const repos = `${r.repos} repo${r.repos === 1 ? "" : "s"}${r.done && r.done < r.repos ? ` (${r.done} read)` : ""}`;
  return `Reading GitHub · ${repos} · ${r.requests} request${r.requests === 1 ? "" : "s"}, started ${age(r.since)} ago`;
}

/** A card body's characters shown before its "more" fold (the orchestrator's limit). */
export const BODY_SHOWN = 600;

/** [shown, rest]: text cut at the last line break before n (at n when a line runs past it);
 *  rest is "" when it all fits. */
export function cutAtLine(text: string, n: number): [string, string] {
  if (text.length <= n) return [text, ""];
  const head = text.slice(0, n);
  const at = head.lastIndexOf("\n");
  const cut = at > 0 ? at : n;
  return [text.slice(0, cut).trimEnd(), text.slice(cut).trimStart()];
}

/** A card's title, or the kind of item when it has none (a card made before its facts were
 *  read was titled "#N"; the header shows the number already). */
export function titleOf(c: Card) {
  const t = String(c.title || "").trim();
  if (t && !/^#\d+$/.test(t)) return t;
  return c.kind === "issue" ? "Issue" : c.kind === "ci" ? "Fork CI" : "Pull request";
}

export type Level = "P1" | "P2" | "P3" | "";
/** "P1: text" findings as the review session wrote them, split into level and text. */
/** A new review is the way on, and none is running yet. */
export const newReviewDue = (c: Card) => c.again?.state !== "running";

const REVIEWED = ["pr", "issue", "stale"];
/** Its draft can't be posted: new commits (or a new comment), or none came back. */
export const unusable = (c: Card) =>
  REVIEWED.includes(String(c.kind)) && (!!c.headMoved || ((c.state || "open") === "failed" && !!c.noDraft));
/** A card with no usable draft whose new review is on its way: nothing for the maintainer to do. */
export const renewing = (c: Card) =>
  unusable(c) && ["open", "failed"].includes(c.state || "open") && (!newReviewDue(c) || c.again?.state === "asked");

/** What the desk is doing about a draft that can't be used, in one sentence. */
/** A card's state, and for a result, a refusal or the orchestrator's note the words verbatim:
 *  nothing code writes about the item. null for an open card with nothing to say beyond it. */
export interface CardStatus {
  tone: "err" | "warn" | "info";
  title: string;
  text?: string;
}

export function cardStatus(c: Card): CardStatus | null {
  const st = c.state || "open";
  const result = c.result || undefined;
  if (st === "closed") return { tone: "info", title: c.closed?.revive === "asked" ? "Bringing back" : "Session closed" };
  if (st === "decided") return { tone: "info", title: "Queued" };
  if (st === "working") return { tone: "info", title: "Working" };
  if (st === "with_reviewer") return { tone: "info", title: "With the reviewer" };
  if (st === "done") return { tone: "info", title: "Done", text: result };
  if (st === "set_aside") return { tone: "info", title: "Set aside" };
  if (c.headMoved && c.kind !== "merge" && c.kind !== "ci")
    return {
      tone: "warn",
      title: c.kind === "issue" ? "New comment since the draft" : "New commits since the draft",
      text: c.kind === "issue" ? result : c.movedTo ? `${c.head7 || "?"} → ${c.movedTo}` : undefined,
    };
  if (st === "failed") return { tone: "err", title: c.noDraft ? "No usable draft" : "Failed", text: result };
  const sec = sectionOf(c);
  if (sec === "set_aside") return { tone: "info", title: "Set aside", text: c.note || undefined };
  if (sec === "waiting") return { tone: "info", title: WAIT_LABEL[waitReason(c)], text: c.note || undefined };
  if (c.back) return { tone: "info", title: `Back from the reviewer: ${c.back.kind}` };
  return null;
}

/** The top bar's one-glance state: what the desk is doing now. */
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
      sub: r.repos > 1 ? `${Math.min(r.done + 1, r.repos)} of ${r.repos} repos` : `${r.requests} request${r.requests === 1 ? "" : "s"}`,
    };
  const q = p.status?.github;
  if (q) return { tone: "warn", label: q.state === "low" ? "GitHub quota low" : "GitHub quota used up", sub: `next read ${clock(q.resetAt)}` };
  if (o.status === "starting") return { tone: "busy", label: "Starting", sub: "the orchestrator" };
  if (o.status === "thinking") return { tone: "busy", label: "Orchestrator thinking", sub: o.queued ? "more queued" : "" };
  const last = [o.at, p.status?.lastPass].filter(Boolean).sort().pop();
  return { tone: "ok", label: "Idle", sub: last ? `since ${clock(last)}` : "" };
}

/** "Changed 2h ago by the orchestrator: Only widgets, as asked." */
export function lastChange(v: RulesVersion | undefined, custom: boolean | undefined) {
  if (!v) return custom ? "Changed before the desk kept a history." : "No instructions yet.";
  const who = v.by === "orchestrator" ? "the orchestrator" : "you";
  const why = v.why || (v.kind === "reset" ? "Reset to defaults" : v.kind === "edit" ? "Edited by hand" : "");
  return `Changed ${when(v.at)} by ${who}${why ? `: ${why.replace(/\.$/, "")}` : ""}.`;
}

export type WaitReason = "again" | "commits" | "author" | "ci" | "review" | "other";
export const WAIT_LABEL: Record<WaitReason, string> = {
  again: "Waiting for a new review",
  commits: "New commits since the draft",
  author: "Waiting on the author",
  ci: "Waiting on CI",
  review: "Waiting on other reviewers",
  other: "Waiting",
};

/** Why a waiting card waits, from its facts: the first that applies. */
export function waitReason(c: Card): WaitReason {
  if (renewing(c)) return "again";
  if (c.headMoved) return "commits";
  if (c.waitOn === "author") return "author";
  if (c.checks?.state === "pending" || c.checks?.state === "failing") return "ci";
  if (c.waitOn === "review") return "review";
  return "other";
}

export interface HomeData {
  need: Card[];
  /** review sessions at work with no card yet */
  running: Run[];
  /** cards being posted or with the reviewer */
  busy: Card[];
  waiting: { reason: WaitReason; label: string; cards: Card[] }[];
  decided: Card[];
  /** "Nothing needs you." or "2 cards need you." */
  title: string;
  /** "3 reviews running, 4 waiting on authors." */
  line: string;
}

const n = (k: number, one: string, many = one + "s") => `${k} ${k === 1 ? one : many}`;

export function homeOf(p: Payload | null): HomeData {
  const g = groups(p);
  const running = runsOf(p);
  const busy = g.wait.filter((c) => BUSY.includes(c.state || ""));
  const by = new Map<WaitReason, Card[]>();
  for (const c of g.wait.filter((c) => !BUSY.includes(c.state || "") && c.state !== "closed")) {
    const r = waitReason(c);
    by.set(r, [...(by.get(r) || []), c]);
  }
  const order: WaitReason[] = ["again", "commits", "author", "ci", "review", "other"];
  const waiting = order.filter((r) => by.has(r)).map((r) => ({ reason: r, label: WAIT_LABEL[r], cards: by.get(r)! }));
  const count = (r: WaitReason) => by.get(r)?.length || 0;
  const parts = [
    running.length ? `${n(running.length, "review")} running` : "",
    busy.length ? `${busy.length} being posted or with the reviewer` : "",
    count("again") ? `${count("again")} waiting for a new review` : "",
    count("author") ? `${count("author")} waiting on ${count("author") === 1 ? "its author" : "authors"}` : "",
    count("ci") ? `${count("ci")} waiting on CI` : "",
    count("review") ? `${count("review")} waiting on other reviewers` : "",
    count("commits") ? `${count("commits")} with new commits` : "",
    count("other") ? `${count("other")} waiting` : "",
  ].filter(Boolean);
  const line = parts.length ? parts.join(", ").replace(/^./, (x) => x.toUpperCase()) + "." : "No reviews running and no cards waiting.";
  return {
    need: g.need,
    running,
    busy,
    waiting,
    decided: g.done.filter((c) => c.state === "done").slice(0, 5),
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

/** The focused card's media: only while the payload's media names that card. */
export const mediaOf = (p: Payload | null, key: string): MediaItem[] =>
  p?.media?.key === key ? arr(p.media.items).filter((m) => m && m.link) : [];

/** Shown only as data: images: the frame's CSP blocks every other source. */
export const shownImage = (m: MediaItem) => m.kind === "image" && /^data:image\//.test(m.src || "");
export const posterOf = (m: MediaItem) => (m.kind === "video" && /^data:image\//.test(m.poster || "") ? m.poster! : "");

const WHERE: Record<string, string> = {
  description: "the description",
  comment: "a comment",
  review: "a review",
  "review comment": "a review comment",
};
/** Who posted it and where: "@alice in a comment". */
export function mediaBy(m: MediaItem) {
  const where = m.where ? WHERE[m.where] || m.where : "";
  return [m.by ? `@${m.by}` : "", where ? `in ${where}` : ""].filter(Boolean).join(" ");
}

/** A media item's name: its alt text, else the link's file name, else its kind. */
export function mediaName(m: MediaItem) {
  if (m.alt?.trim()) return m.alt.trim();
  const raw = String(m.link).split(/[?#]/)[0].split("/").pop() || "";
  let last = raw;
  try {
    last = decodeURIComponent(raw);
  } catch {
    // a malformed escape: the raw segment reads well enough
  }
  if (/\.[a-z0-9]{2,5}$/i.test(last)) return last;
  return m.kind === "video" ? "Video" : m.kind === "image" ? "Image" : "File";
}
