// The phone layout (390x844 with touch, and frames too short to stack in): the list is the home, a card is its own view with Back.
import { expect, test } from "@playwright/test";
import { FULL } from "../harness/fixtures";
import { card, loaded, open, opened, pageFrame } from "./harness";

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
  await expect(main.getByText("3 of 7")).toBeVisible(); // of what waits on every desk
  await main.getByRole("button", { name: "Next card" }).click();
  await expect(main.getByRole("heading", { level: 3 })).toContainText(FULL.w7.title!);
  await main.getByRole("button", { name: "Back to the cards" }).click();
  await expect(nav).toBeVisible();
});

test("the card's session button opens the session in place of the desk", async ({ page }) => {
  const { frame } = await open(page, { ...PHONE, link: "w1" });
  const main = await loaded(frame);
  const session = main.getByRole("button", { name: "Open session" });
  await expect(session).toHaveText("Session"); // the bar's only: no link under the title
  await session.click();
  await expect.poll(() => opened(page)).toEqual(["sess-w1"]);
  expect(await opened(page, true)).toEqual([]);
});

test("360 px: the bar holds everything in one line at its touch size, the count gives way to wider fonts", async ({ page }) => {
  const { frame } = await open(page, { ...PHONE, width: 360, desk: null });
  const row = frame.locator("[data-card-bar] > div");
  await frame.locator("[data-rows] button, main button").filter({ hasText: "Ship the theme fix" }).first().click();
  await loaded(frame);
  const count = row.locator("span > span").filter({ hasText: / of / });
  await count.evaluate((e) => (e.textContent = "12 of 120"));
  const buttons = row.getByRole("button");
  await expect(buttons).toHaveText(["All", "Ask", "Session", "", ""]);
  for (const wider of ["0", "0.06em", "0.2em"]) { // this machine's font, about 10% wider, far wider
    await row.evaluate((e, by) => [e, ...e.querySelectorAll<HTMLElement>("*")].forEach((x) => ((x as HTMLElement).style.letterSpacing = by)), wider);
    let end = 0;
    for (const b of await buttons.all()) {
      const at = (await b.boundingBox())!;
      expect(Math.min(at.width, at.height)).toBeGreaterThanOrEqual(44);
      expect(at.x).toBeGreaterThanOrEqual(end);
      end = at.x + at.width;
    }
    expect(end).toBeLessThanOrEqual(360 - 8);
    const [text, room] = [(await count.boundingBox())!, (await count.locator("..").boundingBox())!];
    const whole = text.y < room.y + room.height;
    if (whole) expect(text.x + text.width).toBeLessThanOrEqual(room.x + room.width + 0.5); // never cut
    if (wider === "0.2em") expect(whole).toBe(false);
  }
});

test("a card with no session has no Session button", async ({ page }) => {
  const { frame } = await open(page, { ...PHONE, link: "w6" });
  await expect((await loaded(frame)).getByRole("button", { name: "Open session" })).toHaveCount(0);
});

test("no This card switch: the orchestrator covers the desk, and the card's bar is full", async ({ page }) => {
  const { frame } = await open(page, { ...PHONE, link: "w1" });
  const main = await loaded(frame);
  await expect(main.locator("[data-about-switch]")).toBeHidden();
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

for (const [what, o] of [
  ["a phone on its side", { width: 844, height: 390, touch: true }],
  ["a narrow, short frame with a mouse", { width: 600, height: 420 }],
] as const)
  test(`${what}: the list or the card, with touch sizes`, async ({ page }) => {
    const { frame, errors } = await open(page, { ...o, link: "w2" });
    const main = await loaded(frame);
    const nav = frame.getByRole("navigation", { name: "Cards" });
    await expect(nav).toBeHidden();
    const b = main.getByRole("button", { name: "Approve plan" });
    expect((await b.boundingBox())!.height).toBeGreaterThanOrEqual(44);
    await main.getByRole("button", { name: "Back to the cards" }).click();
    await expect(nav).toBeVisible();
    await expect(main).toBeHidden();
    await expect(nav.locator('[data-key="home"]')).toHaveCount(0);
    expect(errors).toEqual([]);
  });
