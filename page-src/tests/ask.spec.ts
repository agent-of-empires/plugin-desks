// A question about a card, on a phone and a desktop: Ask in the phone's card bar opens the text sheet, a desktop asks in
// a box under the card; either sends one `ask` action about the open card and answers nothing. And a question to the
// desk itself, about no card, beside its status.
import { expect, test, type Page } from "@playwright/test";
import { FULL, payloadFor } from "../harness/fixtures";
import { actions, DESK_META, deskPage, loaded, open, SHOTS, tap, toSession, type Opts } from "./harness";
import { keysOf, UPRIGHT } from "./iphone";

const QUESTION = "Did CI run on the fork?";

test("desktop: Ask about this card opens a box under the card; Send", async ({ page }) => {
  const { frame, errors } = await open(page, { width: 1440, height: 900, link: "w1" });
  const main = await loaded(frame);
  await main.getByRole("button", { name: "Ask about this card" }).click();
  const box = main.getByRole("textbox", { name: /^Your question about / });
  await expect(box).toBeFocused();
  await box.fill(QUESTION);
  await main.getByRole("button", { name: "Send" }).click();
  await expect(box).toHaveCount(0);
  await expect.poll(() => actions(page, "ask")).toEqual([{ key: "w1", card: 2, text: QUESTION }]);
  expect(await actions(page, "answer")).toEqual([]);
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
  await expect(toSession(frame)).toHaveText(""); // its terminal alone
  await expect(toSession(frame).locator("[data-orch-icon]")).toBeVisible();
  await ask.click();
  await expect(box).toHaveValue("And the docs?");
  await frame.getByRole("dialog", { name: "Ask the Build orchestrator" }).getByRole("button", { name: "Send" }).click();
  await expect.poll(() => actions(page, "ask")).toEqual([{ text: QUESTION }, { text: "And the docs?" }]);
  expect(await actions(page, "answer")).toEqual([]);
  expect(errors).toEqual([]);
});

test("desktop: a box grows with its text and has no handle; the desk's question keeps its files and Send in sight", async ({ page }) => {
  const { frame, errors } = await open(page, { width: 1280, height: 600, link: "w1" });
  const main = await loaded(frame);
  const about = main.getByRole("textbox", { name: /^Your question about / });
  await main.getByRole("button", { name: "Ask about this card" }).click();
  await expect(about).toHaveCSS("resize", "none");
  await expect(main.getByRole("textbox", { name: /^Reply on / })).toHaveCSS("resize", "none");
  await frame.getByRole("button", { name: "Ask the Build orchestrator" }).click();
  const panel = frame.getByRole("dialog", { name: "Ask the Build orchestrator" });
  const box = panel.getByRole("textbox");
  await expect(box).toHaveCSS("resize", "none");
  const height = async () => (await box.boundingBox())!.height;
  const empty = await height();
  await box.fill("One more line.\n".repeat(8));
  const some = await height();
  expect(some).toBeGreaterThan(empty);
  await box.fill("One more line.\n".repeat(60));
  expect(await height()).toBeGreaterThan(some);
  await panel.locator('input[type="file"]').setInputFiles({ name: "build.log", mimeType: "text/plain", buffer: Buffer.from("step 3 failed\n") });
  await expect(panel.locator("[data-tile=ready]")).toBeInViewport({ ratio: 1 });
  await expect(panel.getByRole("button", { name: "Send" })).toBeInViewport({ ratio: 1 });
  expect(errors).toEqual([]);
});

/** The ways to the orchestrator, for each way the page shows a desk: once each, and none to its session in a phone's card. */
const WAYS: [string, Opts, string[]][] = [
  ["phone, the list", { ...UPRIGHT, extra: { strip: true } }, ["Ask", "Orchestrator"]],
  ["phone, a card", { ...UPRIGHT, link: "w1", extra: { strip: true } }, ["Ask"]],
  ["narrow window, a card under the list", { width: 600, height: 844, link: "w1" }, ["Ask", "Orchestrator"]],
  ["one desk", { meta: DESK_META.slice(0, 1), on: ["build"], link: "w1" }, ["Ask", "Orchestrator"]],
  ["paused", { payload: "paused", link: "w1" }, ["Ask", "Orchestrator"]],
  ["read-only", { readOnly: true, link: "w1" }, ["Orchestrator"]],
  ["not set up, on a phone", { ...UPRIGHT, payload: "setup", extra: { strip: true } }, ["Set up with the orchestrator"]],
  ["off", { on: ["review"] }, []],
];
for (const [name, o, texts] of WAYS)
  test(`${name}: the ways to the orchestrator on the screen`, async ({ page }) => {
    const { frame, errors } = await open(page, o);
    const ways = frame.getByRole("button", { name: /^(Ask|Open|Set up with) the (Build )?orchestrator$/ });
    await expect(frame.getByRole(o.width === UPRIGHT.width && !o.link ? "navigation" : "main").first()).toBeVisible();
    await expect(ways).toHaveText(texts);
    for (const way of await ways.all()) {
      const b = (await way.boundingBox())!;
      if (o.width === UPRIGHT.width) expect(Math.min(b.width, b.height)).toBeGreaterThanOrEqual(44);
      expect(b.x + b.width).toBeLessThanOrEqual(o.width || 1440);
    }
    expect(errors).toEqual([]);
  });

for (const [on, link, title, hint, params] of [
  ["a desk", undefined, "Ask the Build orchestrator", "Your question. The answer comes back as a card.", {}],
  ["a card", "w1", /^Ask the Build orchestrator about /, "Your question about widgets#74", { key: "w1", card: 2 }],
] as const)
  test(`phone: Ask on ${on} is Cancel, the desk's name, Send and the text, clear of the keyboard`, async ({ page }) => {
    const { frame, errors } = await open(page, { ...UPRIGHT, link, extra: { strip: true } });
    await tap(page, frame.getByRole("button", { name: "Ask the Build orchestrator" }));
    const sheet = frame.getByRole("dialog", { name: title });
    const box = sheet.getByRole("textbox");
    await expect(box).toBeFocused();
    await expect(box).toHaveAttribute("placeholder", hint);
    await expect(sheet).toHaveText(/^CancelSendBuild desk$/);
    for (const part of [box, sheet.getByRole("button", { name: "Send" })]) {
      const b = (await part.boundingBox())!;
      expect(b.y + b.height).toBeLessThanOrEqual(UPRIGHT.height - keysOf(UPRIGHT));
    }
    await page.keyboard.type(QUESTION);
    await tap(page, sheet.getByRole("button", { name: "Send" }));
    await expect(sheet).toHaveCount(0);
    await expect.poll(() => actions(page, "ask")).toEqual([{ ...params, text: QUESTION }]);
    expect(errors).toEqual([]);
  });

for (const [listWidth, name, badge] of [[224, "desk", false], [288, "desk", false], [288, "thinking", false], [358, "thinking", false], [224, "thinking", true], [358, "thinking", true]] as const)
  test(`the list at ${listWidth} px, ${name}${badge ? " with a warning's badge" : ""}: Orchestrator is whole, and the row's buttons stay apart`, async ({ page }) => {
    const payload = payloadFor(name);
    payload.ctx = { ...payload.ctx, layout: { listWidth } };
    if (badge) payload.status = { ...payload.status, disk: { low: true, freeGB: 12, floorGB: 15 } };
    const { frame } = await open(page, { data: { payload, full: structuredClone(FULL) } });
    await expect(toSession(frame)).toHaveText("Orchestrator");
    await expect(frame.locator("[data-warning-badge]")).toHaveCount(badge ? 1 : 0);
    const nav = (await frame.getByRole("navigation", { name: "Cards" }).boundingBox())!;
    const row = frame.locator("[data-status], [data-warning-badge], [data-ask-orch], [data-open-orch], [data-list-hide]");
    const at = await Promise.all((await row.all()).map(async (b) => (await b.boundingBox())!));
    for (const [i, a] of at.entries()) {
      expect(a.x + a.width).toBeLessThanOrEqual(nav.x + nav.width);
      for (const b of at.slice(i + 1)) expect(a.x + a.width <= b.x || b.x + b.width <= a.x || a.y + a.height <= b.y || b.y + b.height <= a.y).toBe(true);
    }
    // nor do the words of one run over the next
    for (const b of await row.all()) expect(await b.evaluate((e) => e.scrollWidth <= e.clientWidth), await b.innerText()).toBe(true);
  });

test("a session that does not open says so on the desk, and once on the desk's page", async ({ page }) => {
  const { frame } = await open(page, { readOnly: true, link: "w1", extra: { goneSessions: ["orch-2"] } });
  await toSession(frame).click();
  await expect(frame.getByRole("alert")).toContainText("Couldn't open it");
  const desk = await deskPage(frame);
  await expect(desk).toContainText("Couldn't open it");
  await expect(frame.getByText("Couldn't open it")).toHaveCount(1);
});

const shot = (page: Page, name: string) => process.env.SCREENSHOTS && page.screenshot({ path: `${SHOTS}/${name}.png` });
const SAID =
  "So I looked at the theme again on my phone this morning and I think the border is fine now, but I want you to check the other pages too before this goes in, because last time the settings page had the old color for two weeks and nobody saw it. ";
const long = (n: number) => SAID.repeat(Math.ceil(n / SAID.length)).slice(0, n - 1) + ".";

test("phone: a long dictated question goes whole; one past the limit stays in the box and says so", async ({ page }) => {
  const { frame, errors } = await open(page, { ...UPRIGHT, link: "w1", extra: { strip: true } });
  await loaded(frame);
  const askIt = () => tap(page, frame.locator("[data-card-bar]").getByRole("button", { name: "Ask the Build orchestrator" }));
  await askIt();
  const sheet = frame.locator("[data-sheet]").getByRole("dialog");
  const box = sheet.getByRole("textbox");
  const send = sheet.getByRole("button", { name: "Send" });
  await box.focus();
  await page.keyboard.insertText(long(20_312));
  await expect(sheet.getByRole("alert")).toHaveText("20,000 characters at most: 312 too many. Nothing is cut: shorten it, or send it in two parts.");
  await expect(send).toBeDisabled();
  await expect(box).toHaveValue(long(20_312));
  await shot(page, "words-too-long-390");
  await box.fill(long(4_200));
  await expect(sheet.getByRole("alert")).toHaveCount(0);
  await box.press("End");
  await shot(page, "words-ask-390");
  await tap(page, send);
  await expect.poll(() => actions(page, "ask")).toEqual([{ key: "w1", card: 2, text: long(4_200) }]);
  expect(errors).toEqual([]);
});

test("phone: a question the desk refused is in the sheet again", async ({ page }) => {
  const payload = payloadFor("desk");
  payload.ctx = { ...payload.ctx, msgs: { "ask:w1": "Nothing sent: the card changed since you opened it; read it again." } };
  const { frame } = await open(page, { ...UPRIGHT, link: "w1", data: { payload, full: structuredClone(FULL) }, extra: { strip: true } });
  await loaded(frame);
  const askIt = () => tap(page, frame.locator("[data-card-bar]").getByRole("button", { name: "Ask the Build orchestrator" }));
  await askIt();
  const sheet = frame.locator("[data-sheet]").getByRole("dialog");
  await page.keyboard.insertText(QUESTION);
  await tap(page, sheet.getByRole("button", { name: "Send" }));
  await expect(sheet).toHaveCount(0);
  await askIt();
  await expect(sheet.getByRole("textbox")).toHaveValue(QUESTION);
});

test("phone: a long question in the updates opens whole", async ({ page }) => {
  const whole = long(9_000);
  const full = structuredClone(FULL);
  const more = { id: "words1", type: "text/plain", size: whole.length };
  full.w1.feed!.push({ at: "2026-12-10T13:45:00Z", by: "you", text: `${whole.slice(0, 600)}…`, ask: true, card: 2, more });
  const { frame, errors } = await open(page, {
    ...UPRIGHT,
    link: "w1",
    data: { payload: payloadFor("desk"), full },
    extra: { strip: true, files: { words1: Buffer.from(whole).toString("base64") } },
  });
  await loaded(frame);
  const line = frame.locator("[data-feed][data-ask]");
  const all = line.getByRole("button", { name: "Show all of your question" });
  await line.evaluate((e) => e.scrollIntoView({ block: "start" }));
  await expect(line).not.toContainText(whole);
  await shot(page, "words-feed-390");
  await tap(page, all);
  await expect(line).toContainText(whole);
  const less = line.getByRole("button", { name: "Show less of your question" });
  await less.scrollIntoViewIfNeeded();
  await shot(page, "words-feed-all-390");
  await tap(page, less);
  await expect(line).not.toContainText(whole);
  expect(errors).toEqual([]);
});

test("read-only: a long question shows how it begins, with no button that could not load it", async ({ page }) => {
  const payload = payloadFor("desk");
  payload.focus = structuredClone(FULL.w1);
  payload.focus.feed!.push({ at: "2026-12-10T13:45:00Z", by: "you", text: `${long(600)}…`, ask: true, more: { id: "words1", type: "text/plain", size: 9_000 } });
  const { frame } = await open(page, { readOnly: true, link: "w1", data: { payload, full: FULL } });
  const line = frame.locator("[data-feed][data-ask]");
  await expect(line).toContainText("The rest shows where you are signed in");
  await expect(line.getByRole("button")).toHaveCount(0);
});
