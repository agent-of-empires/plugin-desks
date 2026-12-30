// The order of the desks: dragged on All with a mouse or a finger. SCREENSHOTS=1 writes pictures to ../screenshots.
import { mkdirSync } from "node:fs";
import { expect, test, type FrameLocator, type Locator, type Page } from "@playwright/test";
import { reviewPayload } from "../harness/fixtures";
import { actions, DESK_META, deskTabs, open, SHOTS, tap } from "./harness";

const META = [...DESK_META, { id: "releases", title: "Release desk", icon: "rocket" }];
const desks = (more = {}) => ({ meta: META.map((m) => ({ ...m })), on: META.map((m) => m.id), desks: more });
const shot = async (page: Page, name: string) => {
  if (!process.env.SCREENSHOTS) return;
  mkdirSync(SHOTS, { recursive: true });
  await page.waitForTimeout(300);
  await page.screenshot({ path: `${SHOTS}/${name}.png` });
};
const line = (f: FrameLocator, id: string) => f.getByRole("list", { name: "Desks" }).locator(`button[data-desk="${id}"]`);
const order = (f: FrameLocator) => f.getByRole("list", { name: "Desks" }).locator("[data-box]").evaluateAll((all) => all.map((x) => (x as HTMLElement).dataset.box));
const middle = async (x: Locator) => {
  const b = (await x.boundingBox())!;
  return { x: b.x + b.width / 2, y: b.y + b.height / 2 };
};
/** The mouse, still down on the other desk's place. */
const drag = async (page: Page, x: Locator, onto: Locator) => {
  await expect(x).toBeInViewport({ ratio: 1 });
  const [from, to] = [await middle(x), await middle(onto)];
  await page.mouse.move(from.x, from.y);
  await page.mouse.down();
  await page.mouse.move(from.x, from.y - 20, { steps: 4 });
  await page.mouse.move(to.x, to.y, { steps: 12 });
};
/** One finger, on the page's own frame too. */
const finger = async (page: Page) => {
  const cdp = await page.context().newCDPSession(page);
  return (type: "touchStart" | "touchMove" | "touchEnd", at?: { x: number; y: number }) => cdp.send("Input.dispatchTouchEvent", { type, touchPoints: at ? [at] : [] });
};
/** Nothing waits on any desk. */
const CALM = { payload: "quiet" as const, extra: { review: { payload: { ...reviewPayload(), items: [] }, full: {} } } };
const MOVED = ["releases", "build", "review"];

for (const waits of [false, true])
test(`desktop, ${waits ? "beside a card" : "nothing waits"}: a desk dragged by its line has its new place at once, on the tabs too, and does not open`, async ({ page }) => {
  const { frame, errors } = await open(page, { width: 1440, height: 1300, desk: null, ...(waits ? {} : CALM), ...desks({ moveLate: 1500 }) });
  await drag(page, line(frame, "releases"), line(frame, "build"));
  await shot(page, `sort-all-${waits ? "card-" : ""}1440`);
  await page.mouse.up();
  await expect.poll(() => order(frame)).toEqual(MOVED);
  await expect(deskTabs(page).getByRole("tab").nth(1)).toContainText("Release desk");
  expect(await actions(page, "desk.move", "releases")).toEqual([{ to: "build", after: false, by: expect.any(String) }]);
  await page.waitForTimeout(2500); // the worker's own order takes over
  expect(await order(frame)).toEqual(MOVED);
  await expect(line(frame, "releases")).toBeVisible();
  expect(errors).toEqual([]);
});

test("phone: a finger that rests moves the desk also when it drifts, one that moves at once scrolls or swipes, a tap opens it", async ({ page }) => {
  const { frame } = await open(page, { width: 390, height: 844, touch: true, desk: null, ...desks() });
  const touch = await finger(page);
  await line(frame, "releases").scrollIntoViewIfNeeded();
  const [from, to] = [await middle(line(frame, "releases")), await middle(line(frame, "review"))];
  const go = async (drift = 0) => {
    for (let i = 1; i <= 12; i++) await touch("touchMove", { x: from.x + (drift * i) / 12, y: from.y + ((to.y - from.y) * i) / 12 });
  };
  const lifted = frame.locator("[data-lifted]");
  await touch("touchStart", from);
  await go();
  await touch("touchEnd");
  expect(await order(frame)).toEqual(["build", "review", "releases"]);
  const at = { ...from, y: (await middle(line(frame, "releases"))).y };
  const by = at.y - from.y;
  from.y += by;
  to.y += by;
  // a swipe to the left that stops short lifts nothing
  await touch("touchStart", from);
  await touch("touchMove", { x: from.x - 30, y: from.y });
  await page.waitForTimeout(250);
  await expect(lifted).toHaveCount(0);
  await touch("touchEnd");
  for (const drift of [0, -60, 60]) {
    await page.evaluate(() => ((window as unknown as { __hints: unknown[] }).__hints.length = 0));
    await touch("touchStart", from);
    await page.waitForTimeout(250);
    await go(drift);
    await expect(lifted).toHaveCount(1);
    if (!drift) await shot(page, "sort-all-390");
    await touch("touchEnd");
    await expect.poll(() => order(frame)).toEqual(["build", "releases", "review"]);
    // aoe hears nothing of a finger that goes to the left
    const sent = await page.evaluate(() => (window as unknown as { __hints: { method: string; phase?: string }[] }).__hints.map((h) => h.phase));
    if (drift < 0) expect(sent).not.toContain("move");
    if (drift === 60) break;
    // and back, for the next one
    [from.y, to.y] = [to.y, from.y];
    await touch("touchStart", from);
    await page.waitForTimeout(250);
    await go(drift);
    await touch("touchEnd");
    await expect.poll(() => order(frame)).toEqual(["build", "review", "releases"]);
    [from.y, to.y] = [to.y, from.y];
  }
  await expect(frame.getByRole("main", { name: "All desks" })).toBeVisible();
  await tap(page, line(frame, "releases"));
  await expect(line(frame, "releases")).toHaveCount(0);
});

test("a move that is refused goes back and says why", async ({ page }) => {
  const why = "Not moved: the order could not be saved.";
  const { frame } = await open(page, { width: 1440, height: 1300, desk: null, ...CALM, ...desks({ moveRefused: why }) });
  await drag(page, line(frame, "releases"), line(frame, "build"));
  await page.mouse.up();
  await expect(frame.getByText(why)).toBeVisible();
  expect(await order(frame)).toEqual(META.map((m) => m.id));
});

test("aoe's header says that a tab was dragged; one desk alone and a read-only page have nothing to drag", async ({ page }) => {
  const { frame } = await open(page, { width: 1440, height: 900, desk: null, ...desks() });
  await expect(line(frame, "review")).toBeVisible();
  await page.evaluate(() => (window as unknown as { __push(e: string, d: unknown): void }).__push("tabMoved", { id: "releases", to: "build" }));
  await expect.poll(() => order(frame)).toEqual(MOVED);
  const sent = () => page.evaluate(() => (window as unknown as { __tabs: { tabs: { id: string; movable?: boolean }[] }[] }).__tabs.at(-1)!.tabs.map((t) => [t.id, !!t.movable]));
  await expect.poll(sent).toEqual([["all", false], ...MOVED.map((id) => [id, true])]);
  await open(page, { width: 1440, height: 900, desk: null, readOnly: true, ...desks() });
  await expect.poll(sent).toEqual([["all", false], ...META.map((m) => [m.id, false])]);
});
