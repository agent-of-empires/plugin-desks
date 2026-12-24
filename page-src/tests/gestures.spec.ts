// aoe's script in the page: it forwards touches, so that a swipe opens aoe's session drawer, and aoe's own shortcuts.
import { expect, test, type CDPSession, type Locator, type Page } from "@playwright/test";
import { FULL, payloadFor } from "../harness/fixtures";
import { card, deskPage, deskTabs, loaded, open, pageFrame, THEMES } from "./harness";

const PHONE = { width: 390, height: 844 };
const rgb = (hex: string) => `rgb(${[1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16)).join(", ")})`;
type Hint = { method: string; phase?: string; x?: number; roomLeft?: boolean; roomRight?: boolean; key?: string; keyboard?: boolean };
const hints = (page: Page, method: string) =>
  page.evaluate((m) => (window as unknown as { __hints: Hint[] }).__hints.filter((h) => h.method === m), method);

/** One finger across the middle of `on`, or from there where `on` is narrower, `by` px sideways, `then` to other places from
 *  its start. Returns the touches the page sent of it. */
async function swipe(page: Page, on: Locator, by: number, ...then: number[]) {
  await page.evaluate(() => ((window as unknown as { __hints: Hint[] }).__hints.length = 0));
  const box = (await on.boundingBox())!;
  const x = box.x + box.width / 2 - (box.width > Math.abs(by) ? by / 2 : 0), y = box.y + box.height / 2;
  const cdp: CDPSession = await page.context().newCDPSession(page);
  const touch = (type: "touchStart" | "touchMove" | "touchEnd", at?: number) =>
    cdp.send("Input.dispatchTouchEvent", { type, touchPoints: at === undefined ? [] : [{ x: at, y }] });
  await touch("touchStart", x);
  for (let i = 1; i <= 5; i++) await touch("touchMove", x + (by * i) / 5);
  for (const to of then) await touch("touchMove", x + to);
  await touch("touchEnd");
  // a later hint on the same channel: what the swipe had to say is there by then
  await pageFrame(page).evaluate(() => {
    document.body.tabIndex = -1;
    document.body.focus();
    document.body.blur();
  });
  await expect.poll(async () => (await hints(page, "input.focus")).length).toBeGreaterThan(0);
  return hints(page, "input.touch");
}

/** A card whose body has code and a table wider than a phone. */
const WIDE_BODY = [
  "Before the code.",
  "",
  "```",
  "x".repeat(200),
  "```",
  "",
  "| " + Array.from({ length: 9 }, (_, i) => `Column ${i}`).join(" | ") + " |",
  "|" + "---|".repeat(9),
  "| " + Array.from({ length: 9 }, () => "some words here").join(" | ") + " |",
].join("\n");

const onTab = (page: Page, name: RegExp) => expect(deskTabs(page).getByRole("tab", { selected: true })).toHaveAccessibleName(name);
const LEFT = -220, RIGHT = 220;

for (const one of [false, true])
  test(`phone: a swipe to the right on ${one ? "the only desk" : "All"} goes to aoe`, async ({ page }) => {
    const { frame, errors } = await open(page, { ...PHONE, ...(one ? { meta: [{ id: "build", title: "Build desk", icon: "hammer" }], on: ["build"] } : { desk: null }) });
    const sent = await swipe(page, frame.locator("[data-key]").nth(2), RIGHT);
    expect(sent[0]).toMatchObject({ phase: "start", roomLeft: false, roomRight: false });
    expect(sent.at(-1)!.phase).toBe("end");
    expect(sent.at(-1)!.x! - sent[0].x!).toBeGreaterThan(150);
    expect(errors).toEqual([]);
  });

test("phone: a swipe goes from All through the desks and back, and aoe opens nothing", async ({ page }) => {
  const { frame, errors } = await open(page, { ...PHONE, desk: null });
  const row = frame.locator("[data-key]").first();
  // aoe hears of the finger, but not that it goes to the left
  expect((await swipe(page, row, LEFT)).map((h) => h.phase)).not.toContain("move");
  await onTab(page, /^Build desk/);
  expect(await swipe(page, row, LEFT)).toEqual([]);
  await onTab(page, /^Review desk/);
  expect(await swipe(page, row, LEFT)).toEqual([]);
  await onTab(page, /^Review desk/); // the last one
  expect(await swipe(page, row, RIGHT)).toEqual([]);
  await onTab(page, /^Build desk/);
  expect(await swipe(page, row, RIGHT)).toEqual([]);
  await onTab(page, /^All desks/);
  expect(errors).toEqual([]);
});

test("phone: from an open card a swipe goes on to the next desk, and what was typed there stays", async ({ page }) => {
  const { frame, errors } = await open(page, { ...PHONE, link: "w1" });
  const main = await loaded(frame);
  await main.locator('[data-option="Other"] label input').first().check();
  const answer = main.getByPlaceholder("Your own answer").first();
  await answer.fill("half a thought");
  const title = main.getByRole("heading", { level: 3 });
  await swipe(page, title, LEFT);
  await onTab(page, /^Review desk/);
  await expect(main).toBeHidden(); // the list, as from the desk's icon
  await swipe(page, frame.locator("[data-key]").first(), RIGHT);
  await onTab(page, /^Build desk/);
  await frame.locator('nav [data-key="w1"]').click();
  await expect(answer).toHaveValue("half a thought");
  expect(errors).toEqual([]);
});

test("phone: a finger that goes left on All and back opens the desk only", async ({ page }) => {
  const { frame } = await open(page, { ...PHONE, desk: null });
  // the strip over the desk stays when the desk changes, so it goes on hearing of the finger
  const sent = await swipe(page, frame.locator("#root > div > div").first(), -120, 60, 120);
  expect(sent.map((h) => h.phase)).not.toContain("move");
  await onTab(page, /^Build desk/);
});

test("phone: on Manage desks a swipe is aoe's, and what is picked there stays", async ({ page }) => {
  const { frame } = await open(page, { ...PHONE, desk: "manage" });
  const main = frame.getByRole("main", { name: "Manage desks" });
  expect((await swipe(page, main, LEFT)).map((h) => h.phase)).toContain("move");
  await expect(main).toBeVisible();
});

test("phone: on the desk's own page a swipe goes to the next desk; an open sheet stays, with what is typed", async ({ page }) => {
  const { frame } = await open(page, { ...PHONE, touch: true });
  const desk = await deskPage(frame);
  await desk.getByRole("button", { name: /^Name/ }).click();
  const sheet = frame.locator("[data-sheet]").getByRole("dialog");
  await sheet.getByRole("textbox").fill("Half a na");
  expect(await swipe(page, sheet, LEFT)).toEqual([]);
  await expect(sheet.getByRole("textbox")).toHaveValue("Half a na");
  await onTab(page, /^Build desk/);
  await sheet.getByRole("button", { name: "Cancel" }).click();
  expect(await swipe(page, desk, LEFT)).toEqual([]);
  await onTab(page, /^Review desk/);
  // and back: the desk's cards, as a tap on its tab
  await swipe(page, frame.getByRole("navigation", { name: "Cards" }), -LEFT);
  await onTab(page, /^Build desk/);
  await expect(desk).toHaveCount(0);
});

test("phone: an open Ask box stays under a swipe", async ({ page }) => {
  const { frame } = await open(page, { ...PHONE, touch: true });
  await frame.getByRole("button", { name: "Ask the Build orchestrator" }).click();
  const box = frame.locator("[data-sheet]").getByRole("textbox");
  await box.fill("What waits?");
  expect(await swipe(page, frame.locator("[data-sheet]").getByRole("dialog"), LEFT)).toEqual([]);
  await expect(box).toHaveValue("What waits?");
  await onTab(page, /^Build desk/);
});

test("phone: code or a table that can still move scrolls, and the desk stays", async ({ page }) => {
  const full = structuredClone(FULL);
  full.w1.card!.body = WIDE_BODY;
  const { frame } = await open(page, { ...PHONE, link: "w1", data: { payload: payloadFor("desk"), full } });
  const main = await loaded(frame);
  for (const what of [".draft-md pre", ".draft-md .md-table"]) {
    const box = main.locator(what).first();
    await box.scrollIntoViewIfNeeded();
    expect(await swipe(page, box, -150), what).toEqual([]);
    await expect.poll(() => box.evaluate((e) => e.scrollLeft), what).toBeGreaterThan(50);
    await swipe(page, box, 150);
    await expect(main).toBeVisible();
    await onTab(page, /^Build desk/);
  }
});

for (const width of [740, 1024])
  test(`a touch screen ${width} px wide: a card opened on All swipes to aoe, and its code and table scroll`, async ({ page }) => {
    const full = structuredClone(FULL);
    full.w1.card!.body = WIDE_BODY;
    const { frame, errors } = await open(page, { width, height: 900, touch: true, desk: null, data: { payload: payloadFor("desk"), full } });
    const waits = frame.getByRole("navigation", { name: "What waits" });
    expect((await swipe(page, waits, 200))[0]).toMatchObject({ phase: "start", roomLeft: false, roomRight: false });
    await frame.locator('[data-key="build:w1"]').click();
    const main = await loaded(frame);
    const color = (e: Element) => getComputedStyle(e).backgroundColor;
    expect(await main.evaluate(color)).toBe(rgb(THEMES.dark.cssVars["--color-surface-900"]));
    expect((await swipe(page, main.getByRole("heading", { level: 3 }), 200))[0]).toMatchObject({ phase: "start", roomLeft: false, roomRight: false });
    for (const what of [".draft-md pre", ".draft-md .md-table"]) {
      const wide = main.locator(what).first();
      await wide.scrollIntoViewIfNeeded();
      expect((await swipe(page, wide, -150))[0], what).toMatchObject({ phase: "start", roomLeft: true, roomRight: false });
      await expect.poll(() => wide.evaluate((e) => e.scrollLeft), what).toBeGreaterThan(50);
      expect((await swipe(page, wide, 60))[0], what).toMatchObject({ phase: "start", roomRight: true });
    }
    expect(errors).toEqual([]);
  });

test("phone: the picture viewer keeps its swipes", async ({ page }) => {
  const { frame } = await open(page, { ...PHONE, link: "w3" });
  const main = await loaded(frame);
  await main.getByRole("button", { name: /: view full size$/ }).first().click();
  const viewer = frame.locator("[data-media-full]");
  await expect(viewer).toBeVisible();
  expect(await swipe(page, viewer, 120)).toEqual([]);
});

test("a finger on the handle between list and card drags it, and opens no drawer", async ({ page }) => {
  const { frame } = await open(page, { width: 740, height: 900, touch: true, link: "w1" });
  await loaded(frame);
  const handle = frame.locator("[data-list-handle]");
  const was = (await handle.boundingBox())!.x;
  expect(await swipe(page, handle, 60)).toEqual([]);
  await expect.poll(async () => (await handle.boundingBox())!.x).toBeGreaterThan(was + 20);
});

test("aoe gets its shortcuts, and no key the page or a text field takes", async ({ page }) => {
  const { frame } = await open(page, { link: "w1" });
  const main = await loaded(frame);
  const keys = async () => (await hints(page, "input.key")).map((h) => h.key);
  const box = main.getByRole("textbox").last();
  await box.click();
  await expect.poll(async () => (await hints(page, "input.focus")).at(-1)?.keyboard).toBe(true);
  await page.keyboard.type("nas?D [");
  await expect(box).toHaveValue("nas?D [");
  // the ask box beside the desk's status closes on Escape by itself
  await frame.getByRole("button", { name: "Ask the Build orchestrator" }).click();
  await page.keyboard.press("Escape");
  await expect(frame.getByRole("dialog", { name: "Ask the Build orchestrator" })).toBeHidden();
  const title = main.getByRole("heading", { level: 3 });
  const first = await title.textContent();
  await page.keyboard.press("ArrowDown");
  await expect(title).not.toHaveText(first!);
  await page.keyboard.press("ArrowUp");
  await expect(title).toHaveText(first!);
  await page.keyboard.press("Control+k");
  await page.keyboard.press("Escape");
  await expect.poll(keys).toEqual(["k", "Escape"]);
});

test("the picture viewer's keys stay in the page", async ({ page }) => {
  const { frame } = await open(page, { link: "w3" });
  await (await loaded(frame)).getByRole("button", { name: /: view full size$/ }).first().click();
  await expect(frame.locator("[data-media-full]")).toBeVisible();
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("Escape");
  await expect(frame.locator("[data-media-full]")).toBeHidden();
  await page.keyboard.press("Escape"); // this one is aoe's
  await expect.poll(async () => (await hints(page, "input.key")).map((h) => h.key)).toEqual(["Escape"]);
});

test("an aoe without the script: the page works, and sends none of it", async ({ page }) => {
  const { frame, errors } = await open(page, { ...PHONE, oldAoe: true });
  await frame.locator('nav [data-key="w3"]').click();
  await loaded(frame);
  await page.keyboard.press("Escape");
  await card(frame).getByRole("button", { name: "Back to the cards" }).click();
  await expect(frame.getByRole("navigation", { name: "Cards" })).toBeVisible();
  expect(await page.evaluate(() => (window as unknown as { __hints: Hint[] }).__hints)).toEqual([]);
  // the policy blocks the tag the server left
  expect(errors.filter((e) => !e.includes("plugin-page-bridge.js"))).toEqual([]);
});

for (const [name, size, surface] of [
  ["a phone", { ...PHONE, touch: true }, "900"],
  ["a touch screen as wide as aoe's phone layout goes", { width: 767, height: 1000, touch: true }, "900"],
  ["a tablet", { width: 768, height: 1024, touch: true }, "950"],
  ["a phone on its side", { width: 844, height: 390, touch: true }, "950"],
  ["a narrow frame with a mouse", { width: 500, height: 844, touch: false }, "950"],
  ["a desktop", { width: 1440, height: 900, touch: false }, "950"],
] as const)
  for (const theme of ["dark", "light"] as const)
    test(`${name}, ${theme}: the page is surface-${surface}, as aoe is around it`, async ({ page }) => {
      await open(page, { ...size, theme });
      const want = rgb(THEMES[theme].cssVars[`--color-surface-${surface}`]);
      const got = await pageFrame(page).evaluate(() =>
        [document.body, document.querySelector("#root > div")!].map((e) => getComputedStyle(e).backgroundColor));
      expect(got).toEqual([want, want]);
    });
