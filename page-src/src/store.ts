// The desk as an external store: bridge pushes, polling, the focus action and decisions all go
// through dispatch, so side effects follow state changes without React effects.
import { errText, type Bridge } from "./bridge";
import {
  arr,
  BUSY,
  decideParams,
  findEntry,
  fullOf,
  groups,
  initialState,
  INSTRUCTIONS,
  isCi,
  POSTS,
  reducer,
  selOf,
  type Action,
  type DeskState,
} from "./model";
import type { GroupName } from "./model";
import type { Card, Context } from "./types";

export const POLL_MS = 3000;
export const NOT_PUBLISHED =
  "The desk worker has not published yet. Check that the plugin is enabled and its worker is running.";

export interface DeskStore {
  get(): DeskState;
  subscribe(fn: () => void): () => void;
  dispatch(a: Action): void;
  /** Subscribe to the bridge and poll once it is open; returns the stop function. */
  start(): () => void;
  poll(): Promise<void>;
  /** a card's button; rewrite: Send back's verdict to rewrite the draft as */
  decide(key: string, action: string, rewrite?: string): Promise<void>;
  openSession(id: string): void;
  /** open or close a card list section, and keep it so per desk */
  setFold(group: GroupName, folded: boolean): void;
  /** History: show this version's diff (null: none) */
  showVersion(id: number | null): void;
  restoreInstructions(id: number): Promise<void>;
  /** Bring back an item the orchestrator skipped: it is asked to look at it. */
  bringBack(key: string, extra: { repo?: string; kind: string; num: number }): Promise<void>;
  /** Pause the desk (no orchestrator turns, no new review sessions) or resume it. */
  setPaused(paused: boolean): Promise<void>;
  /** the blocked banner's Retry: a new orchestrator session */
  retryOrch(): Promise<void>;
}

export const isReadOnly = (s: DeskState) => s.ctx.readOnly || s.ctx.cityhall;
export const fullCard = (s: DeskState, key: string): Card | null => fullOf(s, key);

export function createDeskStore(bridge: Bridge, pollMs = POLL_MS): DeskStore {
  let state = initialState;
  let focusSent = "";
  // the instructions version History shows, sent with the instructions focus
  let version: number | null = null;
  const subs = new Set<() => void>();

  // tell the worker which card is shown, so it publishes that card in full; the Instructions
  // view focuses "instructions", so the worker publishes the text only while it is shown
  const syncFocus = () => {
    if (!state.payload || isReadOnly(state)) return;
    const sel = selOf(state);
    const ins = state.page === "instructions";
    const k = ins ? INSTRUCTIONS : sel.entry?.card ? sel.key : "";
    if (!k || focusSent === k || (!ins && state.payload.focus?.key === k)) return;
    if (ins && state.payload.instructions) {
      focusSent = k;
      return;
    }
    focusSent = k;
    bridge.call("action", { method: "focus", params: ins ? { key: k, version } : { key: k } }).then(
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

  const dispatch = (a: Action) => {
    const next = reducer(state, a);
    if (next === state) return;
    state = next;
    for (const fn of subs) fn();
    syncFocus();
    if (Object.values(state.busy).some((b) => b.loading)) queueMicrotask(clearLoaded);
  };

  // a click made before its full card was here was ignored; once the card is here its button
  // reads as itself again, for a click on what is now on screen
  const clearLoaded = () => {
    for (const [k, b] of Object.entries(state.busy))
      if (b.loading && fullOf(state, k)) dispatch({ type: "busy", key: k, busy: null });
  };

  const poll = async () => {
    try {
      const body = await bridge.call("plugins.uiState");
      const p = findEntry(body, state.ctx.pluginId);
      dispatch({ type: "payload", payload: p, err: p ? "" : NOT_PUBLISHED, now: Date.now() });
    } catch (e) {
      dispatch({ type: "error", err: `Couldn't read the desk: ${errText(e)}` });
    }
  };

  // a click's effect arrives in a push the page has to read: after one, read quickly until the
  // card settles (busy cleared and not being posted or with the reviewer), then back to the slow poll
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
  const cardSettled = (key: string) => () => {
    if (state.busy[key]) return false;
    const c = arr(state.payload?.cards).find((x) => x.key === key);
    return !c || !BUSY.includes(c.state || "open");
  };

  const byKey = (key: string) => {
    const g = groups(state.payload);
    return fullCard(state, key) || [...g.need, ...g.wait, ...g.done].find((c) => c.key === key) || null;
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
    async decide(key, a, rewrite) {
      const c = byKey(key);
      if (!c || (state.busy[key] && !state.busy[key].loading) || isReadOnly(state)) return;
      dispatch({ type: "msg", key, text: null });
      // only a post needs the full card: nothing posts unseen
      if (!fullOf(state, key) && !isCi(c) && POSTS.includes(a)) {
        // the full card is on its way: nothing posts unseen, so the click is ignored and its
        // button says the card is loading
        dispatch({ type: "busy", key, busy: { state: c.state, updatedAt: c.updatedAt, at: Date.now(), action: a, loading: true } });
        void catchUp(key);
        return;
      }
      const r = decideParams(c, a, state.notes[key] || "", state.picks, rewrite);
      if ("msg" in r) {
        dispatch({ type: "msg", key, text: r.msg });
        // an action that needs a note opens the note box (in the card header, under the buttons)
        if (a === "send_back") {
          dispatch({ type: "toggle", key: `${key}:note`, open: true });
          setTimeout(() => document.querySelector<HTMLTextAreaElement>(`textarea[data-note="${CSS.escape(key)}"]`)?.focus(), 0);
        }
        return;
      }
      dispatch({ type: "busy", key, busy: { state: c.state, updatedAt: c.updatedAt, at: Date.now(), action: rewrite ? `${a}:${rewrite}` : a } });
      try {
        await bridge.call("action", { method: "decide", params: r.params });
        dispatch({ type: "sent", key, action: a });
      } catch (e) {
        dispatch({ type: "busy", key, busy: null });
        dispatch({ type: "msg", key, text: "Could not send that: " + errText(e) });
        return;
      }
      follow(key, cardSettled(key));
    },
    async bringBack(key, extra) {
      if (state.busy[key] || isReadOnly(state)) return;
      dispatch({ type: "msg", key, text: null });
      dispatch({ type: "busy", key, busy: { at: Date.now() } });
      try {
        await bridge.call("action", { method: "decide", params: { key, action: "bring_back", reason: "", ...extra } });
      } catch (e) {
        dispatch({ type: "busy", key, busy: null });
        dispatch({ type: "msg", key, text: "Could not send that: " + errText(e) });
        return;
      }
      follow(key, cardSettled(key));
    },
    async retryOrch() {
      const key = "retry";
      if (state.busy[key] || isReadOnly(state)) return;
      dispatch({ type: "msg", key, text: null });
      // busy until a push shows the desk no longer blocked (or the worker answers with a message)
      dispatch({ type: "busy", key, busy: { at: Date.now(), action: "retry" } });
      try {
        await bridge.call("action", { method: "orch.retry", params: {} });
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
        await bridge.call("action", { method: "desk.pause", params: { paused } });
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
      bridge.call("action", { method: "focus", params: { key: INSTRUCTIONS, version: id } }).then(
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
        await bridge.call("action", { method: "instructions.restore", params: { id } });
      } catch (e) {
        dispatch({ type: "msg", key, text: "Could not restore: " + errText(e) });
      }
      dispatch({ type: "busy", key, busy: null });
      setTimeout(poll, 300);
    },
    setFold(group, folded) {
      dispatch({ type: "fold", group, folded });
      if (isReadOnly(state)) return;
      bridge.call("action", { method: "folds.set", params: { folded: { [group]: folded } } }).catch(() => {});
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
