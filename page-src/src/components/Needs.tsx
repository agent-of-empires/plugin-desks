// The rows of a list, drawn the same on All and on a desk: what needs the maintainer in its frame, and the jobs.
import clsx from "clsx";
import { MessageCircle } from "lucide-react";
import type { ReactNode } from "react";
import { age, day, needText, titleOf } from "../model";
import { quietLine } from "../quietLines";
import type { Item, ProgressRow, WaitingCard } from "../types";
import type { Desk } from "../useDesk";
import { DueChip, Note } from "./ui";

const FOCUS =
  "block w-full cursor-pointer text-left focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-500 disabled:cursor-default disabled:opacity-60 tap:min-h-11";
/** The frame: an edge in the colour of what needs the maintainer. */
const FRAME =
  "relative m-0 list-none divide-y divide-surface-700 overflow-hidden rounded-xl border border-status-warning/40 bg-surface-900 p-0 pl-[3px] before:absolute before:inset-y-0 before:left-0 before:w-[3px] before:bg-status-warning before:content-['']";
export const HERE = "bg-surface-800 text-text-bright shadow-[inset_2px_0_0_var(--color-session-active)]";
/** Dots mean one thing each: teal works, amber needs the maintainer, grey is idle, and hollow is left for now. */
const DOT = { works: "bg-accent-500", needs: "bg-status-warning", idle: "bg-surface-600", left: "border-[1.5px] border-text-muted" };
export const Dot = ({ is }: { is: keyof typeof DOT }) => <span aria-hidden data-dot={is} className={clsx("size-2 flex-none rounded-full", DOT[is])} />;

// the open card's row is scrolled into view once: the one that opens by itself after an answer may be further down.
// A job on All has no key: its card's row is the one to scroll to
let scrolled = "";
const seen = (key: string, here: boolean) => (el: HTMLElement | null) => {
  if (!here || !key || !el || scrolled === key) return;
  scrolled = key;
  el.scrollIntoView?.({ block: "nearest" });
};

/** How many cards need the maintainer. */
export const Need = ({ n }: { n: number }) => <span data-need className={n ? "font-medium text-status-warning" : undefined}>{needText(n)}</span>;

/** Something kind, under that, while none does. */
export const Calm = ({ d }: { d: Desk }) => <Note className="pt-0.5">{quietLine(d.s.quiet)}</Note>;

export const Needs = ({ className, children }: { className?: string; children: ReactNode }) => (
  <ul data-needs aria-label="Needs you" className={clsx(FRAME, className)}>{children}</ul>
);

/** A row in the frame. */
export function NeedsRow({ first, second, end, onClick, disabled, here = false, tabIndex, ...rest }: {
  first: ReactNode; second: ReactNode; end?: ReactNode; onClick: () => void; disabled?: boolean; "data-key"?: string; "data-asks"?: string;
  /** its card is the one beside it */
  here?: boolean;
  /** 0 for the tab stop of the rows */
  tabIndex?: number;
}) {
  return (
    <li>
      <button type="button" disabled={disabled} tabIndex={tabIndex} onClick={onClick} ref={seen(rest["data-key"] || "", here)} aria-current={here || undefined}
        className={clsx(FOCUS, "px-3 py-2 tap:py-2.5", here ? "bg-surface-800 text-text-bright" : "text-text-primary hover:bg-surface-850")} {...rest}>
        <span className="flex items-center gap-2 text-note">
          {first}
          {end}
        </span>
        <span className="mt-0.5 flex min-w-0 items-center gap-1.5 text-xs text-text-secondary">{second}</span>
      </button>
    </li>
  );
}

/** A card that waits. `num`: how it is named; `from`: its desk on All, on a desk its stage. `tip`: the mouse shows the whole title. */
export const CardRow = ({ c, num, from, due, tip, ...rest }: {
  c: WaitingCard; num: ReactNode; from: ReactNode; due?: Item["due"]; tip: boolean; "data-key": string; onClick: () => void; disabled?: boolean; here: boolean; tabIndex: number;
}) => (
  <NeedsRow
    {...rest}
    first={
      <>
        <b className="max-w-[7rem] flex-none truncate font-mono text-xs font-medium text-text-secondary tabular-nums">{num}</b>
        <span title={tip ? titleOf(c) : undefined} className="min-w-0 flex-1 truncate font-medium">{titleOf(c)}</span>
      </>
    }
    end={
      <>
        {c.at && <span title="How long it waits" className="flex-none text-xs text-text-muted tabular-nums">{age(c.at)}</span>}
        {due && <DueChip at={due.at} late={due.late} />}
      </>
    }
    second={
      <>
        {from}
        {c.ask && <span className="min-w-0 truncate">{from ? "· " : ""}{c.ask}</span>}
      </>
    }
  />
);

/** How jobs are listed: under the title, or as a `row` in a column of its own. `wraps`: a long title takes a second line. */
export type JobsAs = "row" | "wraps" | undefined;

/** A job as a row has it. `name`: how it is named, else by its number. `said`: how its last answer went, after its status. */
export type Job = ProgressRow & { name?: string; said?: string };

/** A job, with one status and for how long. `line`: how it looks. */
export function JobRow({ x, due, old, as, line, here = false, disabled, tabIndex, onClick, ...rest }: {
  x: Job; due?: { at: string; late?: boolean };
  /** it waits for longer than it should */
  old?: boolean;
  as?: JobsAs; line: string; here?: boolean; disabled?: boolean; tabIndex?: number; onClick: () => void; "data-key"?: string;
}) {
  const since = x.asked ? `asked ${day(x.asked)}` : x.at ? age(x.at) : "";
  const name = x.name ?? (x.num ? `#${x.num}` : "");
  const num = (!!name || as === "row") && (
    <span className={clsx("max-w-[7rem] flex-none truncate font-mono text-xs font-normal text-text-secondary tabular-nums", as === "row" && "min-w-11 leading-5", as === "wraps" && "mr-2")}>
      {name}
    </span>
  );
  const status = (x.status || since || x.said) && (
    <span data-job-status className={clsx("flex min-w-0 text-xs text-text-secondary", as === "row" && "leading-5")}>
      <span title={x.status} className={clsx("min-w-0 truncate", old && "text-status-warning")}>{x.status}</span>
      {since && <span className={clsx("flex-none whitespace-pre", old && "text-status-warning")}>{x.status ? ` · ${since}` : since}</span>}
      {x.said && <span title={x.said} className="min-w-0 shrink-[99] truncate whitespace-pre">{x.status || since ? ` · ${x.said}` : x.said}</span>}
    </span>
  );
  return (
    <li data-way={x.key}>
      <button type="button" disabled={disabled} tabIndex={tabIndex} aria-current={here || undefined} onClick={onClick} ref={seen(rest["data-key"] || "", here)}
        className={clsx(FOCUS, here ? HERE : "hover:bg-surface-850", line)} {...rest}>
        <span className={clsx("flex gap-2 text-note", as ? "items-start" : "items-center")}>
          <span className={clsx("flex flex-none items-center", as && "h-5")}>
            {x.you ? (
              <MessageCircle size={14} aria-hidden data-you className={clsx("-mx-[3px] flex-none", x.open ? "text-status-warning" : x.live ? "text-accent-500" : "text-text-secondary")} />
            ) : (
              <Dot is={x.left ? "left" : x.live ? "works" : "idle"} />
            )}
          </span>
          {x.live && !x.status?.includes("Session working") && <span className="sr-only">Its session works: </span>}
          {as !== "wraps" && num}
          <span title={x.title} className={clsx("min-w-0 flex-1 font-medium text-text-primary", as ? "line-clamp-2 leading-5" : "truncate")}>
            {as === "wraps" && num}
            {x.title}
          </span>
          {due && <DueChip at={due.at} late={due.late} />}
          {as === "row" && <span className="flex w-64 min-w-0 flex-none pl-2 max-lg:w-48">{status}</span>}
        </span>
        {as !== "row" && status && <span className="mt-0.5 flex min-w-0 pl-4">{status}</span>}
      </button>
    </li>
  );
}
