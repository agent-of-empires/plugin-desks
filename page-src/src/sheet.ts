// The text sheet (components/TextSheet.tsx), opened from a button rather than from a tap on a field.

/** What the sheet is open for: its words, the text to start from, and where Done puts the text (false: it can't). */
export type Open = {
  asks: string;
  value: string;
  line: boolean;
  done: string;
  box?: { maxLength?: number; placeholder?: string; numeric?: boolean };
  put: (text: string) => boolean;
  /** another way to the same end, beside the words */
  link?: { label: string; go: () => void };
};

let opener: ((o: Open) => void) | null = null;
export const setOpener = (o: typeof opener) => (opener = o);

/** Opens the sheet, focused inside the same tap, as a tap on a field does. */
export const openSheet = (o: Omit<Open, "line" | "value"> & { value?: string }) => opener?.({ line: false, value: "", ...o });
