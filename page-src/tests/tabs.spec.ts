// The desks as tabs, in aoe's header: what a switch keeps, and Manage desks. SCREENSHOTS=1 writes pictures to ../screenshots.
import { deflateSync } from "node:zlib";
import { mkdirSync } from "node:fs";
import { expect, test, type FrameLocator, type Page } from "@playwright/test";
import { RM, RP } from "../harness/fixtures";
import { actions, card, deskTabs, loaded, menu, open, SHOTS } from "./harness";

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
  { name: "phone", width: 390, height: 844, touch: true },
  { name: "tablet", width: 768, height: 1024, touch: true },
  { name: "desktop", width: 1440, height: 900, touch: false },
];

async function shot(page: Page, name: string) {
  if (!process.env.SCREENSHOTS) return;
  mkdirSync(SHOTS, { recursive: true });
  await page.waitForTimeout(250);
  await page.screenshot({ path: `${SHOTS}/${name}.png` });
}
const tabs = (page: Page) => deskTabs(page).getByRole("tab");
const title = (f: FrameLocator, name: string) => expect(f.getByRole("heading", { name, level: 1 })).toBeAttached();

for (const size of SIZES)
  test(`${size.name}: a switch is there at once and each desk keeps its card, its place and the text not sent`, async ({ page }) => {
    const { frame } = await open(page, { ...size, link: "w1", extra: { openDelay: 3000, focusDelay: 3000 } });
    const main = await loaded(frame);
    await main.getByPlaceholder("Your own answer").first().fill("half a thought");
    const box = main.locator(".scroll-box").first();
    await box.evaluate((el) => (el.scrollTop = 90));
    const at = await box.evaluate((el) => el.scrollTop);
    const t0 = Date.now();
    await tabs(page).nth(2).click();
    await expect(frame.getByRole("navigation", { name: "Cards" }).locator(`[data-key="${RP}"]`)).toBeVisible();
    expect(Date.now() - t0).toBeLessThan(1500); // the worker has not answered yet
    await tabs(page).nth(1).click();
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
  await tabs(page).nth(2).click();
  await expect(frame.getByRole("navigation", { name: "Cards" }).locator(`[data-key="${RP}"]`)).toBeVisible();
  await tabs(page).nth(1).click();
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
  await tabs(page).nth(1).click();
  await expect(frame.getByRole("navigation", { name: "Cards" }).locator('[data-key="w2"]')).toBeVisible();
  expect(errors).toEqual([]);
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
      "Pause", "Instructions", "Rename", "Turn off",
    ]);
    await shot(page, `desk-menu-${size.width}`);
    await panel.getByRole("button", { name: "Pause" }).click();
    await expect(frame.getByRole("button", { name: /^Desk status: Paused/ })).toContainText("Paused");
    await panel.getByRole("button", { name: "Instructions" }).click();
    await expect(frame.getByRole("main", { name: "Instructions" })).toBeVisible();
    await tabs(page).nth(1).click(); // back to the cards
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
    for (const back of [frame.getByRole("button", { name: "All desks", exact: true }), tabs(page).first()]) {
      await tabs(page).first().click();
      await manage.click();
      await title(frame, "Manage desks");
      await expect(frame.getByRole("main", { name: "Manage desks" }).getByRole("heading", { name: "Manage desks" })).toBeVisible();
      await expect(deskTabs(page).getByRole("tab", { selected: true })).toHaveAccessibleName(/^All desks/);
      await shot(page, `manage-${size.width}`);
      await back.click();
      await title(frame, "All desks");
    }
    expect(errors).toEqual([]);
  });
