// An answer is held a few seconds before the orchestrator hears of it: the card stays, with Undo
// and a bar that empties, then the next card opens. u takes it back; Enter does not.
import { expect, test, type Page } from "@playwright/test";
import { FULL } from "../harness/fixtures";
import { actions, card, loaded, open, SHOTS } from "./harness";

const shot = (page: Page, name: string) => process.env.SCREENSHOTS && page.screenshot({ path: `${SHOTS}/${name}.png` });

for (const size of [
  { name: "desktop", width: 1440, height: 844 },
  { name: "phone", width: 390, height: 844 },
]) {
  test(`${size.name}: a held answer keeps its card with Undo until the hold ends`, async ({ page }) => {
    const { frame, errors } = await open(page, { width: size.width, height: size.height, link: "w2", extra: { hold: 2000 } });
    const main = await loaded(frame);
    const approve = () => main.locator("[data-actions]").getByRole("button", { name: "Approve plan" }).click();
    const sent = card(frame).getByRole("region", { name: "Your answer" });

    await approve();
    await expect(sent.locator("[data-hold-left]")).toHaveText(/^Sending in [12] s$/);
    await expect(sent.locator("[data-hold-bar]")).toBeVisible();
    await expect(main.getByRole("heading", { level: 3 })).toContainText(FULL.w2.title!);
    await shot(page, `undo-hold-${size.width}`);
    if (size.name === "phone") {
      const undo = (await sent.getByRole("button", { name: "Undo" }).boundingBox())!;
      expect(undo.height).toBeGreaterThanOrEqual(44);
      expect(undo.width).toBeGreaterThan(300);
      await expect(main.getByRole("button", { name: "Next card" })).toBeEnabled();
    }
    await page.keyboard.press("Enter"); // a second Enter takes nothing back
    await page.keyboard.press("u");
    await expect.poll(() => actions(page, "undo")).toEqual([{ key: "w2" }]);
    await expect(main.locator("[data-actions]").getByRole("button", { name: "Approve plan" })).toBeEnabled();

    // answered again and left alone: the next card opens once the hold ends
    await approve();
    await expect(sent.locator("[data-hold-left]")).toBeVisible();
    await expect(main.getByRole("heading", { level: 3 })).not.toContainText(FULL.w2.title!, { timeout: 6000 });
    expect(await actions(page, "undo")).toEqual([{ key: "w2" }]);
    expect(errors).toEqual([]);
  });
}
