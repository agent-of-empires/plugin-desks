// The desk the page shows, at the left of the top bar, and behind it every desk: which one needs the
// maintainer, and a click to open it.
import clsx from "clsx";
import { ChevronDown, Settings2 } from "lucide-react";
import { createElement, useRef, useState } from "react";
import { iconOf } from "../icons";
import { ALL, arr, deskRow } from "../model";
import type { DeskList, DeskRow } from "../types";
import type { Desk } from "../useDesk";
import { Button, Popover } from "./ui";

/** What a desk's row says besides its count, and whether it waits for the maintainer. */
const WORDS: Record<NonNullable<DeskRow["state"]>, [string, boolean]> = {
  off: ["Off", false],
  held: ["Can't start", true],
  setup: ["Set it up", true],
  paused: ["Paused", false],
  stopped: ["Stopped", true],
  waits: ["Orchestrator waits", true],
};

export const DeskIcon = ({ name, className }: { name?: string; className?: string }) =>
  createElement(iconOf(name), { size: 14, "aria-hidden": true, className: clsx("flex-none", className) });

/** What a desk's row says at its end: its state, and how many of its cards need the maintainer. */
export function RowState({ r }: { r: DeskRow }) {
  const [word, waits] = r.state ? WORDS[r.state] || ["", false] : ["", false];
  return (
    <>
      {word && <span className={clsx("text-xs whitespace-nowrap", waits ? "text-status-warning" : "text-text-secondary")}>{word}</span>}
      {!!r.need && (
        <span className="text-xs whitespace-nowrap text-status-warning">
          <b className="font-mono font-semibold tabular-nums">{r.need}</b> need{r.need === 1 ? "s" : ""} you
        </span>
      )}
    </>
  );
}

/** The way through a list of desks too long for the page's one entry. */
export function Pager({ d, list, className }: { d: Desk; list: DeskList; className?: string }) {
  const n = list.rows.length;
  const last = list.from + n;
  if (n >= list.total) return null;
  return (
    <div className={clsx("flex items-center gap-2 text-xs text-text-secondary", className)}>
      <span className="mr-auto">
        {list.from + 1} to {last} of {list.total}
      </span>
      <Button small disabled={d.ro || !list.from} onClick={() => d.listDesks(Math.max(0, list.from - n))}>
        Earlier
      </Button>
      <Button small disabled={d.ro || last >= list.total} onClick={() => d.listDesks(last)}>
        Later
      </Button>
    </div>
  );
}

export function Switcher({ d }: { d: Desk }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLButtonElement>(null);
  const { s } = d;
  const list = s.desks;
  const rows = arr(list?.rows);
  const mine = deskRow(s);
  const all = s.desk === ALL;
  const title = all ? "Desks" : s.payload?.desk?.title || s.off?.title || mine?.title;
  if (!list || !title) return null;
  const others = list.need - (mine?.need || 0);
  const close = () => setOpen(false);
  return (
    <>
      <button
        ref={ref}
        type="button"
        data-switcher
        aria-expanded={open}
        aria-haspopup="dialog"
        aria-controls="desk-list"
        aria-label={`${title}. Switch desk${others ? `: ${others} need you on other desks` : ""}`}
        onClick={() => setOpen(!open)}
        className="inline-flex h-7 min-w-0 shrink cursor-pointer items-center gap-1.5 rounded-lg border border-surface-700 bg-surface-800 px-2 text-[13px] font-semibold text-text-primary hover:border-surface-600 hover:bg-surface-700 focus-visible:outline-2 focus-visible:outline-accent-500 tap:h-11"
      >
        <DeskIcon name={s.payload?.desk?.icon || mine?.icon} className="text-text-secondary" />
        <span className="truncate">{title}</span>
        {others > 0 && (
          <b className="rounded-full bg-status-warning/15 px-1.5 font-mono text-[11px] leading-[18px] font-semibold text-status-warning tabular-nums">
            {others}
          </b>
        )}
        <ChevronDown size={13} aria-hidden className="flex-none text-text-muted" />
      </button>
      <Popover anchor={ref} open={open} onClose={close} label="Desks" id="desk-list" align="start" className="w-[20rem] p-1.5">
        <ul className="m-0 min-h-0 list-none overflow-y-auto p-0">
          {rows.map((r) => {
            const here = r.id === s.desk;
            return (
              <li key={r.id}>
                <button
                  type="button"
                  data-desk={r.id}
                  aria-current={here ? "page" : undefined}
                  disabled={d.ro && !here}
                  onClick={() => {
                    close();
                    if (!here) d.openDesk(r.id);
                  }}
                  className={clsx(
                    "flex min-h-9 w-full cursor-pointer items-center gap-2 rounded-lg px-2 text-left hover:bg-surface-800 focus-visible:outline-2 focus-visible:outline-accent-500 disabled:cursor-default disabled:opacity-45 tap:min-h-11",
                    here && "bg-surface-800",
                  )}
                >
                  <DeskIcon name={r.icon} className="text-text-secondary" />
                  <span className="min-w-0 flex-1 truncate font-medium">{r.title}</span>
                  <RowState r={r} />
                </button>
              </li>
            );
          })}
        </ul>
        <Pager d={d} list={list} className="border-t border-surface-700 px-2 pt-1.5" />
        {!all && (
          <button
            type="button"
            disabled={d.ro}
            onClick={() => {
              close();
              d.openDesk(ALL);
            }}
            className="mt-1 flex min-h-9 w-full flex-none cursor-pointer items-center gap-2 rounded-lg border-t border-surface-700 px-2 text-left text-text-secondary hover:bg-surface-800 hover:text-text-primary focus-visible:outline-2 focus-visible:outline-accent-500 disabled:cursor-default disabled:opacity-45 tap:min-h-11"
          >
            <Settings2 size={14} aria-hidden className="flex-none" />
            Manage desks
          </button>
        )}
      </Popover>
    </>
  );
}

/** Another page (a second window, a phone) has another desk open: this one keeps what it had, and takes the
 *  desk back at a click, or when it is looked at again. */
export function Elsewhere({ d }: { d: Desk }) {
  return (
    <div
      role="status"
      data-elsewhere
      className="mx-2 mb-2 flex flex-none items-center gap-2 rounded-lg border border-status-warning/40 bg-status-warning/10 px-3 py-1.5 text-[13px]"
    >
      <p className="m-0 min-w-0 flex-1">Another window shows a different desk, so this one is not up to date.</p>
      <Button small className="flex-none" onClick={d.takeBack}>
        Show it here
      </Button>
    </div>
  );
}
