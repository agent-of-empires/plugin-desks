// A question about a card, on a phone and a desktop: Ask in the phone's card bar opens the text sheet, a desktop asks in
// a box under the card; either sends one `ask` action about the open card and answers nothing. And a question to the
// desk itself, about no card: from the phone's bar, from above the card and from the desk's menu.
import { expect, test } from "@playwright/test";
import { actions, loaded, menu, open, tap } from "./harness";
import { keysOf, UPRIGHT } from "./iphone";

const QUESTION = "Did CI run on the fork?";

test("phone: Ask in the card bar, the question typed in the sheet, Send", async ({ page }) => {
  const { frame, errors } = await open(page, { ...UPRIGHT, link: "w1", extra: { strip: true } });
  await loaded(frame);
  const bar = frame.locator("[data-card-bar]");
  await expect(frame.getByRole("button", { name: "Ask about this card" })).toHaveCount(1); // the bar's; no box under the card
  await tap(page, bar.getByRole("button", { name: "Ask about this card" }));
  const sheet = frame.locator("[data-sheet]").getByRole("dialog");
  await expect(sheet.getByRole("textbox")).toBeFocused();
  await page.keyboard.type(QUESTION);
  await tap(page, sheet.getByRole("button", { name: "Send" }));
  await expect(sheet).toHaveCount(0);
  await expect.poll(() => actions(page, "ask")).toEqual([{ key: "w1", card: 2, text: QUESTION }]);
  expect(await actions(page, "answer")).toEqual([]);
  expect(errors).toEqual([]);
});

test("desktop: Ask about this card opens a box under the card; Send question", async ({ page }) => {
  const { frame, errors } = await open(page, { width: 1440, height: 900, link: "w1" });
  const main = await loaded(frame);
  await main.getByRole("button", { name: "Ask about this card" }).click();
  const box = main.getByRole("textbox", { name: /^Your question about / });
  await expect(box).toBeFocused();
  await box.fill(QUESTION);
  await main.getByRole("button", { name: "Send question" }).click();
  await expect(box).toHaveCount(0);
  await expect.poll(() => actions(page, "ask")).toEqual([{ key: "w1", card: 2, text: QUESTION }]);
  expect(await actions(page, "answer")).toEqual([]);
  expect(errors).toEqual([]);
});

test("phone: the bar asks the desk from the sheet, clear of its keyboard, with a small way to the session", async ({ page }) => {
  const { frame, errors } = await open(page, { ...UPRIGHT, link: "w1", extra: { strip: true } });
  await loaded(frame);
  await tap(page, frame.locator("[data-card-bar]").getByRole("button", { name: "Ask the Build orchestrator" }));
  const sheet = frame.locator("[data-sheet]").getByRole("dialog");
  await expect(sheet).toContainText("Ask the Build orchestrator. The answer comes back as a card.");
  await expect(sheet.getByRole("textbox")).toBeFocused();
  const link = (await sheet.getByRole("button", { name: "Open session" }).boundingBox())!;
  expect(Math.min(link.width, link.height)).toBeGreaterThanOrEqual(44);
  for (const part of [sheet.getByRole("textbox"), sheet.getByRole("button", { name: "Send" })]) {
    const b = (await part.boundingBox())!;
    expect(b.y + b.height).toBeLessThanOrEqual(UPRIGHT.height - keysOf(UPRIGHT));
  }
  await page.keyboard.type(QUESTION);
  await tap(page, sheet.getByRole("button", { name: "Send" }));
  await expect(sheet).toHaveCount(0);
  await expect.poll(() => actions(page, "ask")).toEqual([{ text: QUESTION }]);
  await expect(frame.getByText("Sent. The answer comes back as a card on this desk.")).toBeVisible();
  expect(errors).toEqual([]);
});

test("desktop: the desk is asked from above its card and from its menu; the card's recommended button stays unpressed", async ({ page }) => {
  const { frame, errors } = await open(page, { width: 1440, height: 900, link: "w1" });
  const main = await loaded(frame);
  await main.getByRole("button", { name: "Ask the Build orchestrator" }).first().click();
  const box = frame.getByRole("textbox", { name: "Your question to the Build orchestrator" });
  await expect(box).toBeFocused();
  await box.fill(QUESTION);
  await box.press("Control+Enter");
  await expect(box).toHaveCount(0);
  await (await menu(frame)).getByRole("button", { name: "Ask the orchestrator" }).click();
  await expect(box).toBeFocused();
  await box.fill("And the docs?");
  await frame.getByRole("dialog", { name: "Desk status" }).getByRole("button", { name: "Send question" }).click();
  await expect.poll(() => actions(page, "ask")).toEqual([{ text: QUESTION }, { text: "And the docs?" }]);
  expect(await actions(page, "answer")).toEqual([]);
  expect(errors).toEqual([]);
});
