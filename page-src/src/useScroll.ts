import { useLayoutEffect, useRef } from "react";

/** Where each desk's list and card were scrolled to, and which item the card was. */
const left = new Map<string, { what: string; top: number }>();

/** A scroll box that is where it was left when its desk is shown again. Another item (`what`) starts at the top. */
export function useScroll<T extends HTMLElement>(box: string, what = "") {
  const ref = useRef<T>(null);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const was = left.get(box);
    el.scrollTop = was?.what === what ? was.top : 0;
    const keep = () => left.set(box, { what, top: el.scrollTop });
    keep();
    el.addEventListener("scroll", keep, { passive: true });
    return () => el.removeEventListener("scroll", keep);
  }, [box, what]);
  return ref;
}
