// A review round's drafted replies on one card, on a desktop and a phone: each reply with its
// place and the comment it answers, to read, then edit or skip; Post all sends only what changed; an emptied reply
// is refused on the page; the record of an earlier round shows its count.
import { expect, test } from "@playwright/test";
import { actions, card, editReply, loaded, open } from "./harness";

const SIZES = [
  { name: "desktop", width: 1440, height: 844 },
  { name: "phone", width: 390, height: 844 },
];

for (const size of SIZES) {
  const o = { payload: "replies" as const, link: "w20", width: size.width, height: size.height };

  test(`${size.name}: every reply of the round on one card; Post all sends the edits and skips`, async ({ page }) => {
    const { frame, errors } = await open(page, o);
    const main = await loaded(frame);
    const list = main.getByRole("region", { name: "Drafted replies" });
    await expect(list.getByRole("heading")).toHaveText("3 drafted replies");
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
    await expect(list.getByRole("heading")).toHaveText("3 drafted replies · 2 changed");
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
    const list = main.getByRole("region", { name: "Drafted replies" });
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
  await expect(rec.locator("[data-record-replies]")).toHaveText("· 2 replies");
  await expect(rec.locator("[data-record-answer]")).toHaveText("You answered: Post all");
});

test("the header shows the PR's line from the desk's watch", async ({ page }) => {
  const { frame } = await open(page, { payload: "replies", link: "w20" });
  const line = card(frame).locator("[data-watch]");
  await expect(line).toHaveText("PR #6858: open · CI failing · 1 approval · 1 change request");
  await expect(line).toHaveAttribute("data-watch", "attention");
  await expect(card(frame).locator("[data-watch]")).toHaveCount(1);
});
