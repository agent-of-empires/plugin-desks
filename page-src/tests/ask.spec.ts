// A question about a card, on a phone and a desktop: Ask in the phone's card bar opens the text sheet, a desktop asks in
// a box under the card; either sends one `ask` action about the open card and answers nothing.
import { expect, test } from "@playwright/test";
import { actions, loaded, open, tap } from "./harness";
import { UPRIGHT } from "./iphone";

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
