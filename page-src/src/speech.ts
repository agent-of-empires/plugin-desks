// Dictation through aoe (plugin-api.md "Dictation"): aoe records and draws its row; the page gets the text.
// One recording at a time, into the field whose microphone was pressed; components/SpokenField.tsx keeps room for the row.
import { useLayoutEffect, useRef, useSyncExternalStore } from "react";
import { flushSync } from "react-dom";
import { errText, type Bridge } from "./bridge";

type State = "opening" | "recording" | "finishing" | "done" | "cancelled" | "failed";
interface Push {
  id: number;
  state: State;
  text: string;
  settled: number;
  /** with "done": the row's arrow ended it */
  send?: boolean;
}
/** Where aoe draws its row; null: not in sight. */
export type Strip = { x: number; y: number; width: number; height: number } | null;

/** The field the words go into. */
export interface Box {
  read: () => { text: string; start: number; end: number };
  /** the cursor, or what is selected, goes from `start` to `end` */
  write: (text: string, start: number, end?: number) => void;
  focus: () => void;
}

/** Puts the focus on the field, or on a touch screen on its sheet, where the field would open the keyboard. */
export const focusField = (el: HTMLElement) =>
  (matchMedia("(pointer: coarse)").matches ? el.closest<HTMLElement>('[role="dialog"]') : el)?.focus({ preventScroll: true });

export const boxOf = (el: HTMLTextAreaElement, put: (text: string) => void): Box => ({
  read: () => ({ text: el.value, start: el.selectionStart, end: el.selectionEnd }),
  write: (text, start, end = start) => {
    // drawn first: a new text puts the cursor at its end
    flushSync(() => put(text));
    el.setSelectionRange(start, end);
  },
  focus: () => focusField(el),
});

/** Where the words go: at the cursor, a space apart from what is there. */
function around(box: Box) {
  const { text, start, end } = box.read();
  const before = text.slice(0, start);
  const after = text.slice(end);
  return {
    before: before && !/\s$/.test(before) ? `${before} ` : before,
    after: /^[\p{L}\p{N}]/u.test(after) ? ` ${after}` : after,
    original: { text, start, end },
    text,
  };
}

interface Run {
  field: string;
  box: Box;
  state: State;
  before: string;
  /** the words so far, the first `settled` characters for good */
  draft: string;
  settled: number;
  after: string;
  /** sends the field's text as it is by then */
  send?: () => void;
  /** what the field had, for Cancel, and where the cursor was */
  original: { text: string; start: number; end: number };
  /** what it has now, so an edit meanwhile can be taken back */
  text: string;
  /** aoe's number for it, once it has answered */
  id?: number;
  numbered: Promise<number>;
  /** why aoe refused to start; what fails later its row says */
  refused?: string;
}

let bridge: Bridge | null = null;
/** A push can come before the answer that has its number: kept until then. */
let early: Push | null = null;
let now: { offered: boolean; run: Run | null } = { offered: false, run: null };
const listeners = new Set<() => void>();
const set = (change: Partial<typeof now>) => {
  now = { ...now, ...change };
  for (const l of [...listeners]) l();
};
type Live = Run & { state: "opening" | "recording" | "finishing" };
const runs = (r: Run | null): r is Live => !!r && ["opening", "recording", "finishing"].includes(r.state);

function heard(p: Push) {
  let r = now.run;
  if (!r || r.id !== p.id) return void (early = p);
  // changed meanwhile, as when it was sent: the words go to the cursor instead of undoing that
  if (r.box.read().text !== r.text) r = { ...r, ...around(r.box) };
  const { state, settled } = p;
  // Try again: Cancel then undoes this try only
  if (r.state === "failed" && runs({ ...r, state })) {
    const at = r.before.length + r.draft.length;
    r = { ...r, original: { text: r.text, start: at, end: at } };
  }
  // as a text box keeps it, or its text would look changed
  const said = p.text.replace(/\r\n?/g, "\n");
  const words = state === "cancelled" ? r.original.text : said ? r.before + said + r.after : r.text;
  const over = state === "done" || state === "cancelled";
  // first, so that the text written below is not taken for an edit
  set({ run: over ? null : { ...r, state, text: words, draft: said, settled } });
  if (words === r.text && runs({ ...r, state })) return;
  const { start, end } = r.original;
  if (state === "cancelled" || !said) r.box.write(words, start, end);
  else r.box.write(words, r.before.length + said.length);
  if (p.send && said) r.send?.();
}

export function connectSpeech(b: Bridge) {
  bridge = b;
  return b.subscribe((event, data) => {
    if (event === "speech") heard(data as Push);
    if (event === "context") set({ offered: !!(data as { speech?: boolean }).speech });
  });
}

/** At once where the number is known, so that a Cancel goes out before the next Start. */
function call(r: Run, method: string, more = {}) {
  const go = (id: number) => bridge!.call(method, { id, ...more });
  (r.id === undefined ? r.numbered.then(go) : go(r.id)).catch(() => {});
}

/** Call it inside the tap: an iPhone records only from one. With `send` aoe's row has its arrow. */
export function startSpeech(field: string, box: Box, hints: string[] = [], send?: () => void) {
  if (!bridge || runs(now.run)) return;
  early = null;
  if (now.run) call(now.run, "speech.cancel");
  const numbered = bridge.call<{ id: number }>("speech.start", { hints, send: !!send }).then(({ id }) => id);
  set({
    run: {
      field,
      box,
      numbered,
      state: "opening",
      draft: "",
      settled: 0,
      send,
      ...around(box),
    },
  });
  const mine = () => (now.run?.numbered === numbered ? now.run : null);
  numbered.then(
    (id) => {
      const r = mine();
      if (r) set({ run: { ...r, id } });
      if (r && early?.id === id) heard(early);
    },
    (e) => {
      const r = mine();
      if (r) set({ run: { ...r, state: "failed", refused: errText(e) } });
    },
  );
}
export const stopSpeech = () => now.run && call(now.run, "speech.stop");
/** Tells aoe where the field keeps room for its row. */
export const placeSpeech = (strip: Strip) => now.run && call(now.run, "speech.place", { strip });

/** Ends the field's recording, and aoe forgets its sound. The words so far stay. */
export function leaveSpeech(field: string) {
  const r = now.run;
  if (r?.field !== field) return;
  call(r, "speech.cancel");
  set({ run: null });
}
/** Ends it and brings the old text back, unless the field got another one meanwhile, as when it was sent. */
export function cancelSpeech(field: string) {
  const r = now.run;
  leaveSpeech(field);
  if (r?.field === field && runs(r) && r.box.read().text === r.text) r.box.write(r.original.text, r.original.start, r.original.end);
}

/** The field's text after an edit. While words come it is taken back; after a failure it ends Try again. */
export function edited(field: string, text: string) {
  const r = now.run;
  if (r?.field !== field || text === r.text) return text;
  if (runs(r)) return r.text;
  leaveSpeech(field);
  return text;
}
/** The field got another text without an edit, as when it was sent: a failed recording has no place in it. */
export function replaced(field: string, text: string) {
  const r = now.run;
  if (r?.field === field && !runs(r) && text !== r.text) leaveSpeech(field);
}

/** Stops, and resolves once the final text is in the field; false when none came. */
export function finishSpeech(field: string) {
  return new Promise<boolean>((resolve) => {
    const busy = () => runs(now.run) && now.run.field === field;
    if (!busy()) return resolve(true);
    const check = () => {
      if (busy()) return;
      listeners.delete(check);
      resolve(now.run === null);
    };
    listeners.add(check);
    stopSpeech();
  });
}

const subscribe = (l: () => void) => {
  listeners.add(l);
  return () => void listeners.delete(l);
};

/** `send` for a field whose words go to `what`, a card or some desks: once that is another than when aoe's arrow was
 *  pressed, the text waits in the field instead. */
export function useSendTo(what: string, send: () => void) {
  const { run } = useSyncExternalStore(subscribe, () => now);
  const was = useRef(what);
  useLayoutEffect(() => {
    if (run && run.state !== "finishing") was.current = what;
  });
  return () => {
    if (was.current === what) send();
  };
}

export function useSpeech(field: string) {
  const { offered, run } = useSyncExternalStore(subscribe, () => now);
  const mine = run?.field === field ? run : null;
  return {
    offered,
    state: mine?.state,
    run: runs(mine) ? mine : null,
    /** Words are still to come into this field: it can't be sent yet. */
    busy: runs(mine),
    /** Another field has the microphone. */
    taken: runs(run) && !mine,
    /** aoe draws its row in the field: it records, or says what went wrong. */
    row: !!mine && !mine.refused,
    refused: mine?.refused,
  };
}
