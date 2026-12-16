// All: what waits for the maintainer on every desk, the longest waiting first, then the desks and what each is
// doing. The page starts here when there is more than one desk.
import clsx from "clsx";
import { ChevronRight, Plus, Sparkles } from "lucide-react";
import { createElement, type ReactNode } from "react";
import { markOf } from "../icons";
import { age, arr, DESK_WORDS, MANAGE, needText, refOf, titleOf } from "../model";
import type { DeskRow, WaitingCard } from "../types";
import type { Desk } from "../useDesk";
import { usePhone } from "../usePhone";
import { useScroll } from "../useScroll";
import { DeskIcon, Pager } from "./Tabs";
import { Button, Note } from "./ui";

const BOX = "m-0 list-none divide-y divide-surface-700 overflow-hidden rounded-xl border border-surface-700 bg-surface-900 p-0";
const ROW =
  "block w-full cursor-pointer px-3 py-2 text-left hover:bg-surface-850 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-500 disabled:cursor-default disabled:opacity-60 tap:min-h-11 tap:py-2.5";
const DOT: Partial<Record<NonNullable<DeskRow["state"]>, string>> = {
  off: "bg-surface-600",
  held: "bg-status-error-text",
  stopped: "bg-status-error-text",
  setup: "bg-status-warning",
  waits: "bg-status-warning",
  paused: "bg-status-idle",
};

/** What a desk being designed needs the maintainer for. */
const DESIGN: Record<string, [(title: string) => string, string]> = {
  ready: [(t) => `Read the draft of the ${t}`, "It starts once you approve it"],
  asks: [(t) => `The designer of the ${t} waits`, "It shows a prompt in its session"],
  failed: [(t) => `The design of the ${t} stopped`, "Start over or drop it"],
};

/** What a desk itself needs the maintainer for. */
const ASKS: Partial<Record<NonNullable<DeskRow["state"]>, [(title: string) => string, string]>> = {
  setup: [(t) => `Set up the ${t}`, "It asks you a few questions, then starts"],
  stopped: [(t) => `The ${t} stopped`, "Its orchestrator failed twice: Retry on the desk"],
  waits: [(t) => `The ${t}'s orchestrator waits`, "It shows a prompt in its session"],
  held: [(t) => `The ${t} can't start`, "Its definition can't be used"],
};

function Line({ first, second, end, onClick, disabled, ...rest }: {
  first: ReactNode; second: ReactNode; end?: ReactNode; onClick: () => void; disabled?: boolean; "data-key"?: string; "data-asks"?: string;
}) {
  return (
    <li>
      <button type="button" disabled={disabled} onClick={onClick} className={ROW} {...rest}>
        <span className="flex items-center gap-2 text-[13px] text-text-primary">
          {first}
          {end}
        </span>
        <span className="mt-0.5 flex min-w-0 items-center gap-1.5 text-xs text-text-secondary">{second}</span>
      </button>
    </li>
  );
}

export function Overview({ d, className }: { d: Desk; className?: string }) {
  const { desks, waiting } = d.s;
  const phone = usePhone();
  const ref = useScroll<HTMLDivElement>("all");
  const rows = arr(desks?.rows);
  const of = new Map(rows.map((r) => [r.id, r]));
  const asking = rows.filter((r) => r.state && ASKS[r.state]);
  const need = desks?.need || 0;
  const designs = arr(desks?.designs).filter((x) => DESIGN[x.state]);
  // the rest: cards past what fits the page's entry, and desks on another part of the list
  const rest = need - waiting.length - asking.length - designs.length;
  // a read-only page opens the desks the worker sent along
  const shut = (id: string) => d.ro && !d.s.bodies[id];
  const name = (id: string) => of.get(id)?.title || id;
  const card = (c: WaitingCard) => (
    <Line
      key={`${c.desk}:${c.key}`}
      data-key={`${c.desk}:${c.key}`}
      disabled={shut(c.desk)}
      onClick={() => d.dispatch({ type: "card", desk: c.desk, key: c.key, fromAll: true })}
      first={
        <>
          <b className="max-w-[7rem] flex-none truncate font-mono text-xs font-medium text-text-secondary tabular-nums">{refOf(c)}</b>
          <span className="min-w-0 flex-1 truncate font-medium">{titleOf(c)}</span>
        </>
      }
      end={c.at && <span title="How long it waits" className="flex-none text-xs text-text-muted tabular-nums">{age(c.at)}</span>}
      second={
        <>
          <DeskIcon name={of.get(c.desk)?.icon} size={13} />
          <span className="max-w-[45%] flex-none truncate">{name(c.desk)}</span>
          {c.ask && <span className="min-w-0 truncate">· {c.ask}</span>}
        </>
      }
    />
  );
  return (
    <main ref={ref} aria-label="All desks" className={clsx("scroll-box min-h-0 min-w-0 flex-1", className)}>
      <div className="mx-auto max-w-[820px] px-3 pt-4 pb-8 max-sm:px-2 max-sm:pt-2">
        <h2 className="m-0 px-1.5 text-base font-semibold text-text-primary">{needText(need)}</h2>
        {!need && <Note className="px-1.5 pt-0.5">The desks go on by themselves.</Note>}
        {need > 0 && (
          <ul aria-label="Needs you" className={clsx(BOX, "mt-2.5")}>
            {asking.map((r) => (
              <Line
                key={r.id}
                data-asks={r.id}
                disabled={shut(r.id)}
                onClick={() => d.openDesk(r.id)}
                first={
                  <>
                    {createElement(markOf(DESK_WORDS[r.state!].mark!), { size: 14, "aria-hidden": true, className: "flex-none text-status-warning" })}
                    <span className="min-w-0 flex-1 truncate font-medium">{ASKS[r.state!]![0](r.title)}</span>
                  </>
                }
                second={
                  <>
                    <DeskIcon name={r.icon} size={13} />
                    <span className="min-w-0 truncate" title={r.why}>{r.why || ASKS[r.state!]![1]}</span>
                  </>
                }
              />
            ))}
            {designs.map((x, i) => (
              <Line
                key={i}
                data-asks="design"
                disabled={d.ro}
                onClick={() => d.openDesk(MANAGE)}
                first={
                  <>
                    <Sparkles size={14} aria-hidden className="flex-none text-status-warning" />
                    <span className="min-w-0 flex-1 truncate font-medium">{DESIGN[x.state][0](x.title)}</span>
                  </>
                }
                second={
                  <>
                    <DeskIcon name={x.icon} size={13} />
                    {DESIGN[x.state][1]}
                  </>
                }
              />
            ))}
            {waiting.map(card)}
            {rest > 0 && <li data-rest className="px-3 py-2 text-xs text-text-secondary">+{rest} more on the desks</li>}
          </ul>
        )}
        <h3 className="mt-5 mb-1.5 px-1.5 text-xs font-medium text-text-secondary">Desks</h3>
        <ul aria-label="Desks" className={BOX}>
          {rows.map((r) => {
            const w = r.state && DESK_WORDS[r.state];
            return (
              <li key={r.id}>
                <button type="button" data-desk={r.id} disabled={shut(r.id)} onClick={() => d.openDesk(r.id)} className={clsx(ROW, "flex! items-center gap-2")}>
                  <DeskIcon name={r.icon} size={15} className="text-text-secondary" />
                  <b className="min-w-0 truncate text-[13px] font-semibold text-text-primary">{r.title}</b>
                  <span aria-hidden className={clsx("size-2 flex-none rounded-full", (r.state && DOT[r.state]) || "bg-status-running")} />
                  <span className={clsx("flex-none text-xs", w?.waits ? "text-status-warning" : "text-text-secondary")}>{w?.word || "Idle"}</span>
                  <span className="min-w-0 flex-1 truncate text-right text-xs text-text-muted">
                    {r.way ? `${r.way} under way${phone || !r.first ? "" : `: ${r.first}`}` : ""}
                  </span>
                  <ChevronRight size={14} aria-hidden className="flex-none text-text-muted" />
                </button>
              </li>
            );
          })}
        </ul>
        {desks && <Pager d={d} list={desks} className="px-1.5 pt-2" />}
        <Button className="mt-4" disabled={d.ro} onClick={() => d.openDesk(MANAGE)}>
          <Plus size={14} aria-hidden />
          Add or manage desks
        </Button>
      </div>
    </main>
  );
}
