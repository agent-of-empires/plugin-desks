// aoe's split pane beside the desk: it holds the orchestrator and nothing else; a work
// session gets a browser tab; and the narrow frame a split leaves on a desktop stacks the list
// above the card. harness/host.html stands in for aoe's split.
import { expect, test, type FrameLocator, type Page } from "@playwright/test";
import { FULL } from "../harness/fixtures";
import { actions, card, DESK_META, deskTabs, loaded, open, opened, pageFrame, toSession } from "./harness";

const ORCH = "orch-2";
const nav = (f: FrameLocator) => f.getByRole("navigation", { name: "Cards" });
const pane = (page: Page) => page.getByRole("region", { name: "Session pane" }).locator("b");
const ask = (f: FrameLocator, desk = "Build") => f.getByRole("button", { name: `Ask the ${desk} orchestrator` });
const row = (f: FrameLocator, key: string) => nav(f).locator(`[data-key="${key}"]`);

/** The worker's next push, with the desk's orchestrator session replaced. */
const replaceOrch = (page: Page, session: string | null) =>
  page.evaluate((id) => {
    const p = (window as unknown as { __HARNESS: { payload: { orch: object; ctx: { rev: number } } } }).__HARNESS.payload;
    p.orch = { ...p.orch, session: id };
    p.ctx.rev += 1;
  }, session);

// toggle: an aoe that still has its Split view button, turned on
for (const [side, toggle] of [["below", false], ["beside", false], ["below", true]] as const) {
  test(`${side}${toggle ? ", older aoe" : ""}: the ask box puts the orchestrator in the pane; picking cards never changes it`, async ({ page }) => {
    const { frame, errors } = await open(page, { link: "w1", height: 1000, extra: { split: { on: true, side, toggle } } });
    await loaded(frame);
    if (toggle) await expect(pane(page)).toHaveText("No session selected");
    else await expect(pane(page)).toBeHidden();
    await ask(frame).click();
    await toSession(frame).click();
    await expect(pane(page)).toHaveText(ORCH);
    await expect(toSession(frame)).toHaveCount(0);
    await frame.locator("[data-ask-desk]").getByRole("button", { name: "Cancel" }).click();
    for (const k of ["w2", "w3", "w1"]) await row(frame, k).click();
    await (await loaded(frame)).getByRole("button", { name: "Open session" }).click();
    await expect.poll(() => opened(page, true)).toEqual(["sess-w1"]);
    await expect(pane(page)).toHaveText(ORCH);
    expect(await opened(page)).toEqual([ORCH]);
    expect(errors).toEqual([]);
  });
}

test("the pane follows a new orchestrator, and stays closed once the maintainer closes it", async ({ page }) => {
  const { frame } = await open(page, { link: "w1", height: 1000, extra: { split: { on: true, side: "below" } } });
  await loaded(frame);
  await ask(frame).click();
  await toSession(frame).click();
  await expect(pane(page)).toHaveText(ORCH);
  await replaceOrch(page, null);
  await page.waitForTimeout(3500); // past a poll with no orchestrator
  await replaceOrch(page, "orch-3");
  await expect(pane(page)).toHaveText("orch-3", { timeout: 10_000 });
  await page.evaluate(() => (window as unknown as { __select: (id: null) => void }).__select(null));
  await expect(toSession(frame)).toBeVisible();
  await replaceOrch(page, "orch-4");
  await page.waitForTimeout(3500); // past a poll
  await expect(pane(page)).toBeHidden();
  expect(await opened(page)).toEqual([ORCH, "orch-3"]);
});

test("no split here: nothing opens by itself, and a work session still gets a tab", async ({ page }) => {
  const { frame } = await open(page, { link: "w1", extra: { split: { on: false } } });
  const main = await loaded(frame);
  await main.getByRole("button", { name: "Open session" }).click();
  await expect.poll(() => opened(page, true)).toEqual(["sess-w1"]);
  expect(await opened(page)).toEqual([]);
  await expect(ask(frame)).toBeVisible();
});

for (const width of [500, 600, 700])
  test(`${width}px with a mouse: the list above the card`, async ({ page }) => {
    const { frame, errors } = await open(page, { width, height: 844, link: "w1" });
    const main = await loaded(frame);
    const n = (await nav(frame).boundingBox())!;
    const c = (await main.boundingBox())!;
    expect(n.y + n.height).toBeLessThanOrEqual(c.y);
    expect(n.height).toBeLessThanOrEqual(844 / 3);
    expect(c.height).toBeGreaterThan(844 / 2);
    await expect(row(frame, "w1")).toBeInViewport();
    await expect(deskTabs(page).getByRole("tab", { name: "Build desk, 5 need you" })).toBeVisible();
    await expect(frame.getByRole("separator", { name: "Resize the card list" })).toBeHidden();
    await expect(main.locator("[data-card-bar]")).toBeHidden();
    // a desktop's button sizes
    for (const b of [main.getByRole("button", { name: "Submit" }), frame.getByRole("button", { name: /^Desk status/ })])
      expect((await b.boundingBox())!.height).toBeLessThanOrEqual(32);
    const w = await pageFrame(page).evaluate(() => document.scrollingElement!.scrollWidth);
    expect(w).toBeLessThanOrEqual(width);
    const inner = await main.locator(".scroll-box").evaluate((e) => [e.scrollWidth, e.clientWidth]);
    expect(inner[0]).toBeLessThanOrEqual(inner[1]);
    // the keyboard, as on a wide desktop; the list follows the card
    await row(frame, "w1").click();
    for (let i = 0; i < 5; i++) await page.keyboard.press("ArrowDown");
    const at = nav(frame).locator("[aria-current]");
    await expect(at).not.toHaveAttribute("data-key", "w1");
    await expect(at).toBeInViewport();
    await page.keyboard.press("[");
    await expect(nav(frame)).toBeHidden();
    const rail = (await frame.locator("[data-list-rail]").boundingBox())!;
    expect(rail.height).toBeLessThanOrEqual(40);
    expect(rail.width).toBeGreaterThan(width - 30);
    await frame.getByRole("button", { name: "Show the card list" }).click();
    await expect(nav(frame)).toBeVisible();
    expect(errors).toEqual([]);
  });

test("crossing 720px keeps the card, the reply and the list's width", async ({ page }) => {
  const { frame } = await open(page, { width: 900, height: 844, link: "w2" });
  const main = await loaded(frame);
  const reply = main.getByRole("textbox", { name: /Reply on/ });
  await reply.fill("Keep the old flag too.");
  const before = (await nav(frame).boundingBox())!.width;
  for (const width of [719, 560, 720, 900]) {
    await page.setViewportSize({ width, height: 844 });
    await expect(nav(frame)).toBeVisible();
    await expect(main.getByRole("heading", { level: 3 })).toContainText(FULL.w2.title!);
    await expect(reply).toHaveValue("Keep the old flag too.");
    await expect(row(frame, "w2")).toBeInViewport();
    const [n, c] = [(await nav(frame).boundingBox())!, (await card(frame).boundingBox())!];
    if (width < 720) expect(n.y + n.height).toBeLessThanOrEqual(c.y);
    else expect(n.x + n.width).toBeLessThanOrEqual(c.x);
  }
  expect((await nav(frame).boundingBox())!.width).toBe(before);
  expect(await actions(page, "layout.set")).toEqual([]);
});

for (const [name, width, side] of [["beside, wide", 1760, "beside"], ["stacked", 1240, "beside"], ["below", 1440, "below"]] as const) {
  test(`${name}: This card or Anything else stays in view over the scrolled card, and resets on another card`, async ({ page }) => {
    const { frame, errors } = await open(page, { link: "w1", width, height: 1000, extra: { split: { on: true, side, width: 640, session: ORCH } } });
    const main = await loaded(frame);
    const about = main.getByRole("radiogroup", { name: "To the orchestrator, “this” is" });
    await main.getByRole("region", { name: "Updates" }).scrollIntoViewIfNeeded();
    await expect(about).toBeInViewport({ ratio: 1 });
    // one row
    expect((await about.boundingBox())!.height).toBeLessThan(44);
    await about.getByText("Anything else").click();
    await expect.poll(async () => (await actions(page, "focus")).at(-1)).toEqual({ key: "w1", aside: true });
    if (name === "stacked") await frame.locator("[data-list-line]").getByRole("button", { name: "Next card" }).click();
    else await row(frame, "w2").click();
    await expect(about.getByRole("radio", { name: "This card" })).toBeChecked();
    await expect.poll(async () => (await actions(page, "focus")).at(-1)).toEqual({ key: "w2" });
    // the keyboard moves the switch, not the list
    await about.getByRole("radio", { name: "This card" }).focus();
    await page.keyboard.press("ArrowRight");
    await expect.poll(async () => (await actions(page, "focus")).at(-1)).toEqual({ key: "w2", aside: true });
    expect(errors).toEqual([]);
  });
}

test("another desk's tab leaves the pane as it is, with a way to show its own orchestrator", async ({ page }) => {
  const { frame } = await open(page, { link: "w1", height: 1000, extra: { split: { on: true, side: "below", session: ORCH } } });
  await loaded(frame);
  await expect(pane(page)).toHaveText(ORCH);
  await page.evaluate(() => Object.assign((window as unknown as { __HARNESS: { review: { payload: { orch: object } } } }).__HARNESS.review.payload.orch, { session: "orch-r" }));
  await page.waitForTimeout(3300); // past a poll
  await deskTabs(page).getByRole("tab", { name: /^Review desk/ }).click();
  await ask(frame, "Review").click();
  const show = toSession(frame);
  await expect(show).toBeVisible();
  await expect(pane(page)).toHaveText(ORCH);
  await show.click();
  await expect(pane(page)).toHaveText("orch-r");
  await expect(show).toHaveCount(0);
});

test("Home tells the worker no card is open", async ({ page }) => {
  const { frame } = await open(page, { link: "w2", meta: DESK_META.slice(0, 1), on: ["build"] });
  await loaded(frame);
  await row(frame, "home").click();
  await expect.poll(async () => (await actions(page, "focus")).at(-1)).toEqual({ key: null });
});

test("beside a session: the keyboard goes on from the list to its line and back, and the list's edge has its width after it", async ({ page }) => {
  const select = (id: string | null) => page.evaluate((x) => (window as unknown as { __select: (id: string | null) => void }).__select(x), id);
  const { frame, errors } = await open(page, { link: "w1", width: 1240, height: 900, extra: { split: { on: true, side: "beside", width: 640, session: ORCH } } });
  await loaded(frame);
  const all = frame.getByRole("button", { name: "All cards" });
  await all.focus();
  await page.keyboard.press("Enter");
  await expect(row(frame, "w1")).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(row(frame, "w2")).toBeFocused();
  // a push draws the list again meanwhile
  await page.evaluate(() => {
    const p = (window as unknown as { __HARNESS: { payload: { items: { key: string; title: string }[]; ctx: { rev: number } } } }).__HARNESS.payload;
    p.items.find((i) => i.key === "w2")!.title = "Renamed meanwhile";
    p.ctx.rev += 1;
  });
  await expect(row(frame, "w2")).toContainText("Renamed meanwhile");
  await page.keyboard.press("Enter");
  await expect(all).toBeFocused();
  await select(null);
  await expect(nav(frame)).toBeVisible();
  const width = Math.round((await nav(frame).boundingBox())!.width);
  expect(width).toBeGreaterThan(224);
  await expect(frame.getByRole("separator", { name: "Resize the card list" })).toHaveAttribute("aria-valuenow", String(width));
  expect(errors).toEqual([]);
});
