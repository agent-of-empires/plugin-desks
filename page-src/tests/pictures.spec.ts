// A card's pictures and videos, on a desktop and a phone: the small previews at once, the sharp ones in their place
// piece by piece, and the viewer with its zoom, its next and previous, and every way to close it.
import { expect, test, type FrameLocator, type Page } from "@playwright/test";
import { deskPayload, FULL, payloadFor } from "../harness/fixtures";
import { FILES, PICTURES } from "../harness/pictures";
import type { Item, Media, Payload } from "../src/types";
import { actions, card, loaded, open, pageFrame, requests, sentActions, SHOTS, type Opts } from "./harness";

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
    await expect(sharp(frame)).toHaveCount(4, { timeout: 15_000 }); // 60 ms a piece, and more on a busy machine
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

test("with aoe's worker requests a picture is one reply, and zooming in brings its original", async ({ page }) => {
  const original = PICTURES.items[0].orig!;
  const sliceBytes = Math.ceil(original.size / 9) * 3; // three replies, cut where base64 can be
  const { frame, main, errors } = await openCard(page, { ...DESKTOP, workerRequests: true }, { sliceBytes: 9e6 });
  await expect(sharp(frame)).toHaveCount(4);
  expect((await requests(page)).map((r) => `${r.name} ${r.id}@${r.at}`)).toEqual(["a1", "a2", "a3", "a4"].map((id) => `desks.media ${id}@0`));
  await page.evaluate((h) => Object.assign((window as unknown as { __HARNESS: object }).__HARNESS, h), { sliceBytes, sliceDelay: 400 });
  await main.getByRole("button", { name: /^Before: the list/ }).click();
  const v = viewer(frame);
  const pixels = () => big(frame).evaluate((e: HTMLImageElement) => e.naturalWidth);
  await expect(big(frame)).toHaveAttribute("data-sharp", "");
  await page.waitForTimeout(300);
  expect(await requests(page)).toHaveLength(4); // opened, and not yet zoomed
  await v.getByRole("button", { name: "Zoom in" }).click();
  const z = await box(frame);
  await expect(v.locator("[data-media-status]")).toHaveText(/^Loading the original \d\d%$/);
  expect(await pixels()).toBe(1440); // the sharp one until it is there
  await expect.poll(pixels).toBe(2880);
  await expect(v.locator("[data-media-status]")).toHaveCount(0);
  expect((await box(frame)).width).toBeCloseTo(z.width, 0);
  expect((await requests(page)).slice(4).map((r) => [r.id, r.at])).toEqual([0, 1, 2].map((i) => ["o1", i * sliceBytes]));
  await v.locator('[data-zoom="fit"]').click();
  await page.keyboard.press("ArrowRight");
  await v.getByRole("button", { name: "Zoom in" }).click();
  await page.waitForTimeout(300);
  expect(await requests(page)).toHaveLength(7); // this one has no other original
  expect(await actions(page, "media.want")).toEqual([]);
  expect(errors).toEqual([]);
});

test("an original the desk no longer has says so over the sharp picture, and an aoe without requests is not asked for it", async ({ page }) => {
  const { frame, main } = await openCard(page, { ...DESKTOP, workerRequests: true }, { files: { ...FILES, o1: undefined } });
  await main.getByRole("button", { name: /^Before: the list/ }).click();
  await viewer(frame).getByRole("button", { name: "Zoom in" }).click();
  await expect(viewer(frame).locator("[data-media-status]")).toHaveText("The original did not come.");
  await expect(viewer(frame).getByRole("button", { name: "Try again" })).toBeVisible();
  await expect(big(frame)).toHaveAttribute("data-sharp", "");
  const old = await openCard(page, DESKTOP);
  await expect(sharp(old.frame)).toHaveCount(4);
  await old.main.getByRole("button", { name: /^Before: the list/ }).click();
  await viewer(old.frame).getByRole("button", { name: "Zoom in" }).click();
  await page.waitForTimeout(400);
  await expect(viewer(old.frame).locator("[data-media-status]")).toHaveCount(0);
  expect((await actions(page, "media.want")).map((a) => a.id)).not.toContain("o1");
  expect(await requests(page)).toEqual([]);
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
  await page.waitForTimeout(300);
  expect((await actions(page, "media.want")).map((a) => a.id)).not.toContain("a5"); // the largest by far: not before it is opened
  await main.getByRole("button", { name: "Filtering the list: play" }).click();
  await expect(viewer(frame).locator('[data-media-play="on"]')).toBeVisible();
  await expect(big(frame)).toHaveAttribute("data-sharp", "");
  expect(await colours(page, frame)).toBeGreaterThan(1);
  await viewer(frame).getByRole("button", { name: "Pause" }).click();
  expect(await colours(page, frame)).toBe(1);
});

const FILMS = { workerRequests: true, inlineMedia: true };
const film = (f: FrameLocator) => f.locator("video[data-media-film]");
const state = (f: FrameLocator) =>
  film(f).evaluate((v: HTMLVideoElement & { webkitAudioDecodedByteCount?: number }) => ({ at: v.currentTime, paused: v.paused, muted: v.muted, sound: v.webkitAudioDecodedByteCount }));

for (const [name, size] of [["desktop", DESKTOP], ["phone", PHONE]] as const) {
  test(`${name}: where aoe lets a page play video, one plays with its sound and the browser's controls`, async ({ page }) => {
    const { frame, main, errors } = await openCard(page, { ...size, ...FILMS });
    await expect(sharp(frame)).toHaveCount(4);
    await expect(main.getByText(/^Shortened/)).toHaveCount(0);
    expect((await requests(page)).map((r) => r.id)).not.toContain("v1"); // not before it is opened
    await page.evaluate(() => Object.assign((window as unknown as { __HARNESS: object }).__HARNESS, { sliceDelay: 500 }));
    const second = main.getByRole("button", { name: "Filtering the list: play" });
    await second.click();
    const v = viewer(frame);
    await expect(v.locator("[data-media-status]")).toHaveText("Loading the video");
    const still = await box(frame);
    await expect(film(frame)).toBeVisible();
    await expect.poll(async () => (await state(frame)).at).toBeGreaterThan(0.3);
    const s = await state(frame);
    expect([s.muted, s.sound! > 0]).toEqual([false, true]);
    const b = (await film(frame).boundingBox())!;
    expect([b.x, b.width, b.height].map(Math.round)).toEqual([still.x, still.width, still.height].map(Math.round)); // in the frame's place
    await page.screenshot({ path: `${SHOTS}/pictures-${name}-video.png` });
    await expect(v.locator("[data-media-status], [data-zoom], [data-media-play]")).toHaveCount(0);
    expect((await requests(page)).map((r) => r.id)).not.toContain("a5");
    await page.keyboard.press("Escape");
    await expect(v).toHaveCount(0);
    expect(errors).toEqual([]);
  });
}

test("the video's keys: Space, and the arrows on the video seek and beside it go on", async ({ page }) => {
  const { frame, main } = await openCard(page, { ...DESKTOP, ...FILMS });
  await main.getByRole("button", { name: "Filtering the list: play" }).click();
  const v = viewer(frame);
  await expect.poll(async () => (await state(frame)).paused).toBe(false);
  await page.keyboard.press(" ");
  await expect.poll(async () => (await state(frame)).paused).toBe(true);
  await film(frame).evaluate((e: HTMLVideoElement) => void (e.currentTime = 0));
  await expect(async () => {
    await page.keyboard.press("Tab");
    await expect(film(frame)).toBeFocused({ timeout: 100 });
  }).toPass();
  await page.keyboard.press("ArrowRight");
  await expect.poll(async () => (await state(frame)).at).toBeGreaterThan(0);
  await expect(v.locator("[data-media-at]")).toHaveText("4 of 4");
  await v.focus();
  await page.keyboard.press("ArrowLeft");
  await expect(v.locator("[data-media-at]")).toHaveText("3 of 4");
  await page.keyboard.press("ArrowRight");
  await expect(film(frame)).toBeVisible();
  await page.mouse.click(30, 700); // beside it
  await expect(v).toHaveCount(0);
});

test("with an aoe that lets no page play video, and in a browser with no H.264, the moving picture says what it leaves out", async ({ page }) => {
  for (const [o, codec] of [[{ workerRequests: true }, true], [FILMS, false]] as const) {
    if (!codec) await page.addInitScript(() => void (HTMLVideoElement.prototype.canPlayType = () => ""));
    const { frame, main } = await openCard(page, { ...DESKTOP, ...o });
    await expect(main.getByText("Shortened: the first 30 of 95 seconds.")).toBeVisible();
    await main.getByRole("button", { name: "Filtering the list: play" }).click();
    await expect(big(frame)).toHaveAttribute("data-sharp", "");
    expect(await colours(page, frame)).toBeGreaterThan(1);
    await expect(film(frame)).toHaveCount(0);
    expect((await requests(page)).map((r) => r.id)).not.toContain("v1");
  }
});

test("a video that can't be decoded says so over its frame", async ({ page }) => {
  const broken = Buffer.from(FILES.v1, "base64").fill(7, 40);
  const { frame, main } = await openCard(page, { ...DESKTOP, ...FILMS }, { files: { ...FILES, v1: broken.toString("base64") } });
  await main.getByRole("button", { name: "Filtering the list: play" }).click();
  await expect(viewer(frame).locator("[data-media-status]")).toHaveText("This browser can't show the video.");
  await expect(big(frame)).toBeVisible();
});

/** The next state the worker sends: the card in focus with this number and these pictures, or no card. */
const put = (page: Page, n: number | null, media: unknown) =>
  page.evaluate(
    ([n, media]) => {
      const H = (window as unknown as { __HARNESS: { media: Record<string, unknown>; payload: Payload } }).__HARNESS;
      const p = H.payload;
      const row = p.items!.find((i) => i.key === "w3")!;
      for (const it of [p.focus!, row]) {
        if (n === null) delete it.card;
        else it.card = { ...(it.card || { body: "Another one." }), n } as Item["card"];
        it.updatedAt = new Date().toISOString();
        if (it === row) it.card &&= { n: n! } as Item["card"];
      }
      if (media) H.media.w3 = p.media = { ...(media as Media), n: n! };
      else {
        delete p.media;
        delete H.media.w3;
      }
      p.ctx!.rev = (p.ctx!.rev || 0) + 1;
    },
    [n, media] as const,
  );

test("the pictures go with their card, and an open viewer does not come back with a later one", async ({ page }) => {
  const { frame, main } = await openCard(page, DESKTOP, { media: { w3: { ...PICTURES, n: FULL.w3.card!.n } } });
  await expect(sharp(frame)).toHaveCount(4);
  await main.getByRole("button", { name: /^Before: the list/ }).click();
  await expect(viewer(frame)).toBeVisible();
  await put(page, 41, null);
  await expect(viewer(frame)).toHaveCount(0);
  await expect(main.locator("[data-media-item]")).toHaveCount(0);
  await put(page, 42, PICTURES);
  await expect(main.locator("[data-media-item]")).toHaveCount(4);
  await page.waitForTimeout(200);
  await expect(viewer(frame)).toHaveCount(0);
  await put(page, null, null); // closed, with no card after it
  await expect(main.locator("[data-media-item]")).toHaveCount(0);
});

test("while a picture comes the other desks open at once, and their cards show none of its pictures", async ({ page }) => {
  const { frame, main, errors } = await openCard(page, DESKTOP, { pieceDelay: 250, pieceBytes: 3000 });
  await expect(main.locator("[data-media-item]")).toHaveCount(4);
  await expect.poll(async () => (await actions(page, "media.want")).length).toBeGreaterThan(2);
  await frame.getByRole("tab", { name: /Review desk/ }).click();
  await expect(frame.getByRole("heading", { name: "Review desk", level: 1 })).toBeAttached();
  await expect(frame.locator("[data-media-item]")).toHaveCount(0);
  await expect.poll(async () => (await sentActions(page)).filter((a) => a.method === "media.stop").length).toBeGreaterThan(0);
  expect(await actions(page, "media.want", "review")).toEqual([]);
  await frame.getByRole("tab", { name: /Build desk/ }).click();
  await expect(card(frame).locator("[data-media-item]")).toHaveCount(4);
  expect(errors).toEqual([]);
});

test("one kept on its side shows with its own proportions", async ({ page }) => {
  // what a worker says of a phone's photo it could not tell was turned
  const media = { ...PICTURES, items: PICTURES.items.map((m, i) => (i === 2 ? { ...m, w: m.h, h: m.w } : m)) };
  const { frame, main } = await openCard(page, DESKTOP, { media: { w3: media } });
  await expect(sharp(frame)).toHaveCount(4);
  await main.getByRole("button", { name: /^On a phone/ }).click();
  await expect(big(frame)).toHaveAttribute("data-sharp", "");
  await expect.poll(async () => { const b = await box(frame); return b.width / b.height; }).toBeCloseTo(780 / 1688, 2);
});

test("a zoomed picture stays as it is when the line under it goes", async ({ page }) => {
  const long = "A caption that goes on. ".repeat(4); // a line more beside the status than alone
  const media = { ...PICTURES, items: [{ ...PICTURES.items[0], caption: long }, ...PICTURES.items.slice(1)] };
  const { frame, main } = await openCard(page, PHONE, { media: { w3: media }, pieceDelay: 150 });
  await main.getByRole("button", { name: /^A caption that goes on/ }).click();
  const status = viewer(frame).locator("[data-media-status]");
  await expect(status).toHaveText(/^Loading \d\d%$/); // beside "0%" the caption can still fit one line less
  const stage = viewer(frame).locator("[data-media-stage]");
  const before = (await stage.boundingBox())!.height;
  await viewer(frame).getByRole("button", { name: "Zoom in" }).click();
  const z = await box(frame);
  await expect(big(frame)).toHaveAttribute("data-sharp", "");
  await expect(status).toHaveCount(0);
  await expect.poll(async () => (await stage.boundingBox())!.height).toBeGreaterThan(before);
  await page.waitForTimeout(100);
  expect((await box(frame)).width).toBeCloseTo(z.width, 0);
});

test("a click right after a picture opened keeps its zoom, however late the stage is measured", async ({ page }) => {
  // under load the browser's first word on the stage's size can come after the click
  await page.addInitScript(() => {
    const Real = window.ResizeObserver;
    window.ResizeObserver = class extends Real {
      constructor(fn: ResizeObserverCallback) {
        super((...a) => setTimeout(() => fn(...a), 300));
      }
    };
  });
  const { frame, main } = await openCard(page, DESKTOP);
  await expect(sharp(frame)).toHaveCount(4);
  await main.getByRole("button", { name: /^Before: the list/ }).click();
  const fit = await box(frame);
  await page.mouse.click(fit.x + fit.width / 4, fit.y + fit.height / 4);
  await page.waitForTimeout(500);
  expect((await box(frame)).width).toBeGreaterThan(fit.width * 1.5);
});

test("a read-only dashboard asks for nothing and says why the picture stays small", async ({ page }) => {
  // it can't bring a card into focus either: the one another page has open shows in full
  const payload = { ...deskPayload("w3"), media: PICTURES };
  const { frame } = await open(page, { ...DESKTOP, readOnly: true, workerRequests: true, link: "w3", data: { payload, full: FULL } });
  const main = await loaded(frame);
  await main.getByRole("button", { name: /^Before: the list/ }).click();
  await viewer(frame).getByRole("button", { name: "Zoom in" }).click();
  await expect(viewer(frame).locator("[data-media-status]")).toHaveText("This dashboard is read-only: only a small picture shows.");
  expect(await actions(page, "media.want")).toEqual([]);
  expect(await requests(page)).toEqual([]);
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
