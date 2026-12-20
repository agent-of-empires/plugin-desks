// A question about a card, on a phone and a desktop: Ask in the phone's card bar opens the text sheet, a desktop asks in
// a box under the card; either sends one `ask` action about the open card and answers nothing. And a question to the
// desk itself, about no card: beside its status, and in the phone's sheet with its switch on Anything else.
import { expect, test } from "@playwright/test";
import { FULL, payloadFor } from "../harness/fixtures";
import { actions, DESK_META, loaded, open, tap, type Opts } from "./harness";
import { keysOf, UPRIGHT } from "./iphone";

const QUESTION = "Did CI run on the fork?";

test("phone: Ask in the card bar, the question typed in the sheet, Send", async ({ page }) => {
  const { frame, errors } = await open(page, { ...UPRIGHT, link: "w1", extra: { strip: true } });
  await loaded(frame);
  const bar = frame.locator("[data-card-bar]");
  await expect(frame.getByRole("button", { name: "Ask about this card" })).toHaveCount(0); // no box under the card
  await tap(page, bar.getByRole("button", { name: "Ask the Build orchestrator" }));
  const sheet = frame.locator("[data-sheet]").getByRole("dialog");
  await expect(sheet.getByRole("radio", { name: "This card" })).toBeChecked();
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

test("phone: the sheet's switch asks the desk, clear of its keyboard, with a small way to the orchestrator", async ({ page }) => {
  const { frame, errors } = await open(page, { ...UPRIGHT, link: "w1", extra: { strip: true } });
  await loaded(frame);
  await tap(page, frame.locator("[data-card-bar]").getByRole("button", { name: "Ask the Build orchestrator" }));
  const sheet = frame.locator("[data-sheet]").getByRole("dialog");
  await tap(page, sheet.getByText("Anything else"));
  await expect(sheet).toContainText("Ask the Build orchestrator. The answer comes back as a card.");
  await expect(sheet.getByRole("textbox")).toBeFocused();
  for (const on of [sheet.getByRole("button", { name: "Open orchestrator" }), sheet.locator("label").first()]) {
    const b = (await on.boundingBox())!;
    expect(Math.min(b.width, b.height)).toBeGreaterThanOrEqual(44);
  }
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

test("desktop: the desk is asked beside its status, with a card open or not; the card's recommended button stays unpressed", async ({ page }) => {
  const { frame, errors } = await open(page, { width: 1440, height: 900, link: "w1" });
  await loaded(frame);
  const ask = frame.getByRole("button", { name: "Ask the Build orchestrator" });
  await expect(ask).toHaveCount(1);
  await ask.focus();
  await page.keyboard.press("Enter");
  const box = frame.getByRole("textbox", { name: "Your question to the Build orchestrator" });
  await expect(box).toBeFocused();
  await box.fill(QUESTION);
  await box.press("Control+Enter");
  await expect(box).toHaveCount(0);
  await expect(ask).toBeFocused();
  await ask.click();
  await box.fill("And the docs?");
  await page.keyboard.press("Escape");
  await expect(ask).toBeFocused();
  // the list hidden: an icon in its strip, and the text is kept
  await page.keyboard.press("[");
  await expect(ask).toHaveCount(1);
  await expect(ask).toHaveText("");
  await ask.click();
  await expect(box).toHaveValue("And the docs?");
  await frame.getByRole("dialog", { name: "Ask the Build orchestrator" }).getByRole("button", { name: "Send question" }).click();
  await expect.poll(() => actions(page, "ask")).toEqual([{ text: QUESTION }, { text: "And the docs?" }]);
  expect(await actions(page, "answer")).toEqual([]);
  expect(errors).toEqual([]);
});

/** Where the page asks or opens the orchestrator, for each way it shows a desk. */
const ONE: [string, Opts, RegExp, string?][] = [
  ["phone, the list", { ...UPRIGHT, extra: { strip: true } }, /^Ask the Build orchestrator$/, "Ask"],
  ["phone, a card", { ...UPRIGHT, link: "w1", extra: { strip: true } }, /^Ask the Build orchestrator$/, "Ask"],
  ["narrow window, a card under the list", { width: 600, height: 844, link: "w1" }, /^Ask the Build orchestrator$/, "Ask"],
  ["one desk", { meta: DESK_META.slice(0, 1), on: ["build"], link: "w1" }, /^Ask the Build orchestrator$/, "Ask"],
  ["paused", { payload: "paused", link: "w1" }, /^Ask the Build orchestrator$/, "Ask"],
  ["read-only", { readOnly: true, link: "w1" }, /^Open orchestrator$/, "Orchestrator"],
  ["not set up, on a phone", { ...UPRIGHT, payload: "setup", extra: { strip: true } }, /^Set up with the orchestrator$/],
  ["off", { on: ["review"] }, /^$/],
];
for (const [name, o, label, text] of ONE)
  test(`${name}: one way to the orchestrator on the screen`, async ({ page }) => {
    const { frame, errors } = await open(page, o);
    const ways = frame.getByRole("button", { name: /^(Ask the .*|Open|Set up with the) orchestrator$/ });
    if (label.source === "^$") {
      await expect(frame.getByRole("main", { name: "Desk off" })).toBeVisible();
      await expect(ways).toHaveCount(0);
      return;
    }
    await expect(ways).toHaveCount(1);
    await expect(ways).toHaveAccessibleName(label);
    if (text !== undefined) await expect(ways).toHaveText(text);
    const b = (await ways.boundingBox())!;
    if (o.width === UPRIGHT.width) expect(Math.min(b.width, b.height)).toBeGreaterThanOrEqual(44);
    expect(b.x + b.width).toBeLessThanOrEqual(o.width || 1440);
    expect(errors).toEqual([]);
  });

test("phone: the button beside the status asks from the sheet, with no card to choose", async ({ page }) => {
  const { frame } = await open(page, { ...UPRIGHT, extra: { strip: true } });
  await tap(page, frame.getByRole("button", { name: "Ask the Build orchestrator" }));
  await expect(frame.locator("[data-sheet]").getByRole("radio")).toHaveCount(0);
  await expect(frame.locator("[data-sheet]").getByRole("textbox")).toBeFocused();
  await page.keyboard.type(QUESTION);
  await tap(page, frame.locator("[data-sheet]").getByRole("button", { name: "Send" }));
  await expect.poll(() => actions(page, "ask")).toEqual([{ text: QUESTION }]);
});

test("the list at its narrowest: an icon with its name, and the row's buttons stay apart", async ({ page }) => {
  const payload = payloadFor("thinking");
  payload.ctx = { ...payload.ctx, layout: { listWidth: 224 } };
  const { frame } = await open(page, { data: { payload, full: structuredClone(FULL) } });
  const row = ["Desk status: ", "Ask the Build orchestrator", "Hide the card list"].map((n) => frame.getByRole("button", { name: n }));
  await expect(row[1]).toBeVisible();
  await expect(row[1].getByText("Ask")).toBeHidden();
  const at = await Promise.all(row.map(async (b) => (await b.boundingBox())!));
  expect(at[0].x + at[0].width).toBeLessThanOrEqual(at[1].x);
  expect(at[1].x + at[1].width).toBeLessThanOrEqual(at[2].x);
  const nav = (await frame.getByRole("navigation", { name: "Cards" }).boundingBox())!;
  expect(at[2].x + at[2].width).toBeLessThanOrEqual(nav.x + nav.width);
});

test("read-only: a session that does not open says so under the button", async ({ page }) => {
  const { frame } = await open(page, { readOnly: true, link: "w1", extra: { goneSessions: ["orch-2"] } });
  await frame.getByRole("button", { name: "Open orchestrator" }).click();
  await expect(frame.getByRole("dialog", { name: "Open orchestrator" })).toContainText(/\w/);
});
