// An iPhone's keyboard, played in the harness. The page's frame keeps its size; iOS scrolls the window around it:
//  - at focus it centres the field over the keyboard, by the place the field had when it took focus, unless the page
//    focused it with preventScroll (WKContentViewInteraction.mm _zoomToRevealFocusedElement, WKWebViewIOS.mm _zoomToFocusRect)
//  - at each key it scrolls the caret into sight when it is not (Page.cpp revealCurrentSelection)
// aoe's dashboard scrolls the window back to 0 each time (web/src/hooks/useMobileViewportLock.ts).
import { expect, type Page } from "@playwright/test";
import { pageFrame } from "./harness";

export const UPRIGHT = { width: 390, height: 844 };
export const SIDEWAYS = { width: 844, height: 390 };
/** how high the keyboard is, with the bar above its keys */
const KEYS = { upright: 390, sideways: 209 };
export const keysOf = (s: typeof UPRIGHT) => (s.height > s.width ? KEYS.upright : KEYS.sideways);

export type IPhone = {
  /** when iOS reads the field's place: during the focus (Safari's branches up to 7624), or after the next frame (7625) */
  reads?: "at focus" | "after a frame";
  /** aoe's lock holds the window at 0 */
  lock?: boolean;
};

/** Call before `open`. */
export async function iphone(page: Page, { reads = "at focus", lock = true }: IPhone = {}) {
  await page.addInitScript(
    ({ reads, lock, KEYS }) => {
      type Rect = { top: number; bottom: number };
      type Word = { iphone: "focus" | "key" | "blur" | "at"; rect: Rect; caret: Rect; still?: boolean };
      if (top === window) {
        const w = window as never as { __ios: { up: boolean; seen: { y: number; bottom: number }[]; pans: number[] } };
        w.__ios = { up: false, seen: [], pans: [] };
        const keys = () => (innerHeight > innerWidth ? KEYS.upright : KEYS.sideways);
        const frameTop = () => document.getElementById("page")!.getBoundingClientRect().top;
        const pan = (y: number) => {
          // the room a keyboard adds under the page; iOS keeps the window inside it
          const at = Math.round(Math.max(0, Math.min(y, keys())));
          if (at === Math.round(scrollY)) return;
          w.__ios.pans.push(at);
          scrollTo(0, at);
        };
        if (lock)
          addEventListener("scroll", () => {
            const back = () => scrollY && scrollTo(0, 0);
            back();
            requestAnimationFrame(back);
          });
        // room to scroll to under the page, which keeps its own size
        const size = () => {
          document.body.style.height = w.__ios.up ? `${innerHeight}px` : "";
          document.documentElement.style.height = w.__ios.up ? `${innerHeight + keys()}px` : "";
        };
        addEventListener("resize", size);
        let opening = 0;
        addEventListener(
          "message",
          (e: MessageEvent<Word>) => {
            const m = e.data;
            if (!m?.iphone) return;
            e.stopImmediatePropagation();
            const seen = innerHeight - keys();
            if (m.iphone === "blur") {
              clearTimeout(opening);
              opening = window.setTimeout(() => {
                w.__ios.up = false;
                size();
                scrollTo(0, 0);
              }, 60);
            } else if (m.iphone === "focus") {
              clearTimeout(opening);
              const r = { top: m.rect.top + frameTop() + scrollY, bottom: m.rect.bottom + frameTop() + scrollY };
              // the keyboard slides up, and the window with it
              opening = window.setTimeout(() => {
                w.__ios.up = true;
                size();
                if (!m.still) pan((r.top + r.bottom) / 2 - seen / 2);
              }, 250);
            } else if (m.iphone === "key") {
              const c = { top: m.caret.top + frameTop(), bottom: m.caret.bottom + frameTop() };
              if (c.top < 0 || c.bottom > seen) pan(scrollY + (c.top + c.bottom) / 2 - seen / 2);
            } else if (w.__ios.up) {
              const y = Math.round(m.rect.top + frameTop());
              if (w.__ios.seen.at(-1)?.y !== y) w.__ios.seen.push({ y, bottom: Math.round(m.rect.bottom + frameTop()) });
            }
          },
          true,
        );
        return;
      }
      const TEXT = 'textarea, input:not([type="checkbox"], [type="radio"])';
      let still = false;
      const focus = HTMLElement.prototype.focus;
      HTMLElement.prototype.focus = function (o) {
        still = !!o?.preventScroll;
        focus.call(this, o);
        still = false;
      };
      const tell = (iphone: Word["iphone"], el: Element, quiet = false) => {
        const { top: t, bottom: b } = el.getBoundingClientRect();
        // the caret is on the last line: the tests type at the end
        const line = Math.max(t, b - 34);
        parent.postMessage({ iphone, rect: { top: t, bottom: b }, caret: { top: line, bottom: b }, still: quiet }, "*");
      };
      addEventListener(
        "focusin",
        (e) => {
          const el = e.target as Element;
          const quiet = still;
          if (!el.matches(TEXT)) return;
          if (reads === "at focus") tell("focus", el, quiet);
          else requestAnimationFrame(() => setTimeout(() => tell("focus", el, quiet)));
        },
        true,
      );
      addEventListener("focusout", (e) => (e.target as Element).matches(TEXT) && tell("blur", e.target as Element), true);
      addEventListener("input", (e) => (e.target as Element).matches(TEXT) && queueMicrotask(() => tell("key", e.target as Element)), true);
      const at = () => {
        const el = document.activeElement;
        if (el?.matches(TEXT)) tell("at", el);
        requestAnimationFrame(at);
      };
      at();
    },
    { reads, lock, KEYS },
  );
}

const ios = (page: Page) =>
  page.evaluate(() => (window as never as { __ios: { up: boolean; seen: { y: number; bottom: number }[]; pans: number[] } }).__ios);

/** Types like a person, and returns where the focused field was on the screen: from when the keyboard is up until the
 *  first key, and while typing. One place each is what a page that holds still has. */
export async function typed(page: Page, text: string) {
  await expect.poll(async () => (await ios(page)).up, { message: "the keyboard is up" }).toBe(true);
  await settled(page);
  const before = (await ios(page)).seen.length;
  for (const key of text) {
    await page.keyboard.type(key);
    await settled(page);
  }
  const { seen, pans } = await ios(page);
  return { opened: seen.slice(0, before), typing: seen.slice(before - 1), pans };
}

/** Until what a key sets off has been drawn: six frames in both documents. */
async function settled(page: Page) {
  const frames = () => new Promise<void>((r) => { let n = 6; const f = () => (n-- ? requestAnimationFrame(f) : r()); f(); });
  await pageFrame(page).evaluate(frames);
  await page.evaluate(frames);
}
