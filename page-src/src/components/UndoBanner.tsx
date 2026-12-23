// The last answer, while it is held and its card is no longer the open one: what was answered, with Undo. It takes the
// place of the bar under the open card, at its height, so it covers nothing and nothing moves; with no card open it is
// a row of its own at the bottom of the page (App.tsx).
import clsx from "clsx";
import { Undo2 } from "lucide-react";
import type { ReactNode } from "react";
import { AGAIN_MS, heldUntil, HOLD_MS, undoable } from "../model";
import type { Desk } from "../useDesk";
import { useAnswered, useNow } from "./timing";
import { Button } from "./ui";

function useGiven(d: Desk) {
  const end = Math.max(0, ...d.s.given.map((x) => heldUntil(d.s, x)));
  const now = useNow(end + AGAIN_MS);
  const [x, ...more] = undoable(d.s, now);
  return { x, more: more.length, left: x ? Math.min(1, (heldUntil(d.s, x) - now) / HOLD_MS) : 0, late: now >= end && now < end + AGAIN_MS };
}

/** The same for a screen reader. Always there: a status that comes with its text is not read out. */
export function UndoStatus({ d }: { d: Desk }) {
  const { x } = useGiven(d);
  return (
    <p role="status" className="sr-only">
      {x ? `${x.what}, U to undo` : ""}
    </p>
  );
}

/** `children`: the bar whose place it takes. */
export function UndoRow({ d, children }: { d: Desk; children?: ReactNode }) {
  const { x, more, left, late } = useGiven(d);
  const arming = useAnswered(d, d.sel.key);
  // a press that comes too late for Undo reaches no button that is back in its place
  if (!x) return children && <div className={clsx(late && "pointer-events-none")}>{children}</div>;
  return (
    <section
      aria-label="Your last answer"
      data-given
      className="relative mx-auto flex h-8 w-full max-w-[26rem] min-w-0 items-center gap-2 overflow-hidden rounded-lg bg-surface-800 inset-ring inset-ring-surface-600 pl-3 text-note text-text-primary tap:h-11 phone:max-w-none"
    >
      <span id="given" className="min-w-0 flex-1 truncate" title={x.what}>
        {x.what}
      </span>
      {more > 0 && <span className="flex-none text-text-secondary">+{more}</span>}
      <Button
        small
        data-undo
        aria-keyshortcuts="U"
        aria-describedby="given"
        className="h-full! rounded-none! border-y-0! border-r-0! font-semibold tap:px-4!"
        disabled={d.ro || !d.s.connected}
        // the second click of a double click, but not u
        onClick={(e) => void (arming && e.detail ? undefined : d.undoGiven(x.desk, x.key))}
      >
        <Undo2 size={14} aria-hidden />
        Undo
      </Button>
      <div aria-hidden data-hold-bar className="absolute bottom-0 left-0 h-0.5 bg-status-warning transition-[width] duration-100 ease-linear" style={{ width: `${left * 100}%` }} />
    </section>
  );
}
