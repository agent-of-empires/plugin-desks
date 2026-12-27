import { useLayoutEffect, useState, useSyncExternalStore, type RefObject } from "react";
import { writing } from "./useUnsent";

// The page's three layouts. index.css has the same queries as the `phone` and `stack` variants
// (usePhone.test.ts compares them); neither matches on a frame 720px wide or more with a mouse,
// which shows the list beside the card.

/** The list or the card, one at a time, with touch sizes: a narrow frame with touch or too short
 *  to stack in, or a touch screen too short for a wrapped row of buttons (a phone on its side). */
export const PHONE =
  "(width < 720px) and (not (pointer: fine)), (width < 720px) and (height < 600px), (pointer: coarse) and (height <= 500px)";
/** The list above the card: a narrow frame on a desktop, such as beside the split pane. */
export const STACK = "(width < 720px) and (height >= 600px) and (pointer: fine)";

const media = (q: string) => (typeof matchMedia === "function" ? matchMedia(q) : null);

const useMedia = (q: string, now = () => !!media(q)?.matches) => useSyncExternalStore((cb) => watch([q], cb), now);

const boxes = new Set<{ wide: boolean }>();
const waiting = new Set<() => void>();
function watch(queries: string[], cb: () => void) {
  const all = queries.map(media);
  for (const m of all) m?.addEventListener("change", cb);
  waiting.add(cb);
  return () => {
    for (const m of all) m?.removeEventListener("change", cb);
    waiting.delete(cb);
  };
}
/** While `on`, a phone that is folded or unfolded keeps its layout: the other one has not the box that is typed in.
 *  `wide`: so does a window that gets wide or narrow (isWide). */
export function useKeepLayout(on = true, wide = false) {
  useLayoutEffect(() => {
    if (!on) return;
    const box = { wide };
    boxes.add(box);
    return () => {
      boxes.delete(box);
      for (const cb of waiting) cb();
    };
  }, [on, wide]);
}

let phone = false;
let width = 0;
let held = false;
/** Whether the layout is the phone's. A keyboard makes a wide touch screen's frame as low as a phone's on its side: from
 *  a text field on the layout stays, or the field would go with it, until the frame is higher or has another width, and
 *  with a box open until that is closed (useKeepLayout). */
export const isPhone = () => {
  if (boxes.size) return phone;
  const now = !!media(PHONE)?.matches;
  held = now && !phone && innerWidth === width && (held || writing()) && !!media("(pointer: coarse)")?.matches;
  if (!held) [phone, width] = [now, innerWidth];
  return phone;
};
let wide = false;
/** Neither of the two: the list beside the card. */
export const isWide = () => {
  if (![...boxes].some((b) => b.wide)) wide = !isPhone() && !media(STACK)?.matches;
  return wide;
};
/** Calls back when the frame turns wide or no longer is; returns the stop function. */
export function watchWide(cb: (wide: boolean) => void) {
  return watch([PHONE, STACK], () => cb(isWide()));
}
export const usePhone = () => useMedia(PHONE, isPhone);
export const useStacked = () => useMedia(STACK);
/** Whether the page is that narrow because a session is open beside it. */
export const useBeside = (d: { s: { pane: { session?: string | null } } }) => useStacked() && !!d.s.pane.session;
// as the last box measured had it: the next one starts with that, or its layout would move under its scroll place
let hadRoom = true;
/** Whether the box is at least this many rem wide, also where nothing can be measured. */
export function useRoom(box: RefObject<HTMLElement | null>, rem: number) {
  const [room, setRoom] = useState(hadRoom);
  useLayoutEffect(() => {
    const el = box.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const measure = () => setRoom((hadRoom = el.clientWidth >= rem * parseFloat(getComputedStyle(document.documentElement).fontSize)));
    measure();
    const o = new ResizeObserver(measure);
    o.observe(el);
    return () => o.disconnect();
  }, [box, rem]);
  return room;
}
/** A mouse that can rest on something: a tooltip is in reach. */
export const useHover = () => useMedia("(hover: hover) and (pointer: fine)");
/** The system asks for less motion: a video shows its still frame until it is played. */
export const useReducedMotion = () => useMedia("(prefers-reduced-motion: reduce)");
