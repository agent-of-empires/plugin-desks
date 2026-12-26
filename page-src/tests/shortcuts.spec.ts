// Keyboard navigation on the page: vim keys and the arrows move the card and its focus, gg/G jump to the ends,
// ? lists the shortcuts, Esc leaves cards, menus and Instructions.
import { expect, test } from "@playwright/test";
import { FULL } from "../harness/fixtures";
import { DESK_META, deskPage, loaded, open, type Opts } from "./harness";

test("desktop keyboard: j/k, gg/G, ?, Esc and menu focus", async ({ page }) => {
  const { frame, errors } = await open(page, { link: "w1" });
  const main = await loaded(frame);
  const nav = frame.getByRole("navigation", { name: "Cards" });
  const heading = main.getByRole("heading", { level: 3 });
  await nav.locator('[data-key="w1"]').focus();
  await page.keyboard.press("j");
  await expect(heading).toContainText(FULL.w2.title!);
  await expect(nav.locator('[data-key="w2"]')).toBeFocused();
  await page.keyboard.press("k");
  await expect(heading).toContainText(FULL.w1.title!);
  await expect(nav.locator('[data-key="w1"]')).toBeFocused();
  const keys = await nav.locator("[data-key]").evaluateAll((els) => els.map((e) => e.getAttribute("data-key")!).filter((k) => k !== "home"));
  const last = keys[keys.length - 1];
  await page.keyboard.press("Shift+G");
  await expect(heading).toContainText(FULL[last].title!);
  await expect(nav.locator(`[data-key="${last}"]`)).toBeFocused();
  await page.keyboard.press("g");
  await page.keyboard.press("g");
  await expect(heading).toContainText(FULL.w1.title!);
  await expect(nav.locator('[data-key="w1"]')).toBeFocused();

  // ? help takes focus, ignores page keys while open, and gives focus back
  await page.keyboard.type("?");
  const help = frame.getByRole("dialog", { name: "Keyboard shortcuts" });
  await expect(help).toBeVisible();
  await expect(help).toBeFocused();
  await page.keyboard.press("j");
  await expect(heading).toContainText(FULL.w1.title!);
  await page.keyboard.press("Escape");
  await expect(help).toBeHidden();
  await expect(nav.locator('[data-key="w1"]')).toBeFocused();

  // a popover takes focus, keeps Tab inside, and Esc closes it back to the button
  const ask = frame.getByRole("button", { name: "Ask the Build orchestrator" });
  await ask.click();
  const menu = frame.getByRole("dialog", { name: "Ask the Build orchestrator" });
  await expect(menu).toBeVisible();
  expect(await menu.evaluate((el) => el.contains(document.activeElement))).toBe(true);
  await page.keyboard.press("Escape");
  await expect(menu).toBeHidden();
  await expect(ask).toBeFocused();

  // Esc leaves Instructions for the cards
  await (await deskPage(frame)).getByRole("button", { name: "Instructions" }).click();
  await expect(frame.getByRole("main", { name: "Instructions" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(frame.getByRole("main", { name: "Card" })).toBeVisible();
  expect(errors).toEqual([]);
});

test("phone keyboard: Esc leaves a card for the list with its row focused", async ({ page }) => {
  const { frame, errors } = await open(page, { width: 390, height: 844, link: "w1" });
  await loaded(frame);
  const nav = frame.getByRole("navigation", { name: "Cards" });
  await frame.getByRole("heading", { level: 3 }).focus();
  await page.keyboard.press("Escape");
  await expect(nav).toBeVisible();
  await expect(frame.getByRole("main", { name: "Card" })).toHaveCount(0);
  await expect(nav.locator('[data-key="w1"]')).toBeFocused();
  await page.keyboard.press("j");
  await expect(nav.locator('[data-key="w2"]')).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(frame.getByRole("main", { name: "Card" })).toBeVisible();
  await expect(frame.getByRole("main", { name: "Card" }).getByRole("heading", { level: 3 })).toContainText(FULL.w2.title!);
  expect(errors).toEqual([]);
});

for (const [where, opts, works] of [
  ["on All with no card open", { desk: null, payload: "quiet", extra: { review: { payload: { v: 1, items: [] }, full: {} } } }, true],
  ["on All beside a card", { desk: null }, false],
  ["on a desk", { link: "w1" }, false],
  ["with one desk", { meta: DESK_META.slice(0, 1), on: ["build"] }, false],
] as [string, Opts, boolean][])
  test(`the shortcuts name 1 to 9 only while they work: ${where}`, async ({ page }) => {
    const { frame } = await open(page, opts);
    await expect(frame.getByRole("button", { name: "Ask the Build orchestrator" }).first()).toBeVisible();
    await page.locator("#page").focus();
    await page.keyboard.press("1");
    await expect(frame.locator("[data-ask-desk]")).toHaveCount(works ? 1 : 0);
    if (works) await page.keyboard.press("Escape");
    await frame.locator("body").press("?");
    const help = frame.getByRole("dialog", { name: "Keyboard shortcuts" });
    await expect(help).toContainText("Next card");
    await expect(help.getByText("Ask a desk's orchestrator")).toHaveCount(works ? 1 : 0);
  });
