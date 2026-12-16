// A card's pictures and videos, on a desktop and a phone: the small previews at once, the sharp ones in their place
// piece by piece, and the viewer with its zoom, its next and previous, and every way to close it.
import { expect, test, type FrameLocator, type Page } from "@playwright/test";
import { deskPayload, FULL, payloadFor } from "../harness/fixtures";
import { FILES, PICTURES } from "../harness/pictures";
import { actions, card, loaded, open, pageFrame, SHOTS, type Opts } from "./harness";

const DESKTOP = { width: 1440, height: 844 };
const PHONE = { width: 390, height: 844 };

async function openCard(page: Page, o: Opts = {}, extra: Record<string, unknown> = {}) {
  const payload = payloadFor("desk");
  const full = structuredClone(FULL);
  const r = await open(page, { ...o, link: "w3", data: { payload, full }, extra: { media: { w3: PICTURES }, files: FILES, ...extra } });
  return { ...r, main: await loaded(r.frame) };
}
const viewer = (f: FrameLocator) => f.locator("[data-media-full]");
const big = (f: FrameLocator) => f.locator("[data-media-big]");
const sharp = (f: FrameLocator) => card(f).locator("[data-media-item] img[data-sharp]");
const box = async (f: FrameLocator) => (await big(f).boundingBox())!;

/** A finger's way over the picture: press, move in steps, lift. */
async function drag(page: Page, from: [number, number], to: [number, number]) {
  const cdp = await page.context().newCDPSession(page);
  const at = (x: number, y: number) => [{ x, y }];
  await cdp.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: at(...from) });
  for (let i = 1; i <= 5; i++)
    await cdp.send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: at(from[0] + ((to[0] - from[0]) * i) / 5, from[1] + ((to[1] - from[1]) * i) / 5) });
  // the finger rests before it lifts: Chromium takes the tap after a flick as the one that stops it
  await page.waitForTimeout(150);
  await cdp.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
}

for (const [name, size] of [["desktop", DESKTOP], ["phone", PHONE]] as const) {
  test(`${name}: previews at once, then the sharp pictures in their place, and nothing jumps`, async ({ page }) => {
    const { frame, main, errors } = await openCard(page, size, { pieceDelay: 60 });
    const imgs = main.locator("[data-media-item] img");
    await expect(imgs).toHaveCount(4);
    for (const i of [0, 1, 2, 3]) await expect(imgs.nth(i)).toBeVisible();
    expect(await sharp(frame).count()).toBeLessThan(4);
    const before = await imgs.evaluateAll((l) => l.map((e) => Math.round(e.getBoundingClientRect().height)));
    await expect(main.getByText("Shortened: the first 30 of 95 seconds.")).toBeVisible();
    await page.screenshot({ path: `${SHOTS}/pictures-${name}-previews.png` });
    await expect(sharp(frame)).toHaveCount(4);
    expect(await imgs.evaluateAll((l) => l.map((e) => Math.round(e.getBoundingClientRect().height)))).toEqual(before);
    expect(await imgs.first().evaluate((e: HTMLImageElement) => [e.naturalWidth, e.src.slice(0, 5)])).toEqual([1440, "blob:"]);
    await page.screenshot({ path: `${SHOTS}/pictures-${name}.png` });
    expect(await pageFrame(page).evaluate(() => document.scrollingElement!.scrollWidth)).toBeLessThanOrEqual(size.width);
    await expect.poll(async () => (await actions(page, "media.stop")).length).toBeGreaterThan(0);
    const asked = await actions(page, "media.want");
    expect(Object.keys(asked[0]).sort()).toEqual(["at", "id", "page"]); // an id, never a path
    await page.waitForTimeout(600);
    expect((await actions(page, "media.want")).length).toBe(asked.length); // and no more once all are there
    expect(errors).toEqual([]);
  });
}

test("desktop: the viewer's keys, zoom and buttons; the desk behind it hears none of them", async ({ page }) => {
  const { frame, main, errors } = await openCard(page, DESKTOP);
  await expect(sharp(frame)).toHaveCount(4);
  const second = main.getByRole("button", { name: /^After: the filter/ });
  const steps = await page.evaluate(() => history.length);
  await second.click();
  const v = viewer(frame);
  await expect(v).toBeVisible();
  await expect(v.locator("[data-media-at]")).toHaveText("2 of 4");
  await page.screenshot({ path: `${SHOTS}/pictures-desktop-viewer.png` });
  await page.keyboard.press("ArrowRight");
  await expect(v).toHaveAccessibleName("On a phone");
  await page.keyboard.press("ArrowLeft");
  await page.keyboard.press("ArrowLeft");
  await expect(v.getByRole("button", { name: "Previous picture" })).toBeDisabled();
  await expect(main.getByRole("heading", { level: 3 })).toContainText(FULL.w3.title!); // the arrows did not change the card
  const fit = await box(frame);
  await page.mouse.click(fit.x + fit.width / 4, fit.y + fit.height / 4);
  const z = await box(frame);
  expect(z.width).toBeGreaterThan(fit.width * 1.5);
  expect(Math.abs((fit.x + fit.width / 4 - z.x) / z.width - 0.25)).toBeLessThan(0.02); // the clicked point stays
  await page.mouse.move(700, 400);
  await page.mouse.down();
  await page.mouse.move(760, 430, { steps: 3 });
  await page.mouse.up();
  expect((await box(frame)).x).toBeCloseTo(z.x + 60, 0);
  await v.locator('[data-zoom="fit"]').click();
  expect((await box(frame)).width).toBeCloseTo(fit.width, 0);
  await page.keyboard.press("+");
  expect((await box(frame)).width).toBeGreaterThan(fit.width * 1.3);
  for (let i = 0; i < 12; i++) {
    await page.keyboard.press("Tab");
    expect(await v.evaluate((e) => e.contains(document.activeElement))).toBe(true);
  }
  await page.keyboard.press("Escape");
  await expect(v).toHaveCount(0);
  await expect(second).toBeFocused();
  await second.click();
  await expect(v).toBeVisible();
  expect(await page.evaluate(() => history.length)).toBe(steps); // aoe closes a page that goes back in its own history
  await page.mouse.click(30, 700); // beside the picture
  await expect(v).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("phone: back on the list, nothing more is asked for; the card again goes on", async ({ page }) => {
  const { frame, main } = await openCard(page, PHONE, { pieceDelay: 120 });
  await expect.poll(async () => (await actions(page, "media.want")).length).toBeGreaterThan(0);
  await main.getByRole("button", { name: "Back to the cards" }).click();
  await expect.poll(async () => (await actions(page, "media.stop")).length).toBe(1);
  const n = (await actions(page, "media.want")).length;
  await page.waitForTimeout(800);
  expect((await actions(page, "media.want")).length).toBe(n);
  await frame.locator('nav [data-key="w3"]').click();
  await expect(sharp(frame)).toHaveCount(4, { timeout: 15_000 });
});

/** The two colours of the moving picture, read off the screen. */
async function colours(page: Page, frame: FrameLocator) {
  const seen = new Set<string>();
  const b = await box(frame);
  for (let i = 0; i < 12; i++) {
    const png = await page.screenshot({ clip: { x: b.x + b.width / 2, y: b.y + 20, width: 2, height: 2 } });
    seen.add(png.toString("base64"));
    await page.waitForTimeout(90);
  }
  return seen.size;
}

test("a video moves in the viewer, and pauses", async ({ page }) => {
  const { frame, main } = await openCard(page, DESKTOP);
  await expect(sharp(frame)).toHaveCount(4);
  expect((await actions(page, "media.want")).map((a) => a.id)).toContain("a5"); // fetched ahead
  await main.getByRole("button", { name: "Filtering the list: play" }).click();
  await expect(viewer(frame).locator('[data-media-play="on"]')).toBeVisible();
  await expect(big(frame)).toHaveAttribute("data-sharp", "");
  expect(await colours(page, frame)).toBeGreaterThan(1);
  await viewer(frame).getByRole("button", { name: "Pause" }).click();
  expect(await colours(page, frame)).toBe(1);
});

test("a read-only dashboard asks for nothing and says why the picture stays small", async ({ page }) => {
  // it can't bring a card into focus either: the one another page has open shows in full
  const payload = { ...deskPayload("w3"), media: PICTURES };
  const { frame } = await open(page, { ...DESKTOP, readOnly: true, link: "w3", data: { payload, full: FULL } });
  const main = await loaded(frame);
  await main.getByRole("button", { name: /^Before: the list/ }).click();
  await expect(viewer(frame).locator("[data-media-status]")).toHaveText("This dashboard is read-only: only a small picture shows.");
  expect(await actions(page, "media.want")).toEqual([]);
});

test("one the desk no longer has says so, with Try again; leaving the card stops the asking", async ({ page }) => {
  const { frame, main } = await openCard(page, DESKTOP, { files: { ...FILES, a1: undefined }, pieceDelay: 40 });
  await main.getByRole("button", { name: /^Before: the list/ }).click();
  await expect(viewer(frame).locator("[data-media-status]")).toHaveText("The full picture did not come.");
  await expect(viewer(frame).getByRole("button", { name: "Try again" })).toBeVisible();
  await page.keyboard.press("Escape");
  await frame.locator('[data-key="w1"]').first().click();
  await page.waitForTimeout(300);
  const n = (await actions(page, "media.want")).length;
  await page.waitForTimeout(600);
  expect((await actions(page, "media.want")).length).toBe(n);
});

test.describe("with a finger", () => {
  test.use({ hasTouch: true });

  test("phone: swipe, double tap, pinch, and Back", async ({ page }) => {
    const { frame, main, errors } = await openCard(page, PHONE);
    await expect(sharp(frame)).toHaveCount(4);
    await main.getByRole("button", { name: /^Before: the list/ }).tap();
    const v = viewer(frame);
    await expect(v.locator("[data-media-at]")).toHaveText("1 of 4");
    expect(await v.locator("button:visible").evaluateAll((l) => l.filter((e) => e.getBoundingClientRect().height < 44).length)).toBe(0);
    await page.screenshot({ path: `${SHOTS}/pictures-phone-viewer.png` });
    await drag(page, [300, 420], [90, 430]);
    await expect(v.locator("[data-media-at]")).toHaveText("2 of 4");
    await drag(page, [90, 420], [300, 430]);
    await expect(v.locator("[data-media-at]")).toHaveText("1 of 4");
    const fit = await box(frame);
    await page.touchscreen.tap(120, 420);
    await page.touchscreen.tap(120, 420);
    await expect.poll(async () => (await box(frame)).width).toBeGreaterThan(fit.width * 2);
    await page.screenshot({ path: `${SHOTS}/pictures-phone-zoomed.png` });
    const z = await box(frame);
    await drag(page, [200, 420], [150, 420]);
    expect((await box(frame)).x).toBeLessThan(z.x - 20);
    await expect(v.locator("[data-media-at]")).toHaveText("1 of 4"); // zoomed, a finger moves the picture
    await v.locator('[data-zoom="fit"]').tap();
    await expect.poll(async () => (await box(frame)).width).toBeCloseTo(fit.width, 0);
    const cdp = await page.context().newCDPSession(page);
    const two = (d: number) => [{ x: 195 - d, y: 420, id: 1 }, { x: 195 + d, y: 420, id: 2 }];
    await cdp.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: two(40) });
    for (const d of [60, 80, 100, 120]) await cdp.send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: two(d) });
    await cdp.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
    await expect.poll(async () => (await box(frame)).width / fit.width).toBeCloseTo(3, 1);
    await v.getByRole("button", { name: "Back to the card" }).tap();
    await expect(v).toHaveCount(0);
    await expect(main).toBeVisible();
    expect(errors).toEqual([]);
  });

  test("with less motion asked for, a video stays still until it is played, and is not fetched before", async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    const { frame, main } = await openCard(page, PHONE);
    await expect(sharp(frame)).toHaveCount(4);
    await main.getByRole("button", { name: "Filtering the list: play" }).tap();
    const v = viewer(frame);
    await expect(v.locator('[data-media-play="off"]')).toBeVisible();
    expect((await actions(page, "media.want")).map((a) => a.id)).not.toContain("a5");
    await v.getByRole("button", { name: "Play" }).tap();
    await expect(big(frame)).toHaveAttribute("data-sharp", "");
    expect(await colours(page, frame)).toBeGreaterThan(1);
  });
});
