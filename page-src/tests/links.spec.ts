// Links in a card: one click, Enter, a middle click or Ctrl and a click asks the dashboard to open the address, from
// the click itself; the frame stays where it is. An aoe without openUrl leaves them as text.
import { expect, test, type Page } from "@playwright/test";
import { FULL, payloadFor } from "../harness/fixtures";
import { loaded, open, pageFrame } from "./harness";

const BODY = "Read [the fix](https://example.com/fix), then [github.com/acme/widgets](https://evil.example/login). Or [write](mailto:a@example.com).";

async function openCard(page: Page, width: number, extra = {}) {
  const full = structuredClone(FULL);
  full.w3.card!.body = BODY;
  const r = await open(page, { width, height: 844, link: "w3", data: { payload: payloadFor("desk"), full }, extra });
  return { ...r, main: await loaded(r.frame) };
}
const sent = (page: Page) =>
  page.evaluate(() => (window as unknown as { __actions: { openUrl?: string; active?: boolean }[] }).__actions.filter((a) => a.openUrl));

for (const [name, width] of [["desktop", 1440], ["phone", 390]] as const)
  test(`${name}: every way to follow a link opens it in a new tab, and the desk stays`, async ({ page }) => {
    const { main, errors } = await openCard(page, width);
    const at = pageFrame(page).url();
    const fix = main.getByRole("link", { name: "the fix" });
    await expect(fix).toHaveAttribute("title", "https://example.com/fix");
    await fix.click();
    await fix.click({ button: "middle" });
    await fix.click({ modifiers: ["ControlOrMeta"] });
    await fix.focus();
    await page.keyboard.press("Enter");
    await expect.poll(() => sent(page)).toEqual(Array(4).fill({ openUrl: "https://example.com/fix", active: true }));
    await main.locator("a[data-pr-link]").first().click();
    await expect.poll(async () => (await sent(page)).at(-1)?.openUrl).toMatch(/^https:\/\/github\.com\//);
    await expect(main.getByText("github.com/acme/widgets (evil.example)")).toBeVisible();
    await expect(main.getByText("the fix (example.com)")).toBeVisible();
    await expect(main.getByRole("link", { name: "write" })).toHaveCount(0);
    expect(pageFrame(page).url()).toBe(at);
    expect(page.context().pages()).toHaveLength(1);
    expect(errors).toEqual([]);
  });

test("an aoe without openUrl: links are text with their address, and an item's link has its copy button", async ({ page }) => {
  const { main } = await openCard(page, 1440, { noOpenUrl: true });
  await expect(main.getByTitle("https://example.com/fix")).toHaveText("the fix");
  await expect(main.getByRole("link", { name: "the fix" })).toHaveCount(0);
  await expect(main.getByText("(evil.example)")).toBeVisible();
  await expect(main.getByRole("button", { name: /^Copy https:\/\/github/ }).first()).toBeVisible();
  await main.locator("a[data-pr-link]").first().click();
  expect(await sent(page)).toEqual([]);
});
