// What the lists of desks share. The desks' tabs are in aoe's header (store.ts syncTabs).
import clsx from "clsx";
import { createElement } from "react";
import { iconOf } from "../icons";
import { DESK_WORDS } from "../model";
import type { DeskList, DeskRow } from "../types";
import type { Desk } from "../useDesk";
import { Button } from "./ui";

export const DeskIcon = ({ name, size = 14, className }: { name?: string; size?: number; className?: string }) =>
  createElement(iconOf(name), { size, "aria-hidden": true, className: clsx("flex-none", className) });

/** What a desk's row says at its end: its state, and how many of its cards need the maintainer. */
export function RowState({ r }: { r: DeskRow }) {
  const w = r.state && DESK_WORDS[r.state];
  return (
    <>
      {w && <span className={clsx("text-xs whitespace-nowrap", w.waits ? "text-status-warning" : "text-text-secondary")}>{w.word}</span>}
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
