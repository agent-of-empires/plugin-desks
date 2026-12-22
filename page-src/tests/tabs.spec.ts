// The desks as tabs in the page's own bar: how many fit at each width, one click to each, and what a
// switch keeps. SCREENSHOTS=1 writes pictures to ../screenshots.
import { deflateSync } from "node:zlib";
import { mkdirSync } from "node:fs";
import { expect, test, type FrameLocator, type Page } from "@playwright/test";
import { RM, RP } from "../harness/fixtures";
import { actions, card, loaded, menu, open, pageFrame, SHOTS } from "./harness";

const FITS = () => document.documentElement.scrollWidth <= window.innerWidth;
const META = [
  { id: "build", title: "Build desk", icon: "hammer" },
  { id: "review", title: "Review desk", icon: "git-pull-request" },
  { id: "releases", title: "Release desk", icon: "rocket" },
  { id: "docs", title: "Docs and translations desk", icon: "book-open" },
  { id: "triage", title: "Triage desk", icon: "tag" },
  { id: "security", title: "Security advisories and dependency updates", icon: "shield" },
  { id: "support", title: "Support desk", icon: "message-square" },
  { id: "design", title: "Design desk", icon: "palette" },
  { id: "data", title: "Data desk", icon: "database" },
  { id: "news", title: "Newsletter desk", icon: "megaphone" },
  { id: "flaky", title: "Flaky tests desk", icon: "flask-conical" },
  { id: "site", title: "Website desk", icon: "globe" },
];
/** The first n desks: one not set up, one stopped, one off, one paused. */
const desks = (n: number) => ({
  meta: META.slice(0, n),
  on: META.slice(0, n).map((m) => m.id).filter((id) => id !== "triage"),
  desks: { state: { releases: "setup", docs: "stopped", support: "paused" } },
});
const SIZES = [
  { name: "phone", width: 390, height: 844, touch: true, least: 2 },
  { name: "tablet", width: 768, height: 1024, touch: true, least: 5 },
  { name: "desktop", width: 1440, height: 900, touch: false, least: 11 },
];

async function shot(page: Page, name: string) {
  if (!process.env.SCREENSHOTS) return;
  mkdirSync(SHOTS, { recursive: true });
  await page.waitForTimeout(250);
  await page.screenshot({ path: `${SHOTS}/${name}.png` });
}
const tabs = (f: FrameLocator) => f.getByRole("tablist", { name: "Desks" }).getByRole("tab");
const title = (f: FrameLocator, name: string) => expect(f.getByRole("heading", { name, level: 1 })).toBeAttached();

for (const size of SIZES)
  for (const n of [2, 5, 12])
    test(`${size.name}, ${n} desks: one row, every desk a click or two away, the rest behind +N`, async ({ page }) => {
      const { frame, errors } = await open(page, { ...size, ...desks(n) });
      await title(frame, "Build desk");
      const bar = frame.locator("[data-tabs]");
      const high = (await bar.boundingBox())!.height;
      expect(high).toBeLessThanOrEqual(size.touch ? 60 : 44);
      const shown = (await tabs(frame).count()) - 1; // All is always there
      const more = frame.locator("[data-more]");
      if (shown < n) await expect(more).toHaveText(new RegExp(`^\\+${n - shown}`));
      else await expect(more).toHaveCount(0);
      expect(shown).toBeGreaterThanOrEqual(Math.min(n, size.least));
      await expect(frame.getByRole("tab", { selected: true })).toContainText("Build desk");
      if (size.touch)
        for (const b of await bar.getByRole("tab").or(bar.getByRole("button")).all()) {
          const box = (await b.boundingBox())!;
          expect(Math.min(box.width, box.height)).toBeGreaterThanOrEqual(43.5);
        }
      expect(await pageFrame(page).evaluate(FITS)).toBe(true);
      await shot(page, `tabs-${n}-${size.width}`);
      if (shown < n) {
        await more.click();
        const dlg = frame.getByRole("dialog", { name: "More desks" });
        await expect(dlg.getByRole("listitem")).toHaveCount(n - shown);
        await shot(page, `tabs-${n}-${size.width}-more`);
        await dlg.getByRole("listitem").last().getByRole("button").click();
        await title(frame, META[n - 1].title);
        await expect(frame.getByRole("tab", { selected: true })).toContainText(META[n - 1].title); // it takes a tab's place
      }
      expect(errors).toEqual([]);
    });

for (const size of SIZES)
  test(`${size.name}: a switch is there at once and each desk keeps its card, its place and the text not sent`, async ({ page }) => {
    const { frame } = await open(page, { ...size, link: "w1", extra: { openDelay: 3000, focusDelay: 3000 } });
    const main = await loaded(frame);
    await main.getByPlaceholder("Your own answer").first().fill("half a thought");
    const box = main.locator(".scroll-box").first();
    await box.evaluate((el) => (el.scrollTop = 90));
    const at = await box.evaluate((el) => el.scrollTop);
    const t0 = Date.now();
    await tabs(frame).nth(2).click();
    await expect(frame.getByRole("navigation", { name: "Cards" }).locator(`[data-key="${RP}"]`)).toBeVisible();
    expect(Date.now() - t0).toBeLessThan(1500); // the worker has not answered yet
    await tabs(frame).nth(1).click();
    if (size.name === "phone") await frame.locator('nav [data-key="w1"]').click(); // a tab opens the list there
    await expect(card(frame).getByPlaceholder("Your own answer").first()).toHaveValue("half a thought");
    expect(await card(frame).locator(".scroll-box").first().evaluate((el) => el.scrollTop)).toBe(at);
    expect(await actions(page, "desk.open", "review")).toHaveLength(1);
  });

test("the side of a wide card, which comes with the whole item, keeps its place too", async ({ page }) => {
  const { frame } = await open(page, { width: 1440, height: 420, link: "w1", extra: { focusDelay: 500 } });
  await loaded(frame);
  const side = card(frame).locator("[data-aside]");
  await side.evaluate((el) => (el.scrollTop = 40));
  await tabs(frame).nth(2).click();
  await expect(frame.getByRole("navigation", { name: "Cards" }).locator(`[data-key="${RP}"]`)).toBeVisible();
  await tabs(frame).nth(1).click();
  await expect.poll(() => side.evaluate((el) => el.scrollTop)).toBe(40);
});

test("another window on another desk changes nothing here", async ({ page }) => {
  const { frame } = await open(page, { link: "w1" });
  await loaded(frame);
  await page.evaluate(() => (window as unknown as { __openElsewhere: (d: string) => void }).__openElsewhere("review"));
  await page.waitForTimeout(3300); // past a poll
  await title(frame, "Build desk");
  await expect(frame.getByText(/Another window/)).toHaveCount(0);
  await (await menu(frame)).getByRole("button", { name: "Pause" }).click();
  await expect(frame.getByRole("button", { name: "Resume" })).toBeVisible(); // and it still follows its desk
});

test("a desk the worker had no room for shows what it had", async ({ page }) => {
  const { frame } = await open(page, { link: "w1" });
  await loaded(frame);
  await page.evaluate(() => Object.assign((window as unknown as { __HARNESS: object }).__HARNESS, { crowded: ["build"] }));
  await page.waitForTimeout(3300);
  await expect(frame.getByRole("navigation", { name: "Cards" }).locator('[data-key="w2"]')).toBeVisible();
});

test("packed desks open as any other", async ({ page }) => {
  await open(page, { link: "w1" }); // the harness's payloads, as the worker would pack them
  const bodies = await page.evaluate(() => {
    const w = window as unknown as { __bodies: () => Record<string, unknown> };
    return w.__bodies();
  });
  const packed = Object.fromEntries(Object.entries(bodies).map(([id, b]) => [id, { z: deflateSync(JSON.stringify(b)).toString("base64") }]));
  const { frame, errors } = await open(page, { link: `review.${RM.replace(/[/#]/g, "~")}`, extra: { packed } });
  await expect(frame.getByRole("navigation", { name: "Cards" }).locator(`[data-key="${RP}"]`)).toBeVisible();
  await tabs(frame).nth(1).click();
  await expect(frame.getByRole("navigation", { name: "Cards" }).locator('[data-key="w2"]')).toBeVisible();
  expect(errors).toEqual([]);
});

test("desktop: arrow keys, and the open desk's tab goes to its first card", async ({ page }) => {
  const { frame } = await open(page, { ...desks(5), link: "w3" });
  await loaded(frame);
  await tabs(frame).nth(1).focus();
  await page.keyboard.press("ArrowRight");
  await title(frame, "Review desk");
  await page.keyboard.press("ArrowLeft");
  await title(frame, "Build desk");
  await expect(frame.locator('[data-key="w3"][aria-current]')).toBeVisible();
  await tabs(frame).nth(1).click();
  await expect(frame.locator('[data-key="w1"][aria-current]')).toBeVisible();
});

for (const { name, ...size } of SIZES)
  test(`${name}: the status's panel is all on the screen`, async ({ page }) => {
    const { frame } = await open(page, { ...size, ...desks(2) });
    await frame.getByRole("button", { name: /^Desk status/ }).click();
    const box = (await frame.getByRole("dialog", { name: "Desk status" }).boundingBox())!;
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.x + box.width).toBeLessThanOrEqual(size.width);
  });

for (const { name, ...size } of [SIZES[0], SIZES[2]])
  test(`${name}: the desk's menu is under its status, at the top of the cards`, async ({ page }) => {
    const { frame } = await open(page, { ...size, ...desks(5) });
    const panel = await menu(frame);
    await expect(panel.getByRole("toolbar").getByRole("button")).toHaveText([
      "Pause", "Instructions", "Settings", "Rename", "Turn off",
    ]);
    await shot(page, `desk-menu-${size.width}`);
    await panel.getByRole("button", { name: "Pause" }).click();
    await expect(frame.getByRole("button", { name: /^Desk status: Paused/ })).toContainText("Paused");
    await panel.getByRole("button", { name: "Instructions" }).click();
    await expect(frame.getByRole("main", { name: "Instructions" })).toBeVisible();
    await tabs(frame).nth(1).click(); // back to the cards
    await expect(frame.getByRole("navigation", { name: "Cards" })).toBeVisible();
  });

for (const { name, ...size } of [SIZES[0], SIZES[2]])
  test(`${name}: Manage desks opens from All only, and leads back there`, async ({ page }) => {
    const meta = [...META, ...Array.from({ length: 30 }, (_, i) => ({ id: `d${i}`, title: `Desk ${i}`, icon: "tag" }))];
    const { frame, errors } = await open(page, { ...size, meta, on: ["build"] });
    const manage = frame.getByRole("button", { name: /manage desks/i });
    const panel = await menu(frame);
    await expect(panel.getByRole("button", { name: "Turn off" })).toBeVisible();
    await expect(manage).toHaveCount(0);
    await page.keyboard.press("Escape");
    await frame.locator("[data-more]").click();
    const more = frame.getByRole("dialog", { name: "More desks" });
    await expect(more.getByRole("button")).toHaveCount(await more.getByRole("listitem").count());
    await expect(manage).toHaveCount(0);
    await page.keyboard.press("Escape");
    for (const back of [frame.getByRole("button", { name: "All desks", exact: true }), tabs(frame).first()]) {
      await tabs(frame).first().click();
      await manage.click();
      await title(frame, "Manage desks");
      await expect(frame.getByRole("main", { name: "Manage desks" }).getByRole("heading", { name: "Manage desks" })).toBeVisible();
      await expect(frame.getByRole("tab", { selected: true })).toHaveAccessibleName(/^All desks/);
      await shot(page, `manage-${size.width}`);
      await back.click();
      await title(frame, "All desks");
    }
    expect(errors).toEqual([]);
  });

test("more desks than the list holds: the rest a part at a time", async ({ page }) => {
  const meta = [META[0], ...Array.from({ length: 60 }, (_, i) => ({ id: `d${i}`, title: `Desk ${i}`, icon: "tag" }))];
  const { frame } = await open(page, { meta, on: ["build"], desks: { fit: 40 } });
  await frame.locator("[data-more]").click();
  const dlg = frame.getByRole("dialog", { name: "More desks" });
  await expect(dlg).toContainText("1 to 40 of 61");
  await dlg.getByRole("button", { name: "Later" }).click();
  await expect(dlg).toContainText("41 to 61 of 61");
  await expect(frame.getByRole("tab", { selected: true })).toContainText("Build desk");
  await expect(dlg.getByRole("button", { name: "Later" })).toBeDisabled();
});
