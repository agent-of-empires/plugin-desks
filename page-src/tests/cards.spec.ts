// The five card kinds, as the page lays them out: a scene per kind, theme and width, with a
// screenshot each (SHOT_LABEL names the set, "before" or "after" a change).
import { readFileSync, mkdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, test, type Page } from "@playwright/test";
import { FULL, K, L, payloadFor } from "../harness/fixtures";
import type { Card } from "../src/types";

const here = (p: string) => fileURLToPath(new URL(p, import.meta.url));
const THEMES = JSON.parse(readFileSync(here("../harness/aoe-themes.json"), "utf8"));
const HOST = readFileSync(here("../harness/host.html"), "utf8");
const SHOTS = here("../../screenshots");
mkdirSync(SHOTS, { recursive: true });
const LABEL = process.env.SHOT_LABEL || "after";
// the host's headers for a page: sandboxed, inline script and style only
const PAGE_CSP =
  "sandbox allow-scripts allow-downloads; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:";

const KINDS = [
  { kind: "review", key: "17", title: "Add --dry-run to aoe plugin update" },
  { kind: "merge", key: "m40", title: "Bump ratatui to 0.30" },
  { kind: "issue", key: "i52", title: "Sessions vanish from the sidebar after a sleep/wake on macOS" },
  { kind: "fork-ci", key: "ci", title: "Fork CI" },
  { kind: "stale", key: "s33", title: "Configurable idle decay per profile" },
] as const;

async function open(
  page: Page,
  key: string,
  theme: "dark" | "light",
  width: number,
  full: Record<string, Card> = FULL,
  payload = payloadFor("desk"),
) {
  await page.route("http://desk.test/host.html", (r) => r.fulfill({ contentType: "text/html", body: HOST }));
  await page.route("http://desk.test/desk.html", (r) =>
    r.fulfill({
      contentType: "text/html",
      headers: { "content-security-policy": PAGE_CSP, "cache-control": "no-store" },
      body: readFileSync(here("../../page/desk.html"), "utf8"),
    }),
  );
  await page.setViewportSize({ width, height: width < 600 ? 844 : 900 });
  const harness = {
    payload,
    full,
    instructions: { text: "", default: "", custom: false, max: 32768 },
    theme: THEMES[theme],
    ctx: { pluginId: "dev.njbrake.review-desk", link: L(key), readOnly: false },
  };
  await page.addInitScript((h) => {
    (window as unknown as { __HARNESS: unknown }).__HARNESS = h;
  }, harness);
  await page.goto("/host.html");
  const frame = page.frameLocator("#page");
  await expect(frame.getByRole("heading", { name: "Review desk" })).toBeVisible();
  return frame;
}

for (const { kind, key, title } of KINDS)
  for (const theme of ["dark", "light"] as const)
    for (const width of [1440, 375])
      test(`card ${kind} ${theme} ${width}: screenshot`, async ({ page }) => {
        const f = await open(page, key, theme, width);
        const card = f.getByRole("main", { name: "Card" });
        await expect(card).toContainText(title);
        await page.waitForTimeout(300);
        await page.screenshot({ path: `${SHOTS}/card-${kind}-${LABEL}-${theme}-${width}.png` });
      });

test("code shows only the link, title and head; the orchestrator writes the body; the draft open", async ({ page }) => {
  const f = await open(page, "17", "dark", 1440);
  const card = f.getByRole("main", { name: "Card" });
  const head = card.locator("article header");
  await expect(head.getByRole("heading", { level: 3 })).toHaveText(/^#17\s*Add --dry-run to aoe plugin update$/);
  await expect(head.locator("[data-head]")).toHaveText("c3d4e5f");
  // no code-written facts: no author line, no CI chip, no findings
  await expect(head).not.toContainText("grace");
  await expect(head.getByLabel(/^CI /)).toHaveCount(0);
  await expect(card.getByRole("region", { name: "Findings" })).toHaveCount(0);
  await expect(card.locator("[data-help-line]")).toHaveCount(0);
  // the body: the orchestrator's markdown, rendered
  const body = card.locator('[data-brief="orchestrator"]');
  await expect(body.locator("strong").first()).toHaveText("What:");
  await expect(body).toContainText("two small nits, neither blocks");
  const draft = card.getByText("Drafted review");
  await expect(draft.locator("xpath=ancestor::details")).toHaveAttribute("open", "");
  // the buttons come after the header, before the body
  const y = async (l: ReturnType<typeof card.locator>) => (await l.boundingBox())!.y;
  const row = card.locator("[data-actions]");
  expect(await y(row)).toBeGreaterThan(await y(head));
  expect(await y(body)).toBeGreaterThan(await y(row));
});

test("a merge card the orchestrator has not written says No note yet, never generated facts", async ({ page }) => {
  const f = await open(page, "m40", "dark", 1440);
  const card = f.getByRole("main", { name: "Card" });
  await expect(card.locator('[data-brief="none"]')).toHaveText("No note yet");
  await expect(card).not.toContainText("Approved at head");
  await expect(card.getByLabel(/^CI /)).toHaveCount(0);
});

test("a merge card with a body shows the orchestrator's words and no CI chip", async ({ page }) => {
  const f = await open(page, "m46", "dark", 1440);
  const card = f.getByRole("main", { name: "Card" });
  await expect(card.locator('[data-brief="orchestrator"]')).toContainText("the macOS tests are still running");
  await expect(card.getByLabel(/^CI /)).toHaveCount(0);
});

test("a body past 600 characters is cut at a line, with the rest under more", async ({ page }) => {
  const lines = Array.from({ length: 12 }, (_, i) => `- **Line ${i + 1}:** ${"word ".repeat(12).trim()}`);
  const full = { ...FULL, [K("17")]: { ...FULL[K("17")], brief: lines.join("\n") } };
  const f = await open(page, "17", "dark", 1440, full);
  const body = f.getByRole("main", { name: "Card" }).locator("[data-brief]");
  await expect(body).toContainText("Line 7:");
  await expect(body).not.toContainText("Line 12:");
  await body.getByRole("button", { name: "more" }).click();
  await expect(body).toContainText("Line 12:");
  await expect(body.getByRole("button", { name: "less" })).toHaveAttribute("aria-expanded", "true");
});

test("fork CI: the header counts the runs, the body is the orchestrator's, the ticks stay", async ({ page }) => {
  const f = await open(page, "ci", "dark", 1440);
  const card = f.getByRole("main", { name: "Card" });
  await expect(card.getByRole("heading", { level: 3 })).toHaveText(/^Fork CI\s*3$/);
  await expect(card.locator('[data-brief="orchestrator"]')).toContainText("Approve #57 and #61");
  const list = card.getByRole("list", { name: "Pull requests" });
  await expect(list.getByRole("checkbox")).toHaveCount(3);
  for (const gone of ["workflows", "first-time", "approved"]) await expect(list).not.toContainText(gone);
  await expect(card).not.toContainText("Only runs at the head");
});

test("375: the header, then the body; the buttons in the bottom bar", async ({ page }) => {
  const f = await open(page, "17", "light", 375);
  const card = f.getByRole("main", { name: "Card" });
  const h = (await card.getByRole("heading", { level: 3 }).boundingBox())!;
  const b = (await card.locator("[data-brief]").boundingBox())!;
  const bar = (await card.locator("[data-actions]").boundingBox())!;
  expect(b.y).toBeGreaterThan(h.y + h.height - 1);
  expect(bar.y + bar.height, "the bottom bar").toBeGreaterThan(844 - 90);
});

const decides = (page: Page) =>
  page.evaluate(() =>
    (window as unknown as { __actions: { method?: string; params?: { action?: string } }[] }).__actions
      .filter((a) => a.method === "decide")
      .map((a) => a.params?.action),
  );

test("new commits since the draft: both heads and nothing else, the old draft can't post, Review again or Set aside", async ({ page }) => {
  const f = await open(page, "35", "dark", 1440);
  const card = f.getByRole("main", { name: "Card" });
  await expect(card.getByText("Loading the full card…")).toHaveCount(0);
  const st = card.locator("[data-status-panel]");
  await expect(st).toContainText("New commits since the draft");
  await expect(st.locator("[data-status-text]")).toHaveText("35a35a3 → 35f35f3");
  await expect(card.getByText("Old draft (can't be posted)")).toBeVisible();
  const bar = card.locator("[data-actions]");
  await expect(bar.getByRole("button", { name: /^Approve|^Request changes|^Comment|^Send back/ })).toHaveCount(0);
  await expect(bar.locator('[data-primary="true"]')).toHaveAccessibleName("Review again");
  await bar.getByRole("button", { name: "Set aside" }).click();
  await expect.poll(() => decides(page)).toEqual(["set_aside"]);
});

test("a card with no title or author: the number once, a plain fallback, a running new review", async ({ page }) => {
  const f = await open(page, "37", "dark", 1440);
  const card = f.getByRole("main", { name: "Card" });
  await expect(card.getByText("Loading the full card…")).toHaveCount(0);
  const h = card.locator("article header").getByRole("heading", { level: 3 });
  await expect(h).toHaveText(/^#37\s*Pull request$/);
  await expect(card.locator("[data-status-panel]")).toContainText("New commits since the draft");
  await expect(card.locator("[data-actions]").getByRole("button", { name: "Review again" })).toHaveCount(0);
  await expect(card.locator("[data-actions]").getByRole("button", { name: "Open new review session" })).toBeVisible();
  const row = f.locator(`nav [data-key="${K("37")}"]`);
  await expect(row).toBeVisible();
  await expect(row).toContainText("Pull request");
  await expect(row).not.toContainText("#37 #37");
});

for (const { name, key } of [{ name: "with-session", key: "17" }, { name: "no-session", key: "m40" }] as const)
  for (const theme of ["dark", "light"] as const)
    test(`375 card ${name} ${theme}: screenshot`, async ({ page }) => {
      const f = await open(page, key, theme, 375);
      await expect(f.getByRole("main", { name: "Card" }).getByRole("heading", { level: 3 })).toBeVisible();
      await page.waitForTimeout(300);
      await page.screenshot({ path: `${SHOTS}/phone-session-${name}-${LABEL}-${theme}-375.png` });
    });

const opened = (page: Page) =>
  page.evaluate(() =>
    (window as unknown as { __actions: { openSession?: string }[] }).__actions.filter((a) => a.openSession).map((a) => a.openSession),
  );

test("375: the card's review session is a Session button in the top bar, beside Cards and the arrows", async ({ page }) => {
  const f = await open(page, "17", "dark", 375);
  const card = f.getByRole("main", { name: "Card" });
  const btn = card.getByRole("button", { name: "Open review session" });
  await expect(btn).toHaveCount(1); // the meta line's copy is hidden on a phone
  await expect(btn).toHaveText("Session");
  const box = (await btn.boundingBox())!;
  const back = (await card.getByRole("button", { name: "Back to the cards" }).boundingBox())!;
  expect(Math.round(box.y)).toBe(Math.round(back.y)); // the same bar
  expect(box.height).toBeGreaterThanOrEqual(44);
  expect(box.width).toBeGreaterThanOrEqual(44);
  await expect(card.locator("article header").getByRole("button", { name: "Open review session" })).toBeHidden();
  await btn.click();
  await expect.poll(() => opened(page)).toEqual(["sess-17"]);
  // the next card has no session: no button
  await card.getByRole("button", { name: "Next card" }).click();
  await expect(card.getByRole("heading", { level: 3 })).toContainText("Sessions vanish");
  await card.getByRole("button", { name: "Next card" }).click();
  await card.getByRole("button", { name: "Next card" }).click();
  await expect(card.getByRole("heading", { level: 3 })).toContainText("Bump ratatui");
  await expect(card.getByRole("button", { name: "Open review session" })).toHaveCount(0);
});

test("375: a card whose session is gone has no Session button", async ({ page }) => {
  // the worker drops a gone session from the card: from its summary and its full card alike
  const gone = <T extends { key: string; session?: string }>(c: T): T => (c.key === K("17") ? { ...c, session: undefined } : c);
  const p = payloadFor("desk");
  const f = await open(page, "17", "dark", 375, { ...FULL, [K("17")]: gone(FULL[K("17")]) }, { ...p, cards: p.cards!.map(gone) });
  const card = f.getByRole("main", { name: "Card" });
  await expect(card.getByRole("heading", { level: 3 })).toContainText("dry-run");
  await expect(card.getByRole("button", { name: "Back to the cards" })).toBeVisible();
  await expect(card.getByRole("button", { name: "Open review session" })).toHaveCount(0);
});

test("1440: the link stays in the meta line, once; the phone bar is hidden", async ({ page }) => {
  const f = await open(page, "17", "dark", 1440);
  const card = f.getByRole("main", { name: "Card" });
  const btn = card.getByRole("button", { name: "Open review session" });
  await expect(btn).toHaveCount(1);
  await expect(card.locator("article header").getByRole("button", { name: "Open review session" })).toBeVisible();
  await expect(card.getByRole("button", { name: "Back to the cards" })).toBeHidden();
  await btn.click();
  await expect.poll(() => opened(page)).toEqual(["sess-17"]);
});
