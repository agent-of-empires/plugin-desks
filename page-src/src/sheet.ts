// The text sheet (components/TextSheet.tsx), opened from a button rather than from a tap on a field.
import type { Files } from "./files";

/** The files of a box, by the box's name (drafts.ts). */
export type Attach = { files: Files; box: string };

/** What the sheet is open for: its words, the text to start from, and where Done puts the text (false: it can't). */
export type Open = {
  asks: string;
  /** shown in place of `asks`, between the buttons */
  title?: string;
  value: string;
  line: boolean;
  done: string;
  box?: { placeholder?: string; numeric?: boolean };
  put: (text: string) => boolean;
  /** the box takes files */
  attach?: Attach;
  /** has the text at every change, so that it is kept when the page goes; also after Cancel */
  keep?: (text: string) => void;
  /** undoes what `keep` did */
  cancel?: () => void;
  /** Done sends it: not while it is too long, or a file is on its way */
  sends?: boolean;
  /** sends what Done has put in the page's field */
  then?: () => void;
  /** starts recording at once, with these words to expect */
  speak?: string[];
};
type Question = Omit<Open, "line" | "value"> & { line?: boolean; value?: string };

let opener: ((o: Open) => void) | null = null;
export const setOpener = (o: typeof opener) => (opener = o);

/** Opens the sheet, focused inside the same tap, as a tap on a field does. */
export const openSheet = (o: Question) => opener?.({ line: false, value: "", ...o });

let speaker: ((el: HTMLTextAreaElement, hints: string[]) => void) | null = null;
export const setSpeaker = (s: typeof speaker) => (speaker = s);
/** Opens the sheet for a field and records into it, inside the same tap. */
export const speakIn = (el: HTMLTextAreaElement, hints: string[] = []) => speaker?.(el, hints);
/** The fields that can be sent by themselves (SpokenField's `onSend`), each with how as of its last render. */
export const senders = new WeakMap<Element, { current?: () => void }>();
/** The files of a field that takes some. */
export const attaches = new WeakMap<Element, Attach>();
/** Sends the field as it is by then; undefined: it can't be sent by itself. */
export const senderOf = (el: Element) => (senders.has(el) ? () => senders.get(el)?.current?.() : undefined);
