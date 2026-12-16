// One page per desk: each opens straight on its desk with no switcher, and a desk that is off
// says so with Turn on, and Turn off is in the desk status details. SCREENSHOTS=1 writes pictures to
// ../screenshots.
import { mkdirSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";
import { FULL, REVIEW_FULL, RM, RP } from "../harness/fixtures";
import { actions, loaded, open, pageFrame, sentActions, SHOTS } from "./harness";

const PHONE = { width: 390, height: 844 };
const FITS = () => document.documentElement.scrollWidth <= window.innerWidth;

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

test("a desk that is off: one line and Turn on, which brings the desk back", async ({ page }) => {
  const { frame, errors } = await open(page, { pageId: "review", on: ["build"] });
  const off = frame.getByRole("main", { name: "Desk off" });
  await expect(off).toContainText("The Review desk is off. Its data is kept.");
  await expect(off.getByRole("button")).toHaveCount(1);
  await expect(frame.getByRole("navigation", { name: "Cards" })).toHaveCount(0);
  await expect(frame.getByRole("toolbar", { name: "Desk controls" })).toHaveCount(0);
  await page.waitForTimeout(300);
  expect(await sentActions(page)).toEqual([]);
  await shot(page, "desk-off-1440");
  await off.getByRole("button", { name: "Turn on" }).click();
  await expect(frame.getByRole("navigation", { name: "Cards" })).toBeVisible();
  expect(await actions(page, "desk.set", "review")).toEqual([{ enabled: true }]);
  expect(errors).toEqual([]);
});

test("phone: a desk that is off fits the screen", async ({ page }) => {
  const { frame } = await open(page, { ...PHONE, pageId: "build", on: ["review"] });
  const off = frame.getByRole("main", { name: "Desk off" });
  await expect(off).toContainText("The Build desk is off.");
  await expect(off).toBeInViewport();
  expect(await pageFrame(page).evaluate(FITS)).toBe(true);
  await shot(page, "desk-off-390");
});

for (const size of [{ name: "desktop", width: 1440, height: 900 }, { name: "phone", ...PHONE }]) {
  test(`${size.name}: Turn off is in the desk status details and asks first`, async ({ page }) => {
    const { frame, errors } = await open(page, { width: size.width, height: size.height });
    await expect(frame.getByRole("button", { name: "Turn off" })).toHaveCount(0);
    await frame.getByRole("button", { name: /Desk status/ }).click();
    const dlg = frame.getByRole("dialog", { name: "Desk status" });
    await shot(page, `desk-status-${size.width}`);
    await dlg.getByRole("button", { name: "Turn off" }).click();
    await expect(dlg).toContainText("Turn the Build desk off?");
    expect(await actions(page, "desk.set")).toEqual([]);
    const box = await dlg.boundingBox();
    expect(box!.x + box!.width).toBeLessThanOrEqual(size.width);
    expect(box!.y + box!.height).toBeLessThanOrEqual(size.height);
    await shot(page, `desk-turn-off-${size.width}`);
    await dlg.getByRole("button", { name: "Turn off" }).click();
    await expect(frame.getByRole("main", { name: "Desk off" })).toBeVisible();
    expect(await actions(page, "desk.set")).toEqual([{ enabled: false }]);
    expect(errors).toEqual([]);
  });

  test(`${size.name}: a desk held back names the file, and a long path wraps`, async ({ page }) => {
    const why =
      "/home/someone/.agent-of-empires/plugin-data/dev.njbrake.desks/build/definition.json can't be used: it can't be read " +
      "(Expecting ',' delimiter: line 1 column 15 (char 14)). It is left as it is, and the desk's data is kept.";
    const { frame } = await open(page, { width: size.width, height: size.height, on: ["review"], held: { build: { why, turnOn: false } } });
    const off = frame.getByRole("main", { name: "Desk off" });
    await expect(off).toContainText(`The Build desk has not started. ${why}`);
    await expect(off.getByRole("button")).toHaveCount(0);
    expect(await pageFrame(page).evaluate(FITS)).toBe(true);
    await shot(page, `desk-held-${size.width}`);
  });
}

test("a refused Turn off says why, and the desk stays on", async ({ page }) => {
  const { frame } = await open(page, { extra: { setRefused: "Refused: only from a signed-in dashboard click." } });
  await frame.getByRole("button", { name: /Desk status/ }).click();
  const dlg = frame.getByRole("dialog", { name: "Desk status" });
  await dlg.getByRole("button", { name: "Turn off" }).click();
  await dlg.getByRole("button", { name: "Turn off" }).click();
  await expect(dlg).toContainText("Refused: only from a signed-in dashboard click.");
  await expect(dlg.getByRole("button", { name: "Turn off" })).toBeEnabled();
  await expect(frame.getByRole("navigation", { name: "Cards" })).toBeVisible();
});
