// The phone layout on a real aoe: new work from the list, the card's bar and More sheet, the
// note sheet, and Not now then Bring back, which park and restore the item with no session.
import { expect, test } from "@playwright/test";
import { hostSessions, openDesk, shot, until } from "./rig";

const KEY = "w2";
const NOTE = "After the resize fix lands.";

test("phone: new work, a note from the sheet, Not now, Bring back", async ({ page }) => {
  const { frame, errors } = await openDesk(page);
  const sessions = hostSessions().length;

  await frame.getByRole("textbox", { name: "New work" }).fill("https://github.com/acme/widgets/issues/8");
  await frame.getByRole("region", { name: "New work" }).getByRole("button", { name: "Add" }).click();
  await until(KEY, (it) => it.card?.kind === "start", "a Start card");
  await frame.getByRole("navigation", { name: "Cards" }).locator(`[data-key="${KEY}"]`).click();

  // the bar at the bottom holds Start and More
  const bar = frame.locator("[data-actions]").last();
  await expect(bar.getByRole("button", { name: "Start", exact: true })).toBeVisible();
  const vh = page.viewportSize()!.height;
  const b = (await bar.boundingBox())!;
  expect(b.y + b.height).toBeLessThanOrEqual(vh);
  expect(b.y).toBeGreaterThan(vh / 2);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await shot(page, "phone-1-start");

  // a note from the sheet stays on the card
  await frame.getByRole("button", { name: "Add a note" }).click();
  const sheet = frame.locator('[data-note-sheet="open"]');
  await expect(sheet.locator("textarea")).toBeFocused();
  await sheet.locator("textarea").fill(NOTE);
  await shot(page, "phone-2-note");
  await sheet.getByRole("button", { name: "Done" }).click();
  await expect(frame.locator("[data-note-text]")).toHaveText(NOTE);

  // Not now is under More, set aside; it parks the item at once and starts nothing
  await bar.getByRole("button", { name: "More" }).click();
  const more = frame.getByRole("dialog", { name: "More actions" });
  await expect(more.getByRole("heading", { name: "Set aside" })).toBeVisible();
  await more.getByRole("button", { name: "Not now" }).click();
  const parked = await until(KEY, (it) => it.state === "set_aside", "set aside");
  // parked with its card kept for Bring back: no decision, nothing closed
  expect(parked).toMatchObject({ stage: "start", card: { kind: "start" }, history: [] });
  await shot(page, "phone-3-aside");

  // Bring back: the Start card again, and still no session
  // the page went back to the list after the click: the item is under Set aside
  await expect(frame.getByRole("group", { name: "Set aside" }).locator(`[data-key="${KEY}"]`)).toBeVisible();
  await frame.getByRole("navigation", { name: "Cards" }).locator(`[data-key="${KEY}"]`).click();
  await frame.getByRole("button", { name: "Bring back" }).click();
  await until(KEY, (it) => it.state !== "set_aside" && it.card?.kind === "start", "back with its Start card");
  await expect(bar.getByRole("button", { name: "Start", exact: true })).toBeVisible();
  expect(hostSessions().length).toBe(sessions);
  expect(errors).toEqual([]);
});
