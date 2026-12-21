// The desk as an external store: bridge pushes, polling, the focus action and answers all go
// through dispatch, so side effects follow state changes without React effects.
import { errText, type Bridge, type BridgeError } from "./bridge";
import {
  answerParams,
  arr,
  askKey,
  draftKey,
  fullOf,
  initialState,
  ALL,
  headerTabs,
  INSTRUCTIONS,
  MANAGE,
  PAGE_ID,
  pageEntries,
  pauseOf,
  reducer,
  selOf,
  unsent,
  type Action,
  type DeskState,
  type GroupName,
} from "./model";
import { createPictures, type Pictures } from "./pictures";
import { QUIET_LINES } from "./quietLines";
import type { Context, DeskVoiceApi, Frame, Item, Payload, Piece, VoiceSpeechEvent, VoiceStatus } from "./types";
import { unpacked } from "./unpack";
import { writing } from "./useUnsent";
import { isPhone, isWide, watchWide } from "./usePhone";

export const POLL_MS = 3000;
/** How long a page waits before it asks again for a desk the worker does not send it. */
export const ASK_MS = 10_000;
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
  /** answer the item's card: a button's label, or none for Submit and Send */
  answer(key: string, button?: string): Promise<void>;
  /** take back an answer the orchestrator has not read yet */
  undo(key: string): Promise<void>;
  /** ask the orchestrator about the item and its card; the answer comes on the item's feed */
  ask(key: string, card: number | undefined, text: string): Promise<boolean>;
  /** a question to the desk's orchestrator about no card */
  askDesk(desk: string, text: string): Promise<boolean>;
  /** open a session: in the split pane where aoe has one, else in place of the page; with
   *  `newTab` in a browser tab of its own (from a click, or the browser blocks it) */
  openSession(id: string, newTab?: boolean): void;
  /** open a web address in a new tab, from the click itself; false when the dashboard refused */
  openUrl(url: string): Promise<boolean>;
  /** open or close a card list section, and keep it so per desk */
  setFold(group: GroupName, folded: boolean): void;
  /** the card list's width (null: the default) or hidden state, kept per desk; `later` waits
   *  that many ms for more changes before saving (keyboard steps) */
  setLayout(l: { width?: number | null; collapsed?: boolean }, later?: number): void;
  /** History: show this version's diff (null: none); `before`: and the text it replaced */
  showVersion(id: number | null, before?: boolean): void;
  restoreInstructions(id: number): Promise<void>;
  /** Approve or discard the change to the instructions that waits, by its id. */
  decideProposal(id: string, approve: boolean): Promise<void>;
  /** Pause a desk, by default the open one (no orchestrator turns, no new sessions), or resume it. */
  setPaused(paused: boolean, desk?: string): Promise<void>;
  /** Whether each new card on this desk sends a notification. */
  setNotify(on: boolean): Promise<void>;
  /** Turn the desk on or off; off keeps its data and leaves its orchestrator session alone. */
  setOn(on: boolean): Promise<void>;
  /** another name for a desk; why not, or "" */
  renameDesk(desk: string, name: string): Promise<string>;
  /** the blocked banner's Retry: a new orchestrator session */
  retryOrch(): Promise<void>;
  /** voice mode: the host speech bridge and the desk's voice actions */
  voice: DeskVoiceApi;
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
  const speechListeners = new Set<(event: VoiceSpeechEvent) => void>();

  // tell the worker which card is shown, so it publishes that card in full; the Instructions
  // view focuses "instructions", so the worker publishes the text only while it is shown; Home
  // focuses nothing, so the orchestrator never reads a card that is no longer open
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
    const k = ins ? INSTRUCTIONS : sel.entry ? sel.key : "";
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

  // aoe's header draws the tabs where it can; one that refuses them leaves them to the page
  let tabsSent = "";
  const syncTabs = () => {
    if (!state.ctx.headerTabs || !state.desks) return;
    const tabs = headerTabs(state);
    const now = JSON.stringify(tabs);
    if (now === tabsSent) return;
    tabsSent = now;
    bridge.call("header.tabs", tabs).catch(() => dispatch({ type: "context", ctx: { headerTabs: false } }));
  };

  // After an update of the plugin the page loads its new version, once nothing is half written. Asked only after a
  // read of the desk: a click may dispatch before it has sent its answer.
  let reloads = 0;
  let refusedAt = 0;
  const syncVersion = () => {
    if (!state.ctx.pageUpdated) reloads = 0;
    else if (reloads < 2 && Date.now() - refusedAt >= RELOAD_RETRY_MS && !writing() && !unsent(state)) {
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

  const dispatch = (a: Action) => {
    const next = reducer(state, a);
    if (next === state) return;
    state = next;
    for (const fn of subs) fn();
    syncDesk();
    syncFocus();
    syncPane();
    syncTabs();
  };

  // `quiet`: read for a picture's next piece, many a second: the desk itself only when it changed, and never
  // an older one than a poll beside it brought
  let seen = 0;
  const poll = async (quiet = false) => {
    try {
      const body = await bridge.call("plugins.uiState");
      const entry = pageEntries(body, state.ctx.pluginId)[state.ctx.pageId || PAGE_ID];
      const frame = (await unpacked(entry)) as Frame | undefined;
      pictures.take(frame?.piece, (frame?.bodies?.[state.desk] as Payload | undefined)?.media);
      if (quiet && (frame?.rev || 0) <= seen) return;
      seen = frame?.rev || 0;
      dispatch({ type: "entry", body: frame, err: entry ? "" : NOT_PUBLISHED, now: Date.now() });
      syncVersion();
    } catch (e) {
      dispatch({ type: "error", err: `Couldn't read the desk: ${errText(e)}` });
    }
  };

  const pictures = createPictures({
    act,
    slice: (desk, id, at) =>
      state.ctx.workerRequests ? bridge.call<Piece>("request", { name: "desks.media", params: { desk, id, at } }) : null,
    desk: () => state.desk,
    read: () => poll(true),
    can: () => state.connected && !!state.desks && !isReadOnly(state),
  });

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

  const voice: DeskVoiceApi = {
    status: () => bridge.call<VoiceStatus>("speech.status").then(
      (s) => (s && typeof s === "object" ? s : null),
      () => null,
    ),
    start: (lang) => bridge.call("speech.start", lang ? { lang } : {}).then(() => {}),
    stop: () => bridge.call("speech.stop").then(() => {}, () => {}),
    abort: () => bridge.call("speech.abort").then(() => {}, () => {}),
    speak: (text, lang, rate) =>
      bridge.call("speech.speak", { text, ...(lang ? { lang } : {}), ...(rate !== undefined ? { rate } : {}) }).then(
        () => {},
        () => {},
      ),
    cancel: () => bridge.call("speech.cancel").then(() => {}, () => {}),
    wakeLock: (on) => bridge.call(on ? "wakeLock.acquire" : "wakeLock.release").then(() => {}, () => {}),
    onSpeech(listener) {
      speechListeners.add(listener);
      return () => speechListeners.delete(listener);
    },
    async send(desk, id, text) {
      try {
        await act("voice.send", { id, text }, desk);
      } catch (e) {
        return { ok: false, error: errText(e) };
      }
      const began = Date.now();
      for (let i = 0; Date.now() - began < 15_000; i += 1) {
        await new Promise((r) => setTimeout(r, FOLLOW[i] ?? 500));
        await poll();
        if (state.desk !== desk) return { ok: false, error: "The desk changed before the command was sent." };
        const v = state.payload?.orch?.voice;
        if (v?.id !== id) continue;
        if (v.phase === "error") return { ok: false, error: v.error || "Could not send the command." };
        return { ok: true };
      }
      return { ok: false, error: "The desk did not answer. Try again." };
    },
    async end(desk, id) {
      try {
        await act("voice.end", id ? { id } : {}, desk);
      } catch {
        // the page is closing or the bridge is gone
      }
    },
    async setAuto(desk, autoSend) {
      try {
        await act("voice.auto", { autoSend }, desk);
      } catch {
        // the remembered toggle is best effort
      }
    },
  };

  const openDesk = (id: string) => dispatch(id === state.desk ? { type: "home" } : { type: "desk", id });

  const openSession = (id: string, newTab?: boolean) => {
    if (newTab && state.ctx.webLinks) {
      // Safari blocks a tab that aoe opens for the page.
      window.open(`/session/${encodeURIComponent(id)}`, "_blank", "noopener");
      return;
    }
    // the failure shows beside the button that was clicked (OpenSession), for a while
    const key = `open:${id}`;
    dispatch({ type: "msg", key, text: null });
    bridge.call("openSession", newTab ? { id, newTab } : { id }).catch((e) => {
      const why = errText(e).replace(/\.$/, "");
      dispatch({ type: "msg", key, text: `Couldn't open it: ${why}.` });
      setTimeout(() => {
        if (state.msgs[key]) dispatch({ type: "msg", key, text: null });
      }, 10_000);
    });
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
    voice,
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
        } else if (event === "speech") {
          for (const listener of speechListeners) listener(data as VoiceSpeechEvent);
        } else if (event === "link") dispatch({ type: "link", link: (data as { link?: string | null } | null)?.link ?? null });
        else if (event === "selection") {
          const { sessionId } = (data || {}) as { sessionId?: string | null };
          dispatch({ type: "selection", pane: { session: sessionId ?? null } });
        }
      });
      const seen = () => {
        if (!document.hidden) void poll();
      };
      document.addEventListener("visibilitychange", seen);
      const stopWide = watchWide((wide) => dispatch({ type: "wide", wide }));
      bridge.ready.then(
        () => {
          if (stopped) return;
          dispatch({ type: "connected" });
          // no address: a dashboard that has openUrl refuses the params, an older one the method
          bridge.call("openUrl", {}).catch((e: BridgeError) => {
            if (e?.code === "invalid_params") dispatch({ type: "links" });
          });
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
    listDesks(from) {
      act("desk.list", { from }).then(() => poll(), () => {});
    },
    async changeDesks(method, params, desk) {
      const key = MANAGE;
      if (state.busy[key] || isReadOnly(state)) return false;
      dispatch({ type: "msg", key, text: null });
      dispatch({ type: "busy", key, busy: { at: Date.now(), action: method } });
      try {
        const by = token();
        await act(method, { ...params, by }, desk);
        await follow(key, () => state.asked !== by || !state.busy[key], 15_000);
        return state.asked !== by;
      } catch (e) {
        dispatch({ type: "busy", key, busy: null });
        dispatch({ type: "msg", key, text: "Could not send that: " + errText(e) });
        return false;
      }
    },
    async answer(key, button) {
      const it = fullOf(state, key);
      if (!it || state.busy[key] || isReadOnly(state)) return;
      dispatch({ type: "msg", key, text: null });
      const r = answerParams(it, state.forms, state.drafts[draftKey(it)] || "", button, state.edits);
      if ("msg" in r) {
        dispatch({ type: "msg", key, text: r.msg });
        return;
      }
      await send(key, "answer", r.params, button ?? "submit");
    },
    async undo(key) {
      if (!summary(key) || state.busy[key] || isReadOnly(state)) return;
      dispatch({ type: "msg", key, text: null });
      await send(key, "undo", { key }, "undo");
    },
    async ask(key, card, text) {
      const k = `ask:${key}`;
      if (!summary(key) || isReadOnly(state)) return false;
      const typed = { type: "typed", desk: askKey(state.desk, key), text } as const;
      const desk = state.desk;
      dispatch(typed);
      dispatch({ type: "msg", key: k, text: null });
      dispatch({ type: "busy", key: k, busy: { at: Date.now(), action: "ask" }, desk });
      try {
        await question({ key, ...(card ? { card } : {}), text });
        dispatch({ ...typed, sent: true });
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
      if (state.busy[k] || isReadOnly(state)) return false;
      dispatch({ type: "typed", desk, text });
      said(k, null);
      dispatch({ type: "busy", key: k, busy: { at: Date.now(), action: "ask" }, desk: on });
      try {
        await question({ text }, desk);
        dispatch({ type: "typed", desk, text, sent: true });
        said(done, "Sent");
        setTimeout(() => said(done, null), 10_000);
        return true;
      } catch (e) {
        said(k, "Could not send that: " + errText(e));
        return false;
      } finally {
        dispatch({ type: "busy", key: k, busy: null, desk: on });
      }
    },
    async retryOrch() {
      const key = "retry";
      if (state.busy[key] || isReadOnly(state)) return;
      dispatch({ type: "msg", key, text: null });
      // busy until a push shows the desk no longer blocked (or the worker answers with a message)
      dispatch({ type: "busy", key, busy: { at: Date.now(), action: "retry" } });
      try {
        await act("orch.retry", {});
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
    async decideProposal(id, approve) {
      const key = INSTRUCTIONS;
      if (state.busy[key] || isReadOnly(state)) return;
      dispatch({ type: "msg", key, text: null });
      dispatch({ type: "busy", key, busy: { at: Date.now() } });
      try {
        await act(approve ? "instructions.approve" : "instructions.discard", { id });
      } catch (e) {
        dispatch({ type: "msg", key, text: "Could not send that: " + errText(e) });
      }
      dispatch({ type: "busy", key, busy: null });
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
      const { width, collapsed } = state.layout;
      const save = () => {
        act("layout.set", { listWidth: width, listCollapsed: collapsed }, desk).catch(() => {});
      };
      clearTimeout(layoutTimer);
      if (later) layoutTimer = setTimeout(save, later);
      else save();
    },
    openSession,
    // { opened: false }: the browser blocked the tab, and the dashboard shows a toast to click instead
    openUrl: (url) =>
      bridge.call("openUrl", { url }).then(
        () => true,
        () => false,
      ),
  };
}
