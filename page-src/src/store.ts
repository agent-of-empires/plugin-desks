// The desk as an external store: bridge pushes, polling, the focus action and answers all go
// through dispatch, so side effects follow state changes without React effects.
import { errText, type Bridge } from "./bridge";
import {
  answerParams,
  arr,
  askKey,
  draftKey,
  fullOf,
  initialState,
  ALL,
  askListed,
  headerTabs,
  INSTRUCTIONS,
  MANAGE,
  PAGE_ID,
  pageEntries,
  orchWay,
  pauseOf,
  reducer,
  selOf,
  ticked,
  toFind,
  tooMany,
  unsent,
  wentTo,
  wordsFor,
  type Action,
  type DeskState,
  type Found,
  type GroupName,
} from "./model";
import { askBox, createDrafts, replyBox } from "./drafts";
import { createFiles, type Draft, type Files, type Reply } from "./files";
import { createPictures, type Pictures } from "./pictures";
import { QUIET_LINES } from "./quietLines";
import type { Choices, Context, Frame, Item, LabelCard, ManageBody, Media, OmittedDone, Payload, Piece, SessionPanes } from "./types";
import { unpacked } from "./unpack";
import { writing } from "./useUnsent";
import { isPhone, isWide, watchWide } from "./usePhone";

export const POLL_MS = 3000;
/** How long a page waits before it asks again for a desk the worker does not send it. */
export const ASK_MS = 10_000;
/** How long the first look at a desk waits for the drafts kept of it. */
const DRAFTS_MS = 3000;
/** How long a page waits before it asks a second and last time for its new version. */
export const RELOAD_RETRY_MS = 10_000;
export const NOT_PUBLISHED =
  "The desks worker has not published yet. Check that the plugin is enabled and its worker is running.";

export interface DeskStore {
  get(): DeskState;
  subscribe(fn: () => void): () => void;
  dispatch(a: Action): void;
  /** Subscribe to the bridge and poll once it is open; returns the stop function. */
  start(): () => void;
  poll(): Promise<void>;
  /** show another desk, the overview (ALL) or Manage desks (MANAGE); the open one starts over at its first card */
  openDesk(id: string): void;
  /** the list of desks from this one on, when not all of them fit */
  listDesks(from: number): void;
  /** a click on Manage desks: the worker shows what it led to (true), or says why not */
  changeDesks(method: string, params: Record<string, unknown>, desk?: string): Promise<boolean>;
  /** the cards' large pictures */
  pictures: Pictures;
  /** what is attached to each box and not sent */
  files: Files;
  /** answer the item's card: a button's label, or none for Submit and Send */
  answer(key: string, button?: string): Promise<void>;
  /** take back an answer the orchestrator has not read yet */
  undo(key: string): Promise<void>;
  /** Undo of an answer given on another card: that card opens again. */
  undoGiven(desk: string, key: string): Promise<void>;
  /** ask the orchestrator about the item and its card; the answer comes on the item's feed */
  ask(key: string, card: number | undefined, text: string): Promise<boolean>;
  /** a question to the desk's orchestrator about no card */
  askDesk(desk: string, text: string): Promise<boolean>;
  /** show the cards of a label */
  openLabel(label: string): void;
  /** one answer to the ticked cards of the open label: a button's label, or none for the reply alone */
  answerLabel(button?: string): Promise<void>;
  /** take back what is unread of the last answer to a label's cards */
  undoLabel(): Promise<void>;
  /** the message to the desks, as typed, to these */
  messageDesks(desks: string[]): Promise<void>;
  /** open a session: in the split pane where aoe has one, else in place of the page; with
   *  `newTab` in a browser tab of its own (from a click, or the browser blocks it) */
  openSession(id: string, newTab?: boolean): void;
  /** the active card's session panes: diff, terminal, agent, links (desk_core/panes.py) */
  panes(desk: string, key: string): Promise<SessionPanes>;
  /** open or close a card list section, and keep it so per desk */
  setFold(group: GroupName, folded: boolean): void;
  /** the card list's width (null: the default) or hidden state, kept per desk; `later` waits
   *  that many ms for more changes before saving (keyboard steps) */
  setLayout(l: { width: number | null }, later?: number): void;
  /** History: show this version's diff (null: none); `before`: and the text it replaced */
  showVersion(id: number | null, before?: boolean): void;
  restoreInstructions(id: number): Promise<void>;
  /** Pause a desk, by default the open one (no orchestrator turns, no new sessions), or resume it. */
  setPaused(paused: boolean, desk?: string): Promise<void>;
  /** Set the desk's working-hours schedule (null disables it). */
  setSchedule(params: Record<string, unknown>, desk?: string): Promise<void>;
  /** Whether each new card on this desk sends a notification. */
  setNotify(on: boolean): Promise<void>;
  /** This desk's changed orchestrator agent/model overrides; omitted fields stay as saved, blank clears.
   *  `base` is the saved pair they were based on, so the worker can refuse a stale confirmation. Resolves with the
   *  overrides the desk has once the save has settled. */
  setOrchSettings(
    changes: { agent?: string; model?: string },
    base?: { agent?: string; model?: string },
  ): Promise<{ agent?: string; model?: string } | undefined>;
  /** what the orchestrator can run on; what can't be read is "failed" */
  readChoices(q: { choices: string; agent: string; probe: boolean; again: boolean }): Promise<Choices>;
  /** the done cards the desk's last payload left out; with `rev`, only when they match the shown payload's revision */
  readOmittedDone(desk: string, rev?: string): Promise<OmittedDone[]>;
  /** The minutes between two batches of notifications: a desk's (null: as all desks), or with MANAGE all desks'. */
  setEvery(every: number | null, desk: string): Promise<void>;
  /** Turn the desk on or off; off keeps its data and leaves its orchestrator session alone. */
  setOn(on: boolean): Promise<void>;
  /** another name for a desk; why not, or "" */
  renameDesk(desk: string, name: string): Promise<string>;
  /** the desk goes to the place of the desk `to`, here at once and then everywhere */
  moveDesk(desk: string, to: string): Promise<void>;
  /** the blocked banner's Retry: a new orchestrator session */
  retryOrch(desk?: string): Promise<void>;
  /** Look again, while aoe lists none of the desks' sessions */
  lookAgain(): Promise<void>;
  /** Start new ones, once that found none */
  startNew(): Promise<void>;
  /** have aoe register this folder as a project, which a desk with none waits for */
  addProject(path: string): Promise<void>;
}

/** The worker's omitted Done rows are for another payload revision than the one this page shows. */
export class OmittedDoneMismatch extends Error {
  constructor() {
    super("The omitted Done rows do not match this page's payload.");
    this.name = "OmittedDoneMismatch";
  }
}

export const isReadOnly = (s: DeskState) => s.ctx.readOnly || s.ctx.cityhall;
export const fullItem = (s: DeskState, key: string): Item | null => fullOf(s, key);

export function createDeskStore(bridge: Bridge, pollMs = POLL_MS): DeskStore {
  // the frame has no storage, so the lines for when nothing waits start anywhere
  let state: DeskState = { ...initialState, wide: isWide(), quiet: Math.floor(Math.random() * QUIET_LINES.length) };
  // the last focus sent: a key (with " aside"), "" for none (Home), null before the first
  let focusSent: string | null = null;
  // each desk's orchestrator session the split pane shows or was last given
  const given = new Map<string, string>();
  // the instructions version History shows, sent with the instructions focus
  let version: number | null = null;
  // and whether the text it replaced is shown in place of the one in use
  let before = false;
  let layoutTimer: ReturnType<typeof setTimeout> | undefined;
  // this page among the ones open on the worker, and its desk.open calls so far
  const me = Math.random().toString(36).slice(2, 10);
  let asks = 0;
  // the desk the worker was last told this page shows, and when
  let told = { desk: "", at: 0 };
  // the desk the focus sent was about
  let focusDesk = "";
  const subs = new Set<() => void>();

  // tell the worker which card is shown, so it publishes that card in full; the Instructions
  // view focuses "instructions", so the worker publishes the text only while it is shown; Home
  // and Settings focus nothing, so the orchestrator never reads a card that is no longer open
  const syncFocus = () => {
    if (!state.payload || !state.desk || isReadOnly(state)) return;
    if (focusDesk !== state.desk) {
      focusDesk = state.desk;
      focusSent = null;
      version = null;
    }
    const sel = selOf(state);
    const ins = state.page === "instructions";
    if (!ins) before = false; // the view opens on the text in use
    // on the desk's own page no card is open
    // a link's item that this page does not have comes once it has the focus
    const there = sel.entry || (wentTo(state)?.known && sel.key);
    const k = ins ? INSTRUCTIONS : there && state.page === "desk" && !state.group?.shown ? sel.key : "";
    // a phone has no switch: it always means the open card
    const aside = !!k && state.aside === k && !isPhone();
    const id = aside ? `${k} aside` : k;
    if (focusSent === id) return;
    // the worker may have it already; after a first focus only the last one sent says, since
    // the payload can be older than it
    const p = state.payload;
    if (focusSent === null && !ins && (p.focus?.key || "") === k && !!p.ctx?.aside === aside) return;
    if (ins && state.payload.instructions) {
      focusSent = k;
      return;
    }
    focusSent = id;
    act("focus", ins ? { key: k, version } : { key: k || null, ...(aside ? { aside } : {}) }).then(
      () => {
        if (k) void catchUp(k, id);
      },
      () => {
        focusSent = null;
      },
    );
  };

  // the worker answers a focus with a push, not a reply: read it right after the action is
  // acknowledged, a few times over the next second, instead of waiting for the next poll
  // (about 10 s in all: a worker busy elsewhere still answers within it)
  const CATCH_UP = [0, 120, 250, 400, 600, 800, 1000, 1000, 1200, 1500, 1500, 2000];
  const catchUp = async (k: string, id = k) => {
    for (const wait of CATCH_UP) {
      if (wait) await new Promise((r) => setTimeout(r, wait));
      if (focusSent !== id || (k !== INSTRUCTIONS && fullOf(state, k))) return;
      const ins = k === INSTRUCTIONS && state.payload?.instructions;
      if (ins && (version === null || (ins.version?.id === version && (!!ins.shows || !before)))) return;
      await poll();
    }
  };

  const showVersion = (id: number | null, old = false) => {
    version = id;
    before = old;
    if (isReadOnly(state)) return;
    act("focus", { key: INSTRUCTIONS, version: id, ...(old ? { before: true } : {}) }).then(
      () => catchUp(INSTRUCTIONS),
      () => {},
    );
  };

  // The worker sends every desk an open page shows, so it is told which one this page does: at every switch,
  // and again when it no longer counts this page's desk (it restarted, or heard nothing of this page for a while)
  // or had no room for it. Two desks too large for one entry take turns that way. A hidden page does not ask.
  const syncDesk = () => {
    const { desk, viewed, bodies, busy } = state;
    if (!desk || desk === ALL || !state.connected || isReadOnly(state)) return; // every page gets the overview
    const sent = viewed.includes(desk) && !!bodies[desk];
    if (told.desk === desk && (sent || !state.desks || busy[MANAGE] || document.hidden || Date.now() - told.at < ASK_MS)) return;
    tell();
  };
  const token = () => {
    const by = `${me}.${++asks}`;
    dispatch({ type: "asked", by });
    return by;
  };
  const tell = () => {
    const { desk } = state;
    told = { desk, at: Date.now() };
    const by = token();
    act("desk.open", { by }).then(
      async () => {
        for (const wait of CATCH_UP) {
          if (wait) await new Promise((r) => setTimeout(r, wait));
          if (state.asked !== by) return;
          await poll();
        }
      },
      (e) => {
        dispatch({ type: "error", err: `Couldn't open the desk: ${errText(e)}` });
      },
    );
  };

  // While the split pane shows the desk's orchestrator, a session that replaces it takes the pane over. Nothing
  // else opens by itself: where there is no pane, that would leave the desk.
  const syncPane = () => {
    const orch = state.payload?.orch?.session;
    const { desk } = state;
    const { session } = state.pane;
    if (!orch || !session) return;
    if (session === orch) given.set(desk, orch);
    else if (session === given.get(desk)) {
      given.set(desk, orch);
      openSession(orch);
    }
  };

  // aoe's header draws the tabs
  let tabsSent = "";
  const syncTabs = () => {
    if (!state.desks) return;
    const tabs = headerTabs(state);
    const now = JSON.stringify(tabs);
    if (now === tabsSent) return;
    tabsSent = now;
    bridge.call("header.tabs", tabs).catch(() => {});
  };

  // After an update of the plugin the page loads its new version, once nothing is half written. Asked only after a
  // read of the desk: a click may dispatch before it has sent its answer.
  let reloads = 0;
  let refusedAt = 0;
  const syncVersion = () => {
    if (!state.ctx.pageUpdated) reloads = 0;
    else if (reloads < 2 && Date.now() - refusedAt >= RELOAD_RETRY_MS && !writing() && !unsent(state) && !files.busy()) {
      reloads++;
      refusedAt = Infinity; // until it is refused
      // nothing can be typed that the new page would not have
      const root = document.getElementById("root");
      root?.toggleAttribute("inert", true);
      bridge.call("reload").catch(() => {
        refusedAt = Date.now();
        root?.toggleAttribute("inert", false);
      });
    }
  };

  // a page action of this desk: the worker routes it by `desk`
  const act = (method: string, params: Record<string, unknown>, desk = state.desk) =>
    bridge.call("action", { method, params: { ...params, desk } });

  // A browser may repeat a request whose answer was cut off, and the reader sends again what looks unsent: the worker
  // takes an id once, so a question keeps its own until an answer came.
  let questions = 0;
  const asked = new Map<string, string>();
  const question = async (params: Record<string, unknown>, desk = state.desk) => {
    const of = JSON.stringify([desk, params]);
    const id = asked.get(of) ?? `${me}.q${++questions}`;
    asked.set(of, id);
    await act("ask", { ...params, id }, desk);
    asked.delete(of);
  };

  /** A question went out with its box's files. Its refusal can be here already: then they are in the box again, as its words are. */
  const askedWith = (box: string, attached: string[], id: string, text: string) => {
    files.sent(box, attached);
    dispatch({ type: "typed", desk: id, text, sent: true });
    const t = state.typed[id];
    if (t && !t.sent && t.text === text) files.back(box);
  };

  // which item and which closed card a link names, once for each link
  let looked = 0;
  const syncWent = () => {
    const w = state.went;
    if (!w || w.seq === looked || !state.connected || !toFind(w, state)) return;
    looked = w.seq;
    const said = (got: Found | null) => dispatch({ type: "found", seq: w.seq, got });
    if (isReadOnly(state)) return said(null);
    bridge.call<Found>("request", { name: "desks.media", params: { desk: w.desk, link: w.link } }).then((got) => said(got?.ok === false ? null : got), () => said(null));
  };

  const dispatch = (a: Action) => {
    const next = reducer(state, a);
    if (next === state) return;
    // a question the desk refused is in its box again, with its files
    const back = Object.keys(state.typed).filter((id) => state.typed[id].sent && next.typed[id] && !next.typed[id].sent && next.typed[id].text === state.typed[id].text);
    state = next;
    for (const id of back) files.back(askBox(id));
    for (const fn of subs) fn();
    syncDesk();
    syncWent();
    syncFocus();
    syncPane();
    syncTabs();
    drafts.changed();
  };

  let shown = false;
  const poll = async () => {
    try {
      const kept = drafts.load();
      const body = await bridge.call("plugins.uiState");
      // the boxes open with what was typed before: put in later, it would land in the middle of new words
      if (!shown) await Promise.race([kept, new Promise((r) => setTimeout(r, DRAFTS_MS))]);
      shown = true;
      const entry = pageEntries(body, state.ctx.pluginId)[state.ctx.pageId || PAGE_ID];
      const frame = (await unpacked(entry)) as Frame | undefined;
      pictures.take((frame?.bodies?.[state.desk] as Payload | undefined)?.media);
      dispatch({ type: "entry", body: frame, err: entry ? "" : NOT_PUBLISHED, now: Date.now() });
      void readLabel();
      syncVersion();
    } catch (e) {
      dispatch({ type: "error", err: `Couldn't read the desk: ${errText(e)}` });
    }
  };

  // the open label's cards: many, so no part of what every page gets
  let reads = 0;
  let read = 0; // the newest one that came: a slow one still counts while later ones are on their way
  const readLabel = async () => {
    const label = state.group?.label;
    if (!label || isReadOnly(state)) return;
    const n = ++reads;
    try {
      const { rows } = await bridge.call<{ rows?: LabelCard[] }>("request", { name: "desks.media", params: { label } });
      if (n < read) return;
      read = n;
      dispatch({ type: "labelled", label, rows: arr(rows) });
    } catch (e) {
      if (n > read && state.group?.label === label && !state.group.rows) dispatch({ type: "group", is: { why: "Couldn't read the cards: " + errText(e) } });
    }
  };

  // What is not sent yet is this page's alone: aoe marks an action as the signed-in dashboard's, but not a request, so
  // the page tells the worker a pass in the one and shows it in the other. A worker that started anew is told again.
  const pass = [...crypto.getRandomValues(new Uint8Array(32))].map((b) => b.toString(16).padStart(2, "0")).join("");
  let shownPass: Promise<unknown> | undefined;
  const unsentCall = async <T extends { locked?: boolean }>(name: string, params: object): Promise<T> => {
    for (let last = false; ; last = true) {
      const telling = (shownPass ??= act("draft.open", { pass }));
      try {
        await telling;
      } catch (e) {
        shownPass = undefined;
        throw e;
      }
      const r = await bridge.call<T>("request", { name, params: { ...params, pass } });
      if (!r?.locked || last) return r;
      if (shownPass === telling) shownPass = undefined;
    }
  };

  const pictures = createPictures({
    async slice(desk, id, at) {
      const q = { desk, id, at };
      const got = await bridge.call<Piece>("request", { name: "desks.media", params: q });
      if (!got?.gone) return got;
      const mine = await unsentCall<Piece & { locked?: boolean }>("desks.media", q);
      return mine?.locked ? got : mine;
    },
    media: (desk, key) => bridge.call<Media>("request", { name: "desks.media", params: { desk, key } }),
    desk: () => state.desk,
    read: poll,
    can: () => state.connected && !!state.desks && !isReadOnly(state),
  });

  const files = createFiles({
    call: (params) => unsentCall<Reply>("desks.attach", params),
    picture: (ref, ask) => {
      if (ask) pictures.read(ref);
      return pictures.get(ref)?.url;
    },
    keep: () => drafts.flush(),
  });
  const drafts = createDrafts({
    get: () => state,
    dispatch,
    files,
    ask: () => state.connected && !isReadOnly(state),
    save: (p) => act("draft.set", p as Record<string, unknown>),
    load: () => unsentCall<{ drafts?: Record<string, Draft>; locked?: boolean }>("desks.attach", { drafts: true }),
    can: () => state.connected && !!state.desks && !isReadOnly(state),
  });
  files.subscribe(() => drafts.changed());
  pictures.subscribe(files.look);
  /** The box's files as a message names them. */
  const idsOf = (box: string) => files.list(box).map((f) => f.id);

  // a click's effect arrives in a push the page has to read: after one, read quickly until it
  // settles, then back to the slow poll
  const FOLLOW = [150, 300, 500, 800, 1200];
  const following = new Set<string>();
  const follow = async (key: string, settled: () => boolean, maxMs = 60_000) => {
    if (following.has(key)) return;
    following.add(key);
    const t0 = Date.now();
    try {
      for (let i = 0; Date.now() - t0 < maxMs; i++) {
        await new Promise((r) => setTimeout(r, FOLLOW[i] ?? 700));
        await poll();
        if (settled()) return;
      }
    } finally {
      following.delete(key);
    }
  };
  const summary = (key: string) => arr(state.payload?.items).find((c) => c.key === key) || null;

  // aoe lists none of the desks' sessions: look again, or start new orchestrators
  const listed = async (action: "look" | "start") => {
    const was = JSON.stringify(state.desks?.noneListed);
    if (!was || state.listing || isReadOnly(state)) return;
    dispatch({ type: "listing", action });
    try {
      await act(`desks.${action}`, {});
      await follow("listing", () => JSON.stringify(state.desks?.noneListed) !== was, 15_000);
    } catch {
      // the line stays, and its buttons with it
    }
    dispatch({ type: "listing" });
  };

  // an answer or Undo: busy until a push shows the item moved on (or the worker refused), also when another
  // desk is shown by then
  const send = async (key: string, method: string, params: Record<string, unknown>, pressed: string) => {
    const { desk } = state;
    const c = summary(key);
    dispatch({ type: "busy", key, busy: { state: c?.state, updatedAt: c?.updatedAt, at: Date.now(), action: pressed } });
    try {
      await act(method, params);
    } catch (e) {
      dispatch({ type: "busy", key, busy: null, desk });
      dispatch({ type: "msg", key, text: "Could not send that: " + errText(e), desk });
      return;
    }
    follow(key, () => state.desk !== desk || !state.busy[key]);
  };

  const openDesk = (id: string) => dispatch(id === state.desk ? { type: "home" } : { type: "desk", id });

  const moveDesk = async (desk: string, to: string) => {
    if (desk === to || isReadOnly(state)) return;
    const by = `${me}.m${++asks}`;
    const ids = arr(state.desks?.rows).map((r) => r.id);
    const after = ids.indexOf(desk) < ids.indexOf(to);
    dispatch({ type: "move", move: { id: desk, to, after, by } });
    const open = () => state.moves.some((m) => m.by === by);
    let why: string | undefined;
    try {
      await act("desk.move", { to, after, by }, desk);
      await follow(by, () => !open(), 15_000);
      why = open() ? "Not moved: the desk did not answer. Try again." : state.desks?.named?.[by];
    } catch (e) {
      why = "Could not send that: " + errText(e);
    }
    if (!why) return;
    dispatch({ type: "moved", by, why });
    setTimeout(() => state.unmoved === why && dispatch({ type: "moved", why: "" }), 10_000);
    void poll();
  };

  const openSession = (id: string, newTab?: boolean) => {
    // Where aoe has split view, the bridge opens the session in the pane with its own side panels (diff,
    // terminal, agent, GitHub, Linear). Where it would navigate instead (a narrow window), a desktop
    // button keeps the desk with a browser tab; an older aoe omits splitView and keeps the old tab too.
    // Safari blocks a tab that aoe opens for the page.
    if (newTab && state.pane.splitView !== true) {
      window.open(`/session/${encodeURIComponent(id)}`, "_blank", "noopener");
      return;
    }
    // the failure shows beside the button that was clicked (OpenSession), for a while
    const key = `open:${id}`;
    dispatch({ type: "msg", key, text: null });
    bridge.call("openSession", { id }).catch((e) => {
      const why = errText(e).replace(/\.$/, "");
      dispatch({ type: "msg", key, text: `Couldn't open it: ${why}.` });
      setTimeout(() => {
        if (state.msgs[key]) dispatch({ type: "msg", key, text: null });
      }, 10_000);
    });
  };

  const undo = async (key: string) => {
    if (!summary(key) || state.busy[key] || isReadOnly(state)) return;
    dispatch({ type: "msg", key, text: null });
    await send(key, "undo", { key }, "undo");
  };

  return {
    get: () => state,
    subscribe(fn) {
      subs.add(fn);
      return () => subs.delete(fn);
    },
    dispatch,
    poll,
    pictures,
    files,
    start() {
      let stopped = false;
      let timer: ReturnType<typeof setInterval> | undefined;
      const off = bridge.subscribe((event, data) => {
        if (event === "context") {
          tabsSent = "";
          dispatch({ type: "context", ctx: (data || {}) as Partial<Context> });
        } else if (event === "tab") {
          // the header marked the pick already: what the page shows then has the last word
          tabsSent = "";
          const { id } = (data || {}) as { id?: string };
          if (id) openDesk(id);
          syncTabs();
        } else if (event === "tabMoved") {
          tabsSent = "";
          const { id, to } = (data || {}) as { id?: string; to?: string };
          if (id && to) void moveDesk(id, to);
          syncTabs();
        } else if (event === "link") dispatch({ type: "link", link: (data as { link?: string | null } | null)?.link ?? null });
        else if (event === "selection") {
          const { sessionId, splitView } = (data || {}) as { sessionId?: string | null; splitView?: boolean };
          dispatch({
            type: "selection",
            pane: { session: sessionId ?? null, ...(typeof splitView === "boolean" ? { splitView } : {}) },
          });
        }
      });
      const seen = () => {
        if (document.hidden) drafts.flush();
        else void poll();
      };
      document.addEventListener("visibilitychange", seen);
      const stopWide = watchWide((wide) => dispatch({ type: "wide", wide }));
      bridge.ready.then(
        () => {
          if (stopped) return;
          dispatch({ type: "connected" });
          poll();
          timer = setInterval(() => poll(), pollMs);
        },
        (e) => dispatch({ type: "error", err: "The page bridge did not open: " + errText(e) }),
      );
      return () => {
        stopped = true;
        off();
        stopWide();
        document.removeEventListener("visibilitychange", seen);
        clearInterval(timer);
      };
    },
    openDesk,
    moveDesk,
    listDesks(from) {
      act("desk.list", { from }).then(() => poll(), () => {});
    },
    async changeDesks(method, params, desk) {
      const key = MANAGE;
      if (state.busy[key] || isReadOnly(state)) return false;
      const on = state.desk; // another may be shown by the time it is answered
      const done = () => dispatch({ type: "busy", key, busy: null, desk: on });
      dispatch({ type: "msg", key, text: null });
      dispatch({ type: "busy", key, busy: { at: Date.now(), action: method } });
      try {
        const by = token();
        await act(method, { ...params, by }, desk);
        await follow(key, () => state.asked !== by || !state.busy[key], 15_000);
        if (state.acks[by]) return true; // also when another desk was opened since
        done();
        return false;
      } catch (e) {
        done();
        dispatch({ type: "msg", key, text: "Could not send that: " + errText(e), desk: on });
        return false;
      }
    },
    async answer(key, button) {
      const it = fullOf(state, key);
      if (!it || state.busy[key] || isReadOnly(state)) return;
      dispatch({ type: "msg", key, text: null });
      const box = replyBox(state.desk, draftKey(it));
      if (files.waits(box)) return;
      const r = answerParams(it, state.forms, state.drafts[draftKey(it)] || "", button, state.edits, idsOf(box));
      if ("msg" in r) {
        dispatch({ type: "msg", key, text: r.msg });
        return;
      }
      await send(key, "answer", r.params, button ?? "submit");
    },
    undo,
    async undoGiven(desk, key) {
      if (isReadOnly(state)) return;
      dispatch({ type: "card", desk, key, fromAll: state.fromAll || state.desk === ALL });
      await undo(key);
    },
    async ask(key, card, text) {
      const k = `ask:${key}`;
      const box = askBox(askKey(state.desk, key));
      const attached = idsOf(box);
      if (!summary(key) || isReadOnly(state) || files.waits(box) || !(text || attached.length)) return false;
      const typed = { type: "typed", desk: askKey(state.desk, key), text } as const;
      const desk = state.desk;
      dispatch(typed);
      dispatch({ type: "msg", key: k, text: null });
      dispatch({ type: "busy", key: k, busy: { at: Date.now(), action: "ask" }, desk });
      try {
        await question({ key, ...(card ? { card } : {}), text, ...(attached.length ? { files: attached } : {}) });
        askedWith(box, attached, typed.desk, text);
        return true;
      } catch (e) {
        dispatch({ type: "msg", key: k, text: "Could not send that: " + errText(e) });
        return false;
      } finally {
        dispatch({ type: "busy", key: k, busy: null, desk });
      }
    },
    async askDesk(desk, text) {
      // beside the button that was clicked, on whichever desk's page that was
      const on = state.desk;
      const [k, done] = [`askdesk:${desk}`, `asked:${desk}`];
      const said = (key: string, text: string | null) => dispatch({ type: "msg", key, text, desk: on });
      const box = askBox(desk);
      const attached = idsOf(box);
      if (state.busy[k] || isReadOnly(state) || files.waits(box) || !(text || attached.length)) return false;
      dispatch({ type: "typed", desk, text });
      dispatch({ type: "hadAsked", desk });
      said(k, null);
      dispatch({ type: "busy", key: k, busy: { at: Date.now(), action: "ask" }, desk: on });
      try {
        await question({ text, ...(attached.length ? { files: attached } : {}) }, desk);
        askedWith(box, attached, desk, text);
        said(done, "Sent");
        void follow(k, () => askListed(state, desk), 5000); // its row is the sign that it was sent
        // on All with no card beside it until the question's row is there, which is all else that shows it
        const end = () => (state.desk === ALL && !askListed(state, desk) ? void setTimeout(end, 1000) : said(done, null));
        setTimeout(end, 10_000);
        return true;
      } catch (e) {
        said(k, "Could not send that: " + errText(e));
        return false;
      } finally {
        dispatch({ type: "busy", key: k, busy: null, desk: on });
      }
    },
    openLabel(label) {
      dispatch({ type: "label", label });
      void readLabel();
    },
    async answerLabel(button) {
      const { group: g } = state;
      const text = wordsFor(state, g?.label).trim();
      const cards = ticked(state, button).map((c) => [c.desk, c.key, c.n]);
      if (!g || g.out || !cards.length || (!button && !text) || tooMany(text) || isReadOnly(state)) return;
      const { label } = g;
      const by = `${me}.g${++asks}`;
      const took = () => state.press?.said.by === by;
      const why = (why: string) => state.group?.out === by && dispatch({ type: "group", is: { out: "", why } });
      dispatch({ type: "group", is: { out: by, why: "" } });
      try {
        await act("answer", { label, cards, by, ...(button ? { button } : {}), ...(text ? { text } : {}) }, ALL);
        await follow(by, took, 15_000);
        why(took() ? "" : "The desks have not answered yet. Look at the cards before you send it again.");
        // a note names cards it did not reach: the words stay for them
        if (text && took() && state.press?.said.n) dispatch({ type: "gave", by, label, text, all: !state.press.said.note });
      } catch (e) {
        why("Could not send that: " + errText(e));
      }
    },
    async undoLabel() {
      const by = state.press?.by;
      if (!by || isReadOnly(state)) return;
      try {
        await act("undo", { at: by }, ALL);
        await follow(`undo ${by}`, () => state.press?.by !== by, 15_000);
      } catch (e) {
        dispatch({ type: "group", is: { why: "Could not send that: " + errText(e) } });
      }
    },
    async messageDesks(desks) {
      const { text: typed, sending, out: was, held } = state.broadcast;
      const text = typed.trim();
      if (!text || tooMany(text) || !desks.length || sending || isReadOnly(state)) return;
      // with no answer yet it is the same message to the same desks again, and they take it once
      const same = was && (held || (was.text === text && was.desks.join() === desks.join()));
      const out = same ? was : { text, desks, by: `${me}.m${++asks}` };
      dispatch({ type: "broadcast", is: { sending: true, why: "", out, desks: out.desks } });
      const waits = () => state.broadcast.out?.by === out.by;
      let is: Partial<DeskState["broadcast"]> = { held: true, why: "The desks have not answered yet, so it may still go out. Send it again if nothing happens: it goes out once." };
      try {
        await act("desks.message", out);
        await follow(out.by, () => !waits(), 15_000);
      } catch (e) {
        is = { why: "Could not send that: " + errText(e) };
      }
      if (waits()) dispatch({ type: "broadcast", is: { ...is, sending: false } });
    },
    lookAgain: () => listed("look"),
    startNew: () => listed("start"),
    async retryOrch(desk = state.desk) {
      const key = "retry";
      const busy = () => orchWay(state, desk)?.busy;
      if (busy() || isReadOnly(state)) return;
      dispatch({ type: "msg", key, text: null, desk });
      // busy until a push shows the desk no longer blocked (or the worker answers with a message)
      dispatch({ type: "busy", key, busy: { at: Date.now(), action: "retry" }, desk });
      try {
        await act("orch.retry", {}, desk);
        await follow(`${key}:${desk}`, () => !busy(), 15_000);
      } catch (e) {
        dispatch({ type: "msg", key, text: "Could not send that: " + errText(e), desk });
      }
      dispatch({ type: "busy", key, busy: null, desk }); // only the open desk's goes with a push
    },
    async addProject(path) {
      const key = "project";
      if (state.busy[key] || isReadOnly(state)) return;
      dispatch({ type: "msg", key, text: null });
      dispatch({ type: "busy", key, busy: { at: Date.now(), action: path } });
      try {
        await act("project.add", { path });
      } catch (e) {
        dispatch({ type: "busy", key, busy: null });
        dispatch({ type: "msg", key, text: "Could not send that: " + errText(e) });
        return;
      }
      follow(key, () => !state.busy[key], 15_000);
    },
    async setPaused(paused, desk = state.desk) {
      const { busy, refusedAt } = pauseOf(state, desk);
      if (busy || isReadOnly(state)) return;
      // busy until a push shows the desk paused (or running), or the worker refused: the button never offers the press
      // it just took
      dispatch({ type: "pause", desk, busy: true });
      const done = () => {
        const now = pauseOf(state, desk);
        // an old refusal may drop out meanwhile: only a new one ends it
        return now.paused === paused || (now.refusedAt ?? refusedAt) !== refusedAt;
      };
      let msg: string | undefined;
      try {
        await act("desk.pause", { paused }, desk);
        await follow(`pause:${desk}`, done, 15_000);
      } catch (e) {
        msg = "Could not send that: " + errText(e);
      }
      dispatch({ type: "pause", desk, msg });
    },
    async setSchedule(params, desk = state.desk) {
      if (isReadOnly(state)) return;
      const key = "schedule";
      dispatch({ type: "msg", key, text: null, desk });
      dispatch({ type: "busy", key, busy: { at: Date.now(), state: JSON.stringify(params) } });
      try {
        await act("desk.schedule", params, desk);
        await poll();
      } catch (e) {
        dispatch({ type: "busy", key, busy: null, desk });
        dispatch({ type: "msg", key, text: "Could not send that: " + errText(e), desk });
        return;
      }
      dispatch({ type: "busy", key, busy: null, desk });
    },
    async setNotify(on) {
      const { desk } = state;
      const key = "notify";
      if (state.busy[key] || isReadOnly(state)) return;
      dispatch({ type: "msg", key, text: null });
      dispatch({ type: "busy", key, busy: { at: Date.now(), state: String(on) } });
      try {
        await act("notify.set", { on });
      } catch (e) {
        dispatch({ type: "busy", key, busy: null, desk });
        dispatch({ type: "msg", key, text: "Could not send that: " + errText(e), desk });
        return;
      }
      follow(key, () => state.desk !== desk || !state.busy[key], 15_000);
    },
    async readChoices(q) {
      const none: Choices = { agents: "failed", models: "failed", gone: {}, reading: false };
      try {
        const got = await bridge.call<Partial<Choices>>("request", { name: "desks.media", params: q });
        return got.agents === undefined ? none : { ...none, ...got };
      } catch {
        return none;
      }
    },
    async readOmittedDone(desk, rev) {
      const rows: OmittedDone[] = [];
      let snapshotId: string | undefined;
      for (;;) {
        const got = await bridge.call<{ ok?: boolean; error?: string; rows?: OmittedDone[]; more?: boolean; reset?: boolean; snapshotId?: string; rev?: string }>("request", {
          name: "desks.media",
          params: { desk, done: true, ...(rows.length ? { from: rows.length } : {}), ...(snapshotId ? { snapshotId } : {}) },
        });
        if (got?.ok === false) throw new Error(got.error || "Could not read them.");
        if (!Array.isArray(got?.rows)) throw new Error("Could not read them.");
        // another page may have focused a different card since this page's payload: do not cache those rows
        if (rev && got.rev !== rev) throw new OmittedDoneMismatch();
        if (got.snapshotId) snapshotId = got.snapshotId;
        if (got.reset) {
          rows.length = 0;
          snapshotId = got.snapshotId;
        }
        rows.push(...got.rows);
        if (!got.more || !got.rows.length) return rows;
      }
    },
    async setOrchSettings(changes, base) {
      const { desk } = state;
      const key = "orch";
      if (state.busy[key] || isReadOnly(state)) return;
      const sent: { agent?: string; model?: string } = {};
      if ("agent" in changes) sent.agent = (changes.agent ?? "").trim();
      if ("model" in changes) sent.model = (changes.model ?? "").trim();
      if (!("agent" in sent) && !("model" in sent)) return;
      dispatch({ type: "msg", key, text: null });
      dispatch({ type: "busy", key, busy: { at: Date.now(), state: JSON.stringify(sent) } });
      const payload: { agent?: string; model?: string; base?: { agent?: string; model?: string } } = { ...sent };
      if (base) {
        const seen: { agent?: string; model?: string } = {};
        if (base.agent?.trim()) seen.agent = base.agent.trim();
        if (base.model?.trim()) seen.model = base.model.trim();
        payload.base = seen;
      }
      try {
        await act("orch.set", payload);
      } catch (e) {
        dispatch({ type: "busy", key, busy: null, desk });
        dispatch({ type: "msg", key, text: "Could not send that: " + errText(e), desk });
        return;
      }
      await follow(key, () => state.desk !== desk || !state.busy[key], 15_000);
      return state.payload?.ctx?.orchSession?.own;
    },
    async setEvery(every, desk) {
      dispatch({ type: "msg", key: MANAGE, text: null });
      const now = () => state.bodies[desk] as (ManageBody & { ctx?: Payload["ctx"] }) | undefined;
      try {
        await act("notify.every", { every }, desk);
        // a refusal shows as soon as it is there, and the choice in use a little later
        await follow(`every:${desk}:${every}`, () => (desk === MANAGE ? now()?.every : now()?.ctx?.every) === every, 3000);
      } catch (e) {
        dispatch({ type: "msg", key: MANAGE, text: "Could not send that: " + errText(e) });
      }
    },
    async renameDesk(desk, name) {
      const by = `${me}.n${++asks}`;
      const said = () => state.desks?.named?.[by];
      try {
        await act("desk.rename", { name, by }, desk);
      } catch (e) {
        return "Could not send that: " + errText(e);
      }
      await follow(by, () => said() !== undefined, 15_000);
      return said() ?? "The desk did not answer. Try again.";
    },
    async setOn(on) {
      const { desk } = state;
      const key = "power";
      if (state.busy[key] || isReadOnly(state)) return;
      dispatch({ type: "msg", key, text: null });
      // busy until the desk's entry says it is on or off (or why not)
      dispatch({ type: "busy", key, busy: { at: Date.now(), state: String(on) } });
      try {
        await act("desk.set", { enabled: on });
      } catch (e) {
        dispatch({ type: "busy", key, busy: null, desk });
        dispatch({ type: "msg", key, text: "Could not send that: " + errText(e), desk });
        return;
      }
      follow(key, () => state.desk !== desk || !state.busy[key], 15_000);
    },
    showVersion,
    async restoreInstructions(id) {
      before = false;
      const { desk } = state;
      const key = INSTRUCTIONS;
      if (state.busy[key] || isReadOnly(state)) return;
      dispatch({ type: "msg", key, text: null });
      dispatch({ type: "busy", key, busy: { at: Date.now() } });
      try {
        await act("instructions.restore", { id });
      } catch (e) {
        dispatch({ type: "msg", key, text: "Could not restore: " + errText(e), desk });
      }
      dispatch({ type: "busy", key, busy: null, desk });
      setTimeout(() => poll(), 300);
    },
    setFold(group, folded) {
      dispatch({ type: "fold", group, folded });
      if (isReadOnly(state)) return;
      act("folds.set", { folded: { [group]: folded } }).catch(() => {});
    },
    setLayout(l, later = 0) {
      dispatch({ type: "layout", ...l });
      if (isReadOnly(state)) return;
      const { desk } = state;
      const { width } = state.layout;
      const save = () => {
        act("layout.set", { listWidth: width }, desk).catch(() => {});
      };
      clearTimeout(layoutTimer);
      if (later) layoutTimer = setTimeout(save, later);
      else save();
    },
    openSession,
    panes: (desk, key) => bridge.call<SessionPanes>("request", { name: "desks.panes", params: { desk, key } }),
  };
}
