// The Instructions view: the text read-only, who changed it last, one button to the
// orchestrator's session (which keeps the rules), and History with Restore.
import { mkdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, test, type Page } from "@playwright/test";
import { FULL, payloadFor } from "../harness/fixtures";

const here = (p: string) => fileURLToPath(new URL(p, import.meta.url));
const THEMES = JSON.parse(readFileSync(here("../harness/aoe-themes.json"), "utf8"));
const HOST = readFileSync(here("../harness/host.html"), "utf8");
const SHOTS = here("../../screenshots");
const PAGE_CSP =
  "sandbox allow-scripts allow-downloads; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:";

async function open(
  page: Page,
  width: number,
  theme: "dark" | "light" = "dark",
  text = "",
  height = 844,
  extra: Record<string, unknown> = {},
  link = "instructions",
) {
  await page.route("http://desk.test/host.html", (r) => r.fulfill({ contentType: "text/html", body: HOST }));
  await page.route("http://desk.test/desk.html", (r) =>
    r.fulfill({
      contentType: "text/html",
      headers: { "content-security-policy": PAGE_CSP, "cache-control": "no-store" },
      body: readFileSync(here("../../page/desk.html"), "utf8"),
    }),
  );
  await page.setViewportSize({ width, height });
  const harness = {
    payload: payloadFor("desk"),
    full: FULL,
    instructions: { text, default: "", custom: !!text },
    theme: THEMES[theme],
    ctx: { pluginId: "dev.njbrake.review-desk", link, readOnly: false },
    ...extra,
  };
  await page.addInitScript((h) => {
    (window as unknown as { __HARNESS: unknown }).__HARNESS = h;
  }, harness);
  await page.goto("/host.html");
  const frame = page.frameLocator("#page");
  if (link === "instructions" && text) await expect(frame.getByRole("article", { name: "Desk instructions" })).toBeVisible();
  else if (link === "instructions") await expect(frame.getByRole("main", { name: "Instructions" })).toBeVisible();
  else await expect(frame.getByRole("heading", { name: "Review desk" })).toBeVisible();
  return frame;
}

for (const theme of ["dark", "light"] as const)
  for (const width of [1440, 375])
    test(`instructions ${theme} ${width}: screenshot`, async ({ page }) => {
      await open(page, width, theme, MINE, 844, { rules: RULES });
      await page.waitForTimeout(600);
      mkdirSync(SHOTS, { recursive: true });
      await page.screenshot({ path: `${SHOTS}/instructions-${process.env.SHOT_LABEL || "after"}-${theme}-${width}.png` });
    });

test("read-only: the rendered text, who changed it last, and one button that opens the orchestrator", async ({ page }) => {
  const f = await open(page, 1440, "dark", MINE, 844, { rules: RULES });
  const view = f.getByRole("main", { name: "Instructions" });
  const doc = view.getByRole("article", { name: "Desk instructions" });
  await expect(doc.getByRole("heading", { name: "What to watch" })).toBeVisible();
  await expect(doc.getByRole("listitem")).toHaveText(["acme/widgets only.", "No Friday merges."]);
  await expect(view.getByText(/^Changed .* by you: Edited by hand\.$/)).toBeVisible();
  await expect(view.getByRole("textbox")).toHaveCount(0);
  for (const gone of ["Save", "Upload .txt or .md", "Reset to defaults", "Ask"])
    await expect(view.getByRole("button", { name: gone, exact: true })).toHaveCount(0);
  await expect(view.getByText(/it saves the change, and it shows here/)).toBeVisible();
  const go = view.getByRole("button", { name: "Change with the orchestrator" });
  await go.click();
  await expect.poll(() => page.evaluate(() => (window as unknown as { __actions: { openSession?: string }[] }).__actions.filter((a) => a.openSession).map((a) => a.openSession))).toEqual(["orch-2"]);
});

test("no instructions yet: said so, with the button that sets the desk up", async ({ page }) => {
  const f = await open(page, 1440, "dark", "");
  const view = f.getByRole("main", { name: "Instructions" });
  await expect(view.getByText("No instructions yet.")).toBeVisible();
  await expect(view.getByRole("article", { name: "Desk instructions" })).toHaveCount(0);
  await view.getByRole("region", { name: "Set up the desk" }).getByRole("button", { name: "Set up with the orchestrator" }).click();
  await expect.poll(() => page.evaluate(() => (window as unknown as { __actions: { openSession?: string }[] }).__actions.filter((a) => a.openSession).map((a) => a.openSession))).toEqual(["orch-2"]);
});

test("History: who, when and why; a version's diff; Restore is a new version", async ({ page }) => {
  const f = await open(page, 1440, "dark", MINE, 844, { rules: RULES });
  await f.getByRole("button", { name: "History" }).click();
  const hist = f.getByRole("complementary", { name: "History" });
  const items = hist.getByRole("listitem");
  await expect(items).toHaveCount(2);
  await expect(items.first()).toContainText("You");
  await expect(items.first()).toContainText("in use");
  await expect(items.nth(1)).toContainText("Orchestrator");
  await expect(items.nth(1)).toContainText("Only widgets, as asked");
  await items.nth(1).getByRole("button").first().click();
  await expect.poll(() => actions(page, "focus")).toContainEqual({ key: "instructions", version: 1 });
  await expect(items.nth(1).getByLabel("Change")).toContainText("+- acme/widgets only.");
  await expect(items.nth(1).getByRole("textbox")).toHaveCount(0);
  await items.nth(1).getByRole("button", { name: "Restore this version" }).click();
  await expect.poll(() => actions(page, "instructions.restore")).toEqual([{ id: 1 }]);
  await expect(items).toHaveCount(3);
  await expect(items.first()).toContainText("Restored version 1");
  await expect(f.getByRole("article", { name: "Desk instructions" })).not.toContainText("No Friday merges.");
  if (process.env.SCREENSHOTS !== "0") {
    mkdirSync(SHOTS, { recursive: true });
    await page.screenshot({ path: `${SHOTS}/instructions-${process.env.SHOT_LABEL || "after"}-history-dark-1440.png` });
  }
});

test("375: the text, the button with a 44 px target, History in place of the text", async ({ page }) => {
  const f = await open(page, 375, "light", MINE, 844, { rules: RULES });
  const go = (await f.getByRole("button", { name: "Change with the orchestrator" }).boundingBox())!;
  expect(go.height).toBeGreaterThanOrEqual(44);
  await f.getByRole("button", { name: "History" }).click();
  await expect(f.getByRole("complementary", { name: "History" })).toBeVisible();
  await expect(f.getByRole("article", { name: "Desk instructions" })).toBeHidden();
  const b = (await f.getByRole("complementary", { name: "History" }).getByRole("listitem").first().getByRole("button").first().boundingBox())!;
  expect(b.height).toBeGreaterThanOrEqual(44);
  const w = await page.frames().find((fr) => fr.url().includes("desk.html"))!.evaluate(() => document.scrollingElement!.scrollWidth);
  expect(w).toBeLessThanOrEqual(375);
});

// two earlier versions: the orchestrator's, then a hand edit (the text in use)
const MINE = "## What to watch\n- acme/widgets only.\n- No Friday merges.";
const RULES = [
  { id: 1, at: new Date(Date.now() - 3600_000).toISOString(), by: "orchestrator", kind: "orchestrator", why: "Only widgets, as asked",
    text: "## What to watch\n- acme/widgets only.", diff: "@@ -1,2 +1,2 @@\n ## What to watch\n-- Every repository I maintain.\n+- acme/widgets only." },
  { id: 2, at: new Date(Date.now() - 600_000).toISOString(), by: "you", kind: "edit", why: "",
    text: MINE, diff: "@@ -1,2 +1,3 @@\n ## What to watch\n - acme/widgets only.\n+- No Friday merges." },
];
const actions = (page: Page, method: string) =>
  page.evaluate(
    (m) => (window as unknown as { __actions: { method?: string; params?: unknown }[] }).__actions.filter((a) => a.method === m).map((a) => a.params),
    method,
  );
