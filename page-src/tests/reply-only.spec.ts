// A typed reply on a card with buttons, on a desktop and a phone: it sends on its own, and the
// buttons stay where they were.
import { expect, test } from "@playwright/test";
import { actions, loaded, open } from "./harness";

for (const [name, width, height] of [["desktop", 1440, 844], ["phone", 390, 844]] as const)
  test(`${name}: a reply alone answers a card with buttons`, async ({ page }) => {
    const { frame, errors } = await open(page, { link: "w2", width, height });
    const main = await loaded(frame);
    const only = main.getByRole("button", { name: "Send reply only" });
    const approve = main.getByRole("button", { name: "Approve plan" });
    await expect(only).toHaveCount(0);
    await main.getByRole("textbox", { name: /Reply on/ }).fill("Do step 3 first, then show me again.");
    await expect(approve).toHaveAttribute("data-primary", "true");
    const [a, b] = [(await approve.boundingBox())!, (await only.boundingBox())!];
    expect(b.y > a.y || b.x > a.x, "after the card's own buttons").toBe(true);
    expect(b.x + b.width).toBeLessThanOrEqual(width);
    if (name === "phone") expect(b.height).toBeGreaterThanOrEqual(44);
    await only.click();
    await expect.poll(() => actions(page, "answer")).toEqual([{ key: "w2", card: 1, text: "Do step 3 first, then show me again." }]);
    await expect(frame.locator('[data-key="w2"] [data-chip="answered"]')).toHaveCount(1);
    expect(errors).toEqual([]);
  });
