// HTML in card bodies and the item's context, on a desktop and a phone, dark and light: the
// context sits above the ask, a fold is a 44px target on touch, a wide table scrolls in its own
// box, and hostile markup neither covers the card's buttons nor runs.
import { expect, test } from "@playwright/test";
import { actions, loaded, open, pageFrame } from "./harness";

const SIZES = [
  { name: "desktop", width: 1440, height: 844 },
  { name: "phone", width: 390, height: 844 },
];

for (const theme of ["dark", "light"] as const)
  for (const size of SIZES) {
    test(`${theme} ${size.name}: the context by an HTML body, folds and a table that scrolls`, async ({ page }) => {
      const { frame, errors } = await open(page, { payload: "html", link: "w17", theme, width: size.width, height: size.height });
      const main = await loaded(frame);
      if (size.name === "phone") await main.getByRole("button", { name: "Context" }).click();
      const ctx = main.getByRole("region", { name: "Context" });
      await expect(ctx.locator('[data-ctx="about"]')).toContainText("caches it for an hour");
      const [c, b] = [(await ctx.boundingBox())!, (await main.locator("[data-body]").boundingBox())!];
      if (size.name === "phone") expect(c.y + c.height).toBeLessThanOrEqual(b.y);
      else expect(c.x).toBeGreaterThanOrEqual(b.x + b.width);
      await expect(main.locator("[data-callout=warn]")).toBeVisible();
      const summary = main.getByText("CI runs, 3 jobs");
      if (size.name === "phone") expect((await summary.boundingBox())!.height).toBeGreaterThanOrEqual(44);
      await summary.click();
      const table = main.locator(".md-table").first();
      await expect(table).toBeVisible();
      if (size.name === "phone") {
        const [sw, cw] = await table.evaluate((el) => [el.scrollWidth, el.clientWidth]);
        expect(sw, "the table scrolls in its own box").toBeGreaterThan(cw);
      }
      const w = await pageFrame(page).evaluate(() => document.scrollingElement!.scrollWidth);
      expect(w).toBeLessThanOrEqual(size.width);
      // the callout's tint and edge come from the theme
      const edge = await main.locator("[data-callout=warn]").evaluate((el) => getComputedStyle(el).borderLeftColor);
      expect(edge).not.toBe("rgba(0, 0, 0, 0)");
      expect(errors).toEqual([]);
    });

    test(`${theme} ${size.name}: hostile markup covers nothing and runs nothing`, async ({ page }) => {
      const dialogs: string[] = [];
      page.on("dialog", (d) => {
        dialogs.push(d.message());
        void d.dismiss();
      });
      const { frame, errors } = await open(page, { payload: "html", link: "w18", theme, width: size.width, height: size.height });
      const main = await loaded(frame);
      await expect(main.locator("[data-body]")).toContainText("Covered");
      if (size.name === "phone") await main.getByRole("button", { name: "Context" }).click();
      for (const sel of ["[data-body] .draft-md", "[data-context] .draft-md"]) {
        const n = await main.locator(sel).first().evaluate((el) =>
          el.querySelectorAll("button, input, select, form, iframe, svg, img, script, style, [style], [onclick], [tabindex]").length,
        );
        expect(n, sel).toBe(0);
      }
      const fixed = await main.locator("[data-body]").evaluate((el) =>
        [...el.querySelectorAll("*")].filter((x) => ["fixed", "absolute", "sticky"].includes(getComputedStyle(x).position)).length,
      );
      expect(fixed).toBe(0);
      // the card's own Merge is the one that takes the click (Playwright refuses a covered target)
      await main.locator("[data-actions]").getByRole("button", { name: "Merge" }).click({ timeout: 3000 });
      await expect.poll(async () => (await actions(page, "answer")).at(-1)).toEqual({ key: "w18", card: 1, button: "Merge" });
      expect(dialogs).toEqual([]);
      expect(errors).toEqual([]);
    });
  }
