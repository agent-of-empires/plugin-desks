// The page bridge (plugin-api.md "Page bridge"): `ready` to the parent with the URL nonce and
// one end of a MessageChannel; every later request, reply and push travels over that channel.
import type { Theme } from "./types";

export interface BridgeError {
  code?: string;
  message?: string;
}

type Reply = { id: number; result?: unknown; error?: BridgeError };
type Push = { event: string; data: unknown };
export type Listener = (event: string, data: unknown) => void;

export interface Bridge {
  /** Resolves once the dashboard accepted `ready`. */
  ready: Promise<void>;
  call<T = unknown>(method: string, params?: object): Promise<T>;
  /** Subscribe to pushes; the latest push of each event is replayed to a new listener. */
  subscribe(listener: Listener): () => void;
}

/** The channel desk.html's head opened: `ready` (id 1) already sent, and what arrived since. */
export interface EarlyBridge {
  port: MessagePort;
  queue: MessageEvent[];
}

export function openBridge(
  target: Window = window.parent,
  nonce = location.hash.slice(1),
  early = (window as { __deskBridge?: EarlyBridge }).__deskBridge,
): Bridge {
  let next = 0;
  const pending = new Map<number, (m: Reply) => void>();
  const listeners = new Set<Listener>();
  const last = new Map<string, unknown>();
  const channel = early ? null : new MessageChannel();
  const port1 = early ? early.port : channel!.port1;

  const receive = ({ data: m }: MessageEvent) => {
    if (!m || m.aoeBridge !== 1) return;
    if (typeof m.event === "string") {
      const { event, data } = m as Push;
      if (event === "theme") applyTheme(data as Theme);
      last.set(event, data);
      for (const l of listeners) l(event, data);
      return;
    }
    const p = pending.get(m.id);
    if (p) {
      pending.delete(m.id);
      p(m as Reply);
    }
  };

  const request = <T>(msg: object, send: (m: object) => void): Promise<T> => {
    const id = ++next;
    const reply = new Promise<T>((resolve, reject) =>
      pending.set(id, (m) => (m.error ? reject(m.error) : resolve(m.result as T))),
    );
    send({ aoeBridge: 1, id, ...msg });
    return reply;
  };

  port1.onmessage = receive;
  const ready = channel
    ? request<void>({ method: "ready", params: { nonce } }, (m) => target.postMessage(m, "*", [channel.port2]))
    : request<void>({}, () => {});
  early?.queue.splice(0).forEach(receive);

  return {
    ready,
    call: <T>(method: string, params?: object) =>
      request<T>(params === undefined ? { method } : { method, params }, (m) => port1.postMessage(m)),
    subscribe(listener) {
      listeners.add(listener);
      for (const [event, data] of last) listener(event, data);
      return () => listeners.delete(listener);
    },
  };
}

/** Paints the dashboard's resolved theme on <html>, as aoe's lib/theme.ts does for the dashboard itself. */
export function applyTheme(t: Theme | null | undefined, root: HTMLElement = document.documentElement) {
  const appearance = t?.appearance === "light" ? "light" : "dark";
  root.style.colorScheme = appearance;
  root.dataset.themeAppearance = appearance;
  const vars = t?.cssVars || {};
  for (const [k, v] of Object.entries(vars)) {
    if (/^--[\w-]+$/.test(k)) root.style.setProperty(k, String(v));
  }
  // the accent fill (the "say" primary) needs a text colour aoe does not send
  const accent = vars["--color-accent-500"];
  if (accent && !vars["--color-text-on-accent"]) {
    const on = textOn(String(accent));
    if (on) root.style.setProperty("--color-text-on-accent", on);
  }
}

const lum = (hex: string) => {
  const m = /^#([0-9a-f]{6})$/i.exec(hex.trim());
  if (!m) return null;
  const ch = [0, 2, 4].map((i) => parseInt(m[1].slice(i, i + 2), 16) / 255);
  const [r, g, b] = ch.map((x) => (x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};

/** WCAG contrast of two #rrggbb colours, 1 to 21. */
export function contrast(a: string, b: string) {
  const x = lum(a), y = lum(b);
  if (x === null || y === null) return 0;
  return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
}

/** Black or white, whichever reads better on `fill`; null when `fill` is not #rrggbb. */
export function textOn(fill: string) {
  if (lum(fill) === null) return null;
  return contrast(fill, "#000000") >= contrast(fill, "#ffffff") ? "#000000" : "#ffffff";
}

export const errText = (e: unknown) => {
  const b = e as BridgeError | undefined;
  return (b && (b.message || b.code)) || String(e);
};
