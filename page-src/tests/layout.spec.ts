// The card list on a desktop: drag its edge to resize, hide it to a strip, from the keyboard too;
// each desk keeps its own layout across a reload. A phone keeps its full-width list. SCREENSHOTS=1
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
  await expect.poll(() => actions(page, "layout.set")).toEqual([{ listWidth: after, listCollapsed: false }]);
  await expect(edge(frame)).toHaveAttribute("aria-valuenow", String(after));

  // never wider than half the frame
  await drag(page, frame, 900);
  await expect.poll(() => width(frame)).toBe(720);
  await expect.poll(async () => (await actions(page, "layout.set")).at(-1)).toEqual({ listWidth: 720, listCollapsed: false });

  await page.reload();
  await loaded(frame);
  await expect.poll(() => width(frame)).toBe(720);
  // a double-click goes back to the default width
  await edge(frame).dblclick();
  await expect.poll(() => width(frame)).toBe(before);
  expect(errors).toEqual([]);
});

test("Hide the card list: a strip with Show and the Needs you count, kept after a reload", async ({ page }) => {
  const { frame, errors } = await open(page, { link: "w1" });
  const main = await loaded(frame);
  const wide = (await main.boundingBox())!.width;
  await shot(page, "w20-build-1440");
  await nav(frame).getByRole("button", { name: "Hide the card list" }).click();
  await expect(nav(frame)).toBeHidden();
  const show = frame.getByRole("button", { name: "Show the card list" });
  await expect(show).toBeFocused();
  await expect(frame.locator("[data-rail-need]")).toHaveText("Needs you: 5");
  expect((await main.boundingBox())!.width).toBeGreaterThan(wide + 250);
  await expect.poll(() => actions(page, "layout.set")).toEqual([{ listWidth: null, listCollapsed: true }]);
  await shot(page, "w20-build-1440-hidden");

  await page.reload();
  await loaded(frame);
  await expect(nav(frame)).toBeHidden();
  await show.click();
  await expect(nav(frame)).toBeVisible();
  await expect(nav(frame).getByRole("button", { name: "Hide the card list" })).toBeFocused();
  expect(errors).toEqual([]);
});

test("dragged narrow, the list hides", async ({ page }) => {
  const { frame } = await open(page, { link: "w1" });
  await loaded(frame);
  const w = await width(frame);
  await drag(page, frame, -(w - 60));
  await expect(nav(frame)).toBeHidden();
  await expect(frame.getByRole("button", { name: "Show the card list" })).toBeVisible();
  await expect.poll(() => actions(page, "layout.set")).toEqual([{ listWidth: null, listCollapsed: true }]);
});

test("keyboard: on the edge, arrows resize it, Enter hides; [ toggles outside a text field", async ({ page }) => {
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
  await expect.poll(() => actions(page, "layout.set")).toEqual([{ listWidth: w - 32, listCollapsed: false }]);
  await page.keyboard.press("Enter");
  await expect(nav(frame)).toBeHidden();
  await page.keyboard.press("[");
  await expect(nav(frame)).toBeVisible();
  const reply = main.getByRole("textbox", { name: /Reply on/ });
  await reply.click();
  await page.keyboard.type("[");
  await expect(nav(frame)).toBeVisible();
  await expect(reply).toHaveValue("[");
});

test("each desk keeps its own layout", async ({ page }) => {
  const { frame } = await open(page, { link: "w1" });
  await loaded(frame);
  await nav(frame).getByRole("button", { name: "Hide the card list" }).click();
  await expect(nav(frame)).toBeHidden();
  const r = await open(page, { pageId: "review" });
  await expect(nav(r.frame)).toBeVisible();
  await shot(page, "w20-review-1440");
  await drag(page, r.frame, 100);
  await expect.poll(() => actions(page, "layout.set", "review")).toHaveLength(1);
  expect(await actions(page, "layout.set")).toEqual([]);
});

test("phone: no edge and no Hide; a hidden desktop list still shows full width", async ({ page }) => {
  for (const id of ["build", "review"]) {
    const { frame, errors } = await open(page, { ...PHONE, pageId: id });
    await expect(nav(frame)).toBeVisible();
    await expect(edge(frame)).toBeHidden();
    await expect(frame.getByRole("button", { name: "Hide the card list" })).toBeHidden();
    await shot(page, `w20-${id}-390`);
    expect(errors).toEqual([]);
  }
  // the layout a desktop left on the Review desk: hidden and wide
  await page.evaluate(() => sessionStorage.setItem("harness-layout-review", JSON.stringify({ listWidth: 600, listCollapsed: true })));
  await page.reload();
  const frame = page.frameLocator("#page");
  await expect(nav(frame)).toBeVisible();
  expect(Math.round((await nav(frame).boundingBox())!.width)).toBeGreaterThan(PHONE.width - 30);
  await expect(frame.getByRole("button", { name: "Show the card list" })).toBeHidden();
  await nav(frame).locator("[data-key]").first().click();
  await expect(card(frame)).toBeVisible();
});
