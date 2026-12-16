// Parked in the list, on a desktop and a phone, with made-up items. DEMO_SHOTS writes the pictures.
import { mkdirSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";
import { FULL, parkedPayload } from "../harness/fixtures";
import { card, open } from "./harness";

const OUT = process.env.DEMO_SHOTS || "";
const KEYS = ["w31", "w8", "w32", "w30", "w11"];
const PHONE = { width: 390, height: 844 };
const NOTHING = "PR #141: open · CI passing · changes requested by robin, nothing pushed since";
const PUSHED = "PR #142: open · CI running · pushed since robin's review";

async function shot(page: Page, name: string) {
  if (!OUT) return;
  mkdirSync(OUT, { recursive: true });
  await page.waitForTimeout(200);
  await page.screenshot({ path: `${OUT}/${name}.png` });
}

function data(focus: string | null) {
  return {
    payload: parkedPayload(focus),
    full: Object.fromEntries(KEYS.map((k) => [k, structuredClone(FULL[k])])),
  };
}

test("desktop: Parked folded, with the open card still in Needs you", async ({ page }) => {
  const { frame } = await open(page, { link: "w31", width: 1280, height: 800, data: data("w31") });
  const park = frame.getByRole("region", { name: "Parked" });
  await expect(park.locator("[data-key]")).toHaveCount(0);
  await expect(frame.getByRole("region", { name: "Needs you" }).locator('[data-key="w31"]')).toBeVisible();
  await expect(card(frame).locator("[data-watch]")).toHaveText(NOTHING);
  await shot(page, "desktop-parked-folded");
});

test("desktop: Parked open, and a push since the review", async ({ page }) => {
  const { frame } = await open(page, { link: "w32", width: 1280, height: 800, data: data("w32") });
  const park = frame.getByRole("region", { name: "Parked" });
  await park.getByRole("button", { name: /Parked/ }).click();
  await expect(park.locator('[data-key="w30"]')).toBeVisible();
  await expect(card(frame).locator("[data-watch]")).toHaveText(PUSHED);
  await shot(page, "desktop-parked-open");
});

for (const [name, size] of [["desktop", { width: 1280, height: 800 }], ["phone", PHONE]] as const)
  test(`${name}: an answered card of a parked item stays in view, with Undo`, async ({ page }) => {
    const { frame } = await open(page, { link: "w31", ...size, data: data("w31") });
    await card(frame).getByRole("button", { name: "Leave it parked" }).click();
    // the next card opened meanwhile
    await expect(card(frame)).not.toContainText(FULL.w31.title!);
    if (name === "phone") await frame.getByRole("button", { name: "Back to the cards" }).click();
    await frame.getByRole("tab", { name: /^Build desk/ }).click();
    const row = frame.getByRole("region", { name: "In progress" }).locator('[data-key="w31"]');
    await expect(row.locator("[data-chip]")).toHaveText("Sent");
    await row.click();
    await card(frame).getByRole("region", { name: "Your answer" }).getByRole("button", { name: "Undo" }).click();
    await expect(card(frame).getByRole("button", { name: "Leave it parked" })).toBeVisible();
  });

test("phone: the list with Parked folded, then open", async ({ page }) => {
  const { frame } = await open(page, { ...PHONE, data: data(null) });
  const park = frame.getByRole("region", { name: "Parked" });
  await expect(park.locator("[data-key]")).toHaveCount(0);
  await expect(frame.getByRole("navigation", { name: "Cards" })).toBeVisible();
  await shot(page, "phone-list-folded");
  await park.getByRole("button", { name: /Parked/ }).click();
  await expect(park.locator('[data-key="w30"]')).toBeVisible();
  await shot(page, "phone-list-open");
});

test("phone: the open card on a parked item, nothing pushed since", async ({ page }) => {
  const { frame } = await open(page, { ...PHONE, link: "w31", data: data("w31") });
  await expect(frame.getByRole("navigation", { name: "Cards" })).toBeHidden();
  await expect(card(frame).locator("[data-watch]")).toHaveText(NOTHING);
  await shot(page, "phone-card-nothing");
});

test("phone: the PR line after a push since the review", async ({ page }) => {
  const { frame } = await open(page, { ...PHONE, link: "w32", data: data("w32") });
  await expect(card(frame).locator("[data-watch]")).toHaveText(PUSHED);
  await shot(page, "phone-card-pushed");
});
