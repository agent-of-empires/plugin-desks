// Dictation through aoe (plugin-api.md "Dictation"): aoe records, and the page gets the text and how loud it is.
// One recording at a time, into the field whose microphone was pressed; components/SpokenField.tsx draws it there.
import { useSyncExternalStore } from "react";
import { flushSync } from "react-dom";
import { errText, type Bridge } from "./bridge";

type State = "opening" | "recording" | "finishing" | "done" | "cancelled" | "failed";
interface Push {
  id: number;
  state: State;
  text: string;
  settled: number;
  silent?: boolean;
  message?: string;
  retry?: boolean;
}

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
  /** one bar of the waveform each, newest last; read on every frame, so it is no state */
  levels: number[];
  silent?: boolean;
  /** what the field had, for Cancel, and where the cursor was */
  original: { text: string; start: number; end: number };
  /** what it has now, so an edit meanwhile can be taken back */
  text: string;
  /** aoe's number for it, once it has answered */
  id?: number;
  numbered: Promise<number>;
  message?: string;
  retry?: boolean;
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
  const { state, message, retry, settled, silent } = p;
  // as a text box keeps it, or its text would look changed
  const said = p.text.replace(/\r\n?/g, "\n");
  const words = state === "cancelled" ? r.original.text : said ? r.before + said + r.after : r.text;
  const over = state === "done" || state === "cancelled";
  // first, so that the text written below is not taken for an edit
  set({ run: over ? null : { ...r, state, message, retry, text: words, draft: said, settled, silent } });
  if (words === r.text && runs({ ...r, state })) return;
  const { start, end } = r.original;
  if (state === "cancelled" || !said) r.box.write(words, start, end);
  else r.box.write(words, r.before.length + said.length);
}

export function connectSpeech(b: Bridge) {
  bridge = b;
  return b.subscribe((event, data) => {
    if (event === "speech") heard(data as Push);
    if (event === "speechLevel") {
      const { id, level } = data as { id: number; level: number };
      if (runs(now.run) && now.run.id === id) now.run.levels.push(level);
    }
    if (event === "context") set({ offered: !!(data as { speech?: boolean }).speech });
  });
}

/** At once where the number is known, so that a Cancel goes out before the next Start. */
function call(r: Run, method: string) {
  const go = (id: number) => bridge!.call(method, { id });
  (r.id === undefined ? r.numbered.then(go) : go(r.id)).catch(() => {});
}

/** Call it inside the tap: an iPhone records only from one. */
export function startSpeech(field: string, box: Box, hints: string[] = []) {
  if (!bridge || runs(now.run)) return;
  early = null;
  const numbered = bridge.call<{ id: number }>("speech.start", { hints }).then(({ id }) => id);
  set({
    run: {
      field,
      box,
      numbered,
      state: "opening",
      draft: "",
      settled: 0,
      levels: [],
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
      if (r) set({ run: { ...r, state: "failed", message: errText(e) } });
    },
  );
}
export const stopSpeech = () => now.run && call(now.run, "speech.stop");
export function retrySpeech() {
  const r = now.run;
  if (!r) return;
  // Cancel then undoes this try only, not what was edited since the first
  set({ run: { ...r, ...(r.draft ? { original: { text: r.text, start: r.before.length + r.draft.length, end: r.before.length + r.draft.length } } : around(r.box)) } });
  r.box.focus();
  call(r, "speech.retry");
}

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

/** The field's text after an edit. While words come it is taken back; after a failure Try again follows it, and goes
 *  once words that were heard are changed or gone. */
export function edited(field: string, text: string) {
  const r = now.run;
  if (r?.field !== field || text === r.text) return text;
  if (runs(r)) return r.text;
  const { before, draft, after } = r;
  if (draft && text.startsWith(before + draft)) set({ run: { ...r, text, after: text.slice(before.length + draft.length) } });
  else if (draft && text.endsWith(draft + after)) set({ run: { ...r, text, before: text.slice(0, text.length - draft.length - after.length) } });
  else if (!draft && r.retry) set({ run: { ...r, text } });
  else leaveSpeech(field);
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
    problem: mine?.state === "failed" ? { text: mine.message || "That did not work.", retry: !!mine.retry } : null,
  };
}
