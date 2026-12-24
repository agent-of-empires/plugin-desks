// The pictures in a card's text, with a mouse and with a finger: each opens in the viewer of the attached ones, with the
// others of the same text beside it.
import { expect, test, type FrameLocator, type Locator, type Page } from "@playwright/test";
import { deskPayload, FULL, payloadFor } from "../harness/fixtures";
import { card, deskTabs, loaded, open, SHOTS, type Opts } from "./harness";

const DESKTOP = { width: 1440, height: 844 };
const PHONE = { width: 390, height: 844 };
const at = (name: string) => `https://pictures.example/${name}.svg`;
const BODY = [
  "The list before the change, then after it:",
  `![Before](${at("before-900x600")})`,
  `![After](${at("after-900x600")})`,
  `![build passing](${at("badge-90x20")}) <img src="${at("logo-600x600")}" width="16" alt="logo">`,
  `[![The report](${at("report-900x600")})](https://example.com/report)`,
  `![A lost one](${at("gone")})`,
  ...Array.from({ length: 12 }, (_, i) => `Paragraph ${i + 1} of what else changed.`),
].join("\n\n");

/** Serves the pictures, each as large as its name says; returns the referrers they were asked with. */
async function serve(page: Page) {
  const referrers: (string | undefined)[] = [];
  await page.route("https://pictures.example/**", (r) => {
    const size = /-(\d+)x(\d+)\.svg$/.exec(r.request().url());
    if (!size) return r.abort();
    referrers.push(r.request().headers().referer);
    const [, w, h] = size;
    const rows = Array.from({ length: 6 }, (_, i) => `<rect x="8%" y="${12 + i * 13}%" width="${84 - (i % 3) * 14}%" height="7%" rx="8" fill="#93c5fd"/>`);
    return r.fulfill({ contentType: "image/svg+xml", body: `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}"><rect width="100%" height="100%" fill="#1e3a5f"/>${rows.join("")}</svg>` });
  });
  return referrers;
}

async function openCard(page: Page, o: Opts) {
  const full = structuredClone(FULL);
  full.w3.card!.body = BODY;
  // a read-only page can't bring a card into focus: another page has it open
  const payload = o.readOnly ? { ...deskPayload("w3"), focus: full.w3 } : payloadFor("desk");
  const referrers = await serve(page);
  const r = await open(page, { link: "w3", data: { payload, full }, ...o });
  if (o.desk === null) await r.frame.locator('[data-key="build:w3"]').click();
  return { ...r, referrers, main: await loaded(r.frame) };
}
const viewer = (f: FrameLocator) => f.locator("[data-media-full]");
const picture = (on: Locator, name: string) => on.getByRole("button", { name: `${name}: view full size` });

for (const [name, o] of [
  ["a desk's card", {}],
  ["a card on All", { link: null, desk: null }],
  ["a read-only page", { readOnly: true }],
] as [string, Opts][])
  test(`desktop, ${name}: a click or a key opens a picture of the text over the whole frame`, async ({ page }) => {
    const { frame, main, referrers, errors } = await openCard(page, { ...DESKTOP, ...o });
    const v = viewer(frame);
    await picture(main, "Before").click();
    await expect(v).toHaveAccessibleName("Before");
    if (process.env.SHOT) await page.screenshot({ path: process.env.SHOT });
    const [box, whole] = [(await v.boundingBox())!, (await page.locator("#page").boundingBox())!];
    expect(box).toEqual(whole);
    await expect(v.locator("[data-media-at]")).toHaveText("1 of 2"); // not the icons, the link's or the lost one
    const big = v.locator("[data-media-big]");
    const fit = (await big.boundingBox())!;
    expect([fit.width, fit.height].map(Math.round)).toEqual([900, 600]);
    await page.mouse.click(fit.x + 200, fit.y + 200);
    await expect.poll(async () => (await big.boundingBox())!.width).toBeGreaterThan(1300);
    await page.keyboard.press("ArrowRight");
    await expect(v).toHaveAccessibleName("After");
    await page.keyboard.press("Escape");
    await expect(v).toHaveCount(0);
    await expect(picture(main, "Before")).toBeFocused();
    for (const key of ["Enter", " "]) {
      await page.keyboard.press(key);
      await expect(v).toHaveAccessibleName("Before");
      await page.keyboard.press("Escape");
      await expect(picture(main, "Before")).toBeFocused();
    }
    expect(new Set(referrers)).toEqual(new Set([undefined]));
    expect(errors.filter((e) => !e.includes("ERR_FAILED"))).toEqual([]); // the lost one
  });

test("a picture in a link opens the link, and an icon is no button", async ({ page }) => {
  const { frame, main } = await openCard(page, DESKTOP);
  await expect(picture(main, "After")).toBeVisible();
  await main.getByAltText("The report").click();
  await expect.poll(() => page.context().pages().slice(1).map((p) => p.url())).toEqual(["https://example.com/report"]);
  for (const icon of ["build passing", "logo"]) {
    await main.getByAltText(icon).click();
    await expect(main.getByRole("button", { name: icon })).toHaveCount(0);
  }
  await expect(viewer(frame)).toHaveCount(0);
});

test.describe("with a finger", () => {
  test.use({ hasTouch: true });

  /** A finger's way from the middle of `on`. */
  async function drag(page: Page, on: Locator, dx: number, dy: number) {
    const b = (await on.boundingBox())!;
    const [x, y] = [b.x + b.width / 2, b.y + b.height / 2];
    const cdp = await page.context().newCDPSession(page);
    await cdp.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x, y }] });
    for (let i = 1; i <= 5; i++) await cdp.send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: [{ x: x + (dx * i) / 5, y: y + (dy * i) / 5 }] });
    await page.waitForTimeout(150); // Chromium takes a tap after a flick as the one that stops it
    await cdp.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
  }

  test("phone: a tap opens a picture of the text; a scroll or a swipe from it does what it does elsewhere", async ({ page }) => {
    const { frame, main, errors } = await openCard(page, PHONE);
    const v = viewer(frame);
    const before = picture(main, "Before");
    await before.tap();
    await expect(v.locator("[data-media-at]")).toHaveText("1 of 2");
    await page.screenshot({ path: `${SHOTS}/body-picture-phone.png` });
    await drag(page, v.locator("[data-media-stage]"), -200, 0);
    await expect(v).toHaveAccessibleName("After");
    await v.getByRole("button", { name: "Back to the card" }).tap();
    await expect(v).toHaveCount(0);
    await expect(before).toBeFocused();

    const top = async () => (await before.boundingBox())!.y;
    const was = await top();
    await drag(page, before, 0, -120);
    await expect.poll(top).toBeLessThan(was - 60);
    await expect(v).toHaveCount(0);
    await drag(page, picture(card(frame), "After"), -220, 0);
    await expect(deskTabs(page).getByRole("tab", { selected: true })).toHaveAccessibleName(/^Review desk/);
    await expect(v).toHaveCount(0);
    expect(errors.filter((e) => !e.includes("ERR_FAILED"))).toEqual([]);
  });
});
