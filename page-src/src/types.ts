// The page payload review_desk/state.py publishes with ui.state.set, and the bridge's pushes.

export type Kind = "pr" | "issue" | "merge" | "stale" | "ci";
/** decided: the maintainer clicked and the orchestrator has not taken it yet (Queued, Undo);
 *  working: the orchestrator is carrying it out through the guarded commands. */
export type CardState = "open" | "failed" | "decided" | "working" | "with_reviewer" | "set_aside" | "done" | "closed";

export interface Decision {
  action?: string;
  reason?: string;
  /** a decide click's note: the orchestrator changes the text to do what it says */
  note?: string;
  /** when the orchestrator took it (decided -> working) */
  takenAt?: string;
  /** send_back: the verdict the reviewer rewrites the draft as */
  rewrite?: string;
  at?: string;
  dismiss?: string[];
  picks?: string[];
}

export interface StaleBlock {
  login: string;
  head7?: string;
  why?: string;
}

export interface CiItem {
  num: number | string;
  title?: string;
  author?: string;
  url?: string;
  head7?: string;
  risk?: string;
  first?: boolean;
  approved?: boolean;
  since?: string;
  note?: string;
}

export interface Inline {
  path: string;
  line: number | string;
  text: string;
}

export interface QA {
  q: string;
  a: string;
}

export interface Checks {
  state: "green" | "failing" | "pending" | "none";
  failing?: string[];
  pending?: string[];
  /** "passed": GitHub would merge, so every required check passed */
  required?: string;
}

/** A card's summary; the focused card also carries the full fields below. */
export interface Card {
  /** `owner/repo#17`, `#i52`, `#m40`, `#s33` or `#ci` after the repository */
  key: string;
  repo?: string;
  kind?: Kind;
  num: number | string;
  title?: string;
  author?: string;
  url?: string;
  head7?: string;
  state?: CardState;
  rec?: string;
  recNote?: string;
  fit?: string;
  verdict?: string;
  blocked?: string;
  dismissOnly?: boolean;
  result?: string;
  doneAt?: string;
  decision?: Decision;
  /** what the orchestrator offers beyond the draft's verdict: "approve_queue" (Approve and queue) */
  offer?: string[];
  /** a merge card's admin merge: why it is needed and the rule it goes past */
  admin?: { why?: string; bypasses?: string };
  /** a merge card: GitHub would merge it as it is (false: only the admin merge is offered) */
  ready?: boolean;
  session?: string;
  /** state "closed": its review session was removed in aoe or forgotten */
  closed?: Closed;
  /** its review session was removed before it wrote a usable draft; the card stays, for a new review */
  sessionClosed?: { at?: string; session?: string; how?: string };
  /** back from the reviewer after a send back; seen once the card was opened */
  back?: { kind: "revised" | "answered"; at?: string; seen?: boolean };
  setAsideAt?: string;
  /** when the maintainer asked the orchestrator for a new review */
  reviewAgain?: string;
  opened?: string;
  what?: string;
  draftFor?: string;
  updatedAt?: string;
  noDraft?: boolean;
  stale?: StaleBlock[];
  items?: CiItem[];
  /** Where the orchestrator put the card; the maintainer's Bring back (pinned) wins. Absent on a
   *  card whose PR moved since the draft and that the orchestrator has not placed again. */
  section?: Section;
  /** The orchestrator's one-sentence note on the card. */
  note?: string;
  pinned?: boolean;
  headMoved?: boolean;
  /** merge cards: the base branch has a merge queue, so the click queues the PR */
  queue?: boolean;
  /** CI at the card's head, from the facts: required is known for merge cards only */
  checks?: Checks;
  /** the PR's head when it moved past the card's (headMoved) */
  movedTo?: string;
  /** what the desk is doing about a draft that can't be used as is (worker again_of) */
  again?: Again;
  /** where the PR sits in a stack of the repository's branches */
  stack?: { on?: number; next?: number[]; base?: string };
  /** whom an open PR waits on, from its facts: a change request stands at its head, or others are asked to review */
  waitOn?: "author" | "review";
  // full card only
  body?: string;
  bodyCut?: boolean;
  declineDraft?: string;
  impact?: string;
  fitNote?: string;
  findings?: string[];
  inline?: Inline[];
  qa?: QA[];
  checked?: string;
  related?: string;
  options?: string;
  stageNote?: string;
  /** the orchestrator's markdown body for the card */
  brief?: string;
}

export type Section = "needs_you" | "waiting" | "set_aside";

/** running: a new review session (its head, since when); paused: none starts while paused;
 *  asked: the maintainer asked for one; waiting: the orchestrator decides in its next turn. */
export interface Again {
  state: "running" | "paused" | "asked" | "waiting";
  session?: string;
  head7?: string;
  since?: string;
  why?: string;
}

/** how: the worker's words for what removed it; revive: asked, the orchestrator restores it
 *  from aoe's trash. */
export interface Closed {
  at?: string;
  session?: string;
  how?: string;
  was?: string;
  revive?: "asked";
}

/** Images and videos from the focused card's PR description; src only for a data: image small
 *  enough to send. */
export interface MediaItem {
  kind: "image" | "video" | "file";
  link: string;
  src?: string;
  /** a video's poster frame, a data: JPEG (aoe's page CSP plays no video) */
  poster?: string;
  alt?: string;
  /** the review's one line on what it shows */
  caption?: string;
  why?: string;
  /** who posted it, and where: the description, a comment, a review or a review comment */
  by?: string;
  where?: string;
  at?: string;
}

export interface Media {
  key: string;
  items: MediaItem[];
}

/** used_up: GitHub refused for a rate limit; low: the desk stopped below its reserve. Both
 *  read again at resetAt. */
export interface GithubQuota {
  state: "used_up" | "low";
  resetAt: string;
  detail?: string;
}

/** a GitHub read in progress: repos watched, repos read so far, requests sent so far */
export interface Reading {
  since: string;
  repos: number;
  done: number;
  requests: number;
}

export interface Status {
  lastPass?: string;
  /** when the next GitHub read is due; absent while paused or before the first read */
  nextPass?: string;
  reading?: Reading | null;
  /** one entry per repo whose read failed: a short reason, details on expand */
  readErrors?: { repo: string; reason: string; detail?: string }[] | null;
  github?: GithubQuota | null;
  /** free GB on aoe's volume; under the floor no new review starts */
  disk?: { freeGB: number; floorGB: number; low: boolean } | null;
}

/** waiting: its terminal shows a prompt only the maintainer can answer; blocked: two tries failed
 *  in a row, nothing starts until Retry; no_projects: no registered project, so none starts */
export type OrchStatus = "starting" | "thinking" | "idle" | "waiting" | "unavailable" | "blocked" | "no_projects";

/** Why a desk session went to Error: the host's code, its reason, and the fix it suggests. */
export interface Failure {
  code?: string;
  reason?: string;
  hint?: string;
}

/** The orchestrator session's state (orchestrator.py `public`). */
export interface Orch {
  status?: OrchStatus;
  reason?: string;
  session?: string | null;
  gen?: number;
  genStarted?: string | null;
  turns?: number;
  at?: string | null;
  queued?: boolean;
  /** the last failed create or session, until a later session answers */
  failure?: Failure | null;
  blocked?: boolean;
}

/** A candidate the orchestrator chose not to look at. */
export interface Skip {
  repo?: string;
  kind: "pr" | "issue";
  num: number;
  reason?: string;
}

export interface DeskSession {
  id: string;
  repo?: string;
  title?: string;
  role: "review" | "orchestrator";
  kind?: "pr" | "issue";
  num?: number;
  /** the PR or issue's title and author, and when the session was created */
  item?: string;
  author?: string;
  since?: string;
  state?: string;
  card?: string;
  retired?: boolean;
  awaitingRemoval?: boolean;
}

export interface Payload {
  v?: number;
  status?: Status;
  cards?: Card[];
  orch?: Orch;
  skips?: Skip[];
  sessions?: DeskSession[];
  focus?: Card | null;
  /** with focus: the focused card's media, when media.key is its key */
  media?: Media | null;
  /** Full cards the worker sends along with the focused one: its neighbours in the list and
   * the cards opened recently, as far as the payload budget allows. */
  details?: Record<string, Card>;
  omitted?: number;
  ctx?: {
    rev?: number;
    repos?: string[];
    /** when the maintainer paused the desk (ISO time); null while it runs */
    paused?: string | null;
    /** no desk instructions yet: the page offers to set the desk up with the orchestrator */
    setup?: boolean;
    /** the maintainer's GitHub login: the list names no author on his own items */
    maintainer?: string | null;
    /** "No registered projects in this aoe profile", or why none can be watched */
    noProjects?: string | null;
    /** the card list's sections the maintainer opened or closed (group -> folded) */
    folds?: Record<string, boolean>;
    msgs?: Record<string, string>;
    /** when each message was written (worker clock, seconds): a new one answers a click */
    msgAt?: Record<string, number>;
  };
  /** Only while the page shows the Instructions view (focus "instructions"). */
  instructions?: Instructions;
}

export interface Instructions {
  text: string;
  /** false while the defaults are in use */
  custom?: boolean;
  /** the last 50 versions, newest first */
  history?: RulesVersion[];
  /** the version History shows, with its diff from the one before */
  version?: { id: number; diff: string } | null;
}

export interface RulesVersion {
  id: number;
  at: string;
  /** "orchestrator" or "you" */
  by: string;
  /** "orchestrator", "edit", "reset" or "restore" */
  kind: string;
  why: string;
}

export interface Context {
  readOnly: boolean;
  cityhall: boolean;
  pluginId: string | null;
  link: string | null;
}

export interface Theme {
  appearance?: "dark" | "light";
  cssVars?: Record<string, string>;
}
