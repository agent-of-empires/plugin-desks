// The row at the top of a desk's cards: its status, its warnings, Ask and what else is there never lie over each other.
import { expect, test, type Page } from "@playwright/test";
import { FULL, payloadFor } from "../harness/fixtures";
import { open, pageFrame, SHOTS, type Opts } from "./harness";
import { UPRIGHT } from "./iphone";

const low = { freeGB: 32, floorGB: 40, low: true };
const quota = { state: "low" as const, resetAt: "2026-12-10T15:00:00Z" };
const STATES = {
  thinking: { orch: "thinking", status: { disk: low } },
  unavailable: { orch: "unavailable", status: { disk: low, sandboxDisk: { ...low, runtime: "Docker" }, github: quota } },
  unsent: { orch: "unsent", status: { disk: low } },
  quota: { orch: "idle", status: { github: { ...quota, state: "used" as const } } },
} as const;

function payloadOf(state: keyof typeof STATES, listWidth?: number) {
  const { orch, status } = STATES[state];
  const p = payloadFor("thinking");
  p.orch = { ...p.orch!, status: orch };
  p.status = { ...p.status, ...status } as typeof p.status;
  if (listWidth) p.ctx = { ...p.ctx, layout: { listWidth } };
  return p;
}

/** What of the row lies over something else of it, is cut by its button, or ends outside the row. */
const clashes = (page: Page) =>
  pageFrame(page).evaluate(() => {
    const row = document.querySelector("[data-warning-badge]")!.parentElement!;
    const out: string[] = [];
    const seen = [...row.querySelectorAll<HTMLElement>("button, button > *, [data-place]")].filter((e) => e.getClientRects().length);
    // a word may run out of its box, unless that cuts it
    const box = (e: Element) => {
      const { left, right, top, bottom } = e.getBoundingClientRect();
      return { left, top, bottom, right: getComputedStyle(e).overflowX === "visible" ? Math.max(right, left + e.scrollWidth) : right };
    };
    const name = (e: HTMLElement) => e.ariaLabel || e.textContent || e.tagName;
    const { left, right } = row.getBoundingClientRect();
    for (const [i, a] of seen.entries()) {
      const at = box(a);
      if (at.left < left - 1 || at.right > right + 1) out.push(`${name(a)} is outside the row`);
      for (const b of seen.slice(i + 1)) {
        if (a.contains(b)) continue;
        const to = box(b);
        if (at.right > to.left + 1 && to.right > at.left + 1 && at.bottom > to.top + 1 && to.bottom > at.top + 1) out.push(`${name(a)} over ${name(b)}`);
      }
    }
    return out;
  });

const SPLIT = { split: { on: true, side: "beside", width: 640, session: "orch-2" } };
const PLACES: [string, Opts, number?][] = [
  ["the narrowest list", {}, 224],
  ["a list of 288 px", {}, 288],
  ["the default list", {}],
  ["1280 px", { width: 1280, height: 800 }],
  ["1900 px", { width: 1900, height: 1000 }],
  ["the widest list", {}, 720],
  ["stacked", { width: 480, height: 900, touch: false }],
  ["the line beside a session", { width: 1040, height: 900, extra: SPLIT, link: "w1" }],
  ["a phone", { ...UPRIGHT }],
  ["a small phone", { width: 320, height: 568 }],
];

for (const [place, o, listWidth] of PLACES)
  test(`${place}: nothing of the top row lies over anything else, also with larger text`, async ({ page }) => {
    for (const state of Object.keys(STATES) as (keyof typeof STATES)[]) {
      const { frame } = await open(page, { ...o, data: { payload: payloadOf(state, listWidth), full: structuredClone(FULL) } });
      await expect(frame.locator("[data-warning-badge]")).toBeVisible();
      for (const size of [16, 20]) {
        await pageFrame(page).evaluate((n) => void (document.documentElement.style.fontSize = `${n}px`), size);
        await expect(async () => expect(await clashes(page), `${state}, ${size}px`).toEqual([])).toPass({ timeout: 2000 });
        if (/^1[29]/.test(place) && size === 16) await expect(frame.locator("[data-head]"), state).toHaveAttribute("data-lines", "1");
        if (process.env.SCREENSHOTS) await page.screenshot({ path: `${SHOTS}/head-${place.replaceAll(" ", "-")}-${size}-${state}.png` });
      }
    }
  });
