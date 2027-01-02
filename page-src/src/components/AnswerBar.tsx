// Where a card is answered: a bar at the lower edge, in view while the card scrolls and under a short card too, so that
// the buttons are in one place for every card, and on a phone by the thumb.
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
  last = { at: performance.now(), x: e.clientX, y: e.clientY, on: (e.target as Element).closest("button, label") };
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
    const line = () => el.toggleAttribute("data-held", end.current!.getBoundingClientRect().bottom > el.getBoundingClientRect().top + 1);
    const look = () => {
      // what is scrolled to stays clear of it (index.css), and in a low window it leaves the card some room
      pane.style.setProperty("--bar-under", `${el.offsetHeight}px`);
      // a question with its options gets more of it than a reply, which then grows into what the question leaves
      const form = el.querySelector<HTMLElement>("[data-form]");
      const most = Math.max(112, pane.clientHeight * (form ? 0.65 : 0.45));
      // on a phone it may have all but a few lines, in which the card's own text is read
      el.style.maxHeight = `${phone ? pane.clientHeight - Math.min(96, pane.clientHeight * 0.3) : most}px`;
      el.style.setProperty("--bar-most", phone ? "" : `${most - (form ? form.offsetHeight + 12 : 0)}px`);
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
          "sticky bottom-0 z-5 order-last -mx-5 mt-auto grid flex-none gap-2 overflow-y-auto border-t bg-surface-900 px-5",
          phone
            ? "border-transparent py-2 data-held:border-surface-700 max-sm:-mx-4 max-sm:px-4 short:flex short:flex-wrap short:items-start short:gap-y-1"
            : // in a low window it scrolls, under its buttons (scroll-pb: what is scrolled to stays clear of them)
              "scroll-pb-14 border-surface-700 pt-2.5 has-[[data-actions]:empty]:pb-2.5",
        )}
      >
        {children}
      </div>
      {/* the end of the card's text, with room over the bar */}
      <div ref={end} aria-hidden className="h-4 flex-none" />
    </>
  );
}
