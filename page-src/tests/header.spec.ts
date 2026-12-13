// A card's buttons sit in its header on a desktop or tablet (sticky under the title), and in
// the floating bottom bar on a phone.
import { mkdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, test, type Page } from "@playwright/test";
import { FULL, K, L, payloadFor } from "../harness/fixtures";

const here = (p: string) => fileURLToPath(new URL(p, import.meta.url));
const THEMES = JSON.parse(readFileSync(here("../harness/aoe-themes.json"), "utf8"));
const HOST = readFileSync(here("../harness/host.html"), "utf8");
const SHOTS = here("../../screenshots");
const PAGE_CSP =
  "sandbox allow-scripts allow-downloads; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:";

async function open(page: Page, o: { link: string; width: number; height?: number; theme?: "dark" | "light" }) {
  await page.route("http://desk.test/host.html", (r) => r.fulfill({ contentType: "text/html", body: HOST }));
  await page.route("http://desk.test/desk.html", (r) =>
    r.fulfill({
      contentType: "text/html",
      headers: { "content-security-policy": PAGE_CSP, "cache-control": "no-store" },
      body: readFileSync(here("../../page/desk.html"), "utf8"),
    }),
  );
  await page.setViewportSize({ width: o.width, height: o.height || 844 });
  const harness = {
    payload: payloadFor("desk"),
    full: FULL,
    instructions: { text: "", default: "", custom: false, max: 32768 },
    theme: THEMES[o.theme || "dark"],
    ctx: { pluginId: "dev.njbrake.review-desk", link: o.link, readOnly: false },
  };
  await page.addInitScript((h) => {
    (window as unknown as { __HARNESS: unknown }).__HARNESS = h;
  }, harness);
  await page.goto("/host.html");
  const frame = page.frameLocator("#page");
  const main = frame.getByRole("main", { name: "Card" });
  await expect(main.getByText("Loading the full card…")).toHaveCount(0);
  return { frame, main };
}

for (const theme of ["dark", "light"] as const)
  for (const width of [1440, 375])
    for (const card of ["17", "i52", "m40"])
      test(`screenshot ${card} ${theme} ${width}`, async ({ page }) => {
        await open(page, { link: L(card), width, theme });
        await page.waitForTimeout(300);
        mkdirSync(SHOTS, { recursive: true });
        await page.screenshot({ path: `${SHOTS}/card-actions-${process.env.SHOT_LABEL || "after"}-${card}-${theme}-${width}.png` });
      });

test("desktop: the buttons sit right under the title, recommended first and filled, and stay while the card scrolls", async ({ page }) => {
  const { main } = await open(page, { link: L("17"), width: 1440, height: 520 });
  const row = main.locator("[data-actions]");
  const title = main.locator("article h3").first();
  const t = (await title.boundingBox())!;
  const r = (await row.boundingBox())!;
  expect(r.y, "under the title").toBeGreaterThan(t.y + t.height - 1);
  expect(r.y - (t.y + t.height), "right under the title line").toBeLessThan(72);
  const first = row.getByRole("button").first();
  await expect(first).toHaveAttribute("data-primary", "true");
  // the draft opens by default: a card long enough to scroll
  // sticky: the body scrolls, the row stays at the top of the card panel
  const box = main.locator(".scroll-box");
  await box.evaluate((el) => el.scrollTo(0, el.scrollHeight));
  await expect.poll(async () => (await title.boundingBox())!.y).toBeLessThan(t.y - 20);
  const after = (await row.boundingBox())!;
  const panel = (await box.boundingBox())!;
  expect(after.y, "the row at the top of the panel").toBeLessThan(panel.y + 4);
  await expect(first).toBeInViewport();
});

test("desktop: one row; what does not fit goes under More", async ({ page }) => {
  const { main, frame } = await open(page, { link: L("17"), width: 900 });
  const row = main.locator("[data-actions] [data-row]");
  const h = (await row.boundingBox())!.height;
  expect(h, "one row").toBeLessThan(40);
  const more = main.locator("[data-actions]").getByRole("button", { name: "More" });
  await expect(more).toBeVisible();
  await more.click();
  const menu = frame.getByRole("menu", { name: "More actions" });
  await expect(menu.getByRole("menuitem", { name: "Set aside" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(menu).toHaveCount(0);
});

test("desktop: the note box is open under the row without taking focus; an action that needs one focuses it", async ({ page }) => {
  const { main } = await open(page, { link: L("17"), width: 1440 });
  const note = main.getByRole("textbox", { name: "Note to the reviewer on #17" });
  await expect(note).toBeVisible();
  await expect(note).not.toBeFocused();
  await expect(main.getByRole("button", { name: "Add a note" })).toHaveCount(0);
  const r = (await main.locator("[data-actions] [data-row]").boundingBox())!;
  const n = (await note.boundingBox())!;
  expect(n.y, "under the row").toBeGreaterThan(r.y + r.height - 1);
  expect(n.y + n.height, "the row and the note in view").toBeLessThanOrEqual(844);
  // arrow keys still move through the list: focus is not in the note
  await main.locator("article h3").first().click();
  await page.keyboard.press("ArrowDown");
  await expect(main.locator("article")).not.toHaveAttribute("aria-label", /#17$/);
  await page.keyboard.press("ArrowUp");
  await expect(main.locator("article")).toHaveAttribute("aria-label", /#17$/);
  // Send back with no note asks for one; it may sit under More when the row has no room
  const send = main.locator("[data-actions] [data-row]").getByRole("button", { name: "Send back with note", exact: true });
  if (await send.count()) await send.click();
  else {
    await main.locator("[data-actions]").getByRole("button", { name: "More" }).click();
    await main.getByRole("menuitem", { name: "Send back with note", exact: true }).click();
  }
  await expect(note).toBeFocused();
  await expect(main.getByText("Write your note to the reviewer first.")).toBeVisible();
  if (process.env.SCREENSHOTS) await page.screenshot({ path: `${SHOTS}/note-open-dark-1440.png` });
});

test("desktop: a typed note stays with its card when another card is opened", async ({ page }) => {
  const { main, frame } = await open(page, { link: L("17"), width: 1440 });
  await main.getByRole("textbox", { name: "Note to the reviewer on #17" }).fill("Check the retry path.");
  await frame.locator(`nav [data-key="${K("i52")}"]`).click();
  await expect(main.getByRole("textbox", { name: "Note to the reviewer on #52" })).toHaveValue("");
  await frame.locator(`nav [data-key="${K("17")}"]`).click();
  await expect(main.getByRole("textbox", { name: "Note to the reviewer on #17" })).toHaveValue("Check the retry path.");
});

test("desktop: Ctrl+Enter still presses the recommended button", async ({ page }) => {
  const { main } = await open(page, { link: L("22"), width: 1440 });
  const prim = main.locator('[data-actions] [data-primary="true"]');
  await expect(prim).toBeVisible();
  await main.locator("article h3").first().click();
  await page.keyboard.press("Control+Enter");
  await expect
    .poll(() => page.evaluate(() => (window as unknown as { __actions: { method?: string }[] }).__actions.filter((a) => a.method === "decide").length))
    .toBe(1);
});

test("phone: the floating bar stays at the bottom", async ({ page }) => {
  const { main, frame } = await open(page, { link: L("17"), width: 375 });
  const bar = (await main.locator("[data-actions]").boundingBox())!;
  expect(bar.y + bar.height).toBeGreaterThan(844 - 120);
  // the note waits behind Add a note on a phone, and opens in a sheet at the top
  await expect(main.getByRole("textbox", { name: "Note to the reviewer on #17" })).toHaveCount(0);
  await main.getByRole("button", { name: "Add a note" }).click();
  await expect(
    frame.getByRole("dialog").getByRole("textbox", { name: "Note to the reviewer on #17" }),
  ).toBeFocused();
});

void K;
