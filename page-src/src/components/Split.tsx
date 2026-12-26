// The card list's column. On a desktop the list keeps the width it was dragged to, with a handle
// on its right edge; the worker keeps it per desk (the page's frame has no storage). Stacked, it
// sits above the card, at most a third of the height; beside a session an open card leaves it one
// line, until All cards is pressed. On a phone the list is a full-width view, and no handle shows.
import clsx from "clsx";
import { useCallback, useEffect, useRef, useState, type CSSProperties, type FocusEvent, type KeyboardEvent, type PointerEvent } from "react";
import { clampWidth, LIST_MIN, listMax } from "../model";
import type { Desk } from "../useDesk";
import { useBeside, useStacked } from "../usePhone";
import { Place } from "./Cards";
import { ListPane } from "./List";
import { HeadRow } from "./Status";
import { Button } from "./ui";

const STEP = 16;
const BIG_STEP = 64;
const KEY_SAVE_MS = 300;
const frameWidth = () => window.innerWidth;

type Drag = { live: number | null; setLive: (w: number | null) => void };

function Handle({ d, width, live, setLive }: { d: Desk; width: number } & Drag) {
  const drag = useRef<{ x: number; w: number; raw: number } | null>(null);
  // a drag's two clicks are no double-click
  const dragged = useRef(false);
  const max = listMax(frameWidth());

  const down = (e: PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    e.preventDefault();
    e.currentTarget.setPointerCapture?.(e.pointerId);
    drag.current = { x: e.clientX, w: width, raw: width };
    setLive(width);
  };
  const move = (e: PointerEvent<HTMLDivElement>) => {
    const g = drag.current;
    if (!g) return;
    g.raw = g.w + e.clientX - g.x;
    setLive(clampWidth(g.raw, frameWidth()));
  };
  const up = () => {
    const g = drag.current;
    if (!g) return;
    drag.current = null;
    setLive(null);
    dragged.current = Math.round(g.raw) !== Math.round(g.w);
    if (dragged.current) d.setLayout({ width: clampWidth(g.raw, frameWidth()) });
  };
  // arrows move the edge, Shift for bigger steps; Home and End go to the bounds
  const key = (e: KeyboardEvent<HTMLDivElement>) => {
    const step = e.shiftKey ? BIG_STEP : STEP;
    const to = { ArrowLeft: width - step, ArrowRight: width + step, Home: LIST_MIN, End: max }[e.key];
    if (to === undefined) return;
    e.preventDefault();
    e.stopPropagation();
    d.setLayout({ width: clampWidth(to, frameWidth()) }, KEY_SAVE_MS);
  };

  return (
    <div
      role="separator"
      aria-orientation="vertical"
      aria-label="Resize the card list"
      aria-valuemin={LIST_MIN}
      aria-valuemax={max}
      aria-valuenow={Math.round(live ?? width)}
      tabIndex={0}
      data-list-handle
      data-aoe-gesture="off"
      title="Drag to resize; double-click for the default width"
      onPointerDown={down}
      onPointerMove={move}
      onPointerUp={up}
      onPointerCancel={up}
      onDoubleClick={() => !dragged.current && d.setLayout({ width: null })}
      onKeyDown={key}
      className="group relative -mx-2 w-2 flex-none cursor-col-resize touch-none outline-none stack:hidden phone:hidden"
    >
      <span
        aria-hidden
        className={clsx(
          "absolute inset-y-2 left-1/2 w-0.5 -translate-x-1/2 rounded-full transition-colors",
          live !== null ? "bg-accent-500" : "bg-transparent group-hover:bg-surface-600 group-focus-visible:bg-accent-500",
        )}
      />
    </div>
  );
}

/** The list (gone on a phone while a card is open), then its handle. */
export function ListColumn({ d, cardOpen }: { d: Desk; cardOpen: boolean }) {
  const { width } = d.s.layout;
  const box = useRef<HTMLDivElement>(null);
  const [live, setLive] = useState<number | null>(null);
  // All cards was pressed: picking a card, also the same one, folds the list again
  const [listed, setListed] = useState(false);
  const [on, setOn] = useState(d.sel.key);
  if (on !== d.sel.key) {
    setOn(d.sel.key);
    setListed(false);
  }
  const line = useBeside(d) && !!d.sel.entry && !listed;
  // the keyboard's focus goes on from the list to the line in its place, and back
  const focused = useRef(false);
  const focus = {
    onFocus: (e: FocusEvent) => void (focused.current = e.target.matches(":focus-visible")),
    onBlur: () => void (focused.current = false),
  };
  const goOn = useCallback((el: HTMLElement | null) => {
    if (!el || !focused.current) return;
    focused.current = false;
    if (document.activeElement === document.body) el.querySelector<HTMLElement>("[data-all-cards], nav [aria-current]")?.focus();
  }, []);
  // one function for every redraw: a new one would be called again each time, and forget the focus
  const list = useCallback((el: HTMLDivElement | null) => {
    box.current = el;
    goOn(el);
  }, [goOn]);
  // the list's laid-out width (the default is CSS's, and the frame bounds a saved one)
  const [shown, setShown] = useState(0);
  useEffect(() => {
    const nav = box.current?.querySelector("nav");
    if (!nav || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(() => setShown(nav.getBoundingClientRect().width));
    ro.observe(nav);
    return () => ro.disconnect();
  }, [line]);
  // the stacked list is short: the open card's row is scrolled into it
  const stacked = useStacked();
  useEffect(() => {
    if (stacked) box.current?.querySelector("nav [aria-current]")?.scrollIntoView({ block: "nearest" });
  }, [stacked]);
  // the width shown: the saved one as the frame bounds it (known at once, for quick key steps),
  // else the default as laid out
  const now = width !== null ? clampWidth(width, frameWidth()) : Math.round(shown) || LIST_MIN;
  const w = live ?? width;
  if (line)
    return (
      <div key="line" ref={goOn} data-list-line {...focus} className="flex-none px-1 pt-1">
        <HeadRow d={d} className="gap-2">
          {d.s.page === "desk" && <Place d={d} k={d.sel.key} className="ml-auto flex" />}
          <Button small data-all-cards aria-expanded={false} onClick={() => setListed(true)} className="flex-none last:ml-auto">
            All cards
          </Button>
        </HeadRow>
      </div>
    );
  const style = w !== null ? ({ "--list-w": `${w}px` } as CSSProperties) : undefined;
  return (
    <div
      key="list"
      ref={list}
      {...focus}
      onClick={(e) => (e.target as Element).closest("nav [data-key]") && setListed(false)}
      className={clsx("contents", live !== null && "select-none")}
    >
      <ListPane
        d={d}
        style={style}
        className={clsx(
          "flex-none stack:max-h-1/3 stack:w-full phone:w-full phone:flex-1 phone:px-2",
          w !== null ? "w-[min(var(--list-w),50vw)]" : "w-[clamp(18rem,28vw,24rem)]",
          cardOpen ? "phone:hidden" : "phone:block",
          // folded with its box open: all of the frame, whatever else shows
          "phone:has-data-ask-about:block! phone:has-data-ask-about:flex-none",
        )}
      />
      <Handle d={d} width={now} live={live} setLive={setLive} />
    </div>
  );
}
