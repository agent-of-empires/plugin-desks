// The large pictures of a card. The page entry holds only small previews and an id for each large form; this asks
// the worker for one slice after the other and puts the file together as a blob: URL, kept for the visit. Where aoe has
// the bridge's `request`, a slice is its reply. Else the page asks for a piece (media.want) and takes it from the entries
// the store reads; the next question is then also the word that the last piece came, so nothing is sent once the card
// closes or the page goes away.
import type { Media, MediaItem, PicRef, Piece } from "./types";

/** Files kept for the visit; past it the ones shown longest ago go. */
const KEEP_BYTES = 48 * 1024 * 1024;
/** Cards whose previews and ids are kept. */
const CARDS = 30;
/** A question with no answer is asked again after this long, and given up after TRIES of them. */
const ANSWER_MS = 3000;
const TRIES = 4;
/** While the worker makes a card's large forms, its entry is read this often. */
const WAIT_MS = 700;
/** How long the worker takes to put a piece up, at first; what it does take adjusts it. */
const LEAD_MS = 20;
const LEAD = [8, 250] as const;

export interface Pic {
  /** blob: URL, once it is whole */
  url?: string;
  /** a long text, once it is whole */
  text?: string;
  /** 0 to 1 */
  got: number;
  failed?: boolean;
}

interface File_ {
  ref: PicRef;
  /** the desk whose card shows it */
  desk: string;
  bytes: Uint8Array<ArrayBuffer> | null;
  /** the ranges that came, in order and apart */
  have: [number, number][];
  url?: string;
  text?: string;
  tries: number;
  failed?: boolean;
  gone?: boolean;
  used: number;
}

export interface Pictures {
  subscribe(fn: () => void): () => void;
  /** changes whenever what get() or media() gives does */
  version(): number;
  get(ref: PicRef | undefined): Pic | null;
  /** the media of the item's card n: the entry's, or what it last was while another page's card is in focus */
  media(key: string, n: number | undefined, now: Media | undefined): MediaItem[];
  /** ask for the media of a card the entry does not hold */
  ask(key: string | null): void;
  /** what the open card shows, the most wanted first, and whether the worker is still making some of it;
   *  null when it closes */
  show(refs: PicRef[] | null, waiting?: boolean): void;
  /** ask for a long text, also again when that failed */
  read(ref: PicRef): void;
  /** ask again for one that failed */
  retry(ref: PicRef): void;
  /** the piece in an entry the store read, and the shown desk's media */
  take(piece: Piece | undefined, media?: Media): void;
}

const bytesOf = (b: string) => {
  const s = atob(b);
  const out = new Uint8Array(s.length);
  for (let i = 0; i < s.length; i++) out[i] = s.charCodeAt(i);
  return out;
};

/** The media with the previews the page has already: a full entry leaves them out while it carries a piece. */
export function filled(now: Media, had: Media | undefined): Media {
  if (!had || had.key !== now.key || had.n !== now.n || had.items.length !== now.items.length) return now;
  const idOf = (m: MediaItem) => (m.full || m.still)?.id;
  return {
    ...now,
    items: now.items.map((m, i) => {
      const was = had.items[i];
      return m.src || m.poster || m.name !== was.name || idOf(m) !== idOf(was) ? m : { ...m, src: was.src, poster: was.poster };
    }),
  };
}

/** The ranges with one more, joined where they touch. */
export function joined(have: [number, number][], at: number, end: number): [number, number][] {
  const out: [number, number][] = [];
  for (const r of [...have, [at, end] as [number, number]].sort((a, b) => a[0] - b[0])) {
    const last = out[out.length - 1];
    if (last && r[0] <= last[1]) last[1] = Math.max(last[1], r[1]);
    else out.push([r[0], r[1]]);
  }
  return out;
}

export function createPictures(o: {
  act: (method: string, params: Record<string, unknown>, desk?: string) => Promise<unknown>;
  /** a file's bytes from `at` on, by the worker request; null where aoe has none */
  slice?: (desk: string, id: string, at: number) => Promise<Piece> | null;
  /** the desk the page shows: two desks can have a card by the same key */
  desk: () => string;
  /** read the page entry now; its piece comes back through take() */
  read: () => Promise<void>;
  /** the page may ask: it is connected and not read-only */
  can: () => boolean;
}): Pictures {
  const page = Math.random().toString(36).slice(2, 12) || "p";
  const files = new Map<string, File_>();
  const cards = new Map<string, Media>(); // by at()
  const at = (key: string, desk = o.desk()) => `${desk}:${key}`;
  const subs = new Set<() => void>();
  const asked = new Map<string, number>();
  let want: PicRef[] = [];
  const texts = new Map<string, PicRef>(); // asked for, before any picture
  let version = 0;
  let clock = 0;
  let lead = LEAD_MS;
  let running = false;
  let look: ReturnType<typeof setInterval> | undefined;

  const changed = () => {
    version++;
    for (const fn of subs) fn();
  };
  const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
  const hidden = () => typeof document !== "undefined" && document.visibilityState === "hidden";

  const fileOf = (ref: PicRef) => {
    let f = files.get(ref.id);
    if (!f) files.set(ref.id, (f = { ref, desk: o.desk(), bytes: null, have: [], tries: 0, used: 0 }));
    return f;
  };
  const next = () => [...texts.values(), ...want].map(fileOf).find((f) => !f.url && f.text === undefined && !f.failed);
  const missing = (f: File_) => (f.have[0]?.[0] === 0 ? f.have[0][1] : 0);
  const gotOf = (f: File_) => f.have.reduce((n, [a, b]) => n + b - a, 0);

  const trim = () => {
    const kept = new Set([...texts.keys(), ...want.map((r) => r.id)]);
    const old = [...files.values()].filter((f) => !kept.has(f.ref.id)).sort((a, b) => a.used - b.used);
    let total = [...files.values()].reduce((n, f) => n + (f.bytes || f.url ? f.ref.size : 0), 0);
    for (const f of old) {
      if (total <= KEEP_BYTES) return;
      if (f.url) URL.revokeObjectURL(f.url);
      files.delete(f.ref.id);
      total -= f.ref.size;
    }
  };

  /** Bytes of a file, or that the desk no longer has it. */
  const put = (f: File_, p: Piece) => {
    if (p.gone) {
      f.gone = true;
      return;
    }
    if (typeof p.at !== "number" || !p.b || p.size !== f.ref.size) return;
    if (f.have.some(([a, b]) => a <= p.at! && p.at! < b && b >= p.at! + Math.floor((p.b!.length * 3) / 4) - 2)) return;
    const b = bytesOf(p.b);
    f.bytes ||= new Uint8Array(f.ref.size);
    if (p.at + b.length > f.bytes.length) return;
    f.bytes.set(b, p.at);
    f.have = joined(f.have, p.at, p.at + b.length);
    if (f.have[0][0] === 0 && f.have[0][1] === f.ref.size) {
      if (f.ref.type === "text/plain") f.text = new TextDecoder().decode(f.bytes);
      else f.url = URL.createObjectURL(new Blob([f.bytes], { type: f.ref.type }));
      f.bytes = null;
      f.have = [];
      trim();
    }
    changed();
  };

  // one file at a time, one slice at a time. For a piece the poll goes out a moment after the question, not after
  // its reply, so it costs one round trip. After a pause (no connection, a hidden tab) the next read goes on
  const run = async () => {
    if (running || !next() || !o.can() || hidden()) return;
    running = true;
    let pieces = false;
    let f: File_ | undefined;
    while ((f = next()) && o.can() && !hidden()) {
      const was = gotOf(f);
      const moved = () => gotOf(f!) !== was || !!f!.gone || next() !== f;
      let refused = false;
      const reply = o.slice?.(f.desk, f.ref.id, missing(f));
      if (reply) {
        try {
          put(f, await reply);
        } catch {
          refused = true;
        }
        refused ||= !moved();
      } else {
        pieces = true;
        o.act("media.want", { page, id: f.ref.id, at: missing(f) }, f.desk).catch(() => (refused = true));
        const t0 = Date.now();
        for (let wait = lead, first = true; !moved() && !refused && Date.now() - t0 < ANSWER_MS; first = false) {
          await sleep(wait);
          await o.read();
          if (moved()) lead = first ? Math.max(LEAD[0], lead * 0.85) : Math.min(LEAD[1], lead * 1.3);
          wait = Math.min(400, wait * 1.6);
        }
      }
      if (moved() && !f.gone) f.tries = 0;
      else if (f.gone || ++f.tries >= TRIES) {
        f.failed = true;
        changed();
      } else if (refused) await sleep(500);
    }
    running = false;
    if (pieces && o.can()) o.act("media.stop", { page }).catch(() => {});
  };
  const retry = (ref: PicRef) => {
    const f = fileOf(ref);
    f.failed = f.gone = false;
    f.tries = 0;
    changed();
    void run();
  };
  if (typeof document !== "undefined") document.addEventListener("visibilitychange", () => void run());

  return {
    subscribe(fn) {
      subs.add(fn);
      return () => subs.delete(fn);
    },
    version: () => version,
    get(ref) {
      if (!ref) return null;
      const f = files.get(ref.id);
      return { url: f?.url, text: f?.text, got: f ? (f.url ? 1 : gotOf(f) / ref.size) : 0, failed: f?.failed };
    },
    media(key, n, now) {
      const had = cards.get(at(key));
      const m = now?.key === key ? filled(now, had) : had;
      return m && n !== undefined && (m.n == null || m.n === n) ? m.items : [];
    },
    ask(key) {
      if (!key || !o.can()) return;
      const id = at(key);
      const t0 = Date.now();
      if (t0 - (asked.get(id) || 0) < ANSWER_MS) return;
      asked.set(id, t0);
      const before = cards.get(id);
      o.act("media.refs", { page, key }).catch(() => {});
      // it comes in one of the next entries, with the card's focus or as the answer
      void (async () => {
        for (let wait = lead; cards.get(id) === before && Date.now() - t0 < ANSWER_MS && o.can(); wait = Math.min(400, wait * 1.6)) {
          await sleep(wait);
          await o.read();
        }
      })();
    },
    show(refs, waiting = false) {
      want = refs || [];
      clearInterval(look);
      if (waiting) look = setInterval(() => void (hidden() || running || o.read()), WAIT_MS);
      for (const r of want) {
        const f = fileOf(r);
        f.used = ++clock;
        f.desk = o.desk();
      }
      void run();
    },
    read(ref) {
      texts.set(ref.id, ref);
      fileOf(ref).desk = o.desk();
      retry(ref);
    },
    retry,
    take(p, media) {
      if (media?.key) {
        const id = at(media.key);
        const m = filled(media, cards.get(id));
        cards.delete(id);
        cards.set(id, m);
        if (cards.size > CARDS) cards.delete(cards.keys().next().value!);
      }
      void run();
      if (!p) return;
      if (p.items && p.key) {
        const id = at(p.key, p.desk);
        const m = filled({ key: p.key, n: p.n, items: p.items }, cards.get(id));
        if (p.page !== page || JSON.stringify(cards.get(id)) === JSON.stringify(m)) return;
        cards.set(id, m);
        return changed();
      }
      const f = p.id ? files.get(p.id) : undefined;
      if (f && !f.url && f.text === undefined) put(f, p);
    },
  };
}
