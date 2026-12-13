// The page payload desk_core pushes (desk_core/state.py build, worker.py push; docs/framework.md
// "The page schema"). Every desk sends the same shape; its words come in `desk`.

/** open, failed: a card waits on the maintainer. decided: queued for the orchestrator (Undo).
 *  working: the orchestrator carries it out. active: no card now. set_aside: parked.
 *  done, dropped: ended. */
export type ItemState = "open" | "failed" | "decided" | "working" | "active" | "set_aside" | "done" | "dropped";

export type Tone = "go" | "stop" | "say";
export type ButtonGroup = "decide" | "send" | "aside";

/** A button a card offers now (flow.buttons). */
export interface CardAction {
  action: string;
  label: string;
  tone?: Tone;
  /** optional, required or none */
  note?: "optional" | "required" | "none";
  group?: ButtonGroup;
  /** the switch the maintainer turns on before the button acts */
  switch?: string;
  /** the card choice this button picks */
  choice?: string;
  /** it parks the item at the click: no decision to carry out */
  aside?: boolean;
  /** one more button of the action (a rewrite, say): the click carries it, no note needed */
  variant?: string;
  /** "carry": the click carries the ticked rows; "required": at least one must be ticked */
  ticks?: "carry" | "required";
  /** its label as the ticks stand: {names}, {n}, {s} and {label} filled; hide: left out with none ticked */
  ticked?: { some?: string; none?: string; hide?: boolean };
  /** the filled button while a note is typed */
  on_note?: boolean;
}

/** A text a decision posts, verbatim. */
export interface Shown {
  field: string;
  label: string;
  format?: "markdown" | "plain" | "inline";
  /** inline: review comments on lines of the diff */
  text: string | InlineComment[];
}

export interface InlineComment {
  path: string;
  line?: number;
  side?: string;
  text: string;
}

export interface Choice {
  id: string;
  label: string;
  text?: string;
  /** the orchestrator's pick */
  pick?: boolean;
}

export interface Tick {
  id: string;
  label: string;
  /** how a button label names it ({names}) */
  name?: string;
  /** a line under the label */
  text?: string;
  url?: string;
  on?: boolean;
}

/** An item's card: the summary carries kind and n, the full item the rest. */
export interface ItemCard {
  kind?: string;
  n?: number;
  body?: string;
  shown?: Shown[];
  choices?: Choice[];
  ticks?: Tick[];
  /** cut to fit the page: no click acts on it */
  cut?: boolean;
  actions?: CardAction[];
}

export interface Decision {
  action?: string;
  /** the button's label at the click */
  label?: string;
  note?: string;
  at?: string;
  takenAt?: string;
  /** the picked choice's label */
  choice?: string;
}

/** One closed card of an item, newest last. */
export interface HistoryEntry {
  kind?: string;
  n?: number;
  action?: string;
  /** the button's label at the click */
  label?: string;
  choice?: string | { id?: string; label?: string };
  note?: string;
  result?: string;
  at?: string;
}

export interface Item {
  key: string;
  title?: string;
  url?: string;
  num?: number | string;
  repo?: string;
  author?: string;
  stage?: string;
  state?: ItemState;
  note?: string;
  result?: string;
  updatedAt?: string;
  session?: string;
  setAsideAt?: string;
  closedAt?: string;
  sessionGone?: boolean;
  by?: string;
  card?: ItemCard;
  head7?: string;
  /** the recommended action */
  rec?: string;
  decision?: Decision;
  /** the intake text, on an item the maintainer added */
  idea?: string;
  history?: HistoryEntry[];
  /** a focused item cut to fit: only key, title, stage and state came */
  cut?: boolean;
  /** the list group, when the desk works it out itself */
  group?: "need" | "wait" | "done";
  /** the state line, when the desk words it itself */
  status?: { tone: "err" | "warn" | "info"; title: string; text?: string } | null;
  /** the row's chip, when the desk words it itself */
  chip?: { label: string; tone: "warn" | "err" | "quiet" | "plain"; spin?: boolean };
  /** related items and sessions, under the header */
  related?: Related[];
  /** something new on the item since the maintainer last opened it */
  badge?: string;
  /** how a row names it, when it has no number */
  ref?: string;
}

export interface Related {
  label: string;
  items?: { num?: number | string; key?: string; url?: string }[];
  text?: string;
  session?: string;
}

/** An item the orchestrator chose not to look at; Bring back asks it to. */
export interface Skip {
  key: string;
  repo: string;
  kind: string;
  num: number | string;
  reason?: string;
  at?: string;
}

export interface MediaItem {
  kind: "image" | "video" | "file";
  name?: string;
  caption?: string;
  link?: string;
  /** data: URL of the image */
  src?: string;
  /** data: URL of a video's frame */
  poster?: string;
  why?: string;
}

export interface Media {
  key: string;
  items: MediaItem[];
}

export interface Reading {
  since: string;
  repos: number;
  done: number;
  requests: number;
}

export interface GithubQuota {
  state: "low" | "used_up";
  resetAt: string;
  detail?: string;
}

export interface Status {
  lastPass?: string;
  nextPass?: string;
  reading?: Reading | null;
  readErrors?: { repo: string; reason: string; detail?: string }[] | null;
  github?: GithubQuota | null;
  disk?: { freeGB: number; floorGB: number; low: boolean } | null;
}

export type OrchStatus = "starting" | "thinking" | "idle" | "waiting" | "unavailable" | "blocked" | "no_projects";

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
}

export interface DeskSession {
  id: string;
  title?: string;
  key?: string;
  role?: string;
  since?: string;
  state?: string;
  repo?: string;
  num?: number;
  /** the item's title, for a session with no card yet */
  item?: string;
  author?: string;
  /** at work with no card yet: a row of its own in In progress */
  pending?: boolean;
  archived?: boolean;
  snoozed?: boolean;
  retired?: boolean;
  awaitingRemoval?: boolean;
}

/** The desk's own words: its title, stages, kinds and intake box. */
export interface DeskSchema {
  /** the desk's id: its page entry and the `desk` param of its actions */
  id?: string;
  title?: string;
  prefix?: string;
  stages?: { id: string; label: string }[];
  kinds?: Record<string, { label: string }>;
  /** the kinds the orchestrator may skip, by the word for one ("Pull request") */
  skips?: Record<string, string>;
  intake?: { label: string; placeholder: string } | null;
}

export interface PayloadCtx {
  rev?: number;
  repos?: string[];
  paused?: string | null;
  noProjects?: string | null;
  setup?: boolean;
  maintainer?: string | null;
  folds?: Record<string, boolean>;
  msgs?: Record<string, string>;
  msgAt?: Record<string, number>;
}

export interface Payload {
  v?: number;
  status?: Status;
  items?: Item[];
  focus?: Item | null;
  /** items left out to fit the page */
  omitted?: number;
  ctx?: PayloadCtx;
  orch?: Orch;
  sessions?: DeskSession[];
  desk?: DeskSchema;
  /** only while the page shows the Instructions view */
  instructions?: Instructions;
  /** the focused item's media pick */
  media?: Media;
  /** full items beyond the focused one */
  details?: Record<string, Item>;
  /** items the orchestrator skipped, listed under Done */
  skips?: Skip[];
}

export interface Instructions {
  text: string;
  custom?: boolean;
  history?: RulesVersion[];
  version?: { id: number; diff: string } | null;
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
  /** the page entry the dashboard opened: "desk" (Desks) or a desk's id */
  pageId?: string | null;
  link: string | null;
}

// ---- the Desks index: the "desk" page entry, beside one entry per desk ----------------------

/** One of the plugin's desks, on or off. */
export interface DeskRow {
  id: string;
  title: string;
  icon?: string;
  about?: string;
  on: boolean;
  /** on but not set up with its orchestrator yet */
  setup?: boolean;
  /** its Needs you count */
  need?: number;
  paused?: string | null;
  orch?: "starting" | "idle" | "thinking" | "waiting" | "blocked" | null;
}

/** Which desks are on, and who said so. */
export interface DeskChoice {
  /** "setting": the plugin's Desks setting (the page cannot change it); "page": chosen on the
   *  page; null: nothing chosen yet */
  from: "setting" | "page" | null;
  enabled: string[];
  /** names in the setting that match no desk */
  unknown?: string[];
}

/** An item that needs you, in the combined Home: its desk's summary plus the desk's words. */
export interface HomeItem extends Item {
  desk: string;
  stageLabel?: string;
  kindLabel?: string;
}

export interface DeskIndex {
  v?: number;
  rev?: number;
  desks: DeskRow[];
  choice?: DeskChoice;
  home?: { items: HomeItem[]; more?: number };
  /** the host limits the desks share */
  status?: { disk?: Status["disk"]; github?: GithubQuota | null };
  msgs?: Record<string, string>;
  msgAt?: Record<string, number>;
}

export interface Theme {
  appearance?: "dark" | "light";
  cssVars?: Record<string, string>;
}
