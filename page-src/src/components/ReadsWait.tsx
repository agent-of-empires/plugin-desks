// One quiet line over the page while the desks read no pull requests, because GitHub's request limit is low or reached.
// It is the same for every desk, as the limit is, and goes when its time comes, also with no word from the worker.
import { CirclePause } from "lucide-react";
import { useEffect, useState } from "react";
import { clock } from "../model";
import type { Desk } from "../useDesk";

export function ReadsWait({ d }: { d: Desk }) {
  const { until, used } = d.s.desks?.readsWait || {};
  const [now, setNow] = useState(Date.now);
  const left = until ? new Date(until).getTime() - now : 0;
  useEffect(() => {
    if (!until || left <= 0) return;
    const t = setTimeout(() => setNow(Date.now()), new Date(until).getTime() - Date.now()); // `now` may be hours old
    return () => clearTimeout(t);
  }, [until, left]);
  // there while it says nothing too: a screen reader tells what comes into it
  return (
    <div role="status" className="flex-none">
      {left > 0 && (
        <p data-reads-wait className="mx-2 mt-0 mb-2 flex items-start gap-2 rounded-lg border border-surface-700 px-3 py-1.5 text-note text-text-secondary">
          <CirclePause size={14} aria-hidden className="mt-[3px] flex-none" />
          <span className="min-w-0">
            <span className="font-medium text-text-primary">Not reading pull requests until {clock(until)}.</span>{" "}
            GitHub's {used ? "request limit is reached" : "hourly request limit is running low"}. No new work session starts until then either.
          </span>
        </p>
      )}
    </div>
  );
}
