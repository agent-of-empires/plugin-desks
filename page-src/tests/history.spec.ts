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

const ROUNDS = Array.from({ length: 9 }, (_, i) => round(i + 4, { body: `Question ${i + 4}?\n\n${LONG}` }));
const old = round(2, { answer: { at: ago(48), button: "One each", summary: "One each", text: "Not a shared one." } });

for (const size of SIZES)
  test(`${size.name}: a link to an old answer opens the History there and marks it for a moment, each time`, async ({ page }) => {
    const o = withRounds("w20", ROUNDS, "replies");
    const { frame, errors } = await open(page, { ...size, ...o, link: "build.w20.2", extra: { ...size.extra, found: { "w20.2": { key: "w20", n: 2, round: old } } } });
    const two = (await loaded(frame)).locator("[data-record='2']");
    await expect(two.locator("[data-record-text]")).toBeInViewport();
    await expect(two).toHaveAttribute("data-marked", "");
    await expect(frame.locator("[data-marked]")).toHaveCount(1);
    await expect(frame.getByText("Card 2 of its History is marked.")).toBeAttached();
    await expect(two).not.toHaveAttribute("data-marked", "", { timeout: 6000 });
    await expect(two).toBeVisible(); // the History stays open
    const link = (to: string) => page.evaluate((link) => (window as unknown as { __push(e: string, d: unknown): void }).__push("link", { link }), to);
    if (size.name === "phone") await frame.getByRole("button", { name: "Back" }).click();
    await frame.locator("[data-key]:not([data-key='w20'])").first().click(); // another card, and then the same link again
    await expect(two).toHaveCount(0);
    await link("build.w20.2");
    await expect(two).toHaveAttribute("data-marked", "");
    await frame.locator("[data-record='12']").scrollIntoViewIfNeeded();
    await expect(two).not.toBeInViewport();
    await link("build.w20.2");
    await expect(two).toHaveAttribute("data-marked", "");
    await expect(two.locator("[data-record-text]")).toBeInViewport();
    await frame.locator("[data-history] summary").first().click();
    await expect(two).toBeHidden();
    expect(errors).toEqual([]);
  });

test("a link to what is gone says so, and shows no other card in its place", async ({ page }) => {
  const { frame } = await open(page, { ...withRounds("w20", ROUNDS, "replies"), link: "build.w20.1", extra: { found: { "w20.1": { key: "w20", n: 1, gone: true } } } });
  const main = await loaded(frame);
  await expect(main.getByText("Card 1 is not kept any more: a job keeps its last 30.")).toBeVisible();
  await page.evaluate(() => (window as unknown as { __push(e: string, d: unknown): void }).__push("link", { link: "build.w999.4" }));
  await expect(frame.getByRole("main", { name: "Card" })).toHaveText("This card is not there any more: a finished one goes after 14 days.");
});

test("a link the worker can't answer for says so; one to a card that is on its way says nothing is marked yet", async ({ page }) => {
  const { frame } = await open(page, { ...withRounds("w20", ROUNDS, "replies"), link: "build.w20.2", extra: { found: { "w20.2": null, "w20.5": null, "w998.4": { ok: false, error: "the desks are still starting" }, "w999.4": { key: "w999", n: 4, round: old } } } });
  const main = await loaded(frame);
  const link = (to: string) => page.evaluate((link) => (window as unknown as { __push(e: string, d: unknown): void }).__push("link", { link }), to);
  await expect(main.getByText("Card 2 could not be opened. Search for it again.")).toBeVisible();
  await link("build.w20.5"); // one the page has itself
  await expect(frame.locator("[data-record='5']")).toHaveAttribute("data-marked", "");
  await expect(main.getByText("could not be opened")).toHaveCount(0);
  await link("build.w998.4");
  const card = frame.getByRole("main", { name: "Card" });
  await expect(card).toHaveText("This card could not be opened. Search for it again.");
  await link("build.w999.4");
  await expect(card).toHaveText("Loading…");
  await expect.poll(() => page.evaluate(() => (window as unknown as { __requests: { link?: string }[] }).__requests.some((r) => r.link === "w999.4"))).toBe(true);
  await expect(frame.getByText("is marked.")).toHaveCount(0);
});
