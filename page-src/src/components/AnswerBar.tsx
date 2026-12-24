// Where a card is answered: a bar at the lower edge, in view while the card scrolls. On a desktop it stands there under a
// short card too, so that the buttons are in one place for every card; on a phone it is under what it answers.
import clsx from "clsx";
import { useEffect, useRef, type ReactNode } from "react";
import { AGAIN_MS } from "../model";
import { usePhone } from "../usePhone";

/** The second press of a double click or double tap, when another button has come to that spot meanwhile. */
const NEAR = 24;
let last: { at: number; x: number; y: number; on: Element | null } | undefined;
function again(e: MouseEvent) {
  // a press by key, or by a script, has no place
  if (!e.detail || (!e.clientX && !e.clientY)) return false;
  const was = last;
  last = { at: performance.now(), x: e.clientX, y: e.clientY, on: (e.target as Element).closest("button") };
  return !!was && last.on !== was.on && last.at - was.at < AGAIN_MS && Math.hypot(last.x - was.x, last.y - was.y) < NEAR;
}

/** Goes into the scrolled card itself (a flex column), after what it answers: Tab then comes to it last. */
export function AnswerBar({ children }: { children: ReactNode }) {
  const phone = usePhone();
  const bar = useRef<HTMLDivElement>(null);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = bar.current;
    const pane = el?.closest<HTMLElement>(".scroll-box");
    if (!el || !pane || typeof ResizeObserver === "undefined") return;
    // over the text it stands apart from it by a line
    const line = () => el.toggleAttribute("data-held", end.current!.getBoundingClientRect().top > pane.getBoundingClientRect().bottom + 1);
    const look = () => {
      // what is scrolled to stays clear of it (index.css), and in a low window it leaves the card some room
      pane.style.setProperty("--bar-under", `${el.offsetHeight}px`);
      const most = phone ? "" : `${Math.max(112, pane.clientHeight * 0.45)}px`;
      el.style.maxHeight = most;
      el.style.setProperty("--bar-most", most);
      line();
    };
    look();
    const o = new ResizeObserver(look);
    for (const x of [pane, el, ...pane.children]) o.observe(x);
    pane.addEventListener("scroll", line, { passive: true });
    return () => {
      o.disconnect();
      pane.removeEventListener("scroll", line);
      pane.style.removeProperty("--bar-under");
    };
  }, [phone]);
  return (
    <>
      <div
        ref={bar}
        data-answer-bar
        onClickCapture={(e) => {
          if (!again(e.nativeEvent)) return;
          e.preventDefault();
          e.stopPropagation();
        }}
        className={clsx(
          // under the boxes that open from the list, which has a layer of its own (z-10)
          "sticky bottom-0 z-5 -mx-5 grid gap-2 border-t bg-surface-900 px-5",
          phone
            ? "mt-1 border-transparent py-2 data-held:border-surface-700 max-sm:-mx-4 max-sm:px-4 short:flex short:flex-wrap short:items-start short:gap-y-1"
            : // in a low window it scrolls, under its buttons (scroll-pb: what is scrolled to stays clear of them)
              "order-last mt-auto scroll-pb-14 overflow-y-auto border-surface-700 pt-2.5",
        )}
      >
        {children}
      </div>
      {/* the end of the answer, wherever the bar is held; on a desktop the card's lower edge */}
      <div ref={end} data-answer-end aria-hidden className={clsx(!phone && "h-4 flex-none")} />
    </>
  );
}
