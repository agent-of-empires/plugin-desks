// The last answer, while it is held and its card is no longer the open one: a banner in the middle under the desks' tabs,
// in one place for every view. It lies over the page, so nothing moves when it comes and goes.
import { Undo2 } from "lucide-react";
import { heldUntil, HOLD_MS, undoable, type DeskState } from "../model";
import type { Desk } from "../useDesk";
import { useAnswered, useNow } from "./timing";
import { Button } from "./ui";

export function UndoBanner({ d }: { d: Desk }) {
  const arming = useAnswered(d, d.sel.key);
  const now = useNow(Math.max(0, ...d.s.given.map((x) => heldUntil(d.s, x))));
  const [x, ...more] = undoable(d.s, now);
  return (
    <div className="pointer-events-none relative z-20 h-0 flex-none">
      {/* always there: a status that comes with its text is not read out */}
      <p role="status" className="sr-only">
        {x ? `${x.what}, U to undo` : ""}
      </p>
      {x && <Banner d={d} x={x} more={more.length} left={Math.min(1, (heldUntil(d.s, x) - now) / HOLD_MS)} arming={arming} />}
    </div>
  );
}

function Banner({ d, x, more, left, arming }: { d: Desk; x: DeskState["given"][number]; more: number; left: number; arming: boolean }) {
  return (
    <div className="absolute inset-x-2 top-1 flex justify-center">
      <section
        aria-label="Your last answer"
        data-given
        className="card-shadow pointer-events-auto relative flex min-w-0 items-center gap-3 overflow-hidden rounded-xl border border-surface-600 bg-surface-800 py-1.5 pr-1.5 pl-3.5 text-note text-text-primary"
      >
        <span id="given" className="min-w-0 truncate" title={x.what}>
          {x.what}
        </span>
        {more > 0 && <span className="flex-none text-text-secondary">+{more}</span>}
        <Button
          small
          data-undo
          aria-keyshortcuts="U"
          aria-describedby="given"
          className="font-semibold"
          disabled={d.ro || !d.s.connected}
          // the second click of a double click, but not u
          onClick={(e) => void (arming && e.detail ? undefined : d.undoGiven(x.desk, x.key))}
        >
          <Undo2 size={14} aria-hidden />
          Undo
        </Button>
        <div aria-hidden data-hold-bar className="absolute bottom-0 left-0 h-0.5 bg-status-warning transition-[width] duration-100 ease-linear" style={{ width: `${left * 100}%` }} />
      </section>
    </div>
  );
}
