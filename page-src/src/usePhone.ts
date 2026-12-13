import { useSyncExternalStore } from "react";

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
