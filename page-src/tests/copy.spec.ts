// The copy button of a text block in a card, in aoe's sandboxed frame over plain http, where only the old way of copying is there.
import { expect, test } from "@playwright/test";
import { FULL, payloadFor } from "../harness/fixtures";
import { loaded, open, openReply } from "./harness";

const CODE = `aoe add ~/code/widgets -w build/w2-dry-run --base-branch main --title "Dry run" # ${"and more words ".repeat(12)}`.trim();
const BODY = ["Run this on your computer:", "", "```sh", `$ ${CODE}`, "```", "", "Then send this:", "", "```", "Hi Dana,", "x".repeat(200), "```"].join("\n");

for (const size of [{ name: "desktop", width: 1440, height: 844 }, { name: "phone", width: 390, height: 844 }])
  test(`${size.name}: a tap copies the whole block and says so in its place`, async ({ page }) => {
    const full = structuredClone(FULL);
    full.w2.card!.body = BODY;
    const { frame, errors } = await open(page, { data: { payload: payloadFor("desk"), full }, link: "w2", width: size.width, height: size.height });
    const main = await loaded(frame);
    const [one, two] = [main.locator(".md-block").nth(0), main.locator(".md-block").nth(1)];
    const button = one.getByRole("button", { name: /^Copy aoe add/ });
    const [b, box] = [(await button.boundingBox())!, (await one.boundingBox())!];
    if (size.name === "phone") expect(Math.min(b.width, b.height)).toBeGreaterThanOrEqual(44);
    for (const pre of await main.locator(".md-block pre").all())
      expect(await pre.evaluate((el) => el.scrollWidth <= el.clientWidth), "long lines wrap").toBe(true);
    const text = (await two.locator("pre").boundingBox())!;
    expect(text.x + text.width, "beside the button").toBeLessThanOrEqual((await two.getByRole("button").boundingBox())!.x);

    await button.click();
    await expect(one.getByText("Copied").first()).toBeVisible();
    expect(await one.boundingBox(), "nothing moves").toEqual(box);
    await expect(one.getByText("Copied")).toHaveCount(0);
    if (size.name === "phone") await main.locator("[data-write]").click();
    const reply = size.name === "phone" ? frame.locator("[data-sheet]").getByRole("textbox") : await openReply(main);
    await reply.focus();
    await page.keyboard.press("ControlOrMeta+v");
    await expect(reply).toHaveValue(CODE);
    expect(errors).toEqual([]);
  });
