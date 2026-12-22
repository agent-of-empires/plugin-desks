// The text sheet (components/TextSheet.tsx), opened from a button rather than from a tap on a field.

/** What the sheet is open for: its words, the text to start from, and where Done puts the text (false: it can't). */
export type Open = {
  asks: string;
  value: string;
  line: boolean;
  done: string;
  box?: { placeholder?: string; numeric?: boolean };
  put: (text: string) => boolean;
  /** Done sends it: not while it is too long */
  sends?: boolean;
  /** sends what Done has put in the page's field */
  then?: () => void;
  /** another way to the same end, beside the words */
  link?: { label: string; go: () => void };
  /** starts recording at once, with these words to expect */
  speak?: string[];
  /** what it is about, where the sheet lets you choose */
  about?: string;
};
export type Question = Omit<Open, "line" | "value"> & { line?: boolean; value?: string };

let opener: ((all: Open[]) => void) | null = null;
export const setOpener = (o: typeof opener) => (opener = o);

/** Opens the sheet, focused inside the same tap, as a tap on a field does. With more than one it starts at the first
 *  and has a switch. */
export const openSheet = (...all: Question[]) => opener?.(all.map((o) => ({ line: false, value: "", ...o })));

let speaker: ((el: HTMLTextAreaElement, hints: string[]) => void) | null = null;
export const setSpeaker = (s: typeof speaker) => (speaker = s);
/** Opens the sheet for a field and records into it, inside the same tap. */
export const speakIn = (el: HTMLTextAreaElement, hints: string[] = []) => speaker?.(el, hints);
/** The fields that can be sent by themselves (SpokenField's `onSend`), each with how as of its last render. */
export const senders = new WeakMap<Element, { current?: () => void }>();
/** Sends the field as it is by then; undefined: it can't be sent by itself. */
export const senderOf = (el: Element) => (senders.has(el) ? () => senders.get(el)?.current?.() : undefined);
