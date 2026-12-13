// The Desks page: the switcher in the top bar, the combined Home across the desks that are on,
// the chooser that turns desks on or off (and its read-only form when the plugin's Desks
// setting decides), a desk's page while it is off, and the switcher on a phone.
// SCREENSHOTS=1 writes pictures to ../screenshots.
import { mkdirSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";
import { FULL, REVIEW_FULL, RM, RP } from "../harness/fixtures";
import { actions, card, loaded, open, pageFrame, sentActions, SHOTS } from "./harness";

const PHONE = { width: 390, height: 844 };

async function shot(page: Page, name: string) {
  if (!process.env.SCREENSHOTS) return;
  mkdirSync(SHOTS, { recursive: true });
  await page.waitForTimeout(250); // let a click's color transition finish
  await page.screenshot({ path: `${SHOTS}/${name}.png` });
}

const desksSet = async (page: Page) =>
  (await sentActions(page)).filter((a) => a.method === "desks.set").map((a) => a.params);

test("the switcher: Home with the combined count, each desk with its own; switching shows that desk's cards", async ({ page }) => {
  const { frame, errors } = await open(page);
  const sw = frame.getByRole("navigation", { name: "Desks" });
  // build: five need you, review: six
  await expect(sw.getByRole("button", { name: "Home: 11 need you" })).toBeVisible();
  await expect(sw.getByRole("button", { name: "Build desk: 5 need you" })).toHaveAttribute("aria-current", "page");
  await expect(sw.getByRole("button", { name: "Review desk: 6 need you" })).toBeVisible();
  await shot(page, "desks-switcher-1440");

  // the build desk's card, then the review desk's own list and card
  await expect(card(frame).getByRole("heading", { level: 3 })).toContainText(FULL.w4.title!);
  await sw.getByRole("button", { name: /^Review desk/ }).click();
  await expect(frame.getByRole("heading", { name: "Review desk", level: 1 })).toBeAttached();
  const nav = frame.getByRole("navigation", { name: "Cards" });
  await expect(nav.locator(`[data-key="${RP}"]`)).toBeVisible();
  await expect(nav.locator('[data-key="w4"]')).toHaveCount(0);
  const main = await loaded(frame);
  await expect(main.getByRole("heading", { level: 3 })).toContainText(REVIEW_FULL[RP].title!);
  await expect.poll(() => actions(page, "focus", "review")).toContainEqual({ key: RP });
  // a click goes to the review desk, by its id
  await main.locator("[data-actions]").getByRole("button", { name: "Approve and dismiss bob's review", exact: true }).first().click();
  await expect.poll(() => actions(page, "decide", "review")).toHaveLength(1);
  expect((await actions(page, "decide", "review"))[0]).toMatchObject({ key: RP, action: "approve", ticks: ["bob"] });

  // back to the build desk: where it was
  await sw.getByRole("button", { name: /^Build desk/ }).click();
  await expect(card(frame).getByRole("heading", { level: 3 })).toContainText(FULL.w4.title!);
  expect(await actions(page, "decide")).toEqual([]);
  expect(errors).toEqual([]);
});

test("Desks Home: what needs you across the desks; a row opens its card in its desk", async ({ page }) => {
  const { frame, errors } = await open(page, {
    pageId: "desk",
    extra: { sharedStatus: { disk: { freeGB: 12, floorGB: 40, low: true }, github: null } },
  });
  const home = frame.getByRole("main", { name: "Desks home" });
  await expect(home.getByRole("heading", { level: 2 })).toHaveText("11 cards need you.");
  await expect(frame.getByRole("navigation", { name: "Desks" }).getByRole("button", { name: /^Home/ })).toHaveAttribute("aria-current", "page");
  const need = home.getByRole("region", { name: "Needs you" });
  await expect(need.locator("[data-home-row]")).toHaveCount(11);
  await expect(need.locator('[data-home-row="build:w4"] [data-desk-tag]')).toHaveText("Build desk");
  await expect(need.locator(`[data-home-row="review:${RM}"]`)).toContainText("Merge");
  // the shared disk floor, in the banner
  await expect(frame.getByRole("region", { name: "Warnings" })).toContainText("Disk low: 12 GB free, no new sessions on any desk");
  // no desk's own controls on Home
  await expect(frame.getByRole("toolbar", { name: "Desk controls" })).toHaveCount(0);
  await shot(page, "desks-home-1440");

  await need.getByRole("button", { name: /^Review desk: widgets#19/ }).click();
  const main = await loaded(frame);
  await expect(main.getByRole("heading", { level: 3 })).toContainText(REVIEW_FULL[RM].title!);
  await expect(frame.getByRole("navigation", { name: "Desks" }).getByRole("button", { name: /^Review desk/ })).toHaveAttribute("aria-current", "page");
  await expect.poll(() => actions(page, "focus", "review")).toContainEqual({ key: RM });
  expect(errors).toEqual([]);
});

test("Desks Home: a desk that is not set up says so, and the row opens it", async ({ page }) => {
  const { frame } = await open(page, { pageId: "desk", desks: { setup: ["review"] } });
  const sw = frame.getByRole("navigation", { name: "Desks" });
  await expect(sw.getByRole("button", { name: "Review desk: Set up" })).toBeVisible();
  const home = frame.getByRole("main", { name: "Desks home" });
  await expect(home.getByRole("heading", { level: 2 })).toHaveText("5 cards need you.");
  await home.locator('[data-setup-row="review"]').click();
  await expect(frame.getByRole("heading", { name: "Review desk", level: 1 })).toBeAttached();
});

test("a deep link on the Desks page names its desk", async ({ page }) => {
  const { frame } = await open(page, { pageId: "desk", link: "review.acme~widgets~m19" });
  const main = await loaded(frame);
  await expect(main.getByRole("heading", { level: 3 })).toContainText(REVIEW_FULL[RM].title!);
});

test("onboarding: no desk on, the chooser fills the page; Turn on sends desks.set", async ({ page }) => {
  const { frame, errors } = await open(page, { pageId: "desk", desks: { on: [] } });
  const ch = frame.getByRole("main", { name: "Choose desks" });
  await expect(ch.getByRole("heading", { name: "Which desks do you want?" })).toBeVisible();
  await expect(frame.getByRole("navigation", { name: "Desks" })).toHaveCount(0);
  await expect(ch.locator('[data-choice="review"]')).toContainText("Pull requests and issues from others");
  const on = ch.getByRole("button", { name: "Turn on" });
  await expect(on).toBeDisabled();
  await shot(page, "desks-chooser-1440");
  await ch.getByRole("checkbox", { name: /Build desk/ }).check();
  await on.click();
  await expect.poll(() => desksSet(page)).toEqual([{ enabled: ["build"] }]);
  // the build desk is on: Home with it, and the switcher
  await expect(frame.getByRole("main", { name: "Desks home" })).toBeVisible();
  await expect(frame.getByRole("navigation", { name: "Desks" }).getByRole("button", { name: /^Build desk/ })).toBeVisible();
  await expect(frame.getByRole("navigation", { name: "Desks" }).getByRole("button", { name: /^Review desk/ })).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("the plugin's Desks setting decides: the chooser only shows it", async ({ page }) => {
  const { frame } = await open(page, { pageId: "desk", desks: { on: [], from: "setting", unknown: ["triage"] } });
  const ch = frame.getByRole("main", { name: "Choose desks" });
  await expect(ch.locator("[data-from-setting]")).toHaveText("Set in the plugin's Desks setting. Change it there to turn desks on or off.");
  await expect(ch.getByText("The Desks setting names triage, which is no desk here.")).toBeVisible();
  await expect(ch.getByRole("checkbox", { name: /Build desk/ })).toBeDisabled();
  await expect(ch.getByRole("button", { name: "Turn on" })).toHaveCount(0);
  await shot(page, "desks-chooser-setting-1440");
});

test("Choose desks from Home: turn one off, Save; Cancel leaves them", async ({ page }) => {
  const { frame } = await open(page, { pageId: "desk" });
  const home = frame.getByRole("main", { name: "Desks home" });
  await home.getByRole("button", { name: "Choose desks" }).click();
  const ch = frame.getByRole("main", { name: "Choose desks" });
  const save = ch.getByRole("button", { name: "Save" });
  await expect(save).toBeDisabled();
  await ch.getByRole("button", { name: "Cancel" }).click();
  await expect(home).toBeVisible();
  await home.getByRole("button", { name: "Choose desks" }).click();
  await ch.getByRole("checkbox", { name: /Review desk/ }).uncheck();
  await save.click();
  await expect.poll(() => desksSet(page)).toEqual([{ enabled: ["build"] }]);
  await expect(home).toBeVisible();
  await expect(frame.getByRole("navigation", { name: "Desks" }).getByRole("button", { name: /^Review desk/ })).toHaveCount(0);
  await expect(home.locator("[data-home-row]")).toHaveCount(5);
});

test("a desk's own page while it is off says so and offers Choose desks", async ({ page }) => {
  const { frame } = await open(page, { pageId: "review", desks: { on: ["build"] } });
  const off = frame.getByRole("main", { name: "Desk off" });
  await expect(off.getByRole("heading", { name: "The Review desk is off." })).toBeVisible();
  await off.getByRole("button", { name: "Choose desks" }).click();
  await expect(frame.getByRole("main", { name: "Choose desks" })).toBeVisible();
});

test("read-only: the switcher and Home work, the chooser's buttons are off", async ({ page }) => {
  const { frame } = await open(page, { pageId: "desk", readOnly: true });
  await frame.getByRole("main", { name: "Desks home" }).getByRole("button", { name: "Choose desks" }).click();
  const ch = frame.getByRole("main", { name: "Choose desks" });
  await expect(ch.getByRole("checkbox", { name: /Build desk/ })).toBeDisabled();
  await expect(ch.getByRole("button", { name: "Save" })).toBeDisabled();
  await ch.getByRole("button", { name: "Cancel" }).click();
  await frame.getByRole("navigation", { name: "Desks" }).getByRole("button", { name: /^Review desk/ }).click();
  await expect(frame.getByRole("navigation", { name: "Cards" }).locator(`[data-key="${RP}"]`)).toBeVisible();
});

test("phone: the switcher is its own row, fits, and switches", async ({ page }) => {
  const { frame, errors } = await open(page, { ...PHONE, pageId: "desk" });
  const sw = frame.getByRole("navigation", { name: "Desks" });
  await expect(sw).toBeVisible();
  const f = pageFrame(page);
  expect(await f.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  const r = (await sw.boundingBox())!;
  expect(r.x).toBeGreaterThanOrEqual(0);
  expect(r.x + r.width).toBeLessThanOrEqual(PHONE.width);
  for (const b of await sw.getByRole("button").all()) expect((await b.boundingBox())!.height).toBeGreaterThanOrEqual(44);
  const home = frame.getByRole("main", { name: "Desks home" });
  await expect(home.getByRole("heading", { level: 2 })).toHaveText("11 cards need you.");
  await shot(page, "desks-home-390");
  await sw.getByRole("button", { name: /^Review desk/ }).click();
  await expect(frame.getByRole("navigation", { name: "Cards" }).locator(`[data-key="${RP}"]`)).toBeVisible();
  // the desk's own bar is under the switcher, its buttons on one row
  const bar = frame.getByRole("toolbar", { name: "Desk controls" });
  expect((await bar.boundingBox())!.y).toBeGreaterThan(r.y + r.height - 1);
  await shot(page, "desks-review-390");
  await frame.getByRole("navigation", { name: "Cards" }).locator(`[data-key="${RP}"]`).click();
  const main = await loaded(frame);
  await expect(main.locator("[data-actions]").getByRole("button", { name: "Approve and dismiss bob's review", exact: true }).first()).toBeInViewport();
  expect(errors).toEqual([]);
});

test("phone: the chooser on a new install", async ({ page }) => {
  const { frame } = await open(page, { ...PHONE, pageId: "desk", desks: { on: [] } });
  const ch = frame.getByRole("main", { name: "Choose desks" });
  await expect(ch.getByRole("button", { name: "Turn on" })).toBeInViewport();
  await shot(page, "desks-chooser-390");
});
