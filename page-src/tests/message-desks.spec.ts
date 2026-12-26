// A message to the desks: the menu in the head of All, its sheet with the desks to pick, what became of the last message, and
// a send that failed. SCREENSHOTS=1 writes pictures to ../screenshots.
import { mkdirSync } from "node:fs";
import { expect, test, type FrameLocator, type Locator, type Page } from "@playwright/test";
import { DESK_META, open, pageFrame, sentActions, SHOTS, tap } from "./harness";

const META = [...DESK_META, { id: "docs", title: "Docs desk", icon: "book-open" }, { id: "releases", title: "Release desk", icon: "rocket" }];
const DESKS = { meta: META, on: ["build", "review", "docs"], desk: null, desks: { state: { docs: "paused" } } };
const SIZES = [
  { name: "phone", width: 390, height: 844, touch: true },
  { name: "desktop", width: 1440, height: 900, touch: false },
];
const [, DESKTOP] = SIZES;
const TEXT = "New model today: keep plans short, and run the full tests once, at the end.";
const more = (f: FrameLocator) => f.getByRole("button", { name: "More for all desks" });
/** What became of the last one, beside the menu for a while; pressed it opens the sheet too. */
const said = (f: FrameLocator) => f.getByRole("button", { name: /^(Sent to|Not sent|No answer yet)/ });
const start = async (f: FrameLocator) => {
  await more(f).click();
  await f.getByRole("menuitem", { name: "Message all desks" }).click();
};
const sheet = (f: FrameLocator) => f.getByRole("dialog", { name: "Message all desks" });
const box = (f: FrameLocator) => sheet(f).getByRole("textbox");
const desk = (f: FrameLocator, name: string) => sheet(f).getByRole("checkbox", { name });
const send = (f: FrameLocator, n: string) => sheet(f).getByRole("button", { name: `Send to ${n}` });
const last = (f: FrameLocator) => sheet(f).locator("[data-last-message]");
const sent = async (page: Page) => (await sentActions(page)).filter((a) => a.method === "desks.message").map((a) => a.params!);
const change = (page: Page, desks: object) =>
  page.evaluate((x) => Object.assign((window as unknown as { __HARNESS: { desks: object } }).__HARNESS.desks, x), desks);
const inside = async (page: Page, f: FrameLocator) => {
  const b = (await sheet(f).boundingBox())!;
  const { width, height } = page.viewportSize()!;
  expect(b.x >= 0 && b.y >= 0 && b.x + b.width <= width && b.y + b.height <= height).toBe(true);
};

async function shot(page: Page, name: string) {
  if (!process.env.SCREENSHOTS) return;
  mkdirSync(SHOTS, { recursive: true });
  await page.waitForTimeout(250);
  await page.screenshot({ path: `${SHOTS}/${name}.png` });
}

for (const size of SIZES)
  test(`${size.name}: it goes to the desks that are picked, and the sheet has who read it`, async ({ page }) => {
    const { frame, errors } = await open(page, { ...size, ...DESKS });
    const at = (await more(frame).boundingBox())!;
    if (size.touch) expect(at.height).toBeGreaterThanOrEqual(44);
    await more(frame).scrollIntoViewIfNeeded();
    await shot(page, `message-closed-${size.width}`);
    await start(frame);
    await inside(page, frame);
    for (const name of ["Build desk", "Review desk", "Docs desk"]) await expect(desk(frame, name)).toBeChecked();
    await expect(desk(frame, "Release desk")).toBeDisabled();
    await expect(desk(frame, "Release desk")).not.toBeChecked();
    await expect(sheet(frame).getByText("Paused, gets it on resume")).toHaveCount(1);
    await expect(send(frame, "3 desks")).toBeDisabled(); // nothing written yet
    if (size.touch) {
      await tap(page, box(frame));
      const keys = frame.locator("[data-sheet]").getByRole("dialog");
      await keys.getByRole("textbox").fill(TEXT);
      await keys.getByRole("button", { name: "Done" }).click();
    } else {
      await expect(box(frame)).toBeFocused();
      await box(frame).fill(TEXT);
    }
    await desk(frame, "Review desk").uncheck();
    await expect(send(frame, "2 desks")).toBeEnabled();
    await shot(page, `message-open-${size.width}`);
    await send(frame, "2 desks").click();
    await expect(sheet(frame)).toHaveCount(0);
    await expect(said(frame)).toHaveText("Sent to 2 desks");
    expect(await sent(page)).toEqual([{ text: TEXT, desks: ["build", "docs"], by: expect.any(String), desk: size.touch ? "all" : "review" }]); // from the open card's desk, to those picked
    await expect(said(frame)).toHaveCount(0, { timeout: 10_000 });
    await expect(frame.getByText("Last message")).toHaveCount(0); // nothing of it stays on the page

    await start(frame);
    await expect(box(frame)).toHaveValue("");
    await expect(desk(frame, "Review desk")).toBeChecked(); // every desk again
    await expect(last(frame)).toContainText(TEXT);
    await expect(last(frame)).toContainText("Not read yet: Build desk");
    await expect(last(frame)).toContainText("Paused, gets it on resume: Docs desk");
    await change(page, { read: ["build"] });
    await expect(last(frame)).toContainText("Read: Build desk");
    await expect(last(frame)).not.toContainText("Review desk");
    await shot(page, `message-read-${size.width}`);
    for (const name of ["Build desk", "Review desk", "Docs desk"]) await desk(frame, name).uncheck();
    await expect(send(frame, "0 desks")).toBeDisabled();
    expect(await pageFrame(page).evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    expect(errors).toEqual([]);
  });

test("a refused send keeps the text and the picks, and says so beside the menu when the sheet is closed", async ({ page }) => {
  const { frame } = await open(page, { ...DESKTOP, ...DESKS, desks: { messageRefused: "Refused: sign in first.", messageLate: 1500 } });
  await start(frame);
  await box(frame).fill(TEXT);
  await desk(frame, "Docs desk").uncheck();
  await box(frame).press("Control+Enter");
  await page.keyboard.press("Escape"); // before the answer came
  await expect(sheet(frame)).toHaveCount(0);
  await frame.getByRole("list", { name: "Needs you" }).getByRole("button").first().click();
  const reply = frame.getByRole("main", { name: "Card" }).getByRole("textbox", { name: /^Reply on/ });
  await reply.click();
  await expect(said(frame)).toHaveText("Not sent");
  await expect(reply).toBeFocused(); // no word meant for the card goes into the message
  await said(frame).click();
  await expect(sheet(frame).getByRole("alert")).toHaveText("Refused: sign in first.");
  await expect(box(frame)).toHaveValue(TEXT);
  await expect(desk(frame, "Docs desk")).not.toBeChecked();
  await change(page, { messageRefused: "" });
  await send(frame, "2 desks").click();
  await expect(said(frame)).toHaveText("Sent to 2 desks");
  await expect(more(frame)).toBeFocused();
  const [a, b] = await sent(page);
  expect(b.by).not.toBe(a.by); // answered, so it is another try
  expect(b.desks).toEqual(a.desks);
});

test("with no answer nothing changes, the next try is the same message to the same desks, and a late answer counts", async ({ page }) => {
  test.setTimeout(60_000);
  const { frame } = await open(page, { ...DESKTOP, ...DESKS, desks: { mute: true } });
  await start(frame);
  await box(frame).fill(TEXT);
  await desk(frame, "Docs desk").uncheck();
  await send(frame, "2 desks").click();
  await expect(sheet(frame).getByRole("alert")).toContainText("The desks have not answered yet", { timeout: 25_000 });
  await expect(box(frame)).not.toBeEditable(); // other words would go out beside these
  await expect(desk(frame, "Docs desk")).toBeDisabled();
  await sheet(frame).getByRole("button", { name: "Close" }).click();
  await expect(said(frame)).toHaveText("No answer yet");
  await expect(more(frame)).toBeFocused();
  await said(frame).click();
  await expect(desk(frame, "Docs desk")).not.toBeChecked();
  await send(frame, "2 desks").click();
  await expect.poll(async () => (await sent(page)).length).toBe(2);
  const [a, b] = await sent(page);
  expect(b).toEqual(a);
  await change(page, { named: { [a.by as string]: "" } });
  await expect(sheet(frame)).toHaveCount(0, { timeout: 10_000 });
  await expect(said(frame)).toHaveText("Sent to 2 desks");
});

test("Ctrl+Enter in the open sheet never answers the card beside it", async ({ page }) => {
  const { frame } = await open(page, { ...DESKTOP, ...DESKS, desks: { messageRefused: "Refused: sign in first.", messageLate: 1500 } });
  await frame.getByRole("list", { name: "Needs you" }).getByRole("button", { name: /Add --dry-run/ }).click();
  await expect(frame.locator('main [data-primary="true"]')).toBeVisible();
  await start(frame);
  await box(frame).fill(TEXT);
  await desk(frame, "Docs desk").uncheck(); // the focus is on a tick, which the send turns off
  await page.keyboard.press("Control+Enter");
  await page.keyboard.press("Control+Enter");
  await expect(sheet(frame).getByRole("alert")).toHaveText("Refused: sign in first.");
  await sheet(frame).getByText("A desk answers with a card only").click();
  await page.keyboard.press("Control+Enter"); // from its words, after the refusal
  await expect.poll(async () => (await sent(page)).length).toBe(2);
  await page.keyboard.press("Control+Enter");
  await expect(sheet(frame).getByRole("alert")).toBeVisible();
  expect((await sentActions(page)).filter((a) => a.method === "answer")).toEqual([]);
  expect((await sent(page)).length).toBe(2);
  // given up: the next message starts with every desk
  await box(frame).fill("");
  await page.keyboard.press("Escape");
  await expect(said(frame)).toHaveCount(0);
  await start(frame);
  await expect(send(frame, "3 desks")).toBeVisible();
});

test("a message can be dictated: it goes out once the words are final, and Escape ends only the recording", async ({ page }) => {
  const { frame, errors } = await open(page, { ...DESKTOP, ...DESKS, extra: { speech: {} } });
  const heard = (state: string, text: string) =>
    page.evaluate(([s, t]) => (window as unknown as { __heard: (...a: unknown[]) => void }).__heard(s, t, {}), [state, text] as const);
  const stop = page.getByRole("button", { name: "Stop dictating" });
  await start(frame);
  await box(frame).fill("Away.");
  await sheet(frame).getByRole("button", { name: "Dictate" }).click();
  await expect(stop).toBeVisible();
  await heard("recording", "back sunday");
  await expect(box(frame)).toHaveValue("Away. back sunday");
  await expect(send(frame, "3 desks")).toBeDisabled();
  await page.keyboard.press("Control+Enter"); // not while words are to come
  await page.keyboard.press("Escape");
  await expect(box(frame)).toHaveValue("Away.");
  await sheet(frame).getByRole("button", { name: "Dictate" }).click();
  await expect(stop).toBeVisible();
  await heard("done", "Back Monday.");
  await expect(box(frame)).toBeFocused();
  await page.keyboard.press("Control+Enter");
  await expect.poll(async () => (await sent(page)).map((a) => a.text)).toEqual(["Away. Back Monday."]);
  expect(errors).toEqual([]);
});

for (const size of SIZES)
  test(`${size.name}: a message spoken for some desks waits when another one is on before the last words`, async ({ page }) => {
    const { frame, errors } = await open(page, { ...size, ...DESKS, extra: { speech: {} } });
    const heard = (state: string, text: string) =>
      page.evaluate(([s, t]) => (window as unknown as { __heard: (...a: unknown[]) => void }).__heard(s, t, {}), [state, text] as const);
    const go = (l: Locator) => (size.touch ? tap(page, l) : l.press("Enter"));
    const say = async (words: string, meanwhile?: () => Promise<void>) => {
      const arrow = page.getByRole("button", { name: "Stop and send" });
      await go(sheet(frame).getByRole("button", { name: "Dictate" }));
      await expect(arrow).toBeVisible();
      await heard("recording", words);
      await go(arrow);
      await meanwhile?.();
      await heard("done", words);
    };
    await go(more(frame));
    await go(frame.getByRole("menuitem", { name: "Message all desks" }));
    await say("Away.", async () => {
      await change(page, { on: ["build", "review", "docs", "releases"] });
      await expect(desk(frame, "Release desk")).toBeChecked();
    });
    await expect(box(frame)).toHaveValue("Away.");
    await expect(send(frame, "4 desks")).toBeEnabled();
    expect(await sent(page)).toEqual([]);
    await say("Back Monday.");
    await expect.poll(async () => (await sent(page)).map((a) => [a.text, (a.desks as string[]).length])).toEqual([["Away. Back Monday.", 4]]);
    expect(errors).toEqual([]);
  });

test("what is typed stays while the sheet is closed, a desk turned off meanwhile is not sent to, and a read-only page has no sheet", async ({ page }) => {
  const { frame } = await open(page, { ...DESKTOP, ...DESKS });
  await start(frame);
  await box(frame).fill("Half a message");
  await frame.getByRole("list", { name: "Needs you" }).click({ position: { x: 2, y: 2 } }); // beside the sheet
  await expect(sheet(frame)).toHaveCount(0);
  await start(frame);
  await expect(box(frame)).toHaveValue("Half a message");
  await change(page, { on: ["review", "docs"] });
  await expect(desk(frame, "Build desk")).toBeDisabled();
  await send(frame, "2 desks").click();
  await expect(sheet(frame)).toHaveCount(0);
  expect((await sent(page))[0].desks).toEqual(["review", "docs"]);
  const other = await open(await page.context().newPage(), { ...DESKTOP, ...DESKS, readOnly: true });
  await expect(more(other.frame)).toBeDisabled();
});

const FOLDS = [
  ["a phone is folded", { width: 951, height: 620, touch: true }, { width: 466, height: 678 }],
  ["a phone is unfolded", { width: 466, height: 678, touch: true }, { width: 951, height: 620 }],
  ["a window is made narrow", { width: 1280, height: 844 }, { width: 600, height: 844 }],
  ["a window is made wide", { width: 600, height: 844 }, { width: 1280, height: 844 }],
] as const;
for (const [what, from, to] of FOLDS)
  for (const calm of [true, false])
    test(`${what} while a message is written, ${calm ? "with no card waiting" : "with cards waiting"}: its text and ticks stay in sight`, async ({ page }) => {
      const { frame, errors } = await open(page, { ...DESKS, ...from, ...(calm ? { payload: "quiet" as const, extra: { review: { payload: { v: 1, items: [] }, full: {} } } } : {}) });
      await start(frame);
      if ("touch" in from) {
        await tap(page, box(frame));
        const keys = frame.locator("[data-sheet]").getByRole("dialog");
        await keys.getByRole("textbox").fill(TEXT);
        await keys.getByRole("button", { name: "Done" }).click();
      } else await box(frame).fill(TEXT);
      await desk(frame, "Review desk").uncheck();
      await page.setViewportSize(to);
      await pageFrame(page).waitForFunction((w) => innerWidth === w, to.width);
      await pageFrame(page).evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
      await expect(box(frame)).toHaveValue(TEXT);
      await expect(desk(frame, "Review desk")).not.toBeChecked();
      await inside(page, frame);
      await shot(page, `message-fold-${from.width}-${calm ? "calm" : "cards"}`);
      await send(frame, "2 desks").click();
      await expect.poll(async () => (await sent(page)).map((x) => x.text)).toEqual([TEXT]);
      await expect(sheet(frame)).toHaveCount(0);
      expect(errors).toEqual([]);
    });
