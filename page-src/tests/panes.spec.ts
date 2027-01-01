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

test("phone: the panes open with the card's Context", async ({ page }) => {
  const { frame } = await open(page, { width: 390, height: 844, link: "w1", data: withPanes(), extra: { panes: PANES } });
  const main = await loaded(frame);
  await expect(main.getByRole("region", { name: "Session panes" })).toHaveCount(0);
  await main.getByRole("button", { name: "Context" }).click();
  const panes = main.getByRole("region", { name: "Session panes" });
  await expect(panes).toBeVisible();
  await expect(panes.getByRole("tab", { name: "Diff" })).toBeVisible();
});
