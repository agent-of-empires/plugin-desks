// The active card's session panes in the context area: tabs for the panes the item has, filled by the
// desks.panes worker request. Only the panes of the item in focus show; a card with no session panes has none.
import { expect, test, type Page } from "@playwright/test";
import { deskPayload, FULL, PANES } from "../harness/fixtures";
import { loaded, open, SHOTS } from "./harness";

const shot = (page: Page, name: string) => process.env.SCREENSHOTS && page.screenshot({ path: `${SHOTS}/${name}.png` });

const DESKTOP = { width: 1440, height: 900 };

function withPanes() {
  const full = structuredClone(FULL);
  full.w1 = { ...full.w1, panes: ["diff", "terminal", "agent", "links"] };
  const payload = deskPayload("w1");
  payload.focus = structuredClone(full.w1);
  return { payload, full };
}

test("desktop: the open card shows its session panes as tabs, the first with content open", async ({ page }) => {
  const { frame } = await open(page, { ...DESKTOP, link: "w1", data: withPanes(), extra: { panes: PANES } });
  const main = await loaded(frame);
  const panes = main.getByRole("region", { name: "Session panes" });
  await expect(panes).toBeVisible();
  const tabs = panes.getByRole("tab");
  await expect(tabs).toHaveText(["Diff", "Terminal", "Agent", "Links"]);
  await expect(panes.getByRole("tab", { name: "Diff" })).toHaveAttribute("aria-selected", "true");
  await expect(panes.getByText("build/w1-theme")).toBeVisible();
  await expect(panes.locator("[data-pane='diff']")).toContainText("+.card { border-color: var(--border); }");
  await shot(page, "panes-diff");

  await panes.getByRole("tab", { name: "Terminal" }).click();
  await expect(panes.getByRole("tab", { name: "Terminal" })).toHaveAttribute("aria-selected", "true");
  await expect(panes.locator("[data-pane='terminal']")).toContainText("Tests: 3 passed.");
  await shot(page, "panes-terminal");

  await panes.getByRole("tab", { name: "Agent" }).click();
  await expect(panes.locator("[data-pane='agent']")).toContainText("Work session");
  await expect(panes.locator("[data-pane='agent']")).toContainText("Running");
  await panes.getByRole("tab", { name: "Links" }).click();
  await expect(panes.locator("[data-pane='links']")).toContainText("Checks pass; waiting for your answer.");
  await expect(panes.locator("[data-pane='links']")).toContainText("Pull request");

  // the arrow keys move between tabs
  await panes.getByRole("tab", { name: "Links" }).focus();
  await page.keyboard.press("ArrowLeft");
  await expect(panes.getByRole("tab", { name: "Agent" })).toHaveAttribute("aria-selected", "true");
  await page.keyboard.press("Home");
  await expect(panes.getByRole("tab", { name: "Diff" })).toHaveAttribute("aria-selected", "true");
});

test("desktop: a card whose item has no session panes shows no pane tabs", async ({ page }) => {
  const { frame } = await open(page, { ...DESKTOP, link: "w2", data: withPanes(), extra: { panes: PANES } });
  const main = await loaded(frame);
  await expect(main.getByRole("region", { name: "Session panes" })).toHaveCount(0);
});

test("desktop: the panes fill the whole context column, and About swaps in the item's context", async ({ page }) => {
  const { frame } = await open(page, { ...DESKTOP, link: "w1", data: withPanes(), extra: { panes: PANES } });
  const main = await loaded(frame);
  const side = main.locator("[data-aside]");
  const panes = main.getByRole("region", { name: "Session panes" });
  const [aside, box] = [(await side.boundingBox())!, (await panes.boundingBox())!];
  // the pane section takes the column's full height, not a fixed-height block
  expect(box.height).toBeGreaterThan(aside.height - 40);
  // and the diff box fills the rest of it, past the old 18rem cap
  expect((await panes.locator("[data-pane='diff'] pre").boundingBox())!.height).toBeGreaterThan(320);
  await shot(page, "panes-full-height-desktop");

  await panes.getByRole("button", { name: "About" }).click();
  await expect(main.getByRole("region", { name: "Session panes" })).toHaveCount(0);
  await expect(main.getByRole("region", { name: "Context" })).toBeVisible();
  await shot(page, "panes-about-desktop");
  await main.getByRole("button", { name: "Session panes" }).click();
  await expect(panes).toBeVisible();
});

test("phone: Session panes open over the card, at the full height of the frame", async ({ page }) => {
  const { frame } = await open(page, { width: 390, height: 844, link: "w1", data: withPanes(), extra: { panes: PANES } });
  const main = await loaded(frame);
  await expect(main.getByRole("region", { name: "Session panes" })).toHaveCount(0);
  await main.getByRole("button", { name: "Session panes" }).click();
  const sheet = main.getByRole("dialog", { name: "Session panes" });
  await expect(sheet).toBeVisible();
  const frameBox = (await sheet.boundingBox())!;
  expect(frameBox.width).toBe(390);
  expect(frameBox.height).toBe(await frame.locator("html").evaluate(() => innerHeight));
  const panes = sheet.getByRole("region", { name: "Session panes" });
  await expect(panes.getByRole("tab", { name: "Diff" })).toBeVisible();
  await expect(panes.locator("[data-pane='diff'] pre")).toBeVisible();
  // the pane body fills the overlay, not a small fixed block
  expect((await panes.locator("[data-pane='diff'] pre").boundingBox())!.height).toBeGreaterThan(300);
  await shot(page, "panes-sheet-phone");
  await sheet.getByRole("button", { name: "Close" }).click();
  await expect(sheet).toHaveCount(0);
});

test("small desktop: Session panes open over the card, at the full height of the frame", async ({ page }) => {
  const { frame } = await open(page, { width: 900, height: 700, link: "w1", data: withPanes(), extra: { panes: PANES } });
  const main = await loaded(frame);
  await main.getByRole("button", { name: "Session panes" }).click();
  const sheet = main.getByRole("dialog", { name: "Session panes" });
  await expect(sheet).toBeVisible();
  const box = (await sheet.boundingBox())!;
  expect(box.height).toBe(await frame.locator("html").evaluate(() => innerHeight));
  const panes = sheet.getByRole("region", { name: "Session panes" });
  await expect(panes.getByRole("tab", { name: "Terminal" })).toBeVisible();
  await panes.getByRole("tab", { name: "Terminal" }).click();
  await expect(panes.locator("[data-pane='terminal'] pre")).toBeVisible();
  await shot(page, "panes-sheet-small-desktop");
  await page.keyboard.press("Escape");
  await expect(sheet).toHaveCount(0);
});
