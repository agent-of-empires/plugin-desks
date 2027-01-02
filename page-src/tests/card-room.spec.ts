// Where a card's text and its answer stand: the text always whole; the buttons at the foot, on a desktop in one
// place for every card, never out of sight; and no click that lands on something
// else than it was meant for.
import { expect, test, type Page } from "@playwright/test";
import { kindsData } from "../harness/cardKinds";
import { FULL } from "../harness/fixtures";
import { actions, loaded, open, openReply, pageFrame, pick, tap, toReply, writeReply } from "./harness";
import { iphone, keysOf } from "./iphone";

const shot = (page: Page, name: string) => process.env.OUT && page.screenshot({ path: `${process.env.OUT}/${name}.png` });
const PHONE = { width: 390, height: 844 };
const DESKTOP = { width: 1440, height: 900 };
/** Nothing of the card is under its bar once it is scrolled to its end. */
const lastLineClear = (page: Page) =>
  pageFrame(page).evaluate(() => {
    const pane = document.querySelector("main .scroll-box")!;
    pane.scrollTop = pane.scrollHeight;
    const texts = [...document.querySelectorAll("[data-body], [data-form]")].at(-1)!;
    return document.querySelector("[data-answer-bar]")!.getBoundingClientRect().top - texts.getBoundingClientRect().bottom;
  });

test("desktop: the buttons are in one place for every card and stay while it scrolls", async ({ page }) => {
  const { frame } = await open(page, { ...DESKTOP, link: "short", data: kindsData() });
  const main = await loaded(frame);
  const first = main.locator("[data-actions] button").first();
  const places = [];
  for (const [key, label] of [["short", "Merge"], ["long", "Approve plan"]]) {
    await frame.locator(`nav [data-key="${key}"]`).click();
    await expect(first).toHaveText(label);
    const { x, y } = (await first.boundingBox())!;
    places.push([x, y]);
  }
  expect(places[1]).toEqual(places[0]);
  await main.locator("[data-body]").evaluate((e) => e.scrollIntoView({ block: "end" }));
  expect((await first.boundingBox())!.y).toBe(places[0][1]);
  await openReply(main);
  const [note, ways] = [(await main.locator("[data-reply]").boundingBox())!, (await frame.getByRole("button", { name: "Ask about this card" }).boundingBox())!];
  expect(note.y + note.height).toBeLessThanOrEqual(places[0][1]);
  expect(ways.y - places[0][1]).toBeLessThan(80);
  expect(await lastLineClear(page)).toBeGreaterThanOrEqual(0);
});

test("desktop: a double click answers one card once, and neither its Undo nor the next card takes the second click", async ({ page }) => {
  const { frame } = await open(page, { ...DESKTOP, link: "short", data: kindsData(), extra: { hold: 2000 } });
  const main = await loaded(frame);
  const box = (await main.getByRole("button", { name: "Merge" }).boundingBox())!;
  await page.mouse.dblclick(box.x + 20, box.y + 16, { delay: 30 });
  await expect(frame.locator("[data-given]")).toBeVisible();
  await expect(main.getByRole("heading", { level: 3 })).not.toContainText("ratatui");
  await shot(page, "sent-desktop");
  expect(await actions(page, "answer")).toHaveLength(1);
  expect(await actions(page, "undo")).toEqual([]);
});

test("phone: a pick goes on to the next question, and after the last one Send sends once", async ({ page }) => {
  const { frame } = await open(page, { ...PHONE, link: "three", data: kindsData(), extra: { hold: 60_000 } });
  const main = await loaded(frame);
  await expect(main.locator('[data-option="Push now"]')).toBeInViewport({ ratio: 1 });
  await page.waitForTimeout(500);
  await tap(page, main.locator('[data-option="Push now"]'));
  await expect(main.locator('[data-question="q2"]')).toBeVisible();
  await page.waitForTimeout(450);
  await shot(page, "phone-question");
  await pick(main, "q2", "The session");
  await pick(main, "q3", "lint");
  const submit = main.getByRole("button", { name: "Send 3 answers" });
  await expect(submit).toBeInViewport({ ratio: 1 });
  await shot(page, "phone-answered");
  await tap(page, submit);
  await expect(frame.getByRole("button", { name: "Undo" })).toBeInViewport({ ratio: 1 });
  await shot(page, "phone-sent");
  expect(await actions(page, "answer")).toHaveLength(1);
  await page.waitForTimeout(500);
  await tap(page, frame.getByRole("button", { name: "Undo" }));
  await expect(submit).toBeEnabled();
});

for (const [name, size, theme] of [["phone", { ...PHONE, touch: true }, "light"], ["sideways", { width: 844, height: 390, touch: true }, "dark"], ["low desktop window", { width: 1440, height: 480, touch: false }, "dark"]] as const)
  test(`${name}: a long outdated card starts at its top with its whole text, its buttons in view and none of its text under them`, async ({ page }) => {
    const { frame, errors } = await open(page, { ...size, theme, link: "stale", data: kindsData(["short", "stale", "three"]) });
    const main = await loaded(frame);
    const approve = main.getByRole("button", { name: "Approve plan" });
    await expect(approve).toBeInViewport({ ratio: 1 });
    await expect(main.locator("[data-outdated]")).toBeInViewport({ ratio: 1 });
    await expect(main.locator("[data-answer-bar]")).toHaveAttribute("data-held");
    await expect(main.getByRole("button", { name: /^Show all/ })).toHaveCount(0);
    const [top, shown, all, room] = await main.locator("[data-body]").evaluate((e) => {
      const pane = e.closest(".scroll-box")!;
      return [pane.scrollTop, e.clientHeight, e.scrollHeight, pane.clientHeight];
    });
    expect(top).toBe(0);
    expect(shown).toBe(all);
    expect(shown).toBeGreaterThan(room);
    await expect(approve).toBeInViewport({ ratio: 1 });
    await shot(page, `${name}-stale-all`);
    expect(await lastLineClear(page)).toBeGreaterThanOrEqual(0);
    expect(errors).toEqual([]);
  });

test("phone, keyboard open: the reply is written in the sheet over the keys, and the buttons are there again after Done", async ({ page }) => {
  await iphone(page);
  const { frame } = await open(page, { ...PHONE, link: "long", data: kindsData() });
  const main = await loaded(frame);
  await page.waitForTimeout(500);
  await tap(page, toReply(main));
  const sheet = frame.locator("[data-sheet]").getByRole("dialog");
  const box = (await sheet.boundingBox())!;
  expect(box.y + box.height).toBeLessThanOrEqual(PHONE.height - keysOf(PHONE));
  await sheet.getByRole("textbox").fill("Put step 5 first. ".repeat(12).trim());
  await shot(page, "keyboard");
  await sheet.getByRole("button", { name: "Done" }).click();
  await expect(main.getByRole("button", { name: "Send reply only" })).toBeInViewport({ ratio: 1 });
  await expect(main.getByRole("button", { name: "Approve plan" })).toBeInViewport({ ratio: 1 });
  await page.waitForTimeout(300);
  await shot(page, "reply-written");
});

test("desktop: typing a reply leaves the card where it was scrolled to, and a question leaves it some room", async ({ page }) => {
  const { frame } = await open(page, { width: 360, height: 700, touch: false, link: "three", data: kindsData() });
  const main = await loaded(frame);
  const pane = main.locator(".scroll-box");
  await pick(main, "q1", "Push now");
  await expect(main.locator('[data-question="q2"] legend')).toBeInViewport({ ratio: 1 });
  // the bar leaves the card a third of a low window
  const [bar, room] = await pane.evaluate((e) => [e.querySelector<HTMLElement>("[data-answer-bar]")!.offsetHeight, e.clientHeight]);
  expect(bar).toBeLessThan((room * 2) / 3);
  // in a font with wide letters the hint is longer than the box
  await pageFrame(page).addStyleTag({ content: "textarea { letter-spacing: 1px }" });
  const reply = await openReply(main);
  const top = await pane.evaluate((e) => ((e.scrollTop = 150), e.scrollTop));
  await reply.pressSequentially("Yes.");
  expect(await pane.evaluate((e) => e.scrollTop)).toBe(top);
});

test("sideways: every button is whole on the screen, also with a reply written", async ({ page }) => {
  const { frame } = await open(page, { width: 844, height: 390, touch: true, link: "long", data: kindsData() });
  const main = await loaded(frame);
  await writeReply(main, "Step 5 first.");
  await expect(main.locator("[data-actions] button")).toHaveCount(4);
  for (const b of await main.locator("[data-actions] button").all()) await expect(b).toBeInViewport({ ratio: 1 });
});

test("desktop: an opened picture lies over everything, the list and the notes beside the card too", async ({ page }) => {
  const data = kindsData();
  data.full.pics.context = FULL.w1.context;
  const { frame } = await open(page, { ...DESKTOP, link: "pics", data });
  await (await loaded(frame)).locator("[data-media-item] button").first().click();
  await expect(frame.locator("[data-media-full]")).toBeVisible();
  const over = await pageFrame(page).evaluate(() => {
    const at = [];
    for (let x = 20; x < innerWidth; x += 60) for (let y = 20; y < innerHeight; y += 60) at.push(!!document.elementFromPoint(x, y)?.closest('[role="dialog"]'));
    return at.every(Boolean);
  });
  expect(over).toBe(true);
});

for (const [name, size] of [["a sideways phone", { width: 844, height: 390, touch: true }], ["a low desktop window", { width: 360, height: 700, touch: false }]] as const)
  test(`${name}: once sent, Undo is in sight, wherever the card was scrolled to`, async ({ page }) => {
    const { frame } = await open(page, { ...size, link: "three", data: kindsData(), extra: { hold: 60_000 } });
    const main = await loaded(frame);
    await pick(main, "q1", "Push now");
    await pick(main, "q2", "The session");
    await pick(main, "q3", "lint");
    await writeReply(main, "After the demo, and tell grace once it is up.");
    await main.locator("[data-body]").evaluate((e) => e.scrollIntoView({ block: "end" }));
    await main.getByRole("button", { name: "Send 3 answers" }).click();
    await expect(frame.getByRole("button", { name: "Undo" })).toBeInViewport({ ratio: 1 });
  });
