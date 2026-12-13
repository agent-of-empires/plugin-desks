// The phone layout (390x844): the list is the home, a card is its own view with its buttons in
// a bar at the bottom and the rest under More, and a note is typed in a sheet at the top of
// the frame, its field focused by the tap so a phone raises its keyboard.
import { expect, test } from "@playwright/test";
import { FULL } from "../harness/fixtures";
import { actions, card, loaded, open, opened, pageFrame } from "./harness";

const PHONE = { width: 390, height: 844 };

test("the list is the home; a row opens its card with Back", async ({ page }) => {
  const { frame } = await open(page, PHONE);
  const nav = frame.getByRole("navigation", { name: "Cards" });
  await expect(nav).toBeVisible();
  await expect(frame.getByRole("main", { name: "Desk home" })).toBeHidden();
  await nav.locator('[data-key="w3"]').click();
  const main = await loaded(frame);
  await expect(main).toBeVisible();
  await expect(nav).toBeHidden();
  await expect(main.getByText("4 of 10")).toBeVisible();
  await main.getByRole("button", { name: "Next card" }).click();
  await expect(main.getByRole("heading", { level: 3 })).toContainText(FULL.w5.title!);
  await main.getByRole("button", { name: "Back to the cards" }).click();
  await expect(nav).toBeVisible();
});

test("the bar holds the recommended button and More; More holds the rest under headings", async ({ page }) => {
  const { frame } = await open(page, { ...PHONE, link: "w1" });
  const main = await loaded(frame);
  const bar = main.locator("[data-actions]");
  const b = (await bar.boundingBox())!;
  expect(b.y + b.height).toBeLessThanOrEqual(PHONE.height);
  expect(b.y).toBeGreaterThan(PHONE.height / 2);
  await expect(bar.locator("[data-lead] button")).toHaveText("Approve plan");
  await bar.getByRole("button", { name: "More" }).click();
  const sheet = frame.getByRole("dialog", { name: "More actions" });
  await expect(sheet.getByRole("heading")).toHaveText(["Send back", "Set aside"]);
  await expect(sheet.getByRole("button", { name: "Drop" })).toBeVisible();
  await sheet.getByRole("button", { name: "Cancel" }).click();
  await expect(sheet).toHaveCount(0);
});

test("a button that needs a note opens the note sheet at the top, its field focused", async ({ page }) => {
  const { frame } = await open(page, { ...PHONE, link: "w1" });
  const main = await loaded(frame);
  await main.locator("[data-actions]").getByRole("button", { name: "More" }).click();
  await frame.getByRole("dialog", { name: "More actions" }).getByRole("button", { name: "Send back with note" }).click();
  const sheet = frame.getByRole("dialog", { name: /Note · widgets#52 · Send back with note/ });
  await expect(sheet).toBeVisible();
  const box = sheet.getByRole("textbox", { name: "Note on widgets#52" });
  await expect(box).toBeFocused();
  const r = (await sheet.boundingBox())!;
  expect(r.y).toBeLessThan(10);
  expect(r.y + r.height, "clear of a keyboard in the bottom half").toBeLessThan(PHONE.height / 2);
  const send = sheet.getByRole("button", { name: "Send back with note" });
  await expect(send).toBeDisabled();
  await box.fill("Split step 2 in two.");
  await send.click();
  await expect.poll(async () => (await actions(page, "decide")).at(-1)).toMatchObject({ key: "w1", action: "send_back", reason: "Split step 2 in two." });
  await expect(frame.locator('[data-note-sheet="open"]')).toHaveCount(0);
});

test("Add a note keeps the draft on the card; Edit note opens it again", async ({ page }) => {
  const { frame } = await open(page, { ...PHONE, link: "w3" });
  const main = await loaded(frame);
  await main.getByRole("button", { name: "Add a note" }).click();
  const box = frame.locator('[data-note-sheet="open"] textarea');
  await expect(box).toBeFocused();
  await box.fill("The scroll jumps once on the first refresh.");
  await frame.locator('[data-note-sheet="open"]').getByRole("button", { name: "Done" }).click();
  await expect(main.locator("[data-note-text]")).toHaveText("The scroll jumps once on the first refresh.");
  await main.getByRole("button", { name: "Edit note" }).click();
  await expect(frame.locator('[data-note-sheet="open"] textarea')).toHaveValue("The scroll jumps once on the first refresh.");
  await page.keyboard.press("Escape");
  await main.locator("[data-actions]").getByRole("button", { name: "Looks right" }).click();
  await expect.poll(async () => (await actions(page, "decide")).at(-1)).toMatchObject({ action: "demo_ok", reason: "The scroll jumps once on the first refresh." });
});

test("the session button sits in the card's top bar", async ({ page }) => {
  const { frame } = await open(page, { ...PHONE, link: "w1" });
  const main = await loaded(frame);
  await main.locator("[data-card-bar]").getByRole("button", { name: "Open session" }).click();
  await expect.poll(() => opened(page)).toEqual(["sess-w1"]);
});

test("New work on a phone", async ({ page }) => {
  const { frame } = await open(page, PHONE);
  const box = frame.getByRole("textbox", { name: "New work" });
  await box.fill("Faster startup");
  await frame.getByRole("region", { name: "New work" }).getByRole("button", { name: "Add" }).click();
  await expect(frame.getByText("Added w13; the orchestrator writes its card.")).toBeVisible();
  await expect(frame.locator('nav [data-key="w13"]')).toBeVisible();
});

test("no sideways scroll on any card", async ({ page }) => {
  const { frame } = await open(page, PHONE);
  for (const k of ["w1", "w2", "w3", "w4", "w5"]) {
    await frame.locator(`nav [data-key="${k}"]`).click();
    await loaded(frame);
    const w = await pageFrame(page).evaluate(() => document.scrollingElement!.scrollWidth);
    expect(w, k).toBeLessThanOrEqual(PHONE.width);
    await card(frame).getByRole("button", { name: "Back to the cards" }).click();
  }
});
