// The page's own bar: the desks as tabs, as aoe's header draws them where it can (model.ts tabsOf has both). All is
// first; a click opens a desk, and each says how many of its cards need the maintainer and whether it is off, stopped
// or not set up. When the bar is too narrow for every name, the open one keeps its name and the others are icons; the
// ones that still don't fit are behind "+N".
import clsx from "clsx";
import { PencilLine } from "lucide-react";
import { createElement, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent, type MouseEvent, type PointerEvent } from "react";
import { iconOf, markOf } from "../icons";
import { ALL, DESK_WORDS, fitTabs, MANAGE, tabsOf } from "../model";
import type { DeskList, DeskRow, Tab } from "../types";
import type { Desk } from "../useDesk";
import { useRename } from "./Rename";
import { Button, Popover } from "./ui";

export const DeskIcon = ({ name, size = 14, className }: { name?: string; size?: number; className?: string }) =>
  createElement(iconOf(name), { size, "aria-hidden": true, className: clsx("flex-none", className) });

const Mark = ({ mark }: { mark: NonNullable<Tab["mark"]> }) =>
  createElement(markOf(mark.icon), {
    size: 12,
    "aria-hidden": true,
    className: clsx("flex-none", mark.tone === "warning" ? "text-status-warning" : "text-text-muted"),
  });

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

const GAP = 4;
const TAB =
  "inline-flex h-7 flex-none items-center justify-center gap-1.5 rounded-lg border px-2 text-note whitespace-nowrap tap:h-11 tap:min-w-11";
const PLAIN = "border-transparent text-text-secondary";
const HERE = "border-surface-600 bg-surface-800 text-text-primary";
const CLICK = "cursor-pointer focus-visible:outline-2 focus-visible:outline-accent-500 disabled:cursor-default disabled:opacity-45";
const HOVER = "hover:bg-surface-800 hover:text-text-primary";
const ROW =
  "flex min-h-9 w-full cursor-pointer items-center gap-2 rounded-lg px-2 text-left hover:bg-surface-800 focus-visible:outline-2 focus-visible:outline-accent-500 disabled:cursor-default disabled:opacity-45 tap:min-h-11";

export const Count = ({ n }: { n: number }) => (
  <b className="rounded-full bg-status-warning/15 px-1.5 font-mono text-2xs leading-[18px] font-semibold text-status-warning tabular-nums">
    {n > 99 ? "99+" : n}
  </b>
);

function Face({ t, name, here }: { t: Tab; name: boolean; here?: boolean }) {
  return (
    <>
      <DeskIcon name={t.icon} className={here ? "text-text-primary" : t.mark?.icon === "power" ? "text-text-muted" : undefined} />
      {/* "All" is no longer than an icon is wide */}
      {(name || t.id === ALL) && <span className="max-w-44 truncate max-sm:max-w-28">{t.title}</span>}
      {!!t.count && <Count n={t.count} />}
      {t.mark && <Mark mark={t.mark} />}
    </>
  );
}

const HOLD_MS = 500;

/** Right click on a desk's tab, or press and hold: its menu under it. */
function useTabMenu(d: Desk) {
  const [tab, setTab] = useState<{ id: string; title: string } | null>(null);
  const at = useRef<HTMLElement | null>(null);
  const hold = useRef({ timer: 0, opened: false });
  const stop = useRef(() => {});
  const close = useCallback(() => {
    setTab(null);
    stop.current();
  }, []);
  const rename = useRename(d, tab?.id || "", tab?.title || "", close);
  useEffect(() => void (stop.current = rename.stop));
  const release = () => clearTimeout(hold.current.timer);
  const on = (t: Tab) => {
    if (t.id === ALL || t.id === MANAGE) return {};
    const open = (el: HTMLElement) => {
      rename.stop();
      at.current = el;
      setTab({ id: t.id, title: t.title });
    };
    return {
      onContextMenu: (e: MouseEvent<HTMLElement>) => {
        e.preventDefault();
        release();
        open(e.currentTarget);
      },
      onPointerDown: (e: PointerEvent<HTMLElement>) => {
        const el = e.currentTarget;
        hold.current.opened = false;
        release();
        // iOS sends no contextmenu
        if (e.pointerType !== "mouse")
          hold.current.timer = window.setTimeout(() => {
            hold.current.opened = true;
            open(el);
          }, HOLD_MS);
      },
      onPointerUp: release,
      onPointerCancel: release,
      onPointerLeave: release,
      // the finger that held it opens no desk
      onClickCapture: (e: MouseEvent) => {
        if (!hold.current.opened) return;
        hold.current.opened = false;
        e.stopPropagation();
      },
    };
  };
  const menu = (
    <Popover anchor={at} open={!!tab} onClose={close} label={`${tab?.title} menu`} align="start" className="w-[16rem] p-1.5">
      {rename.box || (
        <button type="button" disabled={d.ro || !d.s.connected} onClick={rename.start} className={ROW}>
          <PencilLine size={14} aria-hidden className="flex-none text-text-secondary" />
          Rename
        </button>
      )}
    </Popover>
  );
  return { on, menu };
}

export function TabBar({ d }: { d: Desk }) {
  const { s } = d;
  const { tabs, selected } = useMemo(() => tabsOf(s), [s]);
  if (!s.desks) return null;
  if (!tabs.length) return null; // the choice of desks has its own heading
  if (tabs.length === 1)
    return (
      <div data-tabs className="flex flex-none items-center gap-2 px-3 pt-2 pb-2 text-note font-semibold text-text-primary max-sm:px-2.5">
        {tabs[0].id !== MANAGE && <DeskIcon name={tabs[0].icon} />}
        <span aria-hidden className="truncate">{tabs[0].title}</span>
      </div>
    );
  return (
    <div className="flex flex-none items-center px-3 pt-2 pb-2 max-sm:px-2">
      <Tabs d={d} list={s.desks} tabs={tabs} selected={selected} />
    </div>
  );
}

function Tabs({ d, list, tabs, selected }: { d: Desk; list: DeskList; tabs: Tab[]; selected: string }) {
  const { s } = d;
  const at = tabs.findIndex((t) => t.id === selected);
  const bar = useRef<HTMLDivElement>(null);
  const ruler = useRef<HTMLDivElement>(null);
  const more = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  const [fit, setFit] = useState<ReturnType<typeof fitTabs>>({ names: true, shown: [] });
  // the tabs are measured as they would be, with and without their names, whenever the bar or a tab changes
  const widths = JSON.stringify(tabs);
  useLayoutEffect(() => {
    const measure = () => {
      const w = [...(ruler.current?.children || [])].map((x) => Math.ceil(x.getBoundingClientRect().width));
      const n = (w.length - 1) / 2;
      const next = fitTabs(w.slice(0, n), w.slice(n, 2 * n), at, bar.current?.clientWidth || 0, w[2 * n], GAP);
      setFit((was) => (JSON.stringify(was) === JSON.stringify(next) ? was : next));
    };
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const o = new ResizeObserver(measure);
    for (const el of [bar.current, ruler.current]) if (el) o.observe(el);
    return () => o.disconnect();
  }, [widths, at]);
  const shown = fit.shown.filter((i) => i < tabs.length);
  const hidden = tabs.filter((_, i) => !shown.includes(i));
  const desks = shown.filter((i) => tabs[i].id !== ALL);
  const rest = list.total - desks.length;
  const restNeed = list.cards - desks.reduce((n, i) => n + (tabs[i].count || 0), 0);
  const inert = (id: string) => d.ro && id !== ALL && !s.bodies[id] && id !== s.desk;
  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const all = [...e.currentTarget.querySelectorAll<HTMLButtonElement>("[role=tab]:not(:disabled)")];
    const i = all.indexOf(e.target as HTMLButtonElement);
    const n = all.length;
    const to = { ArrowRight: (i + 1) % n, ArrowLeft: (i - 1 + n) % n, Home: 0, End: n - 1 }[e.key];
    if (to === undefined || i < 0 || e.metaKey || e.ctrlKey || e.altKey) return;
    e.preventDefault();
    all[to].focus();
    if (to !== i) d.openDesk(all[to].dataset.desk!);
  };
  const close = () => setOpen(false);
  const { on, menu } = useTabMenu(d);
  return (
    <div ref={bar} data-tabs className="relative flex min-w-0 flex-1 items-center gap-1">
      <div ref={ruler} aria-hidden className="pointer-events-none invisible absolute flex w-max gap-1">
        {[true, false].map((name) =>
          tabs.map((t) => (
            <span key={`${name}${t.id}`} className={clsx(TAB, name && "font-semibold")}>
              <Face t={t} name={name} />
            </span>
          )),
        )}
        <span className={TAB}>
          +{list.total}
          {list.cards > 0 && <Count n={list.cards} />}
        </span>
      </div>
      <div role="tablist" aria-label="Desks" onKeyDown={onKey} className="flex flex-none items-center gap-1">
        {shown.map((i) => {
          const t = tabs[i];
          const here = i === at;
          return (
            <button
              key={t.id}
              type="button"
              role="tab"
              id={`tab-${t.id}`}
              data-desk={t.id}
              aria-selected={here}
              aria-controls="desk"
              aria-label={t.label}
              title={t.label}
              tabIndex={here || (at < 0 && i === shown[0]) ? 0 : -1}
              disabled={inert(t.id)}
              onClick={() => d.openDesk(t.id)}
              {...on(t)}
              className={clsx(TAB, CLICK, "touch-manipulation select-none [-webkit-touch-callout:none]", here ? `${HERE} font-semibold` : `${PLAIN} ${HOVER}`)}
            >
              <Face t={t} name={fit.names || here} here={here} />
            </button>
          );
        })}
      </div>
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
          className={clsx(TAB, CLICK, PLAIN, HOVER)}
        >
          +{rest}
          {restNeed > 0 && <Count n={restNeed} />}
        </button>
      )}
      <Popover anchor={more} open={open} onClose={close} label="More desks" id="desk-list" align="start" className="w-[20rem] p-1.5">
        <ul className="m-0 min-h-0 list-none overflow-y-auto p-0">
          {hidden.map((t) => (
            <li key={t.id}>
              <button
                type="button"
                data-desk={t.id}
                disabled={inert(t.id)}
                aria-label={t.label}
                onClick={() => {
                  close();
                  d.openDesk(t.id);
                }}
                className={ROW}
              >
                <DeskIcon name={t.icon} className="text-text-secondary" />
                <span className="min-w-0 flex-1 truncate font-medium">{t.title}</span>
                {!!t.count && <Count n={t.count} />}
                {t.mark && <Mark mark={t.mark} />}
              </button>
            </li>
          ))}
        </ul>
        <Pager d={d} list={list} className="border-t border-surface-700 px-2 pt-1.5" />
      </Popover>
      {menu}
    </div>
  );
}
