// A review round's drafted replies on one card, on a desktop and a phone: each reply with its
// place and the comment it answers, to read, then edit or skip; Post all sends only what changed; an emptied reply
// is refused on the page; the record of an earlier round shows its count.
import { expect, test, type Locator } from "@playwright/test";
import { FULL, payloadFor } from "../harness/fixtures";
import { actions, card, drafts, editReply, loaded, open } from "./harness";

const SIZES = [
  { name: "desktop", width: 1440, height: 844 },
  { name: "phone", width: 390, height: 844 },
];

for (const size of SIZES) {
  const o = { payload: "replies" as const, link: "w20", width: size.width, height: size.height };

  test(`${size.name}: every reply of the round on one card; Post all sends the edits and skips`, async ({ page }) => {
    const { frame, errors } = await open(page, o);
    const main = await loaded(frame);
    const list = await drafts(main);
    await expect(list.getByRole("heading")).toHaveText("3 drafted replies · PR #6858");
    await expect(list.locator("[data-reply-where]")).toHaveText([
      "PR #6858 · review thread · src/index.rs:42",
      "PR #6858 · comment on the PR",
      "PR #6858 · comment on the PR",
    ]);
    // the link to what a reply answers: a desktop's, a phone shows the quote alone
    if (size.name === "phone") await expect(list.locator("[data-reply-item='1'] a")).toHaveCount(0);
    else await expect(list.locator("[data-reply-item='1'] a")).toHaveAttribute("href", "https://github.com/acme/widgets/pull/6858#discussion_r555");
    await expect(list.locator("[data-reply-quote='1']")).toContainText("carol");
    await expect(list.getByRole("textbox")).toHaveCount(0);
    await expect(list.locator("[data-reply-text='3']")).toHaveText("Rebased on main; CI is green.");
    await editReply(frame, list, 2, "Good catch. The TTL is a setting now.");
    await expect(list.locator("[data-reply-item='2']")).toContainText("Edited");
    await list.locator("[data-reply-skip='3']").check();
    await expect(list.locator("[data-reply-edit='3']")).toHaveCount(0);
    await expect(list.getByRole("heading")).toHaveText("3 drafted replies · PR #6858 · 1 edited · 1 skipped");
    const w = await frame.locator("body").evaluate(() => document.scrollingElement!.scrollWidth);
    expect(w, "no sideways scroll").toBeLessThanOrEqual(size.width);
    await main.getByRole("button", { name: "Post all" }).click();
    await expect
      .poll(() => actions(page, "answer"))
      .toEqual([{ key: "w20", card: 4, button: "Post all", replies: [{ i: 2, body: "Good catch. The TTL is a setting now." }, { i: 3, skip: true }] }]);
    expect(errors).toEqual([]);
  });

  test(`${size.name}: an emptied reply is refused, and Use the draft puts it back`, async ({ page }) => {
    const { frame } = await open(page, o);
    const main = await loaded(frame);
    const list = await drafts(main);
    await editReply(frame, list, 1, "   ");
    await expect(main.getByRole("button", { name: "Post all" })).toBeDisabled();
    await expect(main.locator("[data-replies-left]")).toHaveText("Reply 1 is empty: write it, or skip it.");
    await editReply(frame, list, 1, "Something else.");
    await list.locator("[data-reply-reset='1']").click();
    await expect(list.locator("[data-reply-text='1']")).toHaveText("Fixed in abc1234: the cache now keys on the profile.");
    await main.getByRole("button", { name: "Post all" }).click();
    await expect.poll(() => actions(page, "answer")).toEqual([{ key: "w20", card: 4, button: "Post all" }]);
  });
}

test("the record of an earlier round shows how many replies it held", async ({ page }) => {
  const { frame } = await open(page, { payload: "replies", link: "w20" });
  const rec = card(frame).locator("[data-record='3']");
  await expect(rec.locator("[data-record-replies]")).toHaveText("With 2 drafted replies.");
  await expect(rec.locator("[data-record-answer]")).toHaveText("Post all");
});

test("the header shows the PR's line from the desk's watch", async ({ page }) => {
  const { frame } = await open(page, { payload: "replies", link: "w20" });
  const line = card(frame).locator("[data-watch]");
  await expect(line).toHaveText("PR #6858 · The desk: fix CI, answer robin");
  await expect(card(frame).locator("[data-prs]")).toHaveCount(0);
  const two = await line.evaluate((e) => {
    e.firstChild!.textContent = "PR #6858 · The desk: answer carol, ask dana to look again, fix CI on #13, check #99 (unreadable) ";
    return [e.getBoundingClientRect().height, parseFloat(getComputedStyle(e).lineHeight)];
  });
  expect(two[0]).toBeLessThanOrEqual(Math.max(44, 2 * two[1] + 1));
  await line.click();
  await expect(card(frame).locator("[data-prs]")).toContainText("1 approval");
  await expect(line).toHaveAttribute("data-watch", "attention");
  await expect(card(frame).locator("[data-watch]")).toHaveCount(1);
});

const PARAGRAPHS = "The key holds the profile now.\n\nA test switches between two profiles and reads the cache again.\n\nThe old file stays where it is.";

for (const size of SIZES)
  test(`${size.name}: a cut reply, comment or card fades and shows all of it on a button; one that fits has none`, async ({ page }) => {
    const full = structuredClone(FULL);
    full.w20.card!.body = "A line of the round's summary.\n".repeat(40);
    const replies = full.w20.card!.replies!;
    replies[0].body = PARAGRAPHS;
    replies[0].quote!.text = "Two profiles read one cache. ".repeat(40);
    // over the length that may be cut; its three lines have room on a wide card in any font, and wrap on a phone
    replies[1].body = Array(3).fill("Good catch, it is a setting now. The default is still the old value of 60 seconds.").join("\n");
    const { frame } = await open(page, { link: "w20", width: size.name === "phone" ? size.width : 1600, height: size.height, data: { payload: payloadFor("replies"), full } });
    const main = await loaded(frame);
    await drafts(main);
    const first = main.locator("[data-reply-item='1']");
    const masked = (l: Locator) => l.evaluate((e) => getComputedStyle(e).maskImage !== "none");
    for (const [scope, label, text] of [
      [main.locator("[data-body]"), "Show all", main.locator("[data-body] > div")],
      [first, "Show all of what carol wrote", first.locator("[data-reply-quote] p")],
      [first, /^Show all of Reply 1/, first.locator("[data-reply-text]")],
    ] as const) {
      const all = scope.getByRole("button", { name: label });
      await expect(all).toHaveAttribute("aria-expanded", "false");
      expect(await masked(text)).toBe(true);
      if (size.name === "phone") expect((await all.boundingBox())!.height).toBeGreaterThanOrEqual(44);
      const before = (await text.boundingBox())!.height;
      await all.focus();
      await page.keyboard.press("Enter");
      const less = scope.getByRole("button", { name: typeof label === "string" ? label.replace("all", "less") : /^Show less of Reply 1/ });
      await expect(less).toBeFocused();
      await expect(less).toHaveAttribute("aria-expanded", "true");
      expect(await masked(text)).toBe(false);
      expect((await text.boundingBox())!.height).toBeGreaterThan(before);
      await less.click();
      expect((await text.boundingBox())!.height).toBe(before);
    }
    const second = main.locator("[data-reply-item='2']");
    await expect(second.getByRole("button", { name: /^Show all of Reply 2/ })).toHaveCount(size.name === "phone" ? 1 : 0);
    expect(await masked(second.locator("[data-reply-text]"))).toBe(size.name === "phone");
  });

for (const size of SIZES)
  test(`${size.name}: the drafts start folded, open with the keyboard, stay as left, and an empty one opens them`, async ({ page }) => {
    const { frame, errors } = await open(page, { payload: "replies", link: "w20", width: size.width, height: size.height });
    const main = await loaded(frame);
    const list = main.getByRole("region", { name: "Drafted replies" });
    const line = list.locator("summary");
    const first = list.locator("[data-reply-item='1']");
    await expect(line).toHaveText("3 drafted replies · PR #6858");
    await expect(first).toBeHidden();
    await expect(main.getByRole("button", { name: "Post all" })).toBeEnabled();
    if (size.name === "phone") expect((await line.boundingBox())!.height).toBeGreaterThanOrEqual(44);
    await line.focus();
    await page.keyboard.press("Enter");
    await expect(first).toBeVisible();
    await expect(line).toBeFocused();
    // folded again, the line still says what was changed
    await editReply(frame, list, 2, "The TTL is a setting now.");
    await list.locator("[data-reply-skip='3']").check();
    await line.click();
    await expect(first).toBeHidden();
    await expect(line).toHaveText("3 drafted replies · PR #6858 · 1 edited · 1 skipped");
    await line.click();
    // another card and back
    const go = async (key: string) => {
      if (size.name === "phone") await main.getByRole("button", { name: "Back to the cards" }).click();
      await frame.getByRole("navigation", { name: "Cards" }).locator(`[data-key="${key}"]`).click();
    };
    await go("w1");
    await expect(list).toHaveCount(0);
    await go("w20");
    await expect(first).toBeVisible();
    // one that holds up the answer can't be folded away
    await editReply(frame, list, 1, " ");
    await expect(main.getByRole("button", { name: "Post all" })).toBeDisabled();
    await line.click();
    await expect(first).toContainText("Empty: write it, or skip it.");
    await expect(first).toBeVisible();
    expect(errors).toEqual([]);
  });
