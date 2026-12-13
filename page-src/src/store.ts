// The desk as an external store: bridge pushes, polling, the focus action and decisions all go
// through dispatch, so side effects follow state changes without React effects.
import { errText, type Bridge } from "./bridge";
import {
  arr,
  BRING_BACK,
  btnId,
  BUSY,
  decideParams,
  deskBodies,
  entries,
  findIndex,
  fullOf,
  initialState,
  INSTRUCTIONS,
  reducer,
  seenOf,
  selOf,
  UNDO,
  type Action,
  type DeskState,
  type GroupName,
} from "./model";
import type { CardAction, Context, Item } from "./types";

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
  /** a card's button, as the payload lists it */
  decide(key: string, b: CardAction): Promise<void>;
  /** Undo a queued decision, or Bring back a set aside item */
  undo(key: string, action: typeof UNDO | typeof BRING_BACK): Promise<void>;
  /** the New work box: true once the worker took it */
  intake(text: string): Promise<boolean>;
  openSession(id: string): void;
  /** open or close a card list section, and keep it so per desk */
  setFold(group: GroupName, folded: boolean): void;
  /** History: show this version's diff (null: none) */
  showVersion(id: number | null): void;
  restoreInstructions(id: number): Promise<void>;
  /** Pause the desk (no orchestrator turns, no new sessions) or resume it. */
  setPaused(paused: boolean): Promise<void>;
  /** the blocked banner's Retry: a new orchestrator session */
  retryOrch(): Promise<void>;
  /** show a desk ("" for the Desks Home), opening one of its items when key is given */
  switchDesk(desk: string, key?: string): void;
  /** the chooser's Turn on: the desks that are on from now */
  setDesks(enabled: string[]): Promise<void>;
}

export const isReadOnly = (s: DeskState) => s.ctx.readOnly || s.ctx.cityhall;
export const fullItem = (s: DeskState, key: string): Item | null => fullOf(s, key);

export function createDeskStore(bridge: Bridge, pollMs = POLL_MS): DeskStore {
  let state = initialState;
  let focusSent = "";
  // the instructions version History shows, sent with the instructions focus
  let version: number | null = null;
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

  // a page action of the desk shown: the worker routes it by `desk`
  const act = (method: string, params: Record<string, unknown>) =>
    bridge.call("action", { method, params: { ...params, desk: state.desk } });

  const dispatch = (a: Action) => {
    const next = reducer(state, a);
    if (next === state) return;
    // another desk: its focus is its own
    if (next.desk !== state.desk) focusSent = "";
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
      const index = findIndex(body, state.ctx.pluginId);
      dispatch({ type: "uistate", index, bodies: deskBodies(body, state.ctx.pluginId), err: index ? "" : NOT_PUBLISHED, now: Date.now() });
    } catch (e) {
      dispatch({ type: "error", err: `Couldn't read the desk: ${errText(e)}` });
    }
  };

  // a click's effect arrives in a push the page has to read: after one, read quickly until the
  // item settles (busy cleared and not queued or working), then back to the slow poll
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
    const c = arr(state.payload?.items).find((x) => x.key === key);
    return !c || !BUSY.includes(c.state || "open");
  };

  // an item, or a row the page made of a skip or a session at work
  const summary = (key: string) =>
    arr(state.payload?.items).find((c) => c.key === key) || entries(state.payload).find((e) => e.key === key)?.item || null;

  const send = async (key: string, params: Record<string, unknown>, pressed: string) => {
    const c = summary(key);
    dispatch({ type: "busy", key, busy: { state: c?.state, updatedAt: c?.updatedAt, at: Date.now(), action: pressed } });
    try {
      await act("decide", params);
      dispatch({ type: "sent", key, action: String(params.action) });
    } catch (e) {
      dispatch({ type: "busy", key, busy: null });
      dispatch({ type: "msg", key, text: "Could not send that: " + errText(e) });
      return;
    }
    follow(key, cardSettled(key));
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
    async decide(key, b) {
      const sum = summary(key);
      if (!sum || (state.busy[key] && !state.busy[key].loading) || isReadOnly(state)) return;
      dispatch({ type: "msg", key, text: null });
      const it = fullOf(state, key);
      // nothing acts unseen: a click before the full card is here is ignored, and its button
      // says the card is loading
      if (!it) {
        dispatch({ type: "busy", key, busy: { state: sum.state, updatedAt: sum.updatedAt, at: Date.now(), action: btnId(b), loading: true } });
        void catchUp(key);
        return;
      }
      const r = decideParams(it, b, state.notes[key] || "", state.ticks, state.switches[key] || {});
      if ("msg" in r) {
        dispatch({ type: "msg", key, text: r.msg });
        // a note it needs: the note box opens (under the card's buttons)
        if (r.note) {
          dispatch({ type: "toggle", key: `${key}:note`, open: true });
          setTimeout(() => document.querySelector<HTMLTextAreaElement>(`textarea[data-note="${CSS.escape(key)}"]`)?.focus(), 0);
        }
        return;
      }
      await send(key, { ...r.params }, btnId(b));
    },
    async undo(key, action) {
      const it = fullOf(state, key) || summary(key);
      if (!it || state.busy[key] || isReadOnly(state)) return;
      dispatch({ type: "msg", key, text: null });
      await send(key, { key, action, reason: "", seen: seenOf(it) }, action);
    },
    async intake(text) {
      const key = "intake";
      if (state.busy[key] || isReadOnly(state) || !text.trim()) return false;
      dispatch({ type: "msg", key, text: null });
      dispatch({ type: "busy", key, busy: { at: Date.now(), action: key } });
      try {
        await act("intake", { text });
      } catch (e) {
        dispatch({ type: "busy", key, busy: null });
        dispatch({ type: "msg", key, text: "Could not send that: " + errText(e) });
        return false;
      }
      follow(key, () => !state.busy[key], 15_000);
      return true;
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
    switchDesk(desk, key) {
      dispatch({ type: "desk", desk, key, now: Date.now() });
    },
    async setDesks(enabled) {
      const key = "desks";
      if (state.busy[key] || isReadOnly(state) || state.index?.choice?.from === "setting") return;
      dispatch({ type: "msg", key, text: null });
      dispatch({ type: "busy", key, busy: { at: Date.now(), action: key } });
      try {
        await bridge.call("action", { method: "desks.set", params: { enabled } });
      } catch (e) {
        dispatch({ type: "busy", key, busy: null });
        dispatch({ type: "msg", key, text: "Could not send that: " + errText(e) });
        return;
      }
      // the worker's answer is the next index: the desks on, or its message
      const at = state.index?.msgAt?.[key] ?? 0;
      const want = [...enabled].sort().join(",");
      const settled = () => {
        const ix = state.index;
        const on = (ix?.desks || []).filter((d) => d.on).map((d) => d.id).sort().join(",");
        return on === want || (ix?.msgAt?.[key] ?? 0) !== at;
      };
      const t0 = Date.now();
      for (const wait of [150, 300, 500, 800, 1200, 1500, 2000, 2000, 3000, 3000]) {
        await new Promise((r) => setTimeout(r, wait));
        await poll();
        if (settled() || Date.now() - t0 > 15_000) break;
      }
      dispatch({ type: "busy", key, busy: null });
      if (settled()) dispatch({ type: "choosing", open: false });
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
