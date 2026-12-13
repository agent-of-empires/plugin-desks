import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, test, type Locator, type Page } from "@playwright/test";
import { FULL, L, payloadFor } from "../harness/fixtures";

const here = (p: string) => fileURLToPath(new URL(p, import.meta.url));
const THEMES = JSON.parse(readFileSync(here("../harness/aoe-themes.json"), "utf8"));
const HOST = readFileSync(here("../harness/host.html"), "utf8");
const PAGE_CSP =
  "sandbox allow-scripts allow-downloads; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:";

async function open(page: Page, width = 1440) {
  await page.route("http://desk.test/host.html", (r) => r.fulfill({ contentType: "text/html", body: HOST }));
  await page.route("http://desk.test/desk.html", (r) =>
    r.fulfill({ contentType: "text/html", headers: { "content-security-policy": PAGE_CSP }, body: readFileSync(here("../../page/desk.html"), "utf8") }),
  );
  await page.setViewportSize({ width, height: 844 });
  const h = { payload: payloadFor("desk"), full: FULL, theme: THEMES.dark, ctx: { pluginId: "dev.njbrake.review-desk", link: L("17"), readOnly: false } };
  await page.addInitScript((x) => ((window as unknown as { __HARNESS: unknown }).__HARNESS = x), h);
  await page.goto("/host.html");
  const frame = page.frameLocator("#page");
  await expect(frame.getByText("Loading the full card…")).toHaveCount(0);
  return frame;
}

/** Drag across an element's text and return what got selected. */
async function dragSelect(page: Page, l: Locator) {
  const b = (await l.boundingBox())!;
  await page.mouse.move(b.x + 2, b.y + b.height / 2);
  await page.mouse.down();
  await page.mouse.move(b.x + Math.min(b.width - 2, 160), b.y + b.height / 2, { steps: 8 });
  await page.mouse.up();
  const f = page.frames().find((x) => x.url().includes("desk.html"))!;
  return f.evaluate(() => String(getSelection()));
}

test("content text selects: the title, the orchestrator's body and the draft", async ({ page }) => {
  const frame = await open(page);
  const main = frame.getByRole("main", { name: "Card" });
  const targets: [string, Locator][] = [
    ["title", main.getByRole("heading", { level: 3 })],
    ["body", main.locator("[data-brief] strong", { hasText: "Impact" }).first()],
    ["draft", main.locator("[data-draft] p").first()],
  ];
  for (const [name, l] of targets) {
    expect((await dragSelect(page, l)).length, name).toBeGreaterThan(3);
  }
  // buttons and chips stay unselectable
  const sel = await main.getByRole("button", { name: /^Approve/ }).evaluate((e) => getComputedStyle(e).userSelect);
  expect(sel).toBe("none");
});
