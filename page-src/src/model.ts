// What the page knows about the desk, from the payload alone: groups, rows, the selection and
// the params of an answer. No desk's own words live here; they come in payload.desk and on
// each card.
import type { CardReply, DeskList, DeskOffBody, DeskProgress, DeskRow, DraftBody, FeedEntry, FormAnswer, Frame, HistoryRecord, Item, LabelCard, ManageBody, MediaItem, Payload, PayloadCtx, Press, PrWatch, ReplyEdit, RulesVersion, Tab, WaitingCard } from "./types";

export const INSTRUCTIONS = "instructions";
/** The plugin's one page entry (the manifest's). */
export const PAGE_ID = "desks";
/** The desk home: what the right pane shows when no card is open. */
export const HOME = "home";

export const arr = <T>(v: T[] | null | undefined): T[] => (Array.isArray(v) ? v : []);

export const repoName = (repo?: string) => String(repo || "").split("/").pop() || "";

/** An item's deep link: its key with "/" and "#" as "~" (desk_core/slots.py link_value), so
 *  "acme/widgets#17" links as "acme~widgets~17" and w12 as itself. */
export const linkOf = (key: string) => key.replace(/[/#]/g, "~");
/** A deep link's desk and the item in it: "build.w12"; a desk's id has no dot. */
export const splitLink = (link: string): [string, string] => {
  const i = link.indexOf(".");
  return i < 0 ? [link, ""] : [link.slice(0, i), link.slice(i + 1)];
};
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

/** In place of a desk's id, which no desk may have: the overview of them all, and Manage desks. */
export const ALL = "all";
export const MANAGE = "manage";
const manageOf = (body: unknown): ManageBody | null => ((body as ManageBody | null)?.manage === true ? (body as ManageBody) : null);

/** A desk that is off: its entry says so. */
export const offOf = (p: unknown): DeskOffBody | null =>
  p && typeof p === "object" && (p as DeskOffBody).off === true ? (p as DeskOffBody) : null;

/** What the item's session asks, if the line it stopped with is a question (is_question in state.py). */
export const asksOf = (it: Item) => (it.asks && /^(PLAN-|QUESTION|NEED-(?!(\S*-)?slot\b))/.test(it.asks.text) ? it.asks : undefined);

/** An item's note in a list: its status line (status_line in state.py), but for "Answer sent", which the row says
 *  with its answer, and a stage, which it has beside. An ended item has its note. */
export const noteOf = (it: Item) => {
  const l = it.line;
  if (!l) return it.note || "";
  if (l.of === "answer" || l.of === "stage" || l.of === "none") return "";
  return l.at && (l.of === "waits" || l.of === "session" || l.of === "idle") ? `${l.text} · ${age(l.at)}` : l.text;
};

/** Whether the line comes from what the desk knows: a typed stage beside it could say otherwise. */
export const factOf = (it: Item) => !!it.line && !["note", "stage", "none"].includes(it.line.of);

export const when = (iso?: string | null) => {
  const d = new Date(iso || "");
  return isNaN(d.getTime()) ? "" : d.toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
};

/** "14:05": the local clock time of an ISO time. */
export const clock = (iso?: string | null) => {
  const d = new Date(iso || "");
  return isNaN(d.getTime()) ? "" : d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
};

/** "Monday 08:00": the local weekday and clock time of an ISO time. */
export const dayClock = (iso?: string | null) => {
  const d = new Date(iso || "");
  return isNaN(d.getTime()) ? "" : `${d.toLocaleDateString([], { weekday: "long" })} ${d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}`;
};

/** "3h", "2d": how long ago. */
export function age(iso: string | null | undefined, now = Date.now()) {
  const t = new Date(iso || "").getTime();
  if (isNaN(t)) return "";
  const m = Math.max(0, Math.round((now - t) / 60000));
  return m < 60 ? `${m}m` : m < 48 * 60 ? `${Math.round(m / 60)}h` : `${Math.round(m / 1440)}d`;
}

/** "23 Nov", or the time of today. */
export const day = (iso: string) => {
  const d = new Date(iso);
  return d.toDateString() === new Date().toDateString() ? clock(iso) : `${d.getDate()} ${d.toLocaleDateString("en", { month: "short" })}`;
};

/** "by 22:00", with the day when that is not today; "3h late" once it is. */
export function dueText(at: string, late?: boolean) {
  if (late) return `${age(at)} late`;
  return `by ${new Date(at).toDateString() === new Date().toDateString() ? clock(at) : when(at)}`;
}

const n = (k: number, one: string, many = one + "s") => `${k} ${k === 1 ? one : many}`;

// ---- the desk's words ------------------------------------------------------------------------

export const deskTitle = (p: Payload | null) => p?.desk?.title || "Desk";
export const stagesOf = (p: Payload | null) => arr(p?.desk?.stages);
export const stageLabel = (p: Payload | null, id?: string) =>
  (id && stagesOf(p).find((s) => s.id === id)?.label) || id || "";

/** The item's title, or its key when it has none. */
export const titleOf = (it: Pick<Item, "key" | "title">) => String(it.title || "").trim() || it.key;

/** Whether a desk's items are of one repository: its name is then left out beside them. A number with none could be of any. */
export function oneRepo(p: Payload) {
  const repos = new Set(arr(p.items).filter((it) => it.num || it.repo).map((it) => it.repo || ""));
  return repos.size === 1 && !repos.has("");
}

/** "widgets#17", or the key: how a row names its item. */
export function refOf(it: Pick<Item, "key" | "num" | "repo">) {
  if (it.num === undefined || it.num === null || it.num === "") return it.key;
  return `${repoName(it.repo)}#${it.num}`;
}

const STATE_WORD: Record<string, string> = {
  open: "Needs you",
  answered: "Sent",
  done: "Done",
  dropped: "Dropped",
};

// ---- groups --------------------------------------------------------------------------------

/** "wait" is In progress: the folds a desk saved are under these names. */
export type GroupName = "need" | "late" | "wait" | "waiting" | "queued" | "park" | "done";
export const GROUPS: { name: GroupName; label: string }[] = [
  { name: "need", label: "Needs you" },
  { name: "late", label: "Late" },
  { name: "wait", label: "In progress" },
  { name: "waiting", label: "Waiting" },
  { name: "queued", label: "Queued" },
  { name: "park", label: "Parked" },
  { name: "done", label: "Done" },
];
export const DEFAULT_FOLDS: Partial<Record<GroupName, boolean>> = { waiting: true, queued: true, park: true, done: true };

export const ENDED = ["done", "dropped"];

/** The item's group, worked out by the worker (group_of in desk_core/state.py). */
export const groupOf = (it: Item): GroupName => it.group || "need";

/** The item's last answer in a list row: what was answered and when, also once the orchestrator read it. */
export function lastAnswerNote(it: Item, now = Date.now()): string {
  const a = it.lastAnswer;
  if (!a?.summary) return "";
  const word = it.holdMs ? "Sending" : it.state === "answered" ? "Sent" : "Answered";
  const ago = age(a.at, now);
  return ago ? `${word} ${ago} ago: ${a.summary}` : `${word}: ${a.summary}`;
}

/** The item's state in a word, for the card's header. */
export const stateWord = (it: Item) => {
  const st = it.state || "open";
  if (st !== "active") return STATE_WORD[st] || st;
  return GROUPS.find((g) => g.name === groupOf(it))!.label;
};

/** One row: an item, its group, and in In progress its stage. */
export interface Entry {
  key: string;
  group: GroupName;
  sub?: string;
  item: Item;
}

/** In progress subgroups in the desk's stage order, then any stage it did not list. */
export function subgroups(p: Payload | null): { id: string; label: string }[] {
  const used = new Set(arr(p?.items).filter((it) => groupOf(it) === "wait").map((it) => it.stage || ""));
  const out = stagesOf(p).filter((s) => used.has(s.id));
  const known = new Set(out.map((s) => s.id));
  for (const id of used) if (!known.has(id)) out.push({ id, label: id });
  return out;
}

/** Every row in list order (the payload's, which is the orchestrator's); with `folded`, only
 *  the rows of open groups. */
export function entries(p: Payload | null, folded?: Partial<Record<GroupName, boolean>>): Entry[] {
  const items = arr(p?.items).filter((it) => it && it.key);
  const out: Entry[] = [];
  for (const { name } of GROUPS) {
    if (folded?.[name] && name !== "need") continue;
    const mine = items.filter((it) => groupOf(it) === name);
    if (name !== "wait") {
      out.push(...mine.map((item) => ({ key: item.key, group: name, item })));
      continue;
    }
    for (const sg of subgroups(p))
      for (const item of mine) if ((item.stage || "") === sg.id) out.push({ key: item.key, group: name, sub: sg.id, item });
  }
  return out;
}

export interface Groups {
  need: Item[];
  late: Item[];
  wait: Item[];
  waiting: Item[];
  queued: Item[];
  park: Item[];
  done: Item[];
}

export function groups(p: Payload | null): Groups {
  const e = entries(p);
  const of = (g: GroupName) => e.filter((x) => x.group === g).map((x) => x.item);
  return { need: of("need"), late: of("late"), wait: of("wait"), waiting: of("waiting"), queued: of("queued"), park: of("park"), done: of("done") };
}

export interface Sel {
  key: string;
  idx: number;
  entry: Entry | null;
}

/** The shown row. An item picked from Needs you is the queue's: once it leaves Needs you (an
 *  answer moves it on), the item at the same position there is shown. One picked from another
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

// ---- an answer -------------------------------------------------------------------------------

export const CUT_MSG = "The card was cut to fit the page; open the session to read it.";

/** Where a card's reply and form answers are kept as typed: per item and card, so a new card
 *  starts empty and Undo finds the answer as it was. */
export const draftKey = (it: Item) => `${it.key}@${it.card?.n ?? 0}`;

/** The item's feed without the lines a closed card's record already shows: what was answered on
 *  it and what the orchestrator reported doing. */
export function updatesOf(it: Item): FeedEntry[] {
  const recorded = (e: FeedEntry) => {
    const h = e.card ? arr(it.history).find((x) => x.n === e.card) : undefined;
    return !!h && (e.by === "you" ? !!h.answer : arr(h.reports).some((r) => r.at === e.at));
  };
  if (it.feed?.some((e) => e?.ask)) {
    // a question and its answer stay in the updates, the answer right under the question
    const all = arr(it.feed).filter((e) => e && e.text && (e.ask || e.re || !recorded(e)));
    return all.flatMap((e) => (e.re && all.some((q) => q.ask && q.at === e.re) ? [] : [e, ...all.filter((a) => e.ask && a.re === e.at)]));
  }
  return arr(it.feed).filter((e) => e && e.text && !recorded(e));
}

/** Whether a summary is the answer's own words alone, in a line and cut at 300, as the worker writes it (summary in
 *  card.py). A question headed "Reply" starts the same. */
function wordsAlone(line: string, text = "") {
  const words = `Reply: ${text.trim().split(/\s+/).join(" ")}`;
  return line === words || (line.length >= 300 && line.endsWith("…") && words.startsWith(line.slice(0, -1)));
}

/** An answer of the record in its parts: the decision, what was changed of the drafts, and their own words. */
export function saidOf(a: NonNullable<HistoryRecord["answer"]>) {
  const line = a.summary || "";
  const left = a.review && `Drafted review: ${a.review}.`;
  // the summary is all of it in a line: the button first, the review's parts last, or the words alone
  if (a.button) return { what: a.button, changed: left || (line.startsWith(`${a.button}; `) ? line.slice(a.button.length + 2) : ""), text: a.text };
  const what = a.text && wordsAlone(line, a.text) ? "" : a.review && line.endsWith(a.review) ? line.slice(0, -a.review.length).replace(/; $/, "") : line;
  return { what, changed: left || "", text: a.text };
}

/** The folded History in a line: how many decisions, and the last one. */
export function historyLine(l: HistoryRecord[], now = Date.now()) {
  const said = l.filter((h) => h.answer);
  const last = said.at(-1);
  if (!last) return `History · ${n(l.length, "earlier card")}`;
  const { what, changed, text } = saidOf(last.answer!);
  const ago = age(last.answer!.at || last.closedAt, now);
  return `History · ${n(said.length, "decision")} · ${ago ? `${ago} ago` : "last"}: ${what || text || changed}`;
}

/** A drafted reply as the maintainer left it so far: edited text (undefined: as drafted), skipped. */
export interface ReplyDraft {
  body?: string;
  skip?: boolean;
}
export type ReplyDrafts = Record<string, Record<number, ReplyDraft>>;

/** The card's reply edits to send: only the replies changed or skipped; a msg when one is left empty. */
export function replyEdits(it: Item, edits: ReplyDrafts): { list: ReplyEdit[] } | { msg: string } {
  const mine = edits[draftKey(it)] || {};
  const list: ReplyEdit[] = [];
  for (const r of arr(it.card?.replies)) {
    const e = mine[r.i];
    if (!e) continue;
    if (e.skip) list.push({ i: r.i, skip: true });
    else if (e.body !== undefined) {
      const b = e.body.trim();
      if (!b) return { msg: `${replyName(r)} is empty: write it, or skip it.` };
      if (tooMany(b)) return { msg: `${replyName(r)} is too long to send.` };
      if (b !== r.body) list.push({ i: r.i, body: b });
    }
  }
  return { list };
}

/** The drafted parts in groups by file once they are about two files or more: the review text first,
 *  then each file as it first comes, then the rest under "Conversation". One group (name null) else. */
export function replyGroups(rs: CardReply[]): { name: string | null; parts: CardReply[] }[] {
  const files = [...new Set(rs.map((r) => r.path).filter((p): p is string => !!p))];
  if (files.length < 2) return [{ name: null, parts: rs }];
  const top = rs.filter((r) => r.kind === "review");
  const rest = rs.filter((r) => r.kind !== "review" && !r.path);
  return [
    ...(top.length ? [{ name: null, parts: top }] : []),
    ...files.map((f) => ({ name: f, parts: rs.filter((r) => r.path === f && r.kind !== "review") })),
    ...(rest.length ? [{ name: "Conversation", parts: rest }] : []),
  ];
}

/** The folded drafts in a line: how many, where they go, and what was changed of them. */
export function repliesLine(rs: CardReply[], mine: Record<number, ReplyDraft> = {}) {
  const inline = rs.filter((r) => r.kind === "inline").length;
  const what = rs.some((r) => r.kind)
    ? `Drafted review${inline ? `, ${inline} comment${inline === 1 ? "" : "s"}` : ""}`
    : `${rs.length} drafted repl${rs.length === 1 ? "y" : "ies"}`;
  const prs = [...new Set(rs.map((r) => r.pr))];
  const skipped = rs.filter((r) => mine[r.i]?.skip).length;
  const edited = rs.filter((r) => !mine[r.i]?.skip && (mine[r.i]?.body ?? r.body).trim() !== r.body.trim()).length;
  return [
    what,
    prs.length > 3 ? `${prs.length} PRs` : prs.map((n) => `PR #${n}`).join(", "),
    edited && `${edited} edited`,
    skipped && `${skipped} skipped`,
  ]
    .filter(Boolean)
    .join(" · ");
}

/** What a drafted text is called: a reply, or a part of a review. */
export const replyName = (r: CardReply) =>
  r.kind === "review" ? "Review text" : r.kind === "inline" ? `Comment ${r.i}` : `Reply ${r.i}`;

/** A drafted reply's place, in words: "PR #12 · review thread · src/a.py:10"; an inline comment's: "src/a.py:10". */
export function replyWhere(r: CardReply) {
  if (r.kind) return r.path ? `${r.path}${r.line ? `:${r.line}` : ""}` : "";
  return [
    `PR #${r.pr}`,
    r.inReplyTo ? "review thread" : "comment on the PR",
    r.path ? `${r.path}${r.line ? `:${r.line}` : ""}` : "",
  ]
    .filter(Boolean)
    .join(" · ");
}

/** The link to what a reply answers: the comment's own link, or its review thread on the PR. */
export function replyLink(it: Item, r: CardReply) {
  if (r.commentUrl?.startsWith("https://")) return r.commentUrl;
  if (r.inReplyTo && it.repo) return `https://github.com/${it.repo}/pull/${r.pr}#discussion_r${r.inReplyTo}`;
  return "";
}

/** Whether the PR's line stands out: CI fails, it conflicts, or someone else's changes request that no push or
 *  post of the maintainer's has followed. */
export function watchAttention(w: PrWatch | undefined): boolean {
  if (!w) return false;
  if (w.ci === "failure" || w.conflict) return true;
  if (!w.moves) return (w.changes ?? 0) > 0;
  return w.moves.some((m) => m.state === "CHANGES_REQUESTED" && !m.you && !m.headMoved && !m.youPosted);
}

/** A card's first paragraph, which asks, and the rest. Text that starts with anything but words has none. */
export function leadOf(text: string): [string, string] {
  const t = text.trim();
  const end = t.search(/\n\s*\n/);
  const lead = end < 0 ? t : t.slice(0, end);
  return /^(?![-+>] |\d+[.)] |\*\s)[\p{L}\p{N}*_"“'(¿¡]/u.test(lead) && lead.length <= LEAD_MAX ? [lead, t.slice(lead.length)] : ["", t];
}
/** Longer than this it is no question, and reads better in the size of the text. */
const LEAD_MAX = 240;

/** A question's answer as typed so far. */
export const answerOf = (forms: Record<string, Record<string, FormAnswer>>, dk: string, qid: string): FormAnswer =>
  forms[dk]?.[qid] || { picks: [], other: "" };

/** Whether a question has an answer: a pick, or an Other with words in it. */
export const answered = (a: FormAnswer) => a.picks.length > 0 || (!!a.otherOn && !!a.other.trim());

/** The questions of a card still without an answer. */
export const unanswered = (it: Item, forms: Record<string, Record<string, FormAnswer>>) =>
  arr(it.card?.questions).filter((q) => !answered(answerOf(forms, draftKey(it), q.id)));

/** One question's answer after a tap: a single-answer question holds one pick or Other. */
export function choose(prev: FormAnswer, multi: boolean, label: string | null, on: boolean): FormAnswer {
  if (label === null) {
    // Other
    if (multi) return { ...prev, otherOn: on };
    return on ? { ...prev, picks: [], otherOn: true } : { ...prev, otherOn: false };
  }
  if (multi) return { ...prev, picks: on ? [...prev.picks.filter((x) => x !== label), label] : prev.picks.filter((x) => x !== label) };
  return on ? { ...prev, picks: [label], otherOn: false } : { ...prev, picks: [] };
}

/** "a", "a and b", "a, b and c". */
export const names = (l: string[]) => (l.length < 2 ? l.join("") : `${l.slice(0, -1).join(", ")} and ${l[l.length - 1]}`);

/** The `answer` params for a click (a button's label, or none for Submit and Send), or the
 *  message to show instead. Questions: each answered one goes, and every one must have an
 *  answer unless a reply was written. Buttons: the clicked one, or the reply alone. Neither: the
 *  reply. */
export function answerParams(
  it: Item,
  forms: Record<string, Record<string, FormAnswer>>,
  reply: string,
  button?: string,
  edits: ReplyDrafts = {},
  files: string[] = [],
): { params: Record<string, unknown> } | { msg: string } {
  const c = it.card;
  if (!c) return { msg: "There is no card to answer now." };
  if (c.cut) return { msg: CUT_MSG };
  const text = reply.trim();
  if (tooMany(text)) return { msg: "Your reply is too long to send." };
  // diff: this page shows it, and the worker takes an Approve of new instructions from no other
  const params: Record<string, unknown> = { key: it.key, card: c.n, ...(c.diff ? { diff: true } : {}) };
  const qs = arr(c.questions);
  if (qs.length) {
    const left = unanswered(it, forms);
    if (left.length && !text) return { msg: `Answer every question first (${names(left.map((q) => q.header))}), or write a reply.` };
    const out: Record<string, { picks: string[]; other?: string }> = {};
    for (const q of qs) {
      const a = answerOf(forms, draftKey(it), q.id);
      if (!answered(a)) continue;
      if (a.otherOn && tooMany(a.other)) return { msg: `Your answer to ${q.header} is too long to send.` };
      const picks = q.options.map((o) => o.label).filter((l) => a.picks.includes(l));
      out[q.id] = { picks, ...(a.otherOn && a.other.trim() ? { other: a.other.trim() } : {}) };
    }
    if (Object.keys(out).length) params.answers = out;
  } else if (arr(c.buttons).length && (button || !(text || files.length))) {
    if (!arr(c.buttons).some((b) => b.label === button)) return { msg: "Pick one of the card's buttons." };
    params.button = button;
  } else if (!text && !files.length) return { msg: "Write your reply first." };
  if (text) params.text = text;
  if (files.length) params.files = files;
  if (arr(c.replies).length) {
    const r = replyEdits(it, edits);
    if ("msg" in r) return r;
    if (r.list.length) params.replies = r.list;
  }
  return { params };
}

/** The card's buttons, the recommended one first. */
export const buttonsOf = (it: Item) => {
  const l = arr(it.card?.buttons);
  return [...l.filter((b) => b.rec), ...l.filter((b) => !b.rec)];
};

// ---- UI state ----------------------------------------------------------------------------

export interface Busy {
  state?: string;
  updatedAt?: string;
  at: number;
  /** the button pressed: it spins while the others wait */
  action?: string;
}

/** The card list's width bounds in px (the worker's LIST_WIDTH). */
export const LIST_MIN = 224;
export const LIST_MAX = 960;

export type ListLayout = { width: number | null };

/** The widest the list may be in a frame this wide: half of it, within the bounds. */
export const listMax = (frame: number) => Math.round(Math.max(LIST_MIN, Math.min(LIST_MAX, frame / 2)));

/** A width the list may take in a frame this wide. */
export const clampWidth = (w: number, frame: number) => Math.round(Math.min(Math.max(w, LIST_MIN), listMax(frame)));

export interface Pane {
  session: string | null;
  /** whether openSession shows a session in the split pane (false: it navigates instead); absent on an older aoe */
  splitView?: boolean;
}

/** Where a desk is asked: its box or row on All, or above the open card. */
export type AskAt = "list" | "card";

export interface DeskState {
  /** the desk this page shows, or ALL or MANAGE; "" until a link or the worker names one */
  desk: string;
  /** every desk, for the tabs and the overview */
  desks: DeskList | null;
  /** the cards that wait on every desk, the longest waiting first */
  waiting: WaitingCard[];
  labels: { name: string; n: number }[];
  /** the newest unread answer to a label's cards; `end`: when the orchestrators hear of it, `seen`: when its note came, on this page's clock */
  press: (Press & { end: number; seen: number }) | null;
  /** the label opened, and by cardId which of its cards are ticked. `shown`: not while a card opened from it is.
   *  `out`: the token of an answer on its way */
  group: { label: string; shown: boolean; rows: LabelCard[] | null; ticks: Record<string, boolean>; out?: string; why?: string } | null;
  /** the reply as typed, per label */
  said: Record<string, string>;
  /** the words this page sent with an answer to a label, by its token, for an Undo */
  gave: Record<string, { label: string; text: string }>;
  /** goes up each time nothing waits any more: the overview's line for that (quietLines.ts) */
  quiet: number;
  /** what is in progress on every desk */
  progress: Record<string, DeskProgress>;
  /** the open card was opened from the overview, so Back leads there; on a wide frame the overview stays (inAll) */
  fromAll: boolean;
  /** the frame has room for the list beside the card (usePhone.ts) */
  wide: boolean;
  /** the desks as the worker last sent them, and the ones it keeps up to date for an open page */
  bodies: NonNullable<Frame["bodies"]>;
  viewed: string[];
  /** the token of this page's last desk.open or click on the set of desks; "" once it was answered */
  asked: string;
  /** the list as the worker sent it, without `moves` */
  sent: DeskList | null;
  /** the moves of a desk to another one's place that the worker has not answered, each under its token */
  moves: Move[];
  /** why the last move was not made, for a while */
  unmoved: string;
  /** the last clicks the worker answered, each with the desk it led to */
  acks: Record<string, string>;
  /** the other desks as this page left them: what was typed, opened and selected */
  kept: Record<string, Partial<DeskState>>;
  /** the desk is off: its entry says so instead of a payload */
  off: DeskOffBody | null;
  /** Manage desks, in place of a payload */
  manage: ManageBody | null;
  /** each draft as it was first shown: what the maintainer read, also when its session writes another */
  read: Record<number, DraftBody>;
  /** the desk's payload */
  payload: Payload | null;
  ctx: import("./types").Context;
  err: string;
  connected: boolean;
  lastRev: number;
  busy: Record<string, Busy>;
  /** Look again or Start new ones is under way: of all desks, so it is no `busy`, which each desk has its own of */
  listing?: "look" | "start";
  msgs: Record<string, string>;
  /** a Pause or Resume under way, or why it was not sent, per desk: for the desk's own page and the overview */
  pauses: Record<string, { busy?: boolean; msg?: string }>;
  /** text typed in a reply box, per draftKey */
  drafts: Record<string, string>;
  /** a card's answers as typed, per draftKey, by question id */
  forms: Record<string, Record<string, FormAnswer>>;
  /** the question being answered on a card, per draftKey: it shows until the next one is asked for */
  question: Record<string, string>;
  /** a card's drafted replies as edited, per draftKey, by reply number */
  edits: ReplyDrafts;
  /** folds opened on a card: `<key>:<fold>` */
  open: Record<string, boolean>;
  cur: string;
  idx: number;
  fromNeed: boolean;
  folded: Partial<Record<GroupName, boolean>>;
  /** the card list on a desktop: its width (null: the default) and whether it is hidden */
  layout: ListLayout;
  /** on a phone the list and the card are two views */
  view: "list" | "card";
  /** the session aoe's split pane shows beside the page */
  pane: Pane;
  /** the open card's key while what the maintainer types to the orchestrator is not about it;
   *  "" otherwise, and again once another card is open */
  aside: string;
  /** the box open for a question to a desk, and where */
  asking: { desk: string; at: AskAt } | null;
  /** the messages each desk listed on All (`you`) when the last one was sent to it: another one is that one's row */
  hadAsked: Record<string, string[]>;
  /** that question as typed, per desk; once `sent` it shows again only when the desk refused it.
   *  `was`: when the desk last refused one before it went out */
  typed: Record<string, { text: string; sent?: boolean; was?: number }>;
  /** the message to the desks as typed, until it went out; `why` it did not. `out`: what was sent and has no answer yet,
   *  under its token; `held`: it may still go out, so nothing else does meanwhile. `desks`: the ones it was for, while
   *  it has not gone out. `sent`: how many it just went to, and `done` counts the ones that went out */
  broadcast: { text: string; sending: boolean; why: string; out: { by: string; text: string; desks: string[] } | null; held: boolean; desks: string[]; sent: number; done: number };
  /** the desk's cards, its own page, or its instructions */
  page: "desk" | "about" | "instructions";
  /** full items from earlier pushes, oldest first (fullOf uses them only while current) */
  cache: Item[];
  /** the last link to an item, until another card is opened (wentTo) */
  went: Went | null;
  /** how many there were */
  links: number;
  /** an item the selection moved to on its own, or the overview (HOME), and when; `ms`: how long its buttons take no
   *  press right after an answer, else ARM_MS */
  armed?: { key: string; at: number; ms?: number };
  /** when each held answer (`at`: the item's updatedAt) goes to the orchestrator, by "desk key", on this page's clock */
  holds: Record<string, { at?: string; end: number }>;
  /** the last answers sent from this page, newest last, in words, and when: while one is held, UndoRow has its Undo */
  given: { desk: string; key: string; what: string; at: number }[];
}

export const CARD_GONE = "This card is not there any more: a finished one goes after 14 days.";
export const CARD_UNREAD = "This card could not be opened. Search for it again.";

/** Where a link led: to an item, and to a closed card `n` of its History, as a search in aoe finds an old answer. */
export interface Went {
  desk: string;
  /** the link's part after the desk, as the worker is asked for it (opened in desk_core/find.py) */
  link: string;
  key: string;
  n?: number;
  /** another one for each link, so that the same one leads there again */
  seq: number;
  /** the worker said that the item is there: it sends it once it has the focus */
  known?: boolean;
  /** the closed card, which can be older than those in the item's `history` */
  round?: HistoryRecord;
  /** `unread`: the worker could not be asked */
  gone?: "card" | "round" | "unread";
  /** it stood out long enough */
  seen?: boolean;
  /** its History, which the link opened, was folded since */
  folded?: boolean;
}
/** What the worker answers for a link; nothing for a desk that is off, `ok: false` when it failed. */
export type Found = { key?: string; n?: number; round?: HistoryRecord; gone?: boolean; ok?: boolean };

export const initialState: DeskState = {
  went: null,
  links: 0,
  desk: "",
  desks: null,
  waiting: [],
  labels: [],
  press: null,
  group: null,
  said: {},
  gave: {},
  quiet: 0,
  progress: {},
  fromAll: false,
  wide: false,
  bodies: {},
  viewed: [],
  asked: "",
  sent: null,
  moves: [],
  unmoved: "",
  acks: {},
  kept: {},
  off: null,
  manage: null,
  read: {},
  payload: null,
  ctx: { readOnly: false, cityhall: false, pluginId: null, link: null },
  err: "",
  connected: false,
  lastRev: -1,
  busy: {},
  msgs: {},
  pauses: {},
  drafts: {},
  forms: {},
  question: {},
  edits: {},
  open: {},
  cur: "",
  idx: 0,
  fromNeed: true,
  folded: DEFAULT_FOLDS,
  layout: { width: null },
  view: "list",
  pane: { session: null },
  aside: "",
  asking: null,
  hadAsked: {},
  typed: {},
  broadcast: { text: "", sending: false, why: "", out: null, held: false, desks: [], sent: 0, done: 0 },
  page: "desk",
  cache: [],
  holds: {},
  given: [],
};

/** How long an answer waits before the orchestrator hears of it (the worker's HOLD_SECONDS). */
export const HOLD_MS = 2000;

/** How long an item that slid into place on its own keeps its buttons inert. */
export const ARM_MS = 900;
/** The same right after an answer, for the card or the overview that comes then and for Undo: a double click must not reach them. */
export const AGAIN_MS = 400;
/** After this an answer held is not the one sent from here, but one given elsewhere. */
const GIVEN_MS = 15_000;
export const CACHE_MAX = 8;

const summaryOf = (p: Payload | null, key: string) => arr(p?.items).find((c) => c.key === key);

/** The full item for key: the focused one, one the worker sent along, or one from an earlier
 *  push while it has not changed since (its updatedAt, state and lastFeed match the summary). */
export function fullOf(s: DeskState, key: string): Item | null {
  const p = s.payload;
  if (!p) return null;
  if (p.focus?.key === key) return p.focus;
  const sum = summaryOf(p, key);
  const fresh = (c?: Item | null) =>
    c && sum && c.updatedAt === sum.updatedAt && c.state === sum.state && c.lastFeed === sum.lastFeed ? c : null;
  return fresh(p.details?.[key]) || fresh(s.cache.find((c) => c.key === key));
}

function remember(cache: Item[], p: Payload): Item[] {
  const got = [...Object.values(p.details || {}), ...(p.focus ? [p.focus] : [])].filter((c) => c && c.key && !c.card?.cut);
  if (!got.length) return cache;
  const keys = new Set(got.map((c) => c.key));
  return [...cache.filter((c) => !keys.has(c.key)), ...got].slice(-CACHE_MAX);
}

export type Action =
  | { type: "connected" }
  | { type: "wide"; wide: boolean }
  | { type: "entry"; body: unknown; err: string; now: number }
  | { type: "context"; ctx: Partial<import("./types").Context> }
  | { type: "link"; link: string | null }
  /** what the worker says of a link's item; null: it could not be asked */
  | { type: "found"; seq: number; got: Found | null }
  | { type: "seen"; seq: number; folded?: boolean }
  | { type: "desk"; id: string }
  | { type: "card"; desk: string; key: string; fromAll?: boolean; fromLabel?: boolean }
  | { type: "back" }
  | { type: "label"; label: string | null }
  | { type: "labelled"; label: string; rows: LabelCard[] }
  | { type: "group"; is: Partial<NonNullable<DeskState["group"]>> }
  | { type: "said"; label: string; text: string }
  | { type: "gave"; by: string; label: string; text: string; all: boolean }
  | { type: "step"; by: 1 | -1 }
  | { type: "asked"; by: string }
  | { type: "move"; move: Move }
  | { type: "moved"; by?: string; why: string }
  | { type: "selection"; pane: Pane }
  | { type: "aside"; on: boolean }
  | { type: "asking"; at: DeskState["asking"] }
  | { type: "hadAsked"; desk: string }
  | { type: "typed"; desk: string; text: string; sent?: boolean }
  | { type: "broadcast"; is: Partial<DeskState["broadcast"]> }
  | { type: "payload"; payload: Payload | null; err: string; now: number }
  | { type: "error"; err: string }
  | { type: "go"; to: "prev" | "next" | "first" | "last" }
  | { type: "home" }
  | { type: "select"; key: string; view?: boolean }
  | { type: "fold"; group: GroupName; folded: boolean }
  | { type: "layout"; width: number | null }
  | { type: "view"; view: "list" | "card" }
  | { type: "page"; page: DeskState["page"] }
  | { type: "reread"; n: number }
  | { type: "form"; key: string; qid: string; value: FormAnswer }
  | { type: "reply"; key: string; i: number; value: ReplyDraft | null }
  | { type: "toggle"; key: string; open: boolean }
  | { type: "question"; key: string; id?: string }
  // `desk`: the one the click was for, which may not be the one shown by now
  | { type: "draft"; key: string; text: string; desk?: string }
  /** a desk was added with these: the agent and model chosen for it go, unless others were chosen meanwhile */
  | { type: "added"; runs: { agent?: string; model?: string }; desk: string }
  | { type: "msg"; key: string; text: string | null; desk?: string }
  | { type: "busy"; key: string; busy: Busy | null; desk?: string }
  | { type: "listing"; action?: "look" | "start" }
  | { type: "pause"; desk: string; busy?: boolean; msg?: string };

const without = <T>(o: Record<string, T>, ...keys: string[]) => {
  const x = { ...o };
  for (const k of keys) delete x[k];
  return x;
};

export const cardId = (c: LabelCard) => `${c.desk} ${c.key} ${c.n}`;
/** The ticked cards of the open label, or the ones of them with this button. */
export const ticked = (s: DeskState, button?: string) =>
  arr(s.group?.rows).filter((c) => s.group!.ticks[cardId(c)] && (!button || c.buttons.includes(button)));

function press(s: DeskState, p: Press | undefined, now: number): DeskState["press"] {
  const was = s.press;
  return p ? { ...p, end: was && was.by === p.by ? was.end : now + (p.ms || 0), seen: was && JSON.stringify(was.said) === JSON.stringify(p.said) ? was.seen : now } : null;
}

/** The reply as typed for a label, which can have the name of something every object has. */
export const wordsFor = (s: DeskState, label = "") => (Object.hasOwn(s.said, label) ? s.said[label]! : "");

/** After an Undo the words are back in their box, unless there are newer ones. */
function reworded(s: DeskState): DeskState {
  const { by = "", back } = s.press?.said ?? {};
  const was = back ? s.gave[by] : undefined;
  if (!was) return s;
  return { ...s, gave: without(s.gave, by), said: wordsFor(s, was.label).trim() ? s.said : { ...s.said, [was.label]: was.text } };
}

/** Show one row: its group opens, and the queue position follows a Needs you pick. */
function pick(s: DeskState, key: string): DeskState {
  if (s.armed) s = { ...s, armed: undefined };
  s = { ...s, group: null };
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

/** What belongs to one desk: kept while another is shown, since every desk may have a w1. */
const PER_DESK = [
  "off", "manage", "payload", "lastRev", "busy", "msgs", "drafts", "forms", "question", "edits", "open", "cur", "idx", "fromNeed", "folded", "layout",
  "view", "page", "cache",
] as const satisfies readonly (keyof DeskState)[];
const perDesk = (s: DeskState) => Object.fromEntries(PER_DESK.map((k) => [k, s[k]])) as Partial<DeskState>;

/** The page moves to another desk, as it was left there and with what the worker sent of it since. */
function toDesk(s: DeskState, id: string, now = Date.now()): DeskState {
  if (id === s.desk) return s;
  const kept = s.desk ? { ...s.kept, [s.desk]: perDesk(s) } : s.kept;
  const x: DeskState = { ...s, ...perDesk(initialState), ...kept[id], kept, desk: id, fromAll: false, aside: "", asking: null, armed: undefined, err: "" };
  if (x.page === "about") x.page = "desk";
  return x.bodies[id] ? { ...show(x, x.bodies[id], now), armed: undefined } : x;
}

export interface Move {
  id: string;
  /** the desk whose place it takes, and whether it comes right after that one or right before it: true also when done twice */
  to: string;
  after: boolean;
  by: string;
}
/** The desks in the order this page gave them, until the worker has it. */
function moved(desks: DeskList, moves: readonly Move[]): DeskList {
  const rows = [...arr(desks.rows)];
  for (const { id, to, after } of moves) {
    const from = rows.findIndex((r) => r.id === id);
    if (from < 0 || !rows.some((r) => r.id === to)) continue;
    const [row] = rows.splice(from, 1);
    rows.splice(rows.findIndex((r) => r.id === to) + (after ? 1 : 0), 0, row);
  }
  return { ...desks, rows };
}
/** The desk's row in the list of them. */
export const deskRow = (s: DeskState): DeskRow | undefined => arr(s.desks?.rows).find((r) => r.id === s.desk);

/** With one desk the overview is that desk, and with none it is Manage desks. */
const place = ({ desks }: DeskState, id: string) => (id !== ALL || !desks || desks.total > 1 ? id : arr(desks.rows)[0]?.id || MANAGE);

/** A card opens on its desk. One this page has not seen yet is looked for in what the worker sends next. */
function openCard(s: DeskState, desk: string, key: string, fromAll = false): DeskState {
  const x = toDesk(s, desk);
  const here = x.payload && entries(x.payload).some((e) => sameKey(e.key, key));
  return { ...pick(here || desk === s.desk ? x : { ...x, payload: null }, key), view: "card", page: "desk", fromAll };
}

/** A deep link names a desk, and an item of it or its Instructions. */
function jump(s: DeskState, link: string | null | undefined): DeskState {
  if (!link) return s;
  s = { ...s, group: null };
  const [id, item] = splitLink(String(link));
  if (item === INSTRUCTIONS) return { ...toDesk(s, id), page: "instructions" };
  if (!item) return toDesk(s, id);
  // a key can hold a dot itself, so the last part is a card's number only when the whole is no item; the worker has them all
  const round = holds(toDesk(s, id), item) ? null : /^(.+)\.(\d{1,9})$/.exec(item);
  const key = round ? round[1] : item;
  const seq = s.links + 1;
  return { ...openCard(s, id, key), links: seq, went: { desk: id, link: item, key, n: round ? Number(round[2]) : undefined, seq } };
}

const holds = (s: DeskState, key: string) => entries(s.payload).some((e) => linkOf(e.key) === linkOf(key));

/** Where the last link led, while that card is the one selected. */
export const wentTo = (s: DeskState) => (s.went && s.went.desk === s.desk && linkOf(s.went.key) === linkOf(s.cur) ? s.went : null);

/** Whether the worker has to say what a link names: a closed card, or an item that is not among those the page was sent. */
export const toFind = (w: Went | null, s: DeskState) => !!w && !w.known && !w.gone && (w.n !== undefined || (!!s.payload && !holds(s, w.key)));

function found(s: DeskState, seq: number, got: Found | null): DeskState {
  const w = s.went;
  if (w?.seq !== seq) return s;
  if (!got) return { ...s, went: { ...w, gone: "unread" } };
  if (!got.key && !got.gone) return { ...s, went: null };
  if (!got.key) return { ...s, went: { ...w, gone: "card" } };
  const went: Went = { ...w, key: got.key, n: got.n, known: true, round: got.round, gone: got.gone ? "round" : undefined };
  return wentTo(s) ? { ...pick(s, got.key), went } : s;
}

/** An item's earlier cards, with the one a link led to when that is older than the ones the page was sent. */
export function roundsOf(c: Item, w: Went | null): HistoryRecord[] {
  const l = arr(c.history);
  const r = w?.round;
  return r && linkOf(w.key) === linkOf(c.key) && !l.some((h) => h.n === r.n) ? [...l, r].sort((a, b) => a.n - b.n) : l;
}

export function selOf(s: DeskState): Sel {
  const w = wentTo(s);
  // no other card in its place while it is on its way, or when it is gone
  if (w && !holds(s, w.key)) return { key: w.key, idx: s.idx, entry: null };
  return resolveSel(entries(s.payload), s.cur, s.idx, s.fromNeed);
}

export const manyDesks = (s: DeskState) => (s.desks?.total || 0) > 1;

/** Every desk is still to be set up and has no item, so its row says how many `questions` it asks: All shows that alone (listed() in view.py). */
export const allNew = ({ desks }: DeskState) =>
  !!desks && desks.total > 1 && desks.rows.length === desks.total && !desks.drafts && desks.rows.every((r) => r.questions !== undefined);

/** On a wide frame a card opened from All shows there, beside what waits: the page stays on All, while `desk` is the
 *  card's own, so that the card is the same one as on its desk. */
export const inAll = (s: DeskState) =>
  s.wide && s.fromAll && s.view === "card" && s.page === "desk" && s.desk !== ALL && s.desk !== MANAGE && manyDesks(s);

const bodyOf = (s: DeskState, desk: string) => (s.bodies[desk] as Payload | undefined) ?? (desk === s.desk ? s.payload : null);

/** A desk's orchestrator session to open: none while the split pane shows it, or the worker had no room for the desk. */
export const orchToOpen = (s: DeskState, desk = "") => {
  const id = bodyOf(s, desk)?.orch?.session || arr(s.desks?.rows).find((r) => r.id === desk)?.orch;
  return id && id !== s.pane.session ? id : undefined;
};

/** The keys that send, as this machine names them. */
export const SEND_KEYS = /Mac/.test(navigator.platform) ? "⌘↵" : "Ctrl ↵";

/** What stands beside Ask for a desk's orchestrator: its session to open (none yet while it starts), its set up, or Retry
 *  once it stopped. None where there is nothing to open: the desk is off, the split pane shows it, no body came for it. */
export function orchWay(s: DeskState, desk: string): { way: "open" | "setup" | "retry"; name: string; session?: string; busy?: boolean } | undefined {
  const state = arr(s.desks?.rows).find((r) => r.id === desk)?.state;
  const p = bodyOf(s, desk);
  const { name } = askOf(s, desk);
  if (state === "off" || state === "held") return;
  if (state === "stopped" || p?.orch?.status === "blocked") return { way: "retry", name, busy: !!keptOf(s, desk)?.busy?.retry };
  const session = orchToOpen(s, desk);
  if (!session && (p?.orch?.session || p?.orch?.status !== "starting")) return;
  return { way: state === "setup" || p?.ctx?.setup ? "setup" : "open", name, session };
}

const keptOf = (s: DeskState, desk: string) => (desk === s.desk ? s : s.kept[desk]);

/** Why a desk's orchestrator did not open, or could not be retried from All: the open desk says that in its banner. */
export function orchSaid(s: DeskState, desk: string) {
  const p = bodyOf(s, desk);
  const retry = desk === s.desk ? "" : keptOf(s, desk)?.msgs?.retry || p?.ctx?.msgs?.retry;
  return { name: askOf(s, desk).name, said: s.msgs[`open:${p?.orch?.session || orchToOpen(s, desk)}`] || retry || "" };
}

/** The orchestrator's state beside its button, which has its name: "Orchestrator waits" is "Waits". */
export const besideOrch = (label: string) => label.replace(/^Orchestrator (.)/, (_, c: string) => c.toUpperCase());

/** Characters of one text the maintainer writes, wherever they do (card.py). No box cuts at it: it says so, and sends nothing. */
export const WORDS_MAX = 20_000;
export const tooMany = (text: string, max = WORDS_MAX) => {
  const t = text.trim();
  // an emoji is one character, as the worker counts
  return t.length <= max ? 0 : Math.max(0, [...t].length - max);
};
export const overLine = (over: number, max = WORDS_MAX) =>
  `${max.toLocaleString("en-US")} characters at most: ${over.toLocaleString("en-US")} too many. Nothing is cut: shorten it${max === WORDS_MAX ? ", or send it in two parts" : ""}.`;

/** Where a question about a card is kept as typed, beside those to the desks (`typed`). */
export const askKey = (desk: string, key: string) => `${desk} ${key}`;
/** That question, until the desk took it. */
export function askedText(s: DeskState, key: string) {
  const typed = s.typed[askKey(s.desk, key)];
  return typed && (!typed.sent || msgOf(s, `ask:${key}`)) ? typed.text : "";
}

/** When the desk last refused a question (the id in `typed`). */
const refusalAt = (s: DeskState, id: string) => {
  const [desk, key = ""] = id.split(" ");
  return bodyOf(s, desk)?.ctx?.msgAt?.[`ask:${key}`];
};
/** The questions the desk refused after they went out are unsent again: its word for it goes after two minutes. */
function reopened(s: DeskState): DeskState {
  const back = Object.entries(s.typed).filter(([id, t]) => t.sent && (refusalAt(s, id) ?? t.was) !== t.was);
  return back.length ? { ...s, typed: { ...s.typed, ...Object.fromEntries(back.map(([id, t]) => [id, { ...t, sent: false }])) } } : s;
}

/** The desks' answer to a message to them, also one that comes late: sent, or why not. */
function messaged(s: DeskState): DeskState {
  const { out, text, done } = s.broadcast;
  const why = out ? s.desks?.named?.[out.by] : undefined;
  if (!out || why === undefined) return s;
  const now = { ...s.broadcast, sending: false, held: false, out: null, why };
  if (why) return { ...s, broadcast: now };
  const went = { ...now, desks: [], sent: out.desks.length };
  // written anew since: that stays, and its box open
  return { ...s, broadcast: text.trim() === out.text ? { ...went, done: done + 1, text: "" } : went };
}

/** What "this" is to the orchestrator: the words of the switch above a card. */
export const THIS_CARD = "This card";
export const ELSE = "Anything else";

/** Why a question waits, by the desk's state. */
const ASK_WAITS: Partial<Record<NonNullable<DeskRow["state"]>, string>> = {
  paused: "The desk is paused: your question waits until you resume it.",
  stopped: "Its orchestrator stopped: your question waits until you retry it.",
  waits: "Its orchestrator shows a prompt in its session: your question waits until you answer that.",
};

const yoursOn = (s: DeskState, desk: string) => arr(s.progress[desk]?.rows).filter((r) => r.you).map((r) => r.key);
/** Whether the last message sent to the desk has its row on All: a full list has none. */
export const askListed = (s: DeskState, desk: string) => yoursOn(s, desk).some((key) => !s.hadAsked[desk]?.includes(key));

/** A question to a desk's orchestrator from the page: whether the desk takes one, what was typed, and what came of it. */
export function askOf(s: DeskState, desk: string) {
  const row = arr(s.desks?.rows).find((r) => r.id === desk);
  const body = bodyOf(s, desk);
  const ctx = body?.ctx;
  const refused = s.msgs[`askdesk:${desk}`] || ctx?.msgs?.["ask:"] || "";
  const typed = s.typed[desk];
  const title = row?.title || deskTitle(body);
  return {
    title,
    name: `${title.replace(/ desk$/, "")} orchestrator`,
    asks: !!(row || body) && !s.ctx.readOnly && !s.ctx.cityhall && !ctx?.setup && !["off", "held", "setup"].includes(row?.state || ""),
    open: s.asking?.desk === desk ? s.asking.at : undefined,
    waits: (row?.state && ASK_WAITS[row.state]) || "",
    text: typed && (!typed.sent || refused) ? typed.text : "",
    refused,
    sent: !!s.msgs[`asked:${desk}`],
  };
}

/** Whether the page holds something written or picked, on any desk, that it could still show: until the card is closed
 *  an Undo brings it back, whoever answered. Also while something is on its way to the worker. */
export function unsent(s: DeskState, now = Date.now()): boolean {
  // a question just sent comes back when the desk refuses it
  const asking = Object.entries(s.typed).some(([id, typed]) => {
    const [desk, key] = id.split(" ");
    const a = askOf(s, desk);
    if (!key) return !!a.text.trim() || a.sent;
    const p = bodyOf(s, desk);
    return !typed.sent && !!typed.text.trim() && (!p?.items || !!p.omitted || p.items.some((c) => c.key === key));
  });
  if (asking || s.group?.out || s.gave[s.press?.by ?? ""] || Object.entries(s.said).some(([label, x]) => x.trim() && (s.group?.label === label || s.labels.some((l) => l.name === label))) || s.broadcast.sending || s.broadcast.text.trim()) return true;
  return Object.entries({ ...s.kept, [s.desk]: s }).some(([desk, x]) => {
    const p = bodyOf(s, desk) ?? x.payload;
    // a card is gone once the item has another or none; a desk that is off, or Manage desks, lists no items
    const gone = (k: string) => {
      // of the desk itself, another name or a change to it: gone with the desk
      if (!k.includes("@")) return desk !== MANAGE && !!s.desks && arr(s.desks.rows).length === s.desks.total && !arr(s.desks.rows).some((r) => r.id === desk);
      const it = p?.items?.find((c) => k.startsWith(`${c.key}@`));
      return it ? draftKey(it) !== k || (it.state !== "open" && it.state !== "answered") : !!p?.items && !p.omitted;
    };
    const written = [
      ...Object.entries(x.drafts || {}).filter(([, text]) => text.trim()),
      ...Object.entries(x.forms || {}).filter(([, form]) => Object.values(form).some((a) => a.picks.length || a.other.trim())),
      ...Object.entries(x.edits || {}).filter(([, mine]) => Object.keys(mine).length),
    ];
    return written.some(([k]) => !gone(k)) || Object.values(x.busy || {}).some((b) => now - b.at < 15000);
  });
}

/** Pause and Resume of a desk. */
export function pauseOf(s: DeskState, desk: string) {
  const row = arr(s.desks?.rows).find((r) => r.id === desk);
  const ctx = bodyOf(s, desk)?.ctx;
  const paused = !!row?.paused || !!ctx?.paused;
  const sent = s.pauses[desk];
  return {
    paused,
    busy: !!sent?.busy,
    refused: sent?.msg || ctx?.msgs?.pause || "",
    /** when the worker last refused one */
    refusedAt: ctx?.msgAt?.pause,
  };
}

/** A read-only page opens the desks the worker sent along: it can't ask for another. */
export const isShut = (s: DeskState, desk: string) => (s.ctx.readOnly || s.ctx.cityhall) && !s.bodies[desk];

/** All shows a card while it waits. One that was taken back, with none after it on its desk, or whose desk was turned
 *  off, makes way for the next, or with none waiting for the work. */
const settled = (s: DeskState, now: number) => (inAll(s) && (s.off || (s.payload && selOf(s).key === HOME)) ? { ...toDesk(s, ALL, now), asked: "" } : s);

/** A wide All shows a card while one waits: the longest waiting opens, but not in place of a question being written. */
function opens(s: DeskState): DeskState {
  // a desk with very many cards comes without some of them
  const came = (c: WaitingCard) => !s.bodies[c.desk] || entries(bodyOf(s, c.desk)).some((e) => e.key === c.key);
  const writes = !!s.asking && askOf(s, s.asking.desk).asks;
  const first = s.wide && s.desk === ALL && !writes && !s.group?.shown && s.waiting.find((c) => !isShut(s, c.desk) && came(c));
  return first ? { ...openCard(s, first.desk, first.key, true), armed: { key: first.key, at: Date.now() } } : s;
}

/** The card after or before the open one on All, or the first or last. */
function nextInAll(s: DeskState, to: "prev" | "next" | "first" | "last") {
  const q = queueOf(s).filter((c) => !isShut(s, c.desk));
  if (!q.length) return s;
  if (to === "first") return openCard(s, q[0].desk, q[0].key, true);
  if (to === "last") {
    const last = q[q.length - 1];
    return openCard(s, last.desk, last.key, true);
  }
  const by = to === "prev" ? -1 : 1;
  const at = placeIn(q, s.desk, selOf(s).key);
  const next = at < 0 ? undefined : q[at + by];
  return next ? openCard(s, next.desk, next.key, true) : s;
}

/** What waits, in the order the page goes through it: over every desk, or in the one desk's own order. */
export const queueOf = (s: DeskState): { desk: string; key: string }[] => (manyDesks(s) ? s.waiting : ownQueue(s));
export const ownQueue = (s: DeskState) => groups(s.payload).need.map((it) => ({ desk: s.desk, key: it.key }));

export const placeIn = (q: { desk: string; key: string }[], desk: string, key: string) => q.findIndex((c) => c.desk === desk && c.key === key);

/** The queue the open card came from: every desk's when opened from All, else the desk's own rows while it has any. */
const queueHere = (s: DeskState) => (!s.fromAll && ownQueue(s).length ? ownQueue(s) : queueOf(s));
/** When an answer held goes to the orchestrator; 0 for one that is not held. */
export const heldUntil = (s: DeskState, x: { desk: string; key: string }) => s.holds[`${x.desk} ${x.key}`]?.end ?? 0;

/** Once the worker took an answer, the next card opens: on a desk's own page the next row, else the
 *  longest waiting; after the last one the overview, or the one desk's list. UndoRow has the Undo while the answer is held. */
function onward(was: DeskState, s: DeskState, now: number): DeskState {
  const key = selOf(was).key; // others may have been taken in the same push
  const b = was.busy[key];
  const taken = isAnswer(b) && !s.busy[key] && summaryOf(s.payload, key)?.state === "answered";
  if (!taken || s.page !== "desk") return s;
  if (s.group) return { ...backToLabel(s, now), armed: { key: HOME, at: now, ms: AGAIN_MS } };
  const [q, old] = [queueHere(s), queueHere(was)];
  const at = placeIn(old, was.desk, key);
  const waits = (x: { desk: string; key: string }) => placeIn(q, x.desk, x.key) >= 0;
  // after the last row the one above it
  const next = at < 0 ? q[0] : (old.slice(at + 1).find(waits) ?? old.slice(0, at).reverse().find(waits) ?? q[0]);
  const x = next ? openCard(s, next.desk, next.key, s.fromAll) : manyDesks(s) ? toDesk({ ...s, cur: "" }, ALL, now) : { ...s, cur: HOME, view: "list" as const };
  return { ...x, armed: { key: next?.key ?? HOME, at: now, ms: AGAIN_MS } };
}

/** From a card of the open label back to the label. */
function backToLabel(s: DeskState, now?: number): DeskState {
  const { group } = s;
  return { ...(manyDesks(s) ? toDesk(s, ALL, now) : s), view: "list", group: group && { ...group, shown: true } };
}

const isAnswer = (b?: Busy) => b?.state === "open" && b.action !== "undo";
/** An answer is on its way: in words, for UndoRow once the worker holds it. */
function give(s: DeskState, key: string, b: Busy): DeskState["given"] {
  const it = summaryOf(s.payload, key);
  const what = `You answered ${it?.num ? `#${it.num}` : key}${b.action && b.action !== "submit" ? `: ${b.action}` : ""}`;
  return [...s.given.filter((x) => b.at - x.at < GIVEN_MS && !(x.desk === s.desk && x.key === key)), { desk: s.desk, key, what, at: b.at }];
}

/** The answers of this page that can still be taken back from another card, newest first. None while the open card's own
 *  answer is on its way: Undo would be meant for that one. */
export function undoable(s: DeskState, now: number) {
  const { key } = selOf(s);
  if (isAnswer(s.busy[key])) return [];
  return s.given.filter((x) => heldUntil(s, x) > now && now - x.at < GIVEN_MS && !(x.desk === s.desk && x.key === key)).reverse();
}

/** When the held answers in these desks' bodies go. The page gets a body again with every poll, its holdMs as it was
 *  when the worker wrote it, so an answer keeps the earliest end it was given. */
function holdsOf(was: DeskState["holds"], bodies: Record<string, unknown>, now: number): DeskState["holds"] {
  const out = Object.fromEntries(Object.entries(was).filter(([k]) => !(k.split(" ")[0] in bodies)));
  for (const [desk, body] of Object.entries(bodies))
    for (const it of arr((body as Payload | null)?.items)) {
      if (!it.holdMs) continue;
      const k = `${desk} ${it.key}`;
      const end = now + it.holdMs;
      out[k] = { at: it.updatedAt, end: was[k]?.at === it.updatedAt ? Math.min(was[k].end, end) : end };
    }
  return out;
}

export function reducer(s: DeskState, a: Action): DeskState {
  if ((a.type === "msg" || a.type === "busy" || a.type === "draft" || a.type === "added") && a.desk && a.desk !== s.desk) {
    const there = step({ ...s, ...perDesk(initialState), ...s.kept[a.desk] }, a);
    return { ...s, kept: { ...s.kept, [a.desk]: perDesk(there) } };
  }
  let next = step(s, a);
  // a label's cards are of every desk: they show on All, or on the only desk
  if (next.group && (next.group.shown ? manyDesks(next) && next.desk !== ALL : next.page !== "desk" || next.view !== "card")) next = { ...next, group: null };
  next = opens(next);
  return next.aside && next.aside !== selOf(next).key ? { ...next, aside: "" } : next;
}

/** The desk's body, as the worker sent it. */
function show(s: DeskState, body: unknown, now: number): DeskState {
  const off = offOf(body);
  const manage = manageOf(body);
  if (manage) {
    // a click here is answered when its token comes back, or by a refusal
    const b = s.busy[MANAGE];
    const done = b && (manage.msgAt !== s.manage?.msgAt || now - b.at > 15000);
    const x = manage.design;
    const had = x && s.read[x.n];
    // one that the maintainer asked for takes the old one's place, and so does the whole of one that came cut
    const read = x && (!had || had.asked !== x.asked || (had.rev === x.rev && had.cut)) ? { ...s.read, [x.n]: x } : s.read;
    return { ...s, manage, read, off: null, payload: null, lastRev: initialState.lastRev, busy: done ? without(s.busy, MANAGE) : s.busy };
  }
  if (off) {
    // a Turn on or Turn off is answered by the desk's new state or a refusal
    const b = s.busy.power;
    const done = b && (b.state === "false" || off.msgAt !== s.off?.msgAt || now - b.at > 15000);
    let busy = done ? without(s.busy, "power") : s.busy;
    if (off.msgAt !== s.off?.msgAt) busy = without(busy, MANAGE); // a refused change to it
    // a worker that starts later counts its revisions afresh
    return { ...s, off, page: "desk", manage: null, payload: null, lastRev: initialState.lastRev, busy };
  }
  const x = s.off || s.manage ? { ...s, off: null, manage: null } : s;
  return step(x, { type: "payload", payload: body as Payload, err: "", now });
}

function step(s: DeskState, a: Action): DeskState {
  switch (a.type) {
    case "wide":
      return s.wide === a.wide ? s : { ...s, wide: a.wide };
    case "connected":
      return { ...s, connected: true };
    case "context": {
      const x = { ...s, ctx: { ...s.ctx, ...a.ctx } };
      // every push repeats the link: only another one moves the page
      return x.ctx.link !== s.ctx.link ? jump(x, x.ctx.link) : x;
    }
    // a tab, or a row of the overview: the desk's list on a phone, with the card it had beside it elsewhere
    case "desk": {
      const id = place(s, a.id);
      // what was asked of the worker is not to lead back from the overview
      return { ...toDesk({ ...s, group: null, went: null }, id), view: "list", ...(id === ALL ? { asked: "" } : {}) };
    }
    case "card":
      return { ...openCard(s, a.desk, a.key, a.fromAll), went: null, group: a.fromLabel && s.group ? { ...s.group, shown: false } : null };
    case "label":
      if (!a.label) return { ...s, group: null };
      if (s.group?.label !== a.label) s = { ...s, group: { label: a.label, shown: true, rows: null, ticks: {} } };
      return { ...backToLabel(s), page: "desk" };
    case "labelled": {
      const g = s.group;
      if (g?.label !== a.label) return s;
      // all are ticked as it opens; one that is new or changed since was not read, so it is not
      const ticks = Object.fromEntries(a.rows.map((c) => [cardId(c), g.ticks[cardId(c)] ?? !g.rows]));
      return { ...s, group: { ...g, rows: a.rows, ticks: { ...g.ticks, ...ticks }, why: g.rows ? g.why : "" } }; // before the first rows it says they could not be read
    }
    case "group":
      return s.group ? { ...s, group: { ...s.group, ...a.is } } : s;
    case "said":
      return { ...s, said: a.text ? { ...s.said, [a.label]: a.text } : without(s.said, a.label) };
    case "gave":
      s = { ...s, gave: { ...s.gave, [a.by]: { label: a.label, text: a.text } } };
      return a.all && wordsFor(s, a.label).trim() === a.text ? { ...s, said: without(s.said, a.label) } : s;
    case "back":
      s = { ...s, went: null };
      if (s.group) return backToLabel(s);
      return s.fromAll ? step(s, { type: "desk", id: ALL }) : { ...s, view: "list" };
    case "step": {
      const q = queueOf(s);
      const at = placeIn(q, s.desk, selOf(s).key);
      const to = at < 0 ? undefined : q[at + a.by];
      return to ? openCard(s, to.desk, to.key, s.fromAll) : s;
    }
    case "reread": {
      const x = s.manage?.design;
      return x?.n === a.n ? { ...s, read: { ...s.read, [a.n]: x } } : s;
    }
    case "move":
      return { ...s, moves: [...s.moves, a.move], desks: s.desks && moved(s.desks, [a.move]), unmoved: "" };
    case "moved": {
      const moves = s.moves.filter((m) => m.by !== a.by);
      return { ...s, moves, desks: s.sent && moved(s.sent, moves), unmoved: a.why };
    }
    case "asked":
      return { ...s, asked: a.by };
    // none: aoe's Desks row, while the page was open on a link
    case "link":
      s = { ...s, ctx: { ...s.ctx, link: a.link } };
      return a.link ? jump(s, a.link) : step(s, { type: "desk", id: ALL });
    case "found":
      return found(s, a.seq, a.got);
    case "seen":
      return s.went?.seq === a.seq ? { ...s, went: { ...s.went, seen: true, folded: a.folded } } : s;
    case "selection":
      return { ...s, pane: a.pane };
    case "aside":
      return { ...s, aside: a.on ? selOf(s).key : "" };
    case "asking":
      return { ...s, asking: a.at };
    case "hadAsked":
      return { ...s, hadAsked: { ...s.hadAsked, [a.desk]: yoursOn(s, a.desk) } };
    case "broadcast":
      return { ...s, broadcast: { ...s.broadcast, ...a.is } };
    case "typed":
      if (!a.sent) return { ...s, typed: { ...s.typed, [a.desk]: { text: a.text, was: refusalAt(s, a.desk) } } };
      // another one was typed while this one was on its way
      if (s.typed[a.desk]?.text !== a.text) return s;
      return reopened({ ...s, typed: { ...s.typed, [a.desk]: { ...s.typed[a.desk], sent: true } } });
    case "entry": {
      if (!a.body) return { ...s, err: a.err };
      const f = a.body as Frame;
      if (f.desks?.elsewhere) return { ...s, desks: f.desks, err: "" }; // the page stays where it is, for when the desks are here
      const was = s;
      const moves = s.moves.filter((m) => f.desks?.named?.[m.by] === undefined);
      s = { ...s, moves, sent: f.desks || s.sent, desks: f.desks ? moved(f.desks, moves) : s.desks, waiting: arr(f.waiting), labels: arr(f.labels), press: press(s, f.press, a.now), progress: f.progress || {}, bodies: f.bodies || {}, viewed: arr(f.viewed), holds: holdsOf(s.holds, f.bodies || {}, a.now), acks: f.acks || {}, err: "" };
      s = messaged(reopened(reworded(s)));
      if (f.desks && !f.desks.need && was.desks?.need !== 0) s.quiet += 1;
      // the desk this page's last click led to: another one than it asked for, once that one is gone
      const led = s.asked ? f.acks?.[s.asked] : undefined;
      if (led) s = { ...s, asked: "", busy: without(s.busy, MANAGE) };
      const to = place(s, led || s.desk || ALL);
      if (to !== s.desk) return toDesk(s, to, a.now);
      const body = s.bodies[s.desk];
      return body ? settled(onward(was, show(s, body, a.now), a.now), a.now) : s;
    }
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
      // the saved layout likewise, so a change made here stays until the worker sends it back
      const lay = p.ctx?.layout || {};
      if (!s.payload || JSON.stringify(lay) !== JSON.stringify(s.payload.ctx?.layout || {}))
        s = { ...s, layout: { width: typeof lay.listWidth === "number" ? lay.listWidth : null } };
      let { busy, lastRev } = s;
      if (rev !== lastRev) {
        lastRev = rev;
        busy = { ...busy };
        // a message the worker wrote since the last revision (a refusal) answers the click too
        const said = (k: string) => (p.ctx?.msgAt?.[k] ?? 0) !== (s.payload?.ctx?.msgAt?.[k] ?? 0);
        for (const [k, b] of Object.entries(busy)) {
          if (/^ask(desk)?:/.test(k)) continue; // a question is on its way until its answer, which clears it
          const old = a.now - b.at > 15000;
          if (k === MANAGE) {
            // the page goes to Manage desks once the change is taken
            if (said(k) || old) delete busy[k];
          } else if (k === "retry") {
            if (said(k) || old || p.orch?.status !== "blocked") delete busy[k];
          } else if (k === "project") {
            if (said(k) || old || !p.ctx?.step?.project) delete busy[k];
          } else if (k === "power") {
            if (said(k) || old || b.state === "true") delete busy[k];
          } else if (k === "notify") {
            if (said(k) || old || String(!!p.ctx?.notify) === b.state) delete busy[k];
          } else if (k === "orch") {
            const own = (p.ctx?.orchSession?.own ?? {}) as Record<string, string | undefined>;
            let saved: Record<string, string>;
            try {
              saved = JSON.parse(b.state ?? "{}") as Record<string, string>;
            } catch {
              saved = {};
            }
            const done = Object.keys(saved).length > 0 && Object.entries(saved).every(([fld, v]) => (own[fld] ?? "") === v);
            if (said(k) || old || done) delete busy[k];
          } else {
            const c = summaryOf(p, k);
            if (!c || c.state !== b.state || c.updatedAt !== b.updatedAt || said(k) || old) delete busy[k];
          }
        }
      }
      let x: DeskState = { ...s, payload: p, err: a.err, busy, lastRev, cache: remember(s.cache, p) };
      // a deep link that arrived before its item: show it once it is here
      if (x.cur && !s.payload && entries(p).some((e) => e.key === x.cur)) x = { ...pick(x, x.cur), group: x.group };
      const sel = selOf(x);
      if (s.payload && s.cur && sel.key && sel.key !== s.cur) x = { ...x, armed: { key: sel.key, at: a.now } };
      return { ...x, cur: sel.key, idx: sel.idx, fromNeed: sel.entry ? sel.entry.group === "need" || x.fromNeed : x.fromNeed };
    }
    case "go": {
      if (s.group?.shown) return s;
      if (inAll(s)) return nextInAll(s, a.to);
      const list = entries(s.payload, s.folded);
      if (!list.length) return s;
      const at = list.findIndex((e) => e.key === selOf(s).key);
      const i =
        a.to === "first"
          ? 0
          : a.to === "last"
            ? list.length - 1
            : Math.max(0, Math.min(list.length - 1, at < 0 ? 0 : at + (a.to === "prev" ? -1 : 1)));
      return list[i].key === s.cur ? s : pick(s, list[i].key);
    }
    // the open desk's tab: back from its own page or its Instructions, else the cards from the top, with the first that needs you
    case "home": {
      s = { ...s, group: null };
      if (s.page !== "desk") return { ...s, page: "desk" };
      const first = groups(s.payload).need[0];
      return { ...(first ? pick(s, first.key) : s), view: "list", fromAll: false };
    }
    case "select":
      return { ...pick(s, a.key), went: null, page: "desk", view: a.view ? "card" : s.view, fromAll: false };
    case "fold":
      return { ...s, folded: { ...s.folded, [a.group]: a.folded } };
    case "layout":
      return { ...s, layout: { width: a.width } };
    case "view":
      return s.view === a.view ? s : { ...s, view: a.view };
    case "page":
      return s.page === a.page ? s : { ...s, page: a.page };
    case "draft":
      return { ...s, drafts: a.text ? { ...s.drafts, [a.key]: a.text } : without(s.drafts, a.key) };
    case "added": {
      const same = (["agent", "model"] as const).every((k) => (s.drafts[`new:${k}`] || "") === (a.runs[k] || ""));
      return same ? { ...s, drafts: without(s.drafts, "new:agent", "new:model") } : s;
    }
    case "form":
      return {
        ...s,
        forms: { ...s.forms, [a.key]: { ...(s.forms[a.key] || {}), [a.qid]: a.value } },
        question: { ...s.question, [a.key]: a.qid },
      };
    case "reply": {
      const mine = { ...(s.edits[a.key] || {}) };
      if (a.value && (a.value.skip || a.value.body !== undefined)) mine[a.i] = a.value;
      else delete mine[a.i];
      return { ...s, edits: { ...s.edits, [a.key]: mine } };
    }
    case "question":
      return { ...s, question: a.id ? { ...s.question, [a.key]: a.id } : without(s.question, a.key) };
    case "toggle":
      return { ...s, open: a.open ? { ...s.open, [a.key]: true } : without(s.open, a.key) };
    case "msg":
      return { ...s, msgs: a.text === null ? without(s.msgs, a.key) : { ...s.msgs, [a.key]: a.text } };
    case "busy":
      if (a.busy && isAnswer(a.busy)) s = { ...s, given: give(s, a.key, a.busy) };
      return { ...s, busy: a.busy ? { ...s.busy, [a.key]: a.busy } : without(s.busy, a.key) };
    case "listing":
      return { ...s, listing: a.action };
    case "pause":
      return { ...s, pauses: { ...s.pauses, [a.desk]: { busy: a.busy, msg: a.msg } } };
  }
}

// ---- words about the desk ----------------------------------------------------------------

/** How many characters of an earlier card show in the History before Show all. */
export const ASKED_SHOWN = 240;

/** [shown, rest]: text cut at the last line break before n; rest is "" when it all fits. */
export function cutAtLine(text: string, max: number): [string, string] {
  if (text.length <= max) return [text, ""];
  const head = text.slice(0, max);
  const at = head.lastIndexOf("\n");
  const cut = at > 0 ? at : max;
  return [text.slice(0, cut).trimEnd(), text.slice(cut).trimStart()];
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
  const step = p.ctx?.step;
  if (step?.state === "failed")
    return { tone: "err", label: "Failed", sub: step.project ? "needs a project" : step.again ? "retrying" : step.paused ? "paused" : step.session ? "open its session" : "needs Retry" };
  if (o.status === "blocked") return { tone: "err", label: "Stopped", sub: "needs Retry" };
  if (paused) {
    const until = p.ctx?.schedulePausedUntil;
    if (until) return { tone: "warn", label: "Paused", sub: `until ${dayClock(until)}` };
    return { tone: "warn", label: "Paused", sub: `since ${clock(paused)}` };
  }
  if (o.status === "no_projects") return { tone: "warn", label: "No projects", sub: "nothing to watch" };
  if (o.status === "unavailable") return { tone: "err", label: "Orchestrator unavailable", sub: "retrying" };
  if (o.status === "waiting") return { tone: "warn", label: "Orchestrator waits", sub: "open its session" };
  if (o.status === "unsent") return { tone: "warn", label: "Orchestrator waits", sub: "for your unsent text" };
  if (step?.state === "ready") return { tone: "warn", label: "Ready", sub: "for your answers" };
  if (o.status === "starting") return { tone: "busy", label: "Starting", sub: "the orchestrator" };
  if (o.status === "thinking") return { tone: "busy", label: "Orchestrator thinking", sub: o.queued ? "more queued" : "" };
  const last = [o.at, p.status?.lastPass].filter(Boolean).sort().pop();
  return { tone: "ok", label: "Idle", sub: last ? `since ${clock(last)}` : "" };
}

/** Who changed the instructions, as far as the desk can tell: a desk command carries no caller. */
export const changedBy = (v: RulesVersion) => (v.by === "orchestrator" ? "a desk command" : v.by === "terminal" ? "the terminal" : "the page");

/** "Changed Dec 10, 2:05 PM by a desk command: Only widgets." */
export function lastChange(v: RulesVersion | undefined, custom: boolean | undefined) {
  if (!v) return custom ? "Changed before the desk kept a history." : "No instructions yet.";
  const why = v.why || (v.kind === "reset" ? "Reset to defaults" : v.kind === "edit" ? "Edited by hand" : "");
  return `Changed ${when(v.at)} ${v.by === "orchestrator" ? "by" : v.by === "terminal" ? "in" : "on"} ${changedBy(v)}${why ? `: ${why.replace(/\.$/, "")}` : ""}.`;
}

/** The name of the file the shown instructions are saved in: "build-desk-instructions.md". For the text before a change
 *  it says so, with that change's time, as the note over the text does. */
export function instructionsFile(p: Payload) {
  const desk = deskTitle(p).toLowerCase().replace(/\p{Variation_Selector}/gu, "").replace(/[^\p{L}\p{M}\p{N}]+/gu, "-").replace(/^-|-$/g, "") || "desk";
  const { shows, history, version } = p.instructions!;
  const at = new Date(history?.find((v) => v.id === version?.id)?.at || "");
  const two = (n: number) => String(n).padStart(2, "0");
  const time = isNaN(at.getTime()) ? "" : `-${at.getFullYear()}-${two(at.getMonth() + 1)}-${two(at.getDate())}-${two(at.getHours())}${two(at.getMinutes())}`;
  return `${desk}-instructions${shows === "before" ? `-before${time}` : ""}.md`;
}

/** The card a question asked now is about: the open one, else the last one the item had (none: the item). */
export const askedAbout = (it: Item): number | undefined =>
  it.card?.n ?? arr(it.history).reduce<number | undefined>((n, h) => (n === undefined || h.n > n ? h.n : n), undefined);

/** The worker's message for a key (a refusal), or the page's own. */
export const msgOf = (s: { msgs: Record<string, string>; payload: Payload | null }, key: string) =>
  s.msgs[key] || (s.payload?.ctx as PayloadCtx | undefined)?.msgs?.[key] || "";

// ---- media ---------------------------------------------------------------------------------

/** The preview in the entry: a data: image, since the frame's CSP loads nothing from a URL. */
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

// ---- the tabs ----------------------------------------------------------------------------

/** What a desk's row says besides its count, whether it waits for the maintainer, and its icon on the tab. */
export const DESK_WORDS: Record<NonNullable<DeskRow["state"]>, { word: string; waits?: boolean; mark?: string }> = {
  off: { word: "Off", mark: "power" },
  held: { word: "Can't start", waits: true, mark: "triangle-alert" },
  setup: { word: "Needs setup", waits: true, mark: "circle-dashed" },
  paused: { word: "Paused", mark: "pause" },
  stopped: { word: "Stopped", waits: true, mark: "octagon-alert" },
  waits: { word: "Orchestrator waits", waits: true, mark: "circle-alert" },
  busy: { word: "Working" },
};

/** The same for a desk that is being set up. While its orchestrator starts, it waits for nobody. */
const STEP_WORDS: Partial<Record<NonNullable<DeskRow["step"]>, { word: string; waits?: boolean; mark?: string }>> = {
  starting: { word: "Starting", mark: "circle-dashed" },
  ready: { word: "Ready", waits: true, mark: "circle-alert" },
  failed: { word: "Failed", waits: true, mark: "octagon-alert" },
};

export const stateOf = (r: DeskRow) => (r.step && STEP_WORDS[r.step]) || (r.state && DESK_WORDS[r.state]);

/** What a desk does, in words (word() in places.py). */
export const deskWord = (r: DeskRow) =>
  r.state === "busy" && r.way ? `Working on ${r.way}` : r.state ? stateOf(r)!.word : r.live ? `Waiting on ${n(r.live, "Session")}` : "Idle";

export const needText = (k: number) => (k ? `${k} need${k === 1 ? "s" : ""} you` : "Nothing needs you");

/** Manage desks, with the drafts to read there. */
export const draftsText = (n: number) => `Manage desks, ${n} being designed need${n === 1 ? "s" : ""} you`;

/** The page's tabs, as aoe's header takes them, and the open one: All and each desk. One desk is
 *  a heading, with no All. Manage desks opens from All, whose tab leads back from there. */
export function tabsOf(s: DeskState): { tabs: Tab[]; selected: string } {
  const { desks } = s;
  const desk = inAll(s) ? ALL : s.desk;
  if (!desks?.total) return { tabs: [], selected: "" };
  const part = arr(desks.rows);
  const title = s.payload?.desk?.title || s.off?.title;
  // the open desk has its tab, also when the list is so long that another part of it is here
  const rows = desk === ALL || desk === MANAGE || !title || part.some((r) => r.id === desk) ? part : [{ id: desk, title, icon: s.payload?.desk?.icon }, ...part];
  if (desks.total === 1) return { tabs: [desk === MANAGE ? { id: MANAGE, title: "Manage desks" } : { id: rows[0].id, title: rows[0].title, icon: rows[0].icon }], selected: desk };
  const all: Tab = { id: ALL, title: "All", icon: "layout-grid", count: desks.need, label: `All desks, ${needText(desks.need).toLowerCase()}` };
  const of = (r: DeskRow): Tab => {
    const w = stateOf(r);
    return {
      id: r.id,
      title: r.title,
      icon: r.icon,
      count: r.need || 0,
      ...(s.ctx.readOnly || s.ctx.cityhall ? {} : { movable: true }),
      ...(w?.mark ? { mark: { icon: w.mark, tone: w.waits ? "warning" : "muted" } } : {}),
      label: [r.title, r.need ? needText(r.need) : "", w?.mark ? w.word : ""].filter(Boolean).join(", "),
    };
  };
  return { tabs: [all, ...rows.map(of)], selected: desk === MANAGE ? ALL : desk };
}

/** Desks beyond these are on the overview alone: aoe's header takes 50 tabs. */
const HEADER_DESKS = 49;

/** The tabs within the header's limits; the open one is always among them. */
export function headerTabs(s: DeskState): { tabs: Tab[]; selected: string | null } {
  const { tabs, selected } = tabsOf(s);
  const desks = tabs.filter((t) => t.id !== ALL);
  const open = desks.findIndex((t) => t.id === selected);
  const kept = desks.length > HEADER_DESKS ? new Set([...desks.slice(0, open < HEADER_DESKS ? HEADER_DESKS : HEADER_DESKS - 1), ...(open < HEADER_DESKS ? [] : [desks[open]])]) : null;
  const cut = (t: Tab) => ({ ...t, title: t.title.slice(0, 80), ...(t.label ? { label: t.label.slice(0, 200) } : {}) });
  return { tabs: tabs.filter((t) => !kept || !desks.includes(t) || kept.has(t)).map(cut), selected: selected || null };
}

/** The desk, or All, whose icon is next to the open one's in the header. */
export function besideDesk(s: DeskState, by: 1 | -1): string | undefined {
  const { tabs, selected } = headerTabs(s);
  const at = tabs.findIndex((t) => t.id === selected);
  return at < 0 ? undefined : tabs[at + by]?.id;
}
