// Several PRs on an item and a stack, on a desktop and a phone: the card says which PR it acts
// on (each of a stack, bottom first), the item lists its PRs, and nothing runs off the edge.
import { expect, test } from "@playwright/test";
import { actions, loaded, open, pageFrame } from "./harness";

const SIZES = [
  { name: "desktop", width: 1440, height: 844 },
  { name: "phone", width: 390, height: 844 },
];

for (const size of SIZES) {
  test(`${size.name}: a merge card names its PR among the item's three`, async ({ page }) => {
    const { frame, errors } = await open(page, { payload: "prs", link: "w15", width: size.width, height: size.height });
    const main = await loaded(frame);
    const on = main.getByRole("region", { name: "Acts on" });
    await expect(on.getByRole("link", { name: "#81" })).toHaveAttribute("href", "https://github.com/acme/widgets/pull/81");
    await expect(main.getByRole("region", { name: "Pull requests" }).locator("[data-pr]")).toHaveCount(3);
    if (size.name === "phone") {
      const b = (await on.getByRole("link", { name: "#81" }).boundingBox())!;
      expect(b.height, "a tap target").toBeGreaterThanOrEqual(44);
    }
    const w = await pageFrame(page).evaluate(() => document.scrollingElement!.scrollWidth);
    expect(w).toBeLessThanOrEqual(size.width);
    expect(errors).toEqual([]);
  });

  test(`${size.name}: a stack shows bottom first and Open the stack sends the click`, async ({ page }) => {
    const { frame } = await open(page, { payload: "prs", link: "w16", width: size.width, height: size.height });
    const main = await loaded(frame);
    await expect(main.getByRole("region", { name: "Acts on" }).locator("[data-target]")).toHaveText([
      /build\/w16-api\s*into main/,
      /build\/w16-cli\s*into build\/w16-api/,
      /build\/w16-docs\s*into build\/w16-cli/,
    ]);
    await expect(main.getByText("feat: grok in the CLI")).toBeVisible();
    const bar = size.name === "phone" ? main.locator("[data-actions]") : main;
    await bar.getByRole("button", { name: "Open the stack" }).first().click();
    await expect.poll(async () => (await actions(page, "decide")).at(-1)).toMatchObject({ key: "w16", action: "open_stack" });
  });
}
