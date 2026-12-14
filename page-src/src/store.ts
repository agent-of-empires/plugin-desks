// The desk as an external store: bridge pushes, polling, the focus action and answers all go
// through dispatch, so side effects follow state changes without React effects.
import { errText, type Bridge } from "./bridge";
import {
  answerParams,
  arr,
  draftKey,
  fullOf,
  initialState,
  INSTRUCTIONS,
  MESSAGE_MAX,
  msgKey,
  pageEntries,
  reducer,
  selOf,
  type Action,
  type DeskState,
  type GroupName,
} from "./model";
import type { Context, Item } from "./types";

export const POLL_MS = 3000;
export const NOT_PUBLISHED =
  "The desks worker has not published yet. Check that the plugin is enabled and its worker is running.";

export interface DeskStore {
  get(): DeskState;
  subscribe(fn: () => void): () => void;
  dispatch(a: Action): void;
  /** Subscribe to the bridge and poll once it is open; returns the stop function. */
  start(): () => void;
  poll(): Promise<void>;
  /** answer the item's card: a button's label, or none for Submit and Send */
  answer(key: string, button?: string): Promise<void>;
  /** take back an answer the orchestrator has not read yet */
  undo(key: string): Promise<void>;
  /** send a message box's text to the orchestrator: about an item, or with no key the desk */
  message(key?: string): Promise<void>;
  openSession(id: string): void;
  /** open or close a card list section, and keep it so per desk */
  setFold(group: GroupName, folded: boolean): void;
  /** the card list's width (null: the default) or hidden state, kept per desk; `later` waits
   *  that many ms for more changes before saving (keyboard steps) */
  setLayout(l: { width?: number | null; collapsed?: boolean }, later?: number): void;
  /** History: show this version's diff (null: none) */
  showVersion(id: number | null): void;
  restoreInstructions(id: number): Promise<void>;
  /** Pause the desk (no orchestrator turns, no new sessions) or resume it. */
  setPaused(paused: boolean): Promise<void>;
  /** the blocked banner's Retry: a new orchestrator session */
  retryOrch(): Promise<void>;
  /** Fresh orchestrator: the session hands over, then a new one starts with the full brief */
  freshOrch(): Promise<void>;
}

export const isReadOnly = (s: DeskState) => s.ctx.readOnly || s.ctx.cityhall;
export const fullItem = (s: DeskState, key: string): Item | null => fullOf(s, key);

export function createDeskStore(bridge: Bridge, pollMs = POLL_MS): DeskStore {
  let state = initialState;
  let focusSent = "";
  // the instructions version History shows, sent with the instructions focus
  let version: number | null = null;
  let layoutTimer: ReturnType<typeof setTimeout> | undefined;
  const subs = new Set<() => void>();

  // tell the worker which card is shown, so it publishes that card in full; the Instructions
  // view focuses "instructions", so the worker publishes the text only while it is shown
  const syncFocus = () => {
    if (!state.payload || !state.desk || isReadOnly(state)) return;
    const sel = selOf(state);
    const ins = state.page === "instructions";
    const k = ins ? INSTRUCTIONS : sel.entry ? sel.key : "";
    if (!k || focusSent === k || (!ins && state.payload.focus?.key === k)) return;
    if (ins && state.payload.instructions) {
      focusSent = k;
      return;
    }
    focusSent = k;
    act("focus", ins ? { key: k, version } : { key: k }).then(
      () => catchUp(k),
      () => {
        focusSent = "";
      },
    );
  };

  // the worker answers a focus with a push, not a reply: read it right after the action is
  // acknowledged, a few times over the next second, instead of waiting for the next poll
  // (about 10 s in all: a worker busy elsewhere still answers within it)
  const CATCH_UP = [0, 120, 250, 400, 600, 800, 1000, 1000, 1200, 1500, 1500, 2000];
  const catchUp = async (k: string) => {
    for (const wait of CATCH_UP) {
      if (wait) await new Promise((r) => setTimeout(r, wait));
      if (focusSent !== k || (k !== INSTRUCTIONS && fullOf(state, k))) return;
      if (k === INSTRUCTIONS && state.payload?.instructions) return;
      await poll();
    }
  };

  // a page action of this desk: the worker routes it by `desk`
  const act = (method: string, params: Record<string, unknown>) =>
    bridge.call("action", { method, params: { ...params, desk: state.desk } });

  const dispatch = (a: Action) => {
    const next = reducer(state, a);
    if (next === state) return;
    state = next;
    for (const fn of subs) fn();
    syncFocus();
  };

  const poll = async () => {
    try {
      const body = await bridge.call("plugins.uiState");
      const all = pageEntries(body, state.ctx.pluginId);
      // an older aoe names no page entry: the first desk's
      if (!state.desk && Object.keys(all).length) dispatch({ type: "context", ctx: { pageId: Object.keys(all)[0] } });
      const entry = state.desk ? all[state.desk] : undefined;
      dispatch({ type: "entry", body: entry, err: entry ? "" : NOT_PUBLISHED, now: Date.now() });
    } catch (e) {
      dispatch({ type: "error", err: `Couldn't read the desk: ${errText(e)}` });
    }
  };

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

  // an answer or Undo: busy until a push shows the item moved on (or the worker refused)
  const send = async (key: string, method: string, params: Record<string, unknown>, pressed: string) => {
    const c = summary(key);
    dispatch({ type: "busy", key, busy: { state: c?.state, updatedAt: c?.updatedAt, at: Date.now(), action: pressed } });
    try {
      await act(method, params);
    } catch (e) {
      dispatch({ type: "busy", key, busy: null });
      dispatch({ type: "msg", key, text: "Could not send that: " + errText(e) });
      return;
    }
    follow(key, () => !state.busy[key]);
  };

  return {
    get: () => state,
    subscribe(fn) {
      subs.add(fn);
      return () => subs.delete(fn);
    },
    dispatch,
    poll,
    start() {
      let stopped = false;
      let timer: ReturnType<typeof setInterval> | undefined;
      const off = bridge.subscribe((event, data) => {
        if (event === "context") dispatch({ type: "context", ctx: (data || {}) as Partial<Context> });
        else if (event === "link") dispatch({ type: "link", link: (data as { link?: string | null } | null)?.link ?? null });
      });
      bridge.ready.then(
        () => {
          if (stopped) return;
          dispatch({ type: "connected" });
          poll();
          timer = setInterval(poll, pollMs);
        },
        (e) => dispatch({ type: "error", err: "The page bridge did not open: " + errText(e) }),
      );
      return () => {
        stopped = true;
        off();
        clearInterval(timer);
      };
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
    async message(key) {
      const k = msgKey(key);
      const text = (state.drafts[k] || "").trim().slice(0, MESSAGE_MAX);
      if (!text || state.busy[k] || isReadOnly(state)) return;
      dispatch({ type: "msg", key: k, text: null });
      dispatch({ type: "busy", key: k, busy: { at: Date.now(), action: "message" } });
      const rev = state.lastRev;
      try {
        await act("message", key ? { key, text } : { text });
      } catch (e) {
        dispatch({ type: "busy", key: k, busy: null });
        dispatch({ type: "msg", key: k, text: "Could not send that: " + errText(e) });
        return;
      }
      dispatch({ type: "busy", key: k, busy: null });
      dispatch({ type: "draft", key: k, text: "" });
      follow(k, () => state.lastRev !== rev, 15_000);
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
    async freshOrch() {
      const key = "fresh";
      if (state.busy[key] || isReadOnly(state)) return;
      dispatch({ type: "msg", key, text: null });
      // busy until a push shows the handover (or the worker says why not)
      dispatch({ type: "busy", key, busy: { at: Date.now(), action: "fresh" } });
      try {
        await act("orch.fresh", {});
      } catch (e) {
        dispatch({ type: "busy", key, busy: null });
        dispatch({ type: "msg", key, text: "Could not send that: " + errText(e) });
        return;
      }
      follow(key, () => !state.busy[key], 15_000);
    },
    async setPaused(paused) {
      const key = "pause";
      if (state.busy[key] || isReadOnly(state)) return;
      dispatch({ type: "msg", key, text: null });
      // busy until a push shows the desk paused (or running), so the button never offers the
      // press it just took
      dispatch({ type: "busy", key, busy: { at: Date.now(), state: String(paused), action: paused ? "pause" : "resume" } });
      try {
        await act("desk.pause", { paused });
      } catch (e) {
        dispatch({ type: "busy", key, busy: null });
        dispatch({ type: "msg", key, text: "Could not send that: " + errText(e) });
        return;
      }
      follow(key, () => !state.busy[key], 15_000);
    },
    showVersion(id) {
      version = id;
      if (isReadOnly(state)) return;
      act("focus", { key: INSTRUCTIONS, version: id }).then(
        () => catchUp(INSTRUCTIONS),
        () => {},
      );
    },
    async restoreInstructions(id) {
      const key = INSTRUCTIONS;
      if (state.busy[key] || isReadOnly(state)) return;
      dispatch({ type: "msg", key, text: null });
      dispatch({ type: "busy", key, busy: { at: Date.now() } });
      try {
        await act("instructions.restore", { id });
      } catch (e) {
        dispatch({ type: "msg", key, text: "Could not restore: " + errText(e) });
      }
      dispatch({ type: "busy", key, busy: null });
      setTimeout(poll, 300);
    },
    setFold(group, folded) {
      dispatch({ type: "fold", group, folded });
      if (isReadOnly(state)) return;
      act("folds.set", { folded: { [group]: folded } }).catch(() => {});
    },
    setLayout(l, later = 0) {
      dispatch({ type: "layout", ...l });
      if (isReadOnly(state)) return;
      const save = () => {
        const { width, collapsed } = state.layout;
        act("layout.set", { listWidth: width, listCollapsed: collapsed }).catch(() => {});
      };
      clearTimeout(layoutTimer);
      if (later) layoutTimer = setTimeout(save, later);
      else save();
    },
    openSession(id) {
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
    },
  };
}
