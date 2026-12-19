import { expect, test } from "@playwright/test";
import { FULL, payloadFor } from "../harness/fixtures";
import type { HistoryRecord } from "../src/types";
import { loaded, open, pageFrame, type Opts } from "./harness";

const SIZES = [
  { name: "computer", width: 1280, height: 800 },
  { name: "phone", width: 390, height: 844, extra: { strip: true } },
];
const ago = (h: number) => new Date(Date.now() - h * 3_600_000).toISOString();
const LONG = Array.from({ length: 12 }, (_, i) => `Step ${i + 1} reads the index from the folder it was written to.`).join("\n\n");
const round = (n: number, more: Partial<HistoryRecord> = {}): HistoryRecord => ({
  n, at: ago(100 - n), body: `Question ${n}?`, closed: "answered", closedAt: ago(50 - n), answer: { at: ago(50 - n), button: "Go", summary: "Go" }, ...more,
});

/** the desk with this item's earlier cards */
const withRounds = (key: string, history: HistoryRecord[], payload: "desk" | "replies"): Opts => {
  const full = structuredClone(FULL);
  full[key].history = history;
  return { link: key, data: { payload: payloadFor(payload), full } };
};

for (const size of SIZES) {
  test(`${size.name}: the history is folded while a card waits, opens from the keyboard and says it all`, async ({ page }) => {
    const rounds = Array.from({ length: 9 }, (_, i) => round(i + 1));
    const last = round(10, { body: LONG, answer: { at: ago(3), button: "Post all", summary: "Post all; replies: 1 edited", text: "Keep it short." } });
    const { frame, errors } = await open(page, { ...size, ...withRounds("w20", [...rounds, last], "replies") });
    const h = (await loaded(frame)).getByRole("region", { name: "History" });
    const line = h.locator("summary").first();
    await expect(line).toHaveText("History · 10 decisions · 3h ago: Post all");
    const ten = h.locator("[data-record='10']");
    await expect(ten).toBeHidden();
    await line.focus();
    await page.keyboard.press("Enter");
    await expect(h.locator("[data-record]")).toHaveCount(10);
    await expect(ten.locator("[data-record-answer]")).toHaveText("Post all");
    await expect(ten.locator("[data-record-changed]")).toHaveText("Replies: 1 edited");
    await expect(ten.locator("[data-record-text]")).toHaveText("Keep it short.");
    await expect(ten.getByText("Step 12 reads")).toHaveCount(0);
    await ten.getByRole("button", { name: "Show all of what card 10 asked" }).click();
    await expect(ten.getByText("Step 12 reads")).toBeVisible();
    await expect(ten.locator("[data-said] time")).toHaveText(size.extra ? /\d:\d\d/ : "3h ago");
    await expect(ten.locator("[data-said] time")).toHaveAttribute("title", /\d:\d\d/);
    expect(await pageFrame(page).evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    expect(errors).toEqual([]);
  });

  test(`${size.name}: with no card waiting a short history is open, and folds`, async ({ page }) => {
    const { frame } = await open(page, { ...size, ...withRounds("w8", [round(1)], "desk") });
    const h = (await loaded(frame)).getByRole("region", { name: "History" });
    await expect(h.getByText("Question 1?")).toBeVisible();
    await h.locator("summary").click();
    await expect(h.getByText("Question 1?")).toBeHidden();
  });
}

test("a long history is folded with no card waiting too", async ({ page }) => {
  const { frame } = await open(page, withRounds("w8", [1, 2, 3, 4].map((n) => round(n)), "desk"));
  const h = (await loaded(frame)).getByRole("region", { name: "History" });
  await expect(h.locator("summary")).toContainText("4 decisions");
  await expect(h.getByText("Question 4?")).toBeHidden();
});
