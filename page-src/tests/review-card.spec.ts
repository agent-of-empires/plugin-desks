// A drafted PR review on one card, on a desktop and a phone: the review text and each inline
// comment in its own box, editable and skippable; a button sends only what changed.
import { expect, test } from "@playwright/test";
import { actions, card, loaded, open } from "./harness";

for (const size of [
  { name: "desktop", width: 1440, height: 844 },
  { name: "phone", width: 390, height: 844 },
]) {
  test(`${size.name}: the review text edited and a comment skipped go with the button`, async ({ page }) => {
    const { frame, errors } = await open(page, { payload: "review", link: "w34", width: size.width, height: size.height });
    const main = await loaded(frame);
    const list = main.getByRole("region", { name: "Drafted review" });
    await expect(list.getByRole("heading")).toHaveText("Drafted review");
    await expect(list.getByRole("textbox")).toHaveCount(4);
    await expect(list.locator("[data-reply-where]")).toHaveText(["src/plugins/index.rs:42", "src/plugins/index.rs:88", "docs/plugins.md"]);
    const text = list.getByRole("textbox", { name: "Review text" });
    expect(await text.evaluate((e) => e.scrollHeight - e.clientHeight), "all of the review text shows").toBeLessThanOrEqual(1);
    await text.fill("");
    await expect(main.getByRole("button", { name: "Request changes" })).toBeDisabled();
    await expect(main.locator("[data-replies-left]")).toHaveText("Review text is empty: write it, or skip it.");
    await text.fill("Please put the profile in the file's name.");
    await list.locator("[data-reply-skip='2']").check();
    await expect(list.getByRole("heading")).toHaveText("Drafted review · 2 changed");
    const w = await frame.locator("body").evaluate(() => document.scrollingElement!.scrollWidth);
    expect(w, "no sideways scroll").toBeLessThanOrEqual(size.width);
    await main.getByRole("button", { name: "Comment", exact: true }).click();
    await expect
      .poll(() => actions(page, "answer"))
      .toEqual([{ key: "w34", card: 2, button: "Comment", replies: [{ i: 0, body: "Please put the profile in the file's name." }, { i: 2, skip: true }] }]);
    expect(errors).toEqual([]);
  });
}

test("the record of an earlier review says what became of each part", async ({ page }) => {
  const { frame } = await open(page, { payload: "review", link: "w34" });
  const rec = card(frame).locator("[data-record='1']");
  await expect(rec.locator("[data-record-review]")).toHaveText("Drafted review: review text edited; comment 1 as drafted; comment 2 skipped.");
  await expect(rec.locator("[data-record-replies]")).toHaveCount(0);
});
