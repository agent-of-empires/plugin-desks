// The phone layout (390x844): the list is the home, a card is its own view with Back, and a
// field that takes focus lifts clear of the keyboard.
import { expect, test } from "@playwright/test";
import { FULL } from "../harness/fixtures";
import { actions, card, loaded, open, opened, pageFrame } from "./harness";

const PHONE = { width: 390, height: 844 };

test("the list is the home; a row opens its card with Back", async ({ page }) => {
  const { frame } = await open(page, PHONE);
  const nav = frame.getByRole("navigation", { name: "Cards" });
  await expect(nav).toBeVisible();
  await expect(frame.getByRole("main", { name: "Desk home" })).toBeHidden();
  await expect(nav.getByRole("region", { name: "Needs you" })).toBeInViewport();
  await expect(nav.getByRole("region", { name: "Desk conversation" })).toHaveCount(0);
  await nav.locator('[data-key="w3"]').click();
  const main = await loaded(frame);
  await expect(nav).toBeHidden();
  await expect(main.getByText("3 of 10")).toBeVisible();
  await main.getByRole("button", { name: "Next card" }).click();
  await expect(main.getByRole("heading", { level: 3 })).toContainText(FULL.w6.title!);
  await main.getByRole("button", { name: "Back to the cards" }).click();
  await expect(nav).toBeVisible();
});

test("the session button sits in the card's top bar", async ({ page }) => {
  const { frame } = await open(page, { ...PHONE, link: "w1" });
  const main = await loaded(frame);
  await main.locator("[data-card-bar]").getByRole("button", { name: "Open session" }).click();
  await expect.poll(() => opened(page)).toEqual(["sess-w1"]);
});

test("Enter is a new line on a phone; Send sends", async ({ page }) => {
  const { frame } = await open(page, { ...PHONE, link: "w8" });
  const main = await loaded(frame);
  const box = main.getByRole("textbox", { name: "Message the orchestrator about this item" });
  await box.fill("one");
  await box.press("Enter");
  await box.pressSequentially("two");
  expect(await actions(page, "message")).toEqual([]);
  const send = main.locator('[data-message="w8"]').getByRole("button", { name: "Send" });
  expect((await send.boundingBox())!.height).toBeGreaterThanOrEqual(44);
  await send.click();
  await expect.poll(() => actions(page, "message")).toEqual([{ key: "w8", text: "one\ntwo" }]);
});

test("a reply box that takes focus moves to the top of the card, clear of the keyboard", async ({ page }) => {
  const { frame } = await open(page, { ...PHONE, link: "w2" });
  const main = await loaded(frame);
  const box = main.getByRole("textbox", { name: /Reply on/ });
  await box.click();
  await expect.poll(async () => (await box.boundingBox())!.y).toBeLessThan(PHONE.height / 3);
  const msg = main.getByRole("textbox", { name: "Message the orchestrator about this item" });
  await msg.click();
  await expect.poll(async () => (await msg.boundingBox())!.y).toBeLessThan(PHONE.height / 3);
});

test("no sideways scroll on any card", async ({ page }) => {
  const { frame } = await open(page, PHONE);
  await frame.getByRole("region", { name: "Done" }).getByRole("button", { name: /Done/ }).click();
  for (const k of ["w1", "w2", "w3", "w6", "w7", "w4", "w5", "w8", "w11"]) {
    await frame.locator(`nav [data-key="${k}"]`).click();
    await loaded(frame);
    const w = await pageFrame(page).evaluate(() => document.scrollingElement!.scrollWidth);
    expect(w, k).toBeLessThanOrEqual(PHONE.width);
    const box = await card(frame).locator(".scroll-box").evaluate((e) => [e.scrollWidth, e.clientWidth]);
    expect(box[0], k).toBeLessThanOrEqual(box[1]);
    await card(frame).getByRole("button", { name: "Back to the cards" }).click();
  }
});
