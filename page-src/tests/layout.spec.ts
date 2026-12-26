// The card list on a desktop: drag its edge to resize, from the keyboard too; each desk keeps
// its own width across a reload. A phone keeps its full-width list. SCREENSHOTS=1
// writes pictures of both desks at both widths.
import { mkdirSync } from "node:fs";
import { expect, test, type FrameLocator, type Page } from "@playwright/test";
import { FULL } from "../harness/fixtures";
import { actions, card, loaded, open, SHOTS } from "./harness";

const PHONE = { width: 390, height: 844 };

async function shot(page: Page, name: string) {
  if (!process.env.SCREENSHOTS) return;
  mkdirSync(SHOTS, { recursive: true });
  await page.waitForTimeout(250);
  await page.screenshot({ path: `${SHOTS}/${name}.png` });
}

const nav = (frame: FrameLocator) => frame.getByRole("navigation", { name: "Cards" });
const edge = (frame: FrameLocator) => frame.getByRole("separator", { name: "Resize the card list" });
const width = async (frame: FrameLocator) => Math.round((await nav(frame).boundingBox())!.width);

/** Drag the list's edge sideways by dx. */
async function drag(page: Page, frame: FrameLocator, dx: number) {
  const b = (await edge(frame).boundingBox())!;
  const x = b.x + b.width / 2;
  const y = b.y + b.height / 2;
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x + dx / 2, y, { steps: 4 });
  await page.mouse.move(x + dx, y, { steps: 4 });
  await page.mouse.up();
}

test("drag the edge: the list takes the width, and keeps it after a reload", async ({ page }) => {
  const { frame, errors } = await open(page, { link: "w1" });
  await loaded(frame);
  const before = await width(frame);
  const cardBefore = (await card(frame).boundingBox())!.width;
  await drag(page, frame, 140);
  await expect.poll(() => width(frame)).toBeGreaterThan(before + 130);
  const after = await width(frame);
  expect((await card(frame).boundingBox())!.width).toBeLessThan(cardBefore - 130);
  await expect.poll(() => actions(page, "layout.set")).toEqual([{ listWidth: after }]);
  await expect(edge(frame)).toHaveAttribute("aria-valuenow", String(after));

  // never wider than half the frame
  await drag(page, frame, 900);
  await expect.poll(() => width(frame)).toBe(720);
  await expect.poll(async () => (await actions(page, "layout.set")).at(-1)).toEqual({ listWidth: 720 });

  await page.reload();
  await loaded(frame);
  await expect.poll(() => width(frame)).toBe(720);
  // a double-click goes back to the default width
  await edge(frame).dblclick();
  await expect.poll(() => width(frame)).toBe(before);
  expect(errors).toEqual([]);
});

test("the list never hides: dragged far it stops at its narrowest, and one saved as hidden shows", async ({ page }) => {
  const { frame, errors } = await open(page, { link: "w1" });
  await loaded(frame);
  await shot(page, "w20-build-1440");
  await drag(page, frame, -(await width(frame)));
  await expect.poll(() => width(frame)).toBe(224);
  await expect.poll(() => actions(page, "layout.set")).toEqual([{ listWidth: 224 }]);
  // what a version of Desks that could hide the list left
  await page.evaluate(() => sessionStorage.setItem("harness-layout-build", JSON.stringify({ listWidth: 300, listCollapsed: true })));
  await page.reload();
  await loaded(frame);
  await expect.poll(() => width(frame)).toBe(300);
  await edge(frame).focus();
  await page.keyboard.press("ArrowRight");
  await expect.poll(async () => (await actions(page, "layout.set")).at(-1)).toEqual({ listWidth: 316 });
  await expect.poll(() => width(frame)).toBe(316);
  expect(errors).toEqual([]);
});

test("keyboard: on the edge, arrows resize it", async ({ page }) => {
  const { frame } = await open(page, { link: "w1" });
  const main = await loaded(frame);
  const w = await width(frame);
  await edge(frame).focus();
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("ArrowRight");
  await expect.poll(() => width(frame)).toBe(w + 32);
  await page.keyboard.press("Shift+ArrowLeft");
  await expect.poll(() => width(frame)).toBe(w - 32);
  // the arrows moved the edge, not the selection
  await expect(main.getByRole("heading", { level: 3 })).toContainText(FULL.w1.title!);
  await expect.poll(() => actions(page, "layout.set")).toEqual([{ listWidth: w - 32 }]);
});

test("each desk keeps its own layout", async ({ page }) => {
  const { frame } = await open(page, { link: "w1" });
  await loaded(frame);
  const w = await width(frame);
  await drag(page, frame, 60);
  await expect.poll(() => width(frame)).toBe(w + 60);
  const r = await open(page, { desk: "review" });
  await expect.poll(() => width(r.frame)).toBe(w);
  await shot(page, "w20-review-1440");
  await drag(page, r.frame, 100);
  await expect.poll(() => actions(page, "layout.set", "review")).toHaveLength(1);
  expect(await actions(page, "layout.set")).toEqual([]);
});

test("phone: no edge; a list left hidden and wide on a desktop shows full width", async ({ page }) => {
  for (const id of ["build", "review"]) {
    const { frame, errors } = await open(page, { ...PHONE, desk: id });
    await expect(nav(frame)).toBeVisible();
    await expect(edge(frame)).toBeHidden();
    await shot(page, `w20-${id}-390`);
    expect(errors).toEqual([]);
  }
  // the layout a desktop left on the Review desk: hidden and wide
  await page.evaluate(() => sessionStorage.setItem("harness-layout-review", JSON.stringify({ listWidth: 600, listCollapsed: true })));
  await page.reload();
  const frame = page.frameLocator("#page");
  await expect(nav(frame)).toBeVisible();
  expect(Math.round((await nav(frame).boundingBox())!.width)).toBeGreaterThan(PHONE.width - 30);
  await nav(frame).locator("[data-key]").first().click();
  await expect(card(frame)).toBeVisible();
});
