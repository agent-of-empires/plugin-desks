// All: what waits on every desk and the desks, where the page starts with more than one; the way from card to card
// over them; and the tabs in aoe's own header where it takes them. SCREENSHOTS=1 writes pictures to ../screenshots.
import { mkdirSync } from "node:fs";
import { expect, test, type FrameLocator, type Page } from "@playwright/test";
import { FULL, REVIEW_FULL, RM, RP } from "../harness/fixtures";
import { actions, card, DESK_META, loaded, open, opened, pageFrame, sentActions, SHOTS } from "./harness";

const PHONE = { width: 390, height: 844 };
const SIZES = [
  { name: "phone", ...PHONE, touch: true },
  { name: "tablet", width: 768, height: 1024, touch: true },
  { name: "desktop", width: 1440, height: 900, touch: false },
];
const META = [
  ...DESK_META,
  { id: "releases", title: "Release desk", icon: "rocket" },
  { id: "docs", title: "Docs and translations desk", icon: "book-open" },
  ...Array.from({ length: 8 }, (_, i) => ({ id: `d${i}`, title: `Desk number ${i + 5}`, icon: "tag" })),
];
const desks = (n: number) => ({
  meta: META.slice(0, n),
  on: META.slice(0, n).map((m) => m.id),
  desks: {
    state: { releases: "setup", docs: "stopped", d0: "paused" },
    why: { docs: { why: "Its sign-in expired" } },
    waiting: [{ desk: "d1", key: "w1", num: 9, repo: "acme/site", title: "Old links on the start page", at: "2026-12-01T10:00:00Z", ask: "Redirect them, or let them go?" }],
  },
});
const all = (f: FrameLocator) => f.getByRole("main", { name: "All desks" });
const needs = (f: FrameLocator) => all(f).getByRole("list", { name: "Needs you" }).getByRole("button");
const title = (f: FrameLocator, name: string) => expect(f.getByRole("heading", { name, level: 1 })).toBeAttached();
const harness = (page: Page, change: object) =>
  page.evaluate((x) => Object.assign((window as unknown as { __HARNESS: object }).__HARNESS, x), change);

async function shot(page: Page, name: string) {
  if (!process.env.SCREENSHOTS) return;
  mkdirSync(SHOTS, { recursive: true });
  await page.waitForTimeout(250);
  await page.screenshot({ path: `${SHOTS}/${name}.png` });
}

for (const size of SIZES)
  for (const n of [2, 5, 12])
    test(`${size.name}, ${n} desks: the page starts on what waits on all of them, then the desks`, async ({ page }) => {
      const { frame, errors } = await open(page, { ...size, ...desks(n), desk: null });
      const count = n === 2 ? 7 : n === 5 ? 9 : 10;
      await expect(all(frame).getByRole("heading", { level: 2 })).toHaveText(`${count} need you`);
      await expect(needs(frame)).toHaveCount(count);
      if (n > 2) {
        await expect(needs(frame).nth(0)).toContainText("Set up the Release desk");
        await expect(needs(frame).nth(1)).toContainText("The Docs and translations desk stoppedIts sign-in expired");
      }
      if (n === 12) await expect(needs(frame).nth(2)).toContainText("Redirect them, or let them go?"); // waits the longest
      const list = all(frame).getByRole("list", { name: "Desks" }).getByRole("button");
      await expect(list).toHaveCount(n);
      await expect(list.nth(0)).toContainText(/Build desk.*Idle.*under way/);
      await expect(frame.getByRole("tab", { selected: true })).toHaveText(`All${count}`);
      if (size.touch) for (const b of await needs(frame).all()) expect((await b.boundingBox())!.height).toBeGreaterThanOrEqual(44);
      expect(await pageFrame(page).evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
      expect((await sentActions(page)).map((a) => a.method)).toEqual([]); // there is nothing to ask the worker for
      await shot(page, `all-${n}-${size.width}`);
      await list.nth(1).click();
      await title(frame, META[1].title);
      await expect(frame.getByRole("tab", { selected: true })).toContainText(META[1].title);
      expect(errors).toEqual([]);
    });

test("nothing waits: the desks go on by themselves", async ({ page }) => {
  const { frame } = await open(page, { desk: null, on: ["review"], payload: "quiet", meta: DESK_META });
  await card(frame).waitFor({ state: "detached" });
  await frame.locator('[data-key^="review:"]').first().click();
  for (const key of [RP, RM]) {
    await expect(card(frame)).toContainText(REVIEW_FULL[key].title!);
    await page.waitForTimeout(1000); // its buttons take no click meant for the card before
    await card(frame).getByRole("button", { name: REVIEW_FULL[key].card!.buttons![0].label }).click();
  }
  await expect(all(frame).getByRole("heading", { level: 2 })).toHaveText("Nothing needs you");
  await expect(all(frame)).toContainText("The desks go on by themselves.");
  await expect(needs(frame)).toHaveCount(0);
  await shot(page, "all-none-1440");
});

for (const size of [SIZES[0], SIZES[2]])
  test(`${size.name}: after an answer the next card opens, whatever desk it is from, and Undo brings the last back`, async ({ page }) => {
    const { frame, errors } = await open(page, { ...size, desk: null });
    await needs(frame).nth(1).click();
    await title(frame, "Review desk");
    const main = await loaded(frame);
    await expect(main).toContainText(REVIEW_FULL[RM].title!);
    await main.getByRole("button", { name: REVIEW_FULL[RM].card!.buttons![0].label }).click();
    const next = (await frame.locator("[data-undo]").textContent()) && (await frame.getByRole("heading", { level: 1 }).textContent());
    expect(next).toBe("Build desk");
    await expect(frame.locator("[data-undo]")).toContainText("Sent to the Review desk");
    await shot(page, `all-next-${size.width}`);
    await frame.locator("[data-undo]").getByRole("button", { name: "Undo" }).click();
    await title(frame, "Review desk");
    await expect(card(frame)).toContainText(REVIEW_FULL[RM].title!);
    await expect(card(frame).getByRole("button", { name: REVIEW_FULL[RM].card!.buttons![0].label })).toBeEnabled();
    expect(await actions(page, "undo", "review")).toEqual([{ key: RM }]);
    await expect(frame.locator("[data-undo]")).toHaveCount(0);
    expect(errors).toEqual([]);
  });

test("a small phone: the Undo after an answer covers none of the next card, nor the bar", async ({ page }) => {
  const { frame } = await open(page, { width: 375, height: 667, desk: null });
  await needs(frame).nth(1).click();
  await (await loaded(frame)).getByRole("button", { name: REVIEW_FULL[RM].card!.buttons![0].label }).click();
  const undo = frame.locator("[data-undo]");
  await title(frame, "Build desk");
  const at = (await undo.boundingBox())!;
  const bar = (await frame.locator("[data-card-bar]").boundingBox())!;
  expect(at.y + at.height).toBeLessThanOrEqual(bar.y);
  const card_ = (await card(frame).locator(".scroll-box").boundingBox())!;
  expect(card_.y + card_.height).toBeLessThanOrEqual(at.y);
  await shot(page, "all-next-375");
});

for (const by of ["tap", "scroll"])
  test(`a small phone: the card's buttons stay where they are when Undo goes, until the next ${by}`, async ({ page }) => {
    const { frame } = await open(page, { width: 375, height: 667, desk: null });
    await needs(frame).nth(1).click();
    await (await loaded(frame)).getByRole("button", { name: REVIEW_FULL[RM].card!.buttons![0].label }).click();
    await title(frame, "Build desk");
    await loaded(frame);
    const box = card(frame).locator(".scroll-box");
    await box.evaluate((e) => e.scrollTo(0, e.scrollHeight));
    const button = frame.getByRole("region", { name: "Your answer" }).getByRole("button").last();
    const was = (await button.boundingBox())!;
    const height = (await box.boundingBox())!.height;
    await expect(frame.locator("[data-undo]")).toHaveCount(0, { timeout: 8000 });
    await page.waitForTimeout(300);
    expect(await button.boundingBox()).toEqual(was);
    if (by === "tap") await frame.getByRole("region", { name: "Your answer" }).getByRole("textbox").last().click();
    else await box.evaluate((e) => e.scrollBy(0, -40));
    await expect.poll(async () => (await box.boundingBox())!.height).toBeGreaterThan(height + 40);
  });

test("phone: the bar under the card goes over every desk, and back to where the card was opened", async ({ page }) => {
  const { frame } = await open(page, { ...PHONE, desk: null });
  await needs(frame).nth(1).click();
  const bar = frame.locator("[data-card-bar]");
  const box = (await bar.boundingBox())!;
  expect(box.y + box.height).toBeGreaterThan(PHONE.height - 2);
  await expect(bar).toContainText("2 of 7");
  await bar.getByRole("button", { name: "Next card" }).click();
  await expect(bar).toContainText("3 of 7");
  await title(frame, "Build desk");
  await bar.getByRole("button", { name: "Previous card" }).click();
  await title(frame, "Review desk");
  await bar.getByRole("button", { name: "Open orchestrator" }).click();
  await expect.poll(() => opened(page)).toHaveLength(1);
  await bar.getByRole("button", { name: "Back to all desks" }).click();
  await title(frame, "All desks");
  // from the desk's own list, back leads there
  await frame.getByRole("tab", { name: /^Build desk/ }).click();
  await frame.getByRole("navigation", { name: "Cards" }).locator('[data-key="w2"]').click();
  await bar.getByRole("button", { name: "Back to the cards" }).click();
  await title(frame, "Build desk");
  await expect(frame.getByRole("navigation", { name: "Cards" }).locator("[aria-current]")).toHaveCount(0);
});

test("a card of a desk the worker had no room for is there once the worker sent it", async ({ page }) => {
  const { frame } = await open(page, { desk: null, extra: { crowded: ["build"], openDelay: 400 } });
  await frame.locator('[data-key="build:w2"]').click();
  await title(frame, "Build desk");
  await expect(card(frame)).toContainText("Loading");
  await harness(page, { crowded: [] });
  await expect(card(frame)).toContainText(FULL.w2.title!);
});

for (const size of [SIZES[0], SIZES[2]])
  test(`${size.name}, one desk: no tabs and no All, its own page is the overview`, async ({ page }) => {
    const { frame } = await open(page, { ...size, meta: DESK_META.slice(0, 1), on: ["build"], desk: null });
    await title(frame, "Build desk");
    await expect(frame.getByRole("tablist")).toHaveCount(0);
    await expect(frame.getByRole("navigation", { name: "Cards" })).toBeVisible();
    await shot(page, `one-desk-${size.width}`);
    await frame.getByRole("button", { name: /^Desk status/ }).click();
    await frame.getByRole("button", { name: "Manage desks" }).click();
    await title(frame, "Manage desks");
    await frame.getByRole("main", { name: "Manage desks" }).getByRole("button", { name: "Build desk", exact: true }).click();
    await title(frame, "Build desk");
  });

test("aoe's Desks row, while the page is open on a link, leads to All", async ({ page }) => {
  const { frame } = await open(page, { link: "w2" });
  await loaded(frame);
  await page.evaluate(() => (window as unknown as { __push: (e: string, d: object) => void }).__push("link", { link: null }));
  await title(frame, "All desks");
});

test.describe("tabs in aoe's own header", () => {
  const header = (page: Page) => page.locator("#header").getByRole("tab");
  const sent = (page: Page) => page.evaluate(() => (window as unknown as { __tabs: { tabs: { id: string }[]; selected: string }[] }).__tabs);

  test("the page has no bar of its own, sends them, and follows a pick, also of the open one", async ({ page }) => {
    const { frame, errors } = await open(page, { ...desks(5), desk: null, headerTabs: true });
    await expect(frame.locator("[data-tabs]")).toHaveCount(0);
    await expect(header(page)).toHaveText(["All 9", "Build desk 5", "Review desk 2", "Release desk", "Docs and translations desk", "Desk number 5", "⚙"]);
    expect(await sent(page)).toHaveLength(1);
    await header(page).nth(1).click();
    await title(frame, "Build desk");
    await shot(page, "header-tabs-1440");
    await frame.locator('[data-key="w2"]').click();
    await header(page).nth(1).click();
    await expect(frame.locator('[data-key="w1"][aria-current]')).toBeVisible();
    expect((await sent(page)).at(-1)!.selected).toBe("build");
    await header(page).last().click();
    await title(frame, "Manage desks");
    await harness(page, { desks: { ...(await page.evaluate(() => (window as unknown as { __HARNESS: { desks: object } }).__HARNESS.desks)), on: ["review"] } });
    await expect(header(page).nth(1)).toHaveText("Build desk"); // off: a changed list is sent again
    expect(errors).toEqual([]);
  });

  test("they work read-only", async ({ page }) => {
    const { frame } = await open(page, { desk: null, readOnly: true, headerTabs: true });
    await header(page).nth(2).click();
    await title(frame, "Review desk");
    await expect(header(page).nth(2)).toHaveAttribute("aria-selected", "true");
  });

  test("one desk is a heading; an aoe that refuses them leaves them to the page", async ({ page }) => {
    await open(page, { meta: DESK_META.slice(0, 1), on: ["build"], headerTabs: true });
    await expect(header(page)).toHaveText(["Build desk"]);
    const { frame } = await open(page, { desk: null, headerTabs: true, extra: { tabsRefused: true } });
    await expect(frame.getByRole("tablist", { name: "Desks" }).getByRole("tab")).toHaveCount(3);
  });
});
