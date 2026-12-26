// A change to the desk instructions is a card like any other: on All, with what it changes, whole, on a phone too.
import { expect, test, type Page } from "@playwright/test";
import { deskPayload, FULL, summary } from "../harness/fixtures";
import type { Item } from "../src/types";
import { DESK_META, open, pageFrame, sentActions, SHOTS } from "./harness";

const shot = (page: Page, name: string) => process.env.SCREENSHOTS && page.screenshot({ path: `${SHOTS}/${name}.png` });
const TITLE = "Change to the desk instructions";
const DIFF = [
  "@@ -12,3 +12,4 @@",
  " ## Merges",
  "-- Ask before every merge.",
  "+- Merge a PR that only changes docs/ once its checks pass.",
  "+- Ask before every other merge.",
  " - Squash, never rebase.",
].join("\n");
const WIDE = `${DIFF}\n+- See https://example.com/${"a-long-path/".repeat(40)}\n+${"x".repeat(400)}\n${Array.from({ length: 40 }, (_, i) => `+- line ${i}`).join("\n")}\n+- the last line`;

const start = (page: Page, width: number, diff: string) => {
  const change: Item = {
    key: "x1", title: TITLE, stage: "new", state: "open", group: "need", updatedAt: "2026-12-10T13:00:00Z", feed: [], history: [],
    card: { n: 2, body: "You said Merge on nine docs PRs in a row, so I would merge those without a card.", buttons: [{ label: "Approve" }, { label: "Discard" }], diff },
  };
  const items = [change, FULL.w2];
  return open(page, {
    width, desk: null, meta: DESK_META, extra: { hold: 60_000 },
    data: { payload: { ...deskPayload(), focus: null, items: items.map(summary) }, full: Object.fromEntries(items.map((x) => [x.key, x])) },
  });
};

for (const size of [{ name: "desktop", width: 1280 }, { name: "phone", width: 390 }]) {
  test(`${size.name}: it is on All, shows what changes, and is approved and taken back like any card`, async ({ page }) => {
    const { frame, errors } = await start(page, size.width, DIFF);
    if (size.name === "phone") await frame.getByRole("button", { name: TITLE }).click();
    const card = frame.getByRole("main", { name: "Card" });
    const change = card.getByRole("region", { name: "Proposed change" });
    await expect(change).toContainText("+- Ask before every other merge.");
    await shot(page, `instruction-card-${size.name}`);
    // no button is the recommended one, so a shortcut approves nothing
    await expect(card.locator("[data-primary]")).toHaveCount(0);
    await card.getByRole("button", { name: "Approve" }).click();
    const undo = frame.getByRole("button", { name: "Undo" });
    await expect(undo).toBeVisible();
    expect((await sentActions(page)).filter((a) => a.method === "answer").map((a) => a.params)).toMatchObject([{ desk: "build", key: "x1", card: 2, button: "Approve", diff: true }]);
    await page.keyboard.press("u"); // a click so soon would be the second one of a double click
    await expect(undo).toHaveCount(0);
    await expect.poll(async () => (await sentActions(page)).filter((a) => a.method === "undo").map((a) => a.params?.key)).toEqual(["x1"]);
    expect(errors).toEqual([]);
  });

  test(`${size.name}: a long change with wide lines shows whole`, async ({ page }) => {
    const { frame } = await start(page, size.width, WIDE);
    if (size.name === "phone") await frame.getByRole("button", { name: TITLE }).click();
    const change = frame.getByLabel("Change", { exact: true });
    await expect(change).toContainText("the last line");
    expect(await change.evaluate((e) => [e.scrollWidth <= e.clientWidth, e.scrollHeight <= e.clientHeight])).toEqual([true, true]);
    expect(await pageFrame(page).evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await change.getByText("the last line").scrollIntoViewIfNeeded();
    await expect(change.getByText("the last line")).toBeInViewport();
    await shot(page, `instruction-card-wide-${size.name}`);
  });
}
