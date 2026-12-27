// An answer is held a few seconds before the orchestrator hears of it: the next card opens at once, and the bar under it
// says what was answered, with Undo. u takes it back too.
import { expect, test, type Page } from "@playwright/test";
import { deskPayload, FULL, reviewPayload } from "../harness/fixtures";
import { actions, DESK_META, loaded, open, pageFrame, SHOTS, tap } from "./harness";

const shot = (page: Page, name: string) => process.env.SCREENSHOTS && page.screenshot({ path: `${SHOTS}/${name}.png` });

for (const size of [
  { name: "desktop", width: 1440, height: 844 },
  { name: "phone", width: 390, height: 844 },
]) {
  test(`${size.name}: the next card opens at once, with an Undo that brings the answered one back as it was`, async ({ page }) => {
    const { frame, errors } = await open(page, { width: size.width, height: size.height, link: "w2", extra: { hold: 2000 } });
    const main = await loaded(frame);
    const title = main.getByRole("heading", { level: 3 });
    const reply = main.locator("[data-reply]");
    const approve = main.locator("[data-actions]").getByRole("button", { name: "Approve plan" });
    const given = frame.locator("[data-given]");
    await reply.evaluate((e: HTMLTextAreaElement) => {
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!.call(e, "after lunch");
      e.dispatchEvent(new Event("input", { bubbles: true }));
    });

    const at = (await approve.boundingBox())!;
    // a double click: neither the next card's buttons nor Undo take the second one
    await page.mouse.dblclick(at.x + 20, at.y + 16, { delay: 30 });
    await expect(title).not.toContainText(FULL.w2.title!);
    await expect(given).toContainText("You answered #52: Approve plan");
    expect(await actions(page, "answer")).toHaveLength(1);
    const places = () => main.locator("[data-actions], [data-body], [data-reply]").evaluateAll((l) => l.map((e) => JSON.stringify(e.getBoundingClientRect())));
    const during = await places();
    await shot(page, `undo-hold-${size.width}`);
    // in the place of the bar under the card, over nothing
    const box = (await given.boundingBox())!;
    const pane = (await main.locator(".scroll-box").first().boundingBox())!;
    expect(box.y).toBeGreaterThanOrEqual(pane.y + pane.height);
    expect(box.y + box.height).toBeLessThanOrEqual(size.height);
    const undo = given.getByRole("button", { name: "Undo" });
    if (size.name === "phone") expect((await undo.boundingBox())!.height).toBeGreaterThanOrEqual(44);
    await page.waitForTimeout(450);
    await main.evaluate((e) => new MutationObserver(() => e.querySelector("[data-sent]") && (document.title = "flash")).observe(e, { childList: true, subtree: true }));
    await undo.click();
    await expect.poll(() => actions(page, "undo")).toEqual([{ key: "w2" }]);
    await expect(title).toContainText(FULL.w2.title!);
    await expect(approve).toBeEnabled();
    await expect(reply).toHaveValue("after lunch");
    expect(await main.evaluate(() => document.title), "the sent answer shows in between").not.toBe("flash");

    // answered again: u takes it back too
    await approve.click();
    await expect(given).toBeVisible();
    await page.keyboard.press("u");
    await expect.poll(() => actions(page, "undo")).toHaveLength(2);
    await expect(approve).toBeEnabled();

    // and left alone: Undo goes, and nothing moves
    await page.waitForTimeout(450); // so soon after the last press there it would be the second one of a double click
    await approve.click();
    await expect(given).toBeVisible();
    const undoAt = (await given.getByRole("button", { name: "Undo" }).boundingBox())!;
    const shown = await title.textContent();
    await pageFrame(page).waitForFunction(() => !document.querySelector("[data-given]")); // looks at every frame: the press comes right after
    // a press too late for Undo reaches nothing that is back in its place
    await page.mouse.click(undoAt.x + undoAt.width - 15, undoAt.y + undoAt.height / 2);
    await page.waitForTimeout(300);
    expect(await title.textContent()).toBe(shown);
    expect(await places()).toEqual(during);
    expect(await actions(page, "undo")).toHaveLength(2);
    expect(errors).toEqual([]);
  });

  for (const one of [false, true])
    test(`${size.name}, ${one ? "one desk" : "many desks"}: after the last card the ${one ? "list" : "overview"} comes at once, with the same small Undo`, async ({ page }) => {
      const { frame, errors } = await open(page, {
        width: size.width, height: size.height, link: one ? "w2" : null, desk: one ? "build" : null, extra: { hold: 2000, review: { payload: { ...reviewPayload(), items: [] }, full: {} } },
        data: { payload: deskPayload(null, 1, "idle", ["w2", "w8", "w11"]), full: structuredClone(FULL) }, ...(one ? { meta: DESK_META.slice(0, 1), on: ["build"] } : {}),
      });
      if (!one && size.name === "phone") await frame.locator('[data-key="build:w2"]').click();
      const main = await loaded(frame);
      const reply = main.locator("[data-reply]");
      await reply.evaluate((e: HTMLTextAreaElement) => {
        Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!.call(e, "after lunch");
        e.dispatchEvent(new Event("input", { bubbles: true }));
      });
      const approve = main.locator("[data-actions]").getByRole("button", { name: "Approve plan" });
      const at = (await approve.boundingBox())!;
      await page.waitForTimeout(1000); // a card that opened by itself takes no press at first
      // a double click answers once
      await page.mouse.dblclick(at.x + 20, at.y + 16, { delay: 30 });
      const given = frame.locator("[data-given]");
      await expect(given).toContainText("You answered #52: Approve plan");
      await expect(frame.locator("[data-sent]")).toHaveCount(0);
      const calm = one ? frame.getByRole("navigation", { name: "Cards" }) : frame.locator("[data-need]", { hasText: "Nothing needs you" });
      await expect(calm).toBeVisible();
      // a row of its own at the bottom of the page: nothing is under it
      const box = (await given.boundingBox())!;
      const desk = (await frame.locator("#desk").boundingBox())!;
      expect([box.y >= desk.y + desk.height, box.y + box.height <= size.height]).toEqual([true, true]);
      await shot(page, `undo-last-${one ? "one-" : ""}${size.width}`);
      await page.waitForTimeout(450);
      const undo = given.getByRole("button", { name: "Undo" });
      await (size.name === "phone" ? tap(page, undo) : undo.click());
      await expect.poll(() => actions(page, "undo")).toEqual([{ key: "w2" }]);
      await expect(approve).toBeEnabled();
      await expect(reply).toHaveValue("after lunch");
      if (!one) await expect(frame.getByRole("heading", { name: size.name === "phone" ? "Build desk" : "All desks", level: 1 })).toBeAttached();

      await approve.click();
      await expect(given).toBeVisible();
      await expect(given).toHaveCount(0, { timeout: 4000 });
      await expect(calm).toBeVisible();
      expect(await actions(page, "undo")).toHaveLength(1);
      expect(errors).toEqual([]);
    });
}
