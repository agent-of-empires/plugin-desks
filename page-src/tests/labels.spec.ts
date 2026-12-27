// The labels on the cards: a label opens as a list of its cards, on every desk, and one press answers the ticked ones.
import { expect, test, type Page } from "@playwright/test";
import { deskPayload, FULL, reviewPayload, summary } from "../harness/fixtures";
import type { Item } from "../src/types";
import { DESK_META, loaded, open, sentActions, SHOTS } from "./harness";

const shot = (page: Page, name: string) => process.env.SCREENSHOTS && page.screenshot({ path: `${SHOTS}/${name}.png` });
const DOCS = "merge when green";

const TITLES = ["Bump zod-lite to 4.1.3", "Bump date-kit to 2.0.8", "Bump tiny-router to 1.9.1", "Fix two dead links", "Bump md-render to 5.0.3", "Typos on the install page", "Correct the port number"];
const item = (i: number, labels: string[], buttons = ["Merge", "Hold"]): Item => ({
  ...FULL.w2, key: `x${i}`, num: 100 + i, title: TITLES[i % TITLES.length], note: `${i + 2} lines, checks pass`, state: "open", group: "need", updatedAt: "2026-12-10T13:00:00Z",
  card: { n: 1, at: `2026-12-10T1${i % 4}:00:00Z`, body: "Approved and green. Merge it?", buttons: buttons.map((label, at) => ({ label, ...(at ? {} : { rec: true }) })), labels } as Item["card"],
});
const desk = <T extends { items?: Item[] }>(payload: T, items: Item[]) => ({
  payload: { ...payload, focus: null, items: items.map(summary) }, full: Object.fromEntries(items.map((x) => [x.key, x])),
});
const some = () => ({
  build: [item(0, [DOCS]), item(1, [DOCS]), item(2, [DOCS]), item(3, [DOCS, "docs"]), item(7, ["docs"], ["Post", "Change it"])],
  review: [item(4, [DOCS]), item(5, [DOCS, "docs"])],
});
const start = (page: Page, size: { width: number; height: number }, { build, review } = some(), extra = {}) =>
  open(page, { ...size, desk: null, meta: DESK_META, data: desk(deskPayload(), build), extra: { hold: 2000, review: desk(reviewPayload(), review), ...extra } });
const answers = async (page: Page) => (await sentActions(page)).filter((a) => a.method === "answer" && a.params?.desk === "all").map((a) => a.params!);

test("desktop: the text of a box that takes no files stays where it is as the box opens", async ({ page }) => {
  const { frame } = await start(page, { width: 1440, height: 844 });
  await frame.getByRole("region", { name: "Labels" }).getByRole("button", { name: DOCS }).click();
  const box = frame.getByRole("textbox", { name: "Reply to the ticked cards" });
  const left = () => box.evaluate((e) => getComputedStyle(e).paddingLeft);
  const shut = await left();
  await box.click();
  await expect(box).toBeFocused();
  expect(await left()).toBe(shut);
});

for (const size of [
  { name: "desktop", width: 1440, height: 844 },
  { name: "phone", width: 390, height: 844 },
]) {
  test(`${size.name}: a label's ticked cards take one answer, and one Undo takes it back`, async ({ page }) => {
    const { frame, errors } = await start(page, size);
    const labels = frame.getByRole("region", { name: "Labels" });
    await expect(labels.locator("[data-label]")).toHaveText([/merge when green\s*6/, /docs\s*3/]);
    await shot(page, `labels-${size.name}-all`);
    await labels.getByRole("button", { name: DOCS }).click();
    const group = frame.locator("[data-group]");
    await expect(group.locator("[data-row]")).toHaveCount(6);
    await group.getByRole("checkbox", { name: TITLES[2] }).uncheck();
    const merge = group.locator("[data-button=Merge]");
    await expect(merge).toHaveText("Merge 5");
    const box = (await merge.boundingBox())!;
    expect(box.y + box.height).toBeLessThanOrEqual(size.height);
    if (size.name === "phone") {
      for (const b of [merge, group.locator("[data-row] label").first(), group.getByRole("button", { name: "Back" })]) {
        const at = (await b.boundingBox())!;
        expect(Math.min(at.width, at.height)).toBeGreaterThanOrEqual(44);
      }
    }
    await group.getByRole("textbox").fill("After lunch");
    await shot(page, `labels-${size.name}-group`);
    await merge.click();
    await expect(group.locator("[data-pressed]")).toContainText("Merge · 5 cards");
    await expect(group.locator("[data-row]")).toHaveCount(1);
    await expect(group.getByRole("textbox")).toHaveValue("");
    await shot(page, `labels-${size.name}-undo`);
    const [sent] = await answers(page);
    expect(sent).toMatchObject({ label: DOCS, button: "Merge", text: "After lunch" });
    expect(sent.cards).toHaveLength(5);
    await page.keyboard.press("u");
    await expect(group.locator("[data-row]")).toHaveCount(6);
    await expect(merge).toHaveText("Merge 5"); // the ticks are as they were, and the words
    await expect(group.getByRole("textbox")).toHaveValue("After lunch");
    expect(errors).toEqual([]);
  });

  test(`${size.name}: a card opens from the label, and its answer leads back to it`, async ({ page }) => {
    const { frame } = await start(page, size);
    await frame.locator("[data-label=docs]").click();
    const group = frame.locator("[data-group]");
    await expect(group.locator("[data-group-actions] button")).toHaveText(["Merge 2", "Hold 2", "Post 1", "Change it 1"]);
    await expect(group).toContainText("A button answers the ticked cards that have it.");
    await shot(page, `labels-${size.name}-mixed`);
    await group.getByRole("checkbox", { name: TITLES[5] }).uncheck();
    await group.getByRole("button", { name: `Open ${TITLES[3]}` }).click();
    const main = await loaded(frame);
    await main.locator("[data-actions]").getByRole("button", { name: "Hold" }).click();
    await expect(group.locator("[data-row]")).toHaveCount(2);
    await expect(group.getByRole("checkbox", { name: TITLES[5] })).not.toBeChecked();
  });
}

test("a card that changes while the label is open is not ticked, and one that changed on the way is named", async ({ page }) => {
  const { frame } = await start(page, { width: 1440, height: 844 });
  await frame.locator(`[data-label="${DOCS}"]`).click();
  const group = frame.locator("[data-group]");
  await expect(group.locator("[data-button=Merge]")).toHaveText("Merge 6");
  const change = (key: string) => page.evaluate((k) => { (window as never as { __HARNESS: { full: Record<string, Item> } }).__HARNESS.full[k].card!.n = 2; }, key);
  await change("x0");
  await expect(group.locator("[data-button=Merge]")).toHaveText("Merge 5", { timeout: 6000 });
  await group.getByRole("textbox").fill("After lunch");
  await change("x1");
  await group.locator("[data-button=Merge]").click();
  await expect(group.locator("[data-pressed]")).toContainText(`Sent to 4 of 5 cards. Not to ${TITLES[1]}`);
  await expect(group.getByRole("textbox")).toHaveValue("After lunch"); // for the one it did not reach
});

test("190 waiting cards: the label has them all, and one press answers them", async ({ page }) => {
  const { frame } = await start(page, { width: 390, height: 844 }, { build: Array.from({ length: 190 }, (_, i) => item(i, [DOCS])), review: [] });
  await frame.locator(`[data-label="${DOCS}"]`).click();
  const merge = frame.locator("[data-group] [data-button=Merge]");
  await expect(merge).toHaveText("Merge 190");
  await expect(merge).toBeInViewport();
  await merge.click();
  await expect(frame.locator("[data-pressed]")).toContainText("Merge · 190 cards");
});

test("with one desk the labels are over its list, and a card of the list closes the open one", async ({ page }) => {
  const { build } = some();
  const { frame } = await open(page, { meta: [DESK_META[0]], data: desk(deskPayload(), build) });
  await frame.locator(`[data-label="${DOCS}"]`).click();
  await expect(frame.locator("[data-group] [data-row]")).toHaveCount(4);
  // a card of the list leaves the label, also from a card opened there: its answer does not lead back
  await frame.getByRole("button", { name: `Open ${TITLES[0]}` }).click();
  await loaded(frame);
  await frame.locator("[data-key=x7]").click();
  await (await loaded(frame)).locator("[data-actions]").getByRole("button", { name: "Post" }).click();
  await expect(frame.getByRole("main", { name: "Card" })).not.toContainText("widgets#107");
  await expect(frame.locator("[data-group]")).toHaveCount(0);
});

test("the page loads after the last answer was read, and Undo says which label it is for", async ({ page }) => {
  const { frame } = await start(page, { width: 1440, height: 844 }, some(), { press: { sent: [], until: 0, said: { by: "x", note: "" } } });
  await frame.locator("[data-label=docs]").click();
  await frame.locator("[data-group] [data-button=Post]").click();
  await expect(frame.locator("[data-pressed]")).toContainText("Post · 1 card · docs");
});

test("a label can have the name of something every object has", async ({ page }) => {
  const names = ["__proto__", "constructor"];
  const { frame, errors } = await start(page, { width: 1440, height: 844 }, { build: [item(0, names), item(1, names)], review: [] });
  for (const name of names) {
    await frame.locator(`[data-label=${name}]`).click();
    const box = frame.locator("[data-group]").getByRole("textbox");
    await expect(box).toHaveValue("");
    await box.fill("Go");
    await expect(box).toHaveValue("Go");
  }
  expect(errors).toEqual([]);
});
