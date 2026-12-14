import { useSyncExternalStore, type FocusEvent } from "react";

/** A phone: below App.tsx's max-[719px] sheet layout, or a touch screen too short for a
 * wrapped row of buttons (a phone in landscape). */
const PHONE = "(max-width: 719px), (pointer: coarse) and (max-height: 500px)";

const media = () => (typeof matchMedia === "function" ? matchMedia(PHONE) : null);

export function usePhone() {
  return useSyncExternalStore(
    (cb) => {
      const m = media();
      if (!m) return () => {};
      m.addEventListener("change", cb);
      return () => m.removeEventListener("change", cb);
    },
    () => !!media()?.matches,
  );
}

/** On a phone the keyboard covers the frame's lower half, which the frame cannot see: a field
 *  that takes focus scrolls to the top of its pane. The pane keeps the room below it for as long
 *  as it lives, so nothing shifts under a tap when the field loses focus. */
export function lift(e: FocusEvent<HTMLElement>) {
  const el = e.currentTarget;
  const box = el.closest<HTMLElement>(".scroll-box");
  if (!box || !media()?.matches) return;
  box.style.paddingBottom = "60vh";
  requestAnimationFrame(() => {
    box.scrollTop += el.getBoundingClientRect().top - box.getBoundingClientRect().top - 8;
  });
}
