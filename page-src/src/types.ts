// The page payload desk_core pushes (one desk's `ui.state.set` slot `page`). The orchestrator
// writes every card; the page shows it and sends the maintainer's answer.

/** open: a card waits on the maintainer. answered: the maintainer answered and the orchestrator has not
 *  read it yet (Undo). active: no open card. done, dropped: ended. */
export type ItemState = "open" | "answered" | "active" | "done" | "dropped";

/** One option of a form question. */
export interface FormOption {
  label: string;
  /** a line under the label */
  text?: string;
  /** the orchestrator's recommendation */
  rec?: boolean;
}

/** One question of a card's form: every question also takes an Other answer. */
export interface FormQuestion {
  id: string;
  /** at most 12 characters */
  header: string;
  text: string;
  options: FormOption[];
  /** pick several */
  multi?: boolean;
}

/** The maintainer's answer to one question as typed so far (page state). */
export interface FormAnswer {
  picks: string[];
  /** the Other answer's text; with otherOn false it is kept but not sent */
  other: string;
  otherOn?: boolean;
}

/** A plain button the orchestrator named. */
export interface CardButton {
  label: string;
  rec?: boolean;
}

/** A reply the card's session drafted (its replies.json): where it goes and the text as it will post. */
export interface CardReply {
  i: number;
  /** a part of a drafted review: its review text (i 0) or an inline comment */
  kind?: "review" | "inline";
  pr: number;
  /** the review comment whose thread it answers */
  inReplyTo?: number;
  /** the comment it answers: its id, or its link */
  comment?: number;
  commentUrl?: string;
  path?: string;
  line?: number;
  body: string;
  /** the comment it answers, as the desk read it */
  quote?: { by: string; text: string };
}

/** The maintainer's change to one drafted reply: a new text, or skip it. */
export interface ReplyEdit {
  i: number;
  body?: string;
  skip?: boolean;
}

/** The item's card. A summary carries only n. */
export interface Card {
  n: number;
  /** Markdown and sanitized HTML; may be "" */
  body?: string;
  questions?: FormQuestion[];
  buttons?: CardButton[];
  /** a review round's drafted replies, each editable or skippable */
  replies?: CardReply[];
  /** a proposed change to the desk instructions, as a diff from the text in use */
  diff?: string;
  /** the PR got new commits after the card was written */
  outdated?: boolean;
  /** the session wrote its drafts again after the card was written */
  rewritten?: boolean;
  /** how many pictures and videos it shows */
  media?: number;
  /** cut to fit the page: no answer can be sent from it */
  cut?: boolean;
}

/** What the maintainer sent, while the item is answered. */
export interface Answer {
  n: number;
  at?: string;
  button?: string;
  text?: string;
  more?: PicRef;
  answers?: { id: string; header: string; question: string; picks: string[]; other?: string; more?: PicRef }[];
  /** the replies they edited or skipped */
  replies?: ReplyEdit[];
  /** a drafted review as they left it: "review text edited; comment 2 skipped" */
  review?: string;
  files?: FileRef[];
  /** given in the terminal view, not on the page */
  from?: "terminal";
}

/** One line of an item's feed: the orchestrator's report, or an old message of the maintainer's. */
export interface FeedEntry {
  at: string;
  by: "you" | "orch";
  text: string;
  /** the maintainer's own words when they are long: `text` is how they begin, and this is all of them */
  more?: PicRef;
  files?: FileRef[];
  /** the card a report is about */
  card?: number;
  /** a question the maintainer asked on the page */
  ask?: boolean;
  /** a question asked of the desk: the card that answered it */
  answered?: number;
  /** the orchestrator's answer to the question asked at this time */
  re?: string;
}

/** One closed card. */
export interface HistoryRecord {
  n: number;
  at?: string;
  body?: string;
  questions?: FormQuestion[];
  buttons?: CardButton[];
  /** how many drafted replies it showed */
  replies?: number;
  /** `label`: the one whose press gave it, for several cards at once */
  answer?: { at?: string; button?: string; label?: string; summary?: string; text?: string; more?: PicRef; files?: FileRef[];
  others?: { header: string; text: string; more?: PicRef }[]; review?: string; from?: "terminal" };
  closed?: "answered" | "replaced" | "withdrawn" | "ended" | "set aside";
  closedAt?: string;
  reports?: { at: string; text: string }[];
}

/** The item's context, written by the orchestrator, at the top of its card. */
export interface ItemContext {
  /** what the work is and why (markdown and the page's HTML) */
  about?: string;
  /** where it came from */
  origin?: string;
  originUrl?: string;
  /** what has happened and what the session does now */
  now?: string;
  /** the item's sessions and their aoe status */
  sessions?: { id: string; role?: string; status?: string; state?: string; archived?: boolean }[];
}

/** One reviewer's latest deciding review, as the watch stored it. */
export interface PrMove {
  by: string;
  state: string;
  at?: string;
  commit?: string;
  /** the PR head differs from that commit */
  headMoved?: boolean;
  /** the maintainer posted after that review */
  youPosted?: boolean;
  /** the maintainer's own review */
  you?: boolean;
}

/** The desk's last read of the item's PR (the GitHub watch). */
export interface PrWatch {
  pr: number;
  state: "open" | "closed" | "merged";
  ci?: "success" | "failure" | "approval" | "cancelled" | "pending" | "none";
  approved?: number;
  changes?: number;
  /** each reviewer's latest deciding review */
  moves?: PrMove[];
  /** it conflicts with its base branch, whatever its CI says */
  conflict?: boolean;
  /** the line: what needs doing now and by whom, else the PR's state (desk_core/prline.py) */
  todo: string;
  /** a line for each of the item's PRs with all the desk knows, when that is more than `todo` */
  more?: string[];
  at?: string;
  /** the last read failed: why */
  error?: string;
}

/** One pane of the active card's session panes (desk_core/panes.py). */
export type PaneId = "diff" | "terminal" | "agent" | "links";

export interface SessionPanes {
  ok?: boolean;
  key?: string;
  session?: string | null;
  error?: string;
  panes?: {
    diff?: { branch: string; base: string; text?: string; note?: string };
    terminal?: { session: string; status?: string; text?: string; note?: string };
    agent?: { session?: string; sessions?: { id: string; role?: string; title?: string; status?: string; state?: string; live?: boolean; current?: boolean }[] };
    links?: { items?: { label: string; url: string }[]; todo?: string };
  };
}

/** An item: the summary fields, and in a full item its context, card, answer, feed and history. */
export interface Item {
  key: string;
  title?: string;
  url?: string;
  num?: number | string;
  repo?: string;
  author?: string;
  stage?: string;
  state?: ItemState;
  /** the group of the list it is in */
  group?: "need" | "late" | "wait" | "waiting" | "queued" | "park" | "done";
  /** in the page's Parked group; an open card still shows in Needs you, an answer not read yet in
   *  In progress */
  parked?: boolean;
  note?: string;
  /** the line its session wrote last on why it stopped (a NEED-, PLAN-, DONE- or QUESTION line), until it works again */
  asks?: { text: string; session: string; at?: string };
  /** what the orchestrator said happens by a time; `late`: it did not, and nobody said why */
  due?: { what: string; at: string; late?: boolean };
  /** what it waits for; `old`: longer than it should */
  waits?: { for: string; since: string; old?: boolean };
  result?: string;
  /** its one status, from what the desk knows (status_line in state.py); absent once it ended */
  line?: { of: "answer" | "card" | "asks" | "pr" | "session" | "waits" | "note" | "idle" | "stage" | "none"; text: string; at?: string };
  updatedAt?: string;
  /** how long its answer still waits before the orchestrator hears of it, in ms when this came */
  holdMs?: number;
  /** its last answer and when it was given, for the list row, also once the orchestrator read it;
   *  absent on an ended item: its history keeps the answer */
  lastAnswer?: { at?: string; summary: string };
  session?: string;
  closedAt?: string;
  sessionGone?: boolean;
  card?: Card;
  /** when the feed last grew (the summary), so a cached full item is known stale */
  lastFeed?: string;
  /** the item is a message of the maintainer's to the desk: where its answer is, and when they last wrote (the summary) */
  message?: { status: string; at: string };
  context?: ItemContext;
  /** its PR, when `url` is another link, such as the issue it began as (full item only) */
  prUrl?: string;
  /** the session panes this item has, in the order the page shows them (full item only) */
  panes?: PaneId[];
  /** the PR's state from the desk's last read (full item only) */
  watch?: PrWatch;
  answer?: Answer;
  feed?: FeedEntry[];
  history?: HistoryRecord[];
}

/** A large form of a picture, or a long text, which the page asks the worker for (pictures.ts). */
export interface PicRef {
  id: string;
  type: string;
  size: number;
}

/** A file the maintainer attached to a question or an answer. */
export interface FileRef extends PicRef {
  name: string;
}

export interface MediaItem {
  kind: "image" | "video" | "file";
  name?: string;
  caption?: string;
  link?: string;
  /** data: URL of the image's small preview */
  src?: string;
  /** https address of a picture in a text: the page's own, never from the worker */
  web?: string;
  /** data: URL of a small frame of a video */
  poster?: string;
  /** the original's size in pixels */
  w?: number;
  h?: number;
  /** the sharp picture, and the file as the session wrote it when that shows more: only a worker request brings it */
  full?: PicRef;
  orig?: PicRef;
  /** a sharp frame of the video, the video as an MP4 with its sound, and as a silent animated image */
  still?: PicRef;
  film?: PicRef;
  play?: PicRef;
  /** the video's length in seconds, when the animated image leaves some of it out and the MP4 does not */
  secs?: number;
  /** the worker is still making the large forms */
  wait?: boolean;
  /** what the maintainer has to know of what it shows: a shortened video */
  note?: string;
  why?: string;
}

/** A list aoe gives, or why there is none. "later": aoe learns it when the agent first runs in the structured view; "unasked": aoe
 *  could not ask the agent; null: nothing is known of it yet. */
export type Listed<T> = T[] | "reading" | "failed" | "later" | "unasked" | null;

/** What a desk's orchestrator can run on (desk_core/choices.py). `gone`: the agents in use that are not offered, and why. */
export interface Choices {
  agents: Listed<{ id: string; custom?: boolean; deprecated?: boolean }>;
  models: Listed<{ id: string; name: string }>;
  gone: Record<string, { mark: string; why: string }>;
  reading: boolean;
  /** what a new desk runs on when nothing is chosen for it */
  base?: { agent: string; model: string };
}

export interface Media {
  key: string;
  /** the card it is of */
  n?: number | null;
  items: MediaItem[];
}

/** Bytes of a file, as the reply to the page's request. */
export interface Piece {
  at?: number;
  size?: number;
  b?: string;
  /** no open card shows that file any more */
  gone?: boolean;
}

export interface Status {
  lastPass?: string;
  disk?: { freeGB: number; floorGB: number; low: boolean; } | null;
  /** The disk sandboxes write to, where that is not the host's own; there only while it is low. */
  sandboxDisk?: { freeGB: number; floorGB: number; low: boolean; runtime: string };
}

export type OrchStatus = "starting" | "thinking" | "idle" | "waiting" | "unsent" | "unavailable" | "blocked" | "no_projects";

export interface Failure {
  code?: string;
  reason?: string;
  hint?: string;
}

/** The orchestrator's state (orchestrator.py public). */
export interface Orch {
  status?: OrchStatus;
  reason?: string;
  session?: string | null;
  gen?: number;
  genStarted?: string | null;
  turns?: number;
  at?: string | null;
  queued?: boolean;
  failure?: Failure | null;
  blocked?: boolean;
  /** its pane shows a billing, quota or API error it stopped on (stall alerts) */
  stall?: { kind: "quota" | "error"; line: string; at?: string } | null;
}

export interface DeskSession {
  id: string;
  title?: string;
  key?: string;
  role?: string;
  since?: string;
  state?: string;
  /** its agent works now */
  live?: boolean;
  repo?: string;
  num?: number;
  item?: string;
  author?: string;
  pending?: boolean;
  archived?: boolean;
  snoozed?: boolean;
  retired?: boolean;
  awaitingRemoval?: boolean;
}

export interface Stage {
  id: string;
  label: string;
  /** its items are listed in this group, not under In progress */
  group?: "waiting" | "queued";
}

/** The desk's own words: its title and stages. */
export interface DeskSchema {
  /** the desk's id: the `desk` param of its actions */
  id?: string;
  title?: string;
  /** a lucide icon's name */
  icon?: string;
  prefix?: string;
  stages?: Stage[];
}

export interface SetupStep {
  /** paused: nothing starts until the desk is resumed */
  state: "starting" | "ready" | "failed" | "paused";
  since?: string | null;
  /** its orchestrator's session, once there is one */
  session?: string;
  /** ready: the seconds its start took */
  took?: number;
  /** failed: the last lines of the desk's own log */
  log?: string[];
  /** why it did not start, as it was told, and what to do about it */
  reason?: string;
  hint?: string;
  /** the desk tries once more by itself */
  again?: boolean;
  /** the same, once the paused desk is resumed */
  paused?: boolean;
  /** no project is registered; `folders`: repositories to choose one from */
  project?: boolean;
  folders?: string[];
  /** about the folder chosen there: it has no git */
  note?: string;
}

export interface PayloadCtx {
  rev?: number;
  paused?: string | null;
  schedule?: { days: number[]; start: string; end: string } | null;
  schedulePausedUntil?: string | null;
  scheduleHoldUntil?: string | null;
  noProjects?: string | null;
  setup?: boolean;
  /** how far the setup of a desk with no instructions is */
  step?: SetupStep;
  /** its open cards and its work sessions, while it is set up */
  holds?: [number, number];
  maintainer?: string | null;
  folds?: Record<string, boolean>;
  /** the card list's width (px) and hidden state on a desktop, as last left */
  layout?: { listWidth?: number };
  /** what the maintainer types to the orchestrator is not about the focused card */
  aside?: boolean;
  /** whether each new card on this desk sends a notification */
  notify?: boolean;
  /** this desk's orchestrator agent/model override, the global values it falls back to, what runs now and the saved target */
  orchSession?: {
    own: { agent?: string; model?: string };
    global: { agent: string; model: string };
    running?: boolean;
    now: { agent: string; model: string } | null;
    target: { agent: string; model: string };
  };
  /** minutes between two batches of them, 0 right away; null: as all desks (`everyAll`) */
  every?: number | null;
  everyAll?: number;
  /** the last one went through an aoe that sends nothing to a phone */
  noPhone?: boolean;
  /** the maintainer's open PRs that no item names, the first of `n` */
  loose?: { n: number; rows: { repo: string; num: number; title: string }[] };
  msgs?: Record<string, string>;
  msgAt?: Record<string, number>;
}

/** What a desk's tab and its row on the overview say. */
export interface DeskRow {
  id: string;
  title: string;
  icon?: string;
  /** its orchestrator's session */
  orch?: string;
  /** cards that need the maintainer */
  need?: number;
  /** held: it could not start. stopped, waits, busy: its orchestrator stopped, shows a prompt, or works */
  state?: "off" | "held" | "setup" | "paused" | "stopped" | "waits" | "busy";
  /** while it is set up: what it does, and how many questions its orchestrator asks first (0: not known) */
  about?: string;
  questions?: number;
  /** how far its setup is, in place of the state's word */
  step?: SetupStep["state"];
  /** also while its state says that it stopped or waits */
  paused?: boolean;
  /** why it stopped or could not start */
  why?: string;
  /** how many items are in progress (not waiting, queued or parked), and the title of the first */
  way?: number;
  first?: string;
  /** how many of them are late, also those its box has no row for */
  late?: number;
  /** its sessions at work, and its parked items */
  live?: number;
  left?: number;
  /** the maintainer's own desk, not a starter: its definition can be edited */
  own?: boolean;
  /** whether it was given the last message to the desks, or what that waits for; none: it was not sent to this desk */
  told?: "read" | "waits" | "paused" | "off";
}

/** Every desk, or the part of them from `from` on that fits the page. */
export interface DeskList {
  /** the desks read no pull requests until then: GitHub's request limit is low, or reached (`used`) */
  readsWait?: { until: string; used?: boolean };
  /** aoe lists none of the desks' sessions, so they wait: how often the maintainer had it look again meanwhile, whether the last
   *  of those looks found none, and why their last click was refused */
  noneListed?: { looks: number; none?: boolean; said?: string };
  /** the MB left on a disk that is almost full: nothing new is taken */
  diskLeft?: number;
  rows: DeskRow[];
  from: number;
  total: number;
  /** the last message to the desks: how it begins, and how many it went to */
  message?: { at: string; text: string; n: number };
  /** cards that need the maintainer, across every desk */
  cards: number;
  /** and what waits in all, with the desks that stopped or are not set up */
  need: number;
  /** desks being designed that need the maintainer */
  drafts?: number;
  /** the first of them */
  designs?: Pick<Design, "title" | "icon" | "state">[];
  /** the token of a page's rename or message to the desks, and why it was not taken, or "" */
  named?: Record<string, string>;
  /** what to say when another Desks program has the desks: then there is nothing else */
  elsewhere?: string;
}

/** A card that waits for the maintainer, in a line. */
export interface WaitingCard {
  desk: string;
  key: string;
  title?: string;
  num?: number;
  repo?: string;
  /** since when */
  at?: string;
  /** what it asks */
  ask?: string;
}

/** A card of a label, as the worker gives it when the label is open. */
export interface LabelCard extends WaitingCard {
  /** its card's number */
  n: number;
  buttons: string[];
  /** the button it recommends */
  rec?: string;
}

/** The newest answer to several cards of a label with some of it unread; without one, only `said`. */
export interface Press {
  by?: string;
  label?: string;
  /** the button's words */
  what?: string;
  /** cards whose answer no orchestrator has read yet */
  left: number;
  /** how long the orchestrators still wait for it */
  ms?: number;
  /** the last press or Undo: how many cards it answered or took back, and which it did not reach or could not take back */
  said: { by: string; n?: number; back?: number; note?: string };
}

/** A job of a desk on the overview: in progress, or left for now. */
export interface ProgressRow {
  key: string;
  title: string;
  num?: number;
  /** the one thing to say of it: its stage, or what it waits for */
  status?: string;
  /** since when; none for an item from before the worker kept that */
  at?: string;
  /** a message of the maintainer's to the desk: the first ones, `at` when they last wrote */
  you?: boolean;
  /** its answer is on an open card, so it is not counted as in progress */
  open?: boolean;
  /** parked: the last ones, not counted as in progress */
  left?: boolean;
  /** when its last card asked the maintainer */
  asked?: string;
  /** a session of it works */
  live?: boolean;
  /** when its promise was due, once that is late */
  late?: string;
}

/** A desk's jobs, as many as fit (`way` and `left` of its row have them all), and what it finished today: how many, and the last ones. */
export interface DeskProgress {
  rows?: ProgressRow[];
  done?: DoneRows;
}
export interface DoneRows {
  n: number;
  /** none from an older worker, which sends the titles alone */
  rows?: { key: string; title: string; result?: string }[];
}

/** A done card the page was not sent: `desks.media {desk, done: true}` lists them. */
export interface OmittedDone {
  key: string;
  title: string;
  result?: string;
  closedAt?: string;
}

/** A tab, as aoe's header takes it (the `header.tabs` request). */
export interface Tab {
  id: string;
  title: string;
  icon?: string;
  count?: number;
  /** a small icon after the count */
  mark?: { icon: string; tone: "muted" | "warning" };
  /** it can be dragged; an older aoe does not know that */
  movable?: boolean;
  /** the tooltip and accessible name */
  label?: string;
}

/** The page's entry: what every open page reads, whichever desk it shows. */
export interface Frame {
  v?: number;
  desks?: DeskList;
  /** what waits on every desk, the longest waiting first; all of it, or as much as fits */
  waiting?: WaitingCard[];
  /** the labels that more than one waiting card has */
  labels?: { name: string; n: number }[];
  press?: Press;
  /** what is in progress on the desks of the list */
  progress?: Record<string, DeskProgress>;
  /** the desks the open pages show, the last one opened first */
  viewed?: string[];
  /** the token of a page's click, and the desk it led to */
  acks?: Record<string, string>;
  /** by desk (and "manage", Manage desks): those shown, and the others while they fit */
  bodies?: Record<string, Payload | DeskOffBody | ManageBody>;
  /** counts what the worker sent */
  rev?: number;
}

export interface Payload {
  v?: number;
  status?: Status;
  /** the orchestrator's order, ended items last */
  items?: Item[];
  focus?: Item | null;
  /** full items beyond the focused one */
  details?: Record<string, Item>;
  /** items left out to fit the page */
  omitted?: number;
  /** done cards left out to fit the page, for the Done section's "show more" */
  omittedDone?: number;
  /** revision of the omitted done rows (key, title, result, closedAt), to refetch them when they change */
  omittedDoneRev?: string;
  ctx?: PayloadCtx;
  orch?: Orch;
  sessions?: DeskSession[];
  desk?: DeskSchema;
  /** only while the page shows the Instructions view */
  instructions?: Instructions;
  /** the focused item's media pick */
  media?: Media;
  /** the last lines of every item's updates, the newest first; left out when the entry is full */
  latest?: { key: string; at: string; by?: "you" | "orch"; text: string }[];
}

export interface Instructions {
  text: string;
  custom?: boolean;
  history?: RulesVersion[];
  /** the version History has open; `before`: the text it replaced can be shown */
  version?: { id: number; diff: string; before?: boolean } | null;
  /** `text` is the one the open version replaced, not the one in use */
  shows?: "before";
}

export interface RulesVersion {
  id: number;
  at: string;
  by: string;
  kind: string;
  why: string;
}

export interface Context {
  readOnly: boolean;
  cityhall: boolean;
  pluginId: string | null;
  /** the page entry the dashboard opened; an older aoe names none */
  pageId?: string | null;
  /** "<desk>" or "<desk>.<item>" */
  link: string | null;
  /** another version of this page is installed, and `reload` loads it */
  pageUpdated?: boolean;
  /** aoe lets the page load `https:` images */
  webImages?: boolean;
}

/** The page on a desk that is off or held back: no payload. */
export interface DeskOffBody  {
  v?: number;
  off: true;
  id?: string;
  /** the desk's title, "Build desk" */
  title?: string;
  /** why it has not started, when it was not turned off */
  why?: string;
  /** the page can turn it on; false: `why` has to be put right first */
  turnOn?: boolean;
  /** the last click the worker refused, and when */
  msg?: string;
  msgAt?: number;
}

export interface Design {
  n: number;
  title: string;
  icon?: string;
  /** the desk it changes; none for a new one */
  desk?: string;
  /** fixing: its draft can't be used yet. ready: to approve.
   *  asks: its session shows a prompt */
  state: "starting" | "working" | "asks" | "fixing" | "ready" | "failed";
  why?: string;
  session?: string;
}

/** What the designer wrote: what approving it makes the desk. */
export interface DeskDraft {
  title: string;
  icon: string;
  about: string;
  stages: Stage[];
  roles: { name: string; brief: string; branch: string; files: { name: string; urgent: boolean }[] }[];
  rules: string;
  /** what it asks first, and what its instructions hold after that */
  setup: [string, string];
}

/** A draft to approve. `asked` grows with each draft the maintainer asked for. */
export interface DraftBody {
  n: number;
  rev: string;
  asked: number;
  draft: DeskDraft;
  cut?: boolean;
  path?: string;
}

/** Manage desks, where they are chosen, added and removed; also what there is with no desk. */
export interface ManageBody {
  v?: number;
  manage: true;
  /** minutes between two batches of notifications, for the desks without their own; 0 right away */
  every?: number;
  /** the starter desks that are not there, to add */
  starters?: { id: string; title: string; icon?: string; about?: string; examples?: [title: string, status: string][] }[];
  /** what each listed desk is for, in a line */
  about?: Record<string, string>;
  /** what a listed desk holds that removing it leaves: its open cards, its work sessions */
  counts?: Record<string, [number, number]>;
  /** the last one first; `at`: YYYYMMDD-HHMMSS */
  removed?: { folder: string; id: string; title: string; icon?: string; at: string }[];
  /** how many more there are, and the folder that has them */
  older?: number;
  where?: string;
  /** desks the designer drafts, or a change to one (`desk`), in the order they were asked for */
  designs?: Design[];
  /** one of them in full: its draft */
  design?: DraftBody;
  /** how many more there are than fit */
  moreDesigns?: number;
  /** why the last click did nothing, and when */
  msg?: string;
  msgAt?: number;
}

export interface Theme {
  appearance?: "dark" | "light";
  cssVars?: Record<string, string>;
}
