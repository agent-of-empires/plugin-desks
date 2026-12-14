// The Review desk on a phone, on a real aoe (iPhone emulation): the card's buttons are tap
// targets that fit, and tapping the recommended one again and again posts one review with the
// drafted text the card showed.
import { readFileSync } from "node:fs";
import { expect, test } from "@playwright/test";
import { deskFrame, openDesk, reviewItem, reviewsOf, shot, STATE, until } from "./rig";

test("phone: tap the recommended button, then again and again: one review with the shown text", async ({ page }, info) => {
  const n = info.project.name === "review-iphone-webkit" ? 22 : 19;
  const shown: string = JSON.parse(readFileSync(`${STATE}/review-drafts.json`, "utf8"))[String(n)].draft;
  const key = reviewItem(n)!.key;
  const { frame, errors } = await openDesk(page, key, "review");
  const main = frame.getByRole("main", { name: "Card" });
  await expect(main.locator("article")).toHaveAttribute("aria-label", new RegExp(`#${n} `));
  await expect(frame.getByText("Loading the full card…")).toHaveCount(0);
  await expect(main).toContainText(shown);

  // the buttons fit the phone, as tap targets
  const ask = main.getByRole("region", { name: "Your answer" });
  const approve = ask.getByRole("button", { name: "Approve", exact: true });
  await approve.scrollIntoViewIfNeeded();
  await expect(approve).toBeVisible();
  await expect(approve).toHaveAttribute("data-primary", "true");
  for (const b of await ask.locator("[data-actions] button").all()) expect((await b.boundingBox())!.height).toBeGreaterThanOrEqual(44);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await shot(page, `${info.project.name}-card`);

  // a real tap, then two more synthetic taps on the same button at once: one answer, one post
  await approve.tap();
  const f = await deskFrame(page);
  await f.evaluate(() => {
    const b = [...document.querySelectorAll("[data-actions] button")].find((x) => x.textContent?.trim() === "Approve");
    for (let i = 0; i < 2; i++) b?.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true }));
  });
  await until(key, (it) => it.state === "done", "the approval posted", 60_000, "review");
  await shot(page, `${info.project.name}-done`);
  const posted = reviewsOf(n);
  expect(posted).toHaveLength(1);
  expect(posted[0].body).toMatchObject({ event: "APPROVE", body: shown });
  expect(errors).toEqual([]);
});
