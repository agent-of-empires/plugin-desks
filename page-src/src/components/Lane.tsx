// The compile line, one for all desks (desk_core/line.py): what runs and until when, what waits in its order, and the
// sessions that ask for a turn. Shown only: the orchestrators change it.
import clsx from "clsx";
import { Hammer } from "lucide-react";
import type { ReactNode } from "react";
import { age, clock, inAll, lineNote } from "../model";
import type { CompileLine, LineRow } from "../types";
import type { Desk } from "../useDesk";

const MIN = 60_000;
const passed = (r: LineRow) => Math.max(0, Math.round((Date.now() - new Date(r.started!).getTime()) / MIN));

const facts = (r: LineRow) => [r.small && "small", r.base, r.go && `go: ${r.go}`].filter(Boolean).join(" · ");

export function Lane({ d, line, className }: { d: Desk; line: CompileLine; className?: string }) {
  const { now, next, asks, more } = line;
  const note = lineNote(line);
  const row = (r: { desk: string; key?: string }, id: string, children: ReactNode) => (
    <li key={id} data-lane={id} className="border-t border-surface-700">
      <button
        type="button"
        disabled={!r.key}
        onClick={() => r.key && d.dispatch({ type: "card", desk: r.desk, key: r.key, fromAll: inAll(d.s) })}
        className="block w-full cursor-pointer px-3 py-1.5 text-left hover:bg-surface-850 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-500 disabled:cursor-default disabled:hover:bg-transparent tap:min-h-11"
      >
        {children}
      </button>
    </li>
  );
  const below = "mt-0.5 block truncate text-xs text-text-secondary";
  return (
    <section aria-label="Compile line" data-compile-line className={clsx("overflow-hidden rounded-xl border border-surface-700 bg-surface-900", className)}>
      <h3 className="m-0 flex items-center gap-2 px-3 py-2 text-[13px] font-semibold text-text-primary">
        <Hammer size={14} aria-hidden className="flex-none text-text-secondary" />
        Compile line
        <span className={clsx("ml-auto text-xs font-normal", note.idle ? "text-status-warning" : "text-text-secondary")}>{note.text}</span>
      </h3>
      <ul className="m-0 list-none p-0">
        {now.map((r) => {
          const ran = passed(r);
          const over = ran > (r.minutes || 0);
          return row(r, `now:${r.desk}:${r.key || r.what}`, (
            <>
              <span className="flex items-center gap-2 text-[13px]">
                <span aria-hidden className="size-2 flex-none rounded-full bg-status-running" />
                <span title={r.what} className="min-w-0 flex-1 truncate font-medium text-text-primary">{r.what}</span>
                <span className={clsx("flex-none text-xs tabular-nums", over ? "text-status-warning" : "text-text-secondary")}>
                  {ran} of ~{r.minutes}m
                </span>
              </span>
              <span aria-hidden className="mt-1.5 block h-1 overflow-hidden rounded-full bg-surface-700">
                <span className={clsx("block h-full rounded-full", over ? "bg-status-warning" : "bg-status-running")} style={{ width: `${Math.min(100, (100 * ran) / (r.minutes || 1))}%` }} />
              </span>
              <span className={below}>{[r.from, `until ${clock(r.until)}`, facts(r)].filter(Boolean).join(" · ")}</span>
            </>
          ));
        })}
        {next.map((r, i) =>
          row(r, `next:${r.desk}:${r.key || r.what}`, (
            <>
              <span className="flex items-center gap-2 text-[13px]">
                <span className="w-3 flex-none font-mono text-xs text-text-muted">{i + 1}</span>
                <span title={r.what} className="min-w-0 flex-1 truncate text-text-primary">{r.what}</span>
                <span className={clsx("flex-none text-xs tabular-nums", r.idle ? "text-status-warning" : "text-text-secondary")}>
                  {r.after && !r.turn ? `from ${clock(r.after)}` : age(r.at)}
                </span>
              </span>
              <span className={clsx(below, "pl-5")}>{[r.from, r.minutes && `~${r.minutes}m`, facts(r) || "no go yet"].filter(Boolean).join(" · ")}</span>
            </>
          )),
        )}
        {asks.map((r) =>
          row(r, `ask:${r.desk}:${r.session || r.key || r.what}`, (
            <>
              <span className="flex items-center gap-2 text-[13px]">
                <span title={r.what} className="min-w-0 flex-1 truncate text-text-primary">{r.what}</span>
                <span className="flex-none text-xs text-text-secondary tabular-nums">{age(r.at)}</span>
              </span>
              <span className={below}>
                {r.from} · <span className="text-status-warning">asks: {r.text}</span>
              </span>
            </>
          )),
        )}
      </ul>
      {!!more && <p className="m-0 border-t border-surface-700 px-3 py-1.5 text-xs text-text-muted">+{more} more</p>}
    </section>
  );
}
