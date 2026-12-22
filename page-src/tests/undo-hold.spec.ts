// An answer is held a few seconds before the orchestrator hears of it: the next card opens at once, and a banner
// under the tabs says what was answered, with Undo. u takes it back too.
import { expect, test, type Page } from "@playwright/test";
import { FULL } from "../harness/fixtures";
import { actions, loaded, open, SHOTS } from "./harness";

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
    // in the middle right under the tabs, clear of what answers the next card
    const box = (await given.boundingBox())!;
    const tabs = (await frame.getByRole("tablist").boundingBox())!;
    expect(Math.abs(box.x + box.width / 2 - size.width / 2)).toBeLessThanOrEqual(1);
    expect(box.y - tabs.y - tabs.height).toBeGreaterThanOrEqual(0);
    expect(box.y - tabs.y - tabs.height).toBeLessThan(20);
    expect((await main.locator("[data-actions]").boundingBox())!.y).toBeGreaterThan(box.y + box.height);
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
    await approve.click();
    await expect(given).toBeVisible();
    await expect(given).toHaveCount(0, { timeout: 4000 });
    expect(await places()).toEqual(during);
    expect(await actions(page, "undo")).toHaveLength(2);
    expect(errors).toEqual([]);
  });
}
