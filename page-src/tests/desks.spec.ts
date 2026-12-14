// One page per desk: each opens straight on its desk with no switcher, and a desk that is off
// shows one line naming the setting that turns it on. SCREENSHOTS=1 writes pictures to
// ../screenshots.
import { mkdirSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";
import { FULL, REVIEW_FULL, RM, RP } from "../harness/fixtures";
import { actions, loaded, open, pageFrame, sentActions, SHOTS } from "./harness";

const PHONE = { width: 390, height: 844 };

async function shot(page: Page, name: string) {
  if (!process.env.SCREENSHOTS) return;
  mkdirSync(SHOTS, { recursive: true });
  await page.waitForTimeout(250);
  await page.screenshot({ path: `${SHOTS}/${name}.png` });
}

test("each desk's page opens on that desk alone, with no switcher", async ({ page }) => {
  const { frame, errors } = await open(page, { pageId: "review" });
  await expect(frame.getByRole("heading", { name: "Review desk", level: 1 })).toBeAttached();
  await expect(frame.getByRole("navigation", { name: "Desks" })).toHaveCount(0);
  const list = frame.getByRole("navigation", { name: "Cards" });
  await expect(list.locator(`[data-key="${RP}"]`)).toBeVisible();
  await expect(list.locator('[data-key="w1"]')).toHaveCount(0);
  await list.locator(`[data-key="${RM}"]`).click();
  await expect((await loaded(frame)).getByText(REVIEW_FULL[RM].title!).first()).toBeVisible();
  // every action names the desk it is for
  await expect.poll(async () => (await actions(page, "focus", "review")).map((a) => a.key)).toContain(RM);
  expect((await sentActions(page)).every((a) => a.params?.desk === "review")).toBe(true);
  await shot(page, "desk-review-1440");
  expect(errors).toEqual([]);
});

test("the Build desk's page shows only the Build desk's cards", async ({ page }) => {
  const { frame } = await open(page, { pageId: "build" });
  await expect(frame.getByRole("navigation", { name: "Desks" })).toHaveCount(0);
  const list = frame.getByRole("navigation", { name: "Cards" });
  await expect(list.locator('[data-key="w1"]')).toBeVisible();
  await expect(list.locator(`[data-key="${RP}"]`)).toHaveCount(0);
  await expect((await loaded(frame)).getByText(FULL.w1.title!).first()).toBeVisible();
});

test("a desk that is off: one line naming its setting, nothing else", async ({ page }) => {
  const { frame, errors } = await open(page, { pageId: "review", on: ["build"] });
  const off = frame.getByRole("main", { name: "Desk off" });
  await expect(off).toHaveText("The Review desk is off. Turn it on in the plugin's settings (Review desk on).");
  await expect(off.getByRole("button")).toHaveCount(0);
  await expect(frame.getByRole("navigation", { name: "Cards" })).toHaveCount(0);
  await expect(frame.getByRole("toolbar", { name: "Desk controls" })).toHaveCount(0);
  await page.waitForTimeout(300);
  expect(await sentActions(page)).toEqual([]);
  await shot(page, "desk-off-1440");
  expect(errors).toEqual([]);
});

test("phone: a desk that is off fits the screen", async ({ page }) => {
  const { frame } = await open(page, { ...PHONE, pageId: "build", on: ["review"] });
  const off = frame.getByRole("main", { name: "Desk off" });
  await expect(off).toContainText("The Build desk is off.");
  await expect(off).toBeInViewport();
  expect(await pageFrame(page).evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await shot(page, "desk-off-390");
});
