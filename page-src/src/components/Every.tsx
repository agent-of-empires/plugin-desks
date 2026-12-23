// When notifications come: right away, or together at an interval. Manage desks has the one for all desks, a desk's page its own.
import { useRef, useState } from "react";
import { MANAGE } from "../model";
import type { Desk } from "../useDesk";

const EVERY: [number, string][] = [[0, "Right away"], [30, "Every 30 minutes"], [60, "Every hour"], [120, "Every 2 hours"]];
const named = (n: number) => (EVERY.find(([x]) => x === n) || EVERY[0])[1];

/** `all`: the interval of all desks, which a desk follows while its own is null. */
export function Every({ d, value, all, desk }: { d: Desk; value: number | null; all?: number; desk: string }) {
  const own = desk !== MANAGE;
  const [sent, setSent] = useState<string>();
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  return (
    <select
      aria-label={own ? "When this desk's notifications come" : "When notifications come"}
      value={sent ?? String(value)}
      disabled={d.ro || !d.s.connected}
      onChange={(e) => {
        const to = e.target.value;
        setSent(to);
        // an arrow key goes through the choices in between: only the one it stops at counts
        clearTimeout(timer.current);
        timer.current = setTimeout(async () => {
          await d.setEvery(JSON.parse(to), desk);
          setSent((now) => (now === to ? undefined : now));
        }, 500);
      }}
      className="h-8 min-w-0 flex-none cursor-pointer rounded-lg border border-surface-700 bg-surface-850 px-2 text-note text-text-primary focus-visible:outline-2 focus-visible:outline-accent-500 disabled:cursor-default disabled:opacity-60 tap:h-11"
    >
      {own && <option value="null">All desks: {named(all || 0).toLowerCase()}</option>}
      {EVERY.map(([n, text]) => (
        <option key={n} value={n}>
          {text}
        </option>
      ))}
    </select>
  );
}
