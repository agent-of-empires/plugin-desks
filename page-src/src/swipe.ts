// On a phone a swipe goes from desk to desk, in the order of the icons in aoe's header. It feels like aoe's own
// (its web/src/hooks/useDrawerSwipe.ts), which goes on opening the sidebar from All.
import { ALL, besideDesk, MANAGE, manyDesks } from "./model";
import type { DeskStore } from "./store";
import { isPhone } from "./usePhone";

/** iOS goes back and forward from there. */
const EDGE = 32;
const SLOP = 8;
/** A finger that rests this long first selects or presses. */
const HOLD_MS = 150;
const FAR = 90;
const DOWN = 16;

export type At = { x: number; y: number; time: number };
/** Follows one finger: 1 once it has swiped to the left (the next desk), -1 to the right, 0 when it is no swipe. */
export function swipeFrom(from: At, width: number) {
  let moved = false;
  return (at: At): 1 | -1 | 0 | undefined => {
    const [dx, dy] = [at.x - from.x, at.y - from.y];
    if (from.x <= EDGE || from.x >= width - EDGE) return 0;
    if (!moved && Math.max(Math.abs(dx), Math.abs(dy)) > SLOP) {
      moved = true;
      if (at.time - from.time >= HOLD_MS) return 0;
    }
    if (Math.abs(dy) >= Math.abs(dx)) return Math.abs(dy) > DOWN ? 0 : undefined;
    return Math.abs(dx) <= FAR ? undefined : dx < 0 ? 1 : -1;
  };
}

/** Whether a table under the finger scrolls that way instead. */
const scrolls = (path: EventTarget[], by: 1 | -1) =>
  path.some((e) => {
    if (!(e instanceof Element) || e.scrollWidth <= e.clientWidth || !/auto|scroll/.test(getComputedStyle(e).overflowX)) return false;
    return by > 0 ? e.scrollLeft + e.clientWidth < e.scrollWidth - 1 : e.scrollLeft > 0;
  });

const atOf = (e: TouchEvent): At => ({ x: e.touches[0].clientX, y: e.touches[0].clientY, time: e.timeStamp });
const selecting = () => document.getSelection()?.isCollapsed === false;

/** Keeps touches from aoe's script, which passes them on: on a desk it gets none, on All none that goes to the left. */
export function watchSwipes(store: DeskStore) {
  type Follow = ReturnType<typeof swipeFrom>;
  let touch: { from: At; onAll: boolean; scrolls: (1 | -1)[]; follow?: Follow; done?: boolean } | null = null;
  let kept: TouchEvent | null = null;
  const options = { capture: true, passive: true };
  addEventListener(
    "touchstart",
    (e) => {
      touch = null;
      const s = store.get();
      if (!isPhone() || !manyDesks(s) || s.desk === MANAGE) return;
      const onAll = s.desk === ALL;
      if (!onAll) (window as { aoeGesture?: { claim(e: Event): void } }).aoeGesture?.claim(e);
      if (e.touches.length !== 1) return;
      const from = atOf(e);
      const path = e.composedPath();
      // an open menu, text sheet or picture stays, with what is typed in it
      const open = !!document.querySelector('[role="dialog"], [role="menu"]');
      touch = { from, onAll, scrolls: ([1, -1] as const).filter((by) => scrolls(path, by)), follow: open ? undefined : swipeFrom(from, innerWidth) };
    },
    options,
  );
  addEventListener(
    "touchmove",
    (e) => {
      if (!touch) return;
      const at = atOf(e);
      if (touch.onAll) {
        const [dx, dy] = [at.x - touch.from.x, at.y - touch.from.y];
        if (touch.done || dx < 0) kept = e;
        // from here it is aoe's, whose sidebar follows the finger
        else if (dx > SLOP && dx > Math.abs(dy)) return void (touch = null);
      }
      const by = selecting() ? 0 : touch.follow?.(at);
      if (by === undefined) return;
      touch.follow = undefined;
      const to = by && !touch.scrolls.includes(by) && besideDesk(store.get(), by);
      if (!to) return;
      touch.done = true;
      store.openDesk(to);
    },
    options,
  );
  // stopped last before the document, where aoe's script listens: a desk that is dragged (DeskList.tsx) hears it too
  document.documentElement.addEventListener("touchmove", (e) => e === kept && e.stopPropagation(), { passive: true });
}
