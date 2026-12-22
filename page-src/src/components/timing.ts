// The page's clock for what lasts a moment: an answer held, buttons that take no press yet.
import { useEffect, useState } from "react";
import { ARM_MS } from "../model";
import type { Desk } from "../useDesk";

/** This page's clock, kept current until `end`. */
export function useNow(end: number): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => {
      const at = Date.now();
      setNow(at);
      if (at >= end) clearInterval(t);
    }, 100);
    return () => clearInterval(t);
  }, [end]);
  return now;
}

/** An item the selection moved to on its own keeps its buttons inert for a beat, so a
 *  second click meant for the item before never lands on it. */
export function useArming(d: Desk, key: string) {
  const armed = d.s.armed;
  const [over, setOver] = useState<object | null>(null);
  useEffect(() => {
    if (!armed || armed.key !== key) return;
    const left = Math.max(0, (armed.ms ?? ARM_MS) - (Date.now() - armed.at));
    const t = setTimeout(() => setOver(armed), left + 20);
    return () => clearTimeout(t);
  }, [armed, key]);
  return !!armed && armed.key === key && over !== armed;
}

/** The same, only right after an answer: a second press meant for its card reaches nothing that came in its place. */
export const useAnswered = (d: Desk, key: string) => useArming(d, key) && !!d.s.armed?.ms;
