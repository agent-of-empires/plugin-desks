// The desks as tabs, in the top bar: a click opens one, and each says how many of its cards need the
// maintainer and whether it is off, stopped or not set up. When the bar is too narrow for every name, the open
// desk keeps its name and the others are icons; the ones that still don't fit are behind "+N".
import clsx from "clsx";
import { CircleAlert, CircleDashed, OctagonAlert, Pause, Power, Settings2, TriangleAlert, type LucideIcon } from "lucide-react";
import { createElement, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { iconOf } from "../icons";
import { ALL, arr, fitTabs } from "../model";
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

/** The state of a desk on its tab, as an icon. */
const MARK: Record<NonNullable<DeskRow["state"]>, LucideIcon> = {
  off: Power,
  held: TriangleAlert,
  setup: CircleDashed,
  paused: Pause,
  stopped: OctagonAlert,
  waits: CircleAlert,
};

const sayRow = (r: DeskRow) =>
  [r.title, r.need ? `${r.need} need${r.need === 1 ? "s" : ""} you` : "", r.state ? WORDS[r.state]?.[0] || "" : ""].filter(Boolean).join(", ");

const GAP = 4;
const TAB =
  "inline-flex h-7 flex-none items-center justify-center gap-1.5 rounded-lg border px-2 text-[13px] whitespace-nowrap tap:h-11 tap:min-w-11";

export const Count = ({ n }: { n: number }) => (
  <b className="rounded-full bg-status-warning/15 px-1.5 font-mono text-[11px] leading-[18px] font-semibold text-status-warning tabular-nums">
    {n}
  </b>
);

function Face({ r, name, here }: { r: DeskRow; name: boolean; here?: boolean }) {
  const [word, waits] = r.state ? WORDS[r.state] || ["", false] : ["", false];
  return (
    <>
      <DeskIcon name={r.icon} className={here ? "text-text-primary" : r.state === "off" ? "text-text-muted" : undefined} />
      {name && <span className="max-w-44 truncate max-sm:max-w-28">{r.title}</span>}
      {!!r.need && <Count n={r.need} />}
      {word &&
        createElement(MARK[r.state!], {
          size: 12,
          "aria-hidden": true,
          className: clsx("flex-none", waits ? "text-status-warning" : "text-text-muted"),
        })}
    </>
  );
}

export function DeskTabs({ d, manage }: { d: Desk; manage: boolean }) {
  const { s } = d;
  const list = s.desks;
  const all = s.desk === ALL;
  const title = s.payload?.desk?.title || s.off?.title;
  // the open desk has its tab, also when the list is so long that another part of it is here
  const rows = useMemo(() => {
    const part = arr(list?.rows);
    return all || !title || part.some((r) => r.id === s.desk) ? part : [{ id: s.desk, title, icon: s.payload?.desk?.icon }, ...part];
  }, [list, all, title, s.desk, s.payload?.desk?.icon]);
  const at = rows.findIndex((r) => r.id === s.desk);
  const bar = useRef<HTMLDivElement>(null);
  const ruler = useRef<HTMLDivElement>(null);
  const more = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  const [fit, setFit] = useState<ReturnType<typeof fitTabs>>({ names: true, shown: [] });
  // the tabs are measured as they would be, with and without their names, whenever the bar or a tab changes
  useLayoutEffect(() => {
    const measure = () => {
      const w = [...(ruler.current?.children || [])].map((x) => Math.ceil(x.getBoundingClientRect().width));
      const n = (w.length - 2) / 2;
      const room = (bar.current?.clientWidth || 0) - (manage ? w[w.length - 1] + GAP : 0);
      const next = fitTabs(w.slice(0, n), w.slice(n, 2 * n), at, bar.current?.clientWidth ? Math.max(1, room) : 0, w[2 * n], GAP);
      setFit((was) => (JSON.stringify(was) === JSON.stringify(next) ? was : next));
    };
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const o = new ResizeObserver(measure);
    for (const el of [bar.current, ruler.current]) if (el) o.observe(el);
    return () => o.disconnect();
  }, [rows, at, manage]);
  if (!list) return <div className="flex-1" />;
  const shown = fit.shown.filter((i) => i < rows.length);
  const hidden = rows.filter((_, i) => !shown.includes(i));
  const rest = list.total - shown.length;
  const restNeed = list.need - shown.reduce((n, i) => n + (rows[i].need || 0), 0);
  const inert = (r: DeskRow) => d.ro && !s.bodies[r.id] && r.id !== s.desk;
  const go = (id: string) => (id === s.desk ? d.dispatch({ type: "home" }) : d.openDesk(id));
  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const tabs = [...e.currentTarget.querySelectorAll<HTMLButtonElement>("[role=tab]:not(:disabled)")];
    const i = tabs.indexOf(e.target as HTMLButtonElement);
    const n = tabs.length;
    const to = { ArrowRight: (i + 1) % n, ArrowLeft: (i - 1 + n) % n, Home: 0, End: n - 1 }[e.key];
    if (to === undefined || i < 0 || e.metaKey || e.ctrlKey || e.altKey) return;
    e.preventDefault();
    tabs[to].focus();
    if (to !== i) go(tabs[to].dataset.desk!);
  };
  const close = () => setOpen(false);
  const manageIcon = <Settings2 size={14} aria-hidden className="flex-none" />;
  const plain = "border-transparent text-text-secondary";
  return (
    <div ref={bar} data-tabs className="relative flex min-w-0 flex-1 items-center gap-1">
      <div ref={ruler} aria-hidden className="pointer-events-none invisible absolute flex w-max gap-1">
        {rows.map((r) => (
          <span key={r.id} className={clsx(TAB, "font-semibold")}>
            <Face r={r} name />
          </span>
        ))}
        {rows.map((r) => (
          <span key={r.id} className={TAB}>
            <Face r={r} name={false} />
          </span>
        ))}
        <span className={TAB}>
          +{list.total}
          {list.need > 0 && <Count n={list.need} />}
        </span>
        <span className={TAB}>{manageIcon}</span>
      </div>
      {rows.length > 0 && (
        <div role="tablist" aria-label="Desks" onKeyDown={onKey} className="flex flex-none items-center gap-1">
          {shown.map((i) => {
            const r = rows[i];
            const here = i === at;
            return (
              <button
                key={r.id}
                type="button"
                role="tab"
                id={`tab-${r.id}`}
                data-desk={r.id}
                aria-selected={here}
                aria-controls="desk"
                aria-label={sayRow(r)}
                title={sayRow(r)}
                tabIndex={here || (at < 0 && i === shown[0]) ? 0 : -1}
                disabled={inert(r)}
                onClick={() => go(r.id)}
                className={clsx(
                  TAB,
                  "cursor-pointer focus-visible:outline-2 focus-visible:outline-accent-500 disabled:cursor-default disabled:opacity-45",
                  here
                    ? "border-surface-600 bg-surface-800 font-semibold text-text-primary"
                    : `${plain} hover:bg-surface-800 hover:text-text-primary`,
                )}
              >
                <Face r={r} name={fit.names || here} here={here} />
              </button>
            );
          })}
        </div>
      )}
      {rest > 0 && (
        <button
          ref={more}
          type="button"
          data-more
          aria-expanded={open}
          aria-haspopup="dialog"
          aria-controls="desk-list"
          aria-label={`${rest} more desk${rest === 1 ? "" : "s"}${restNeed > 0 ? `, ${restNeed} need you` : ""}`}
          onClick={() => setOpen(!open)}
          className={clsx(TAB, plain, "cursor-pointer hover:bg-surface-800 hover:text-text-primary focus-visible:outline-2 focus-visible:outline-accent-500")}
        >
          +{rest}
          {restNeed > 0 && <Count n={restNeed} />}
        </button>
      )}
      {manage && (
        <button
          type="button"
          aria-label="Manage desks"
          title="Manage desks: add, remove or bring back"
          aria-pressed={all}
          disabled={d.ro && !all}
          onClick={() => d.openDesk(ALL)}
          className={clsx(
            TAB,
            "cursor-pointer focus-visible:outline-2 focus-visible:outline-accent-500 disabled:cursor-default disabled:opacity-45",
            all ? "border-surface-600 bg-surface-800 text-text-primary" : `${plain} hover:bg-surface-800 hover:text-text-primary`,
          )}
        >
          {manageIcon}
          {!rows.length && "Desks"}
        </button>
      )}
      <Popover anchor={more} open={open} onClose={close} label="More desks" id="desk-list" align="start" className="w-[20rem] p-1.5">
        <ul className="m-0 min-h-0 list-none overflow-y-auto p-0">
          {hidden.map((r) => (
            <li key={r.id}>
              <button
                type="button"
                data-desk={r.id}
                disabled={inert(r)}
                onClick={() => {
                  close();
                  go(r.id);
                }}
                className="flex min-h-9 w-full cursor-pointer items-center gap-2 rounded-lg px-2 text-left hover:bg-surface-800 focus-visible:outline-2 focus-visible:outline-accent-500 disabled:cursor-default disabled:opacity-45 tap:min-h-11"
              >
                <DeskIcon name={r.icon} className="text-text-secondary" />
                <span className="min-w-0 flex-1 truncate font-medium">{r.title}</span>
                <RowState r={r} />
              </button>
            </li>
          ))}
        </ul>
        <Pager d={d} list={list} className="border-t border-surface-700 px-2 pt-1.5" />
      </Popover>
    </div>
  );
}
