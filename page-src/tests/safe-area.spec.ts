// The strip an iPhone's home indicator lies over. aoe runs the page's frame under it, so the page keeps its own controls
// and the last lines of what scrolls clear of it. Chromium plays the inset: it shows what the page does with one, not
// that an iPhone gives one (WebKit: Page::unobscuredSafeAreaInsets, one value for every document of a page).
import { expect, test, type FrameLocator, type Locator, type Page } from "@playwright/test";
import { deskPage, loaded, open, pageFrame, tap, type Opts } from "./harness";
import { keysOf, SIDEWAYS, UPRIGHT } from "./iphone";

const INSET = { upright: 34, sideways: 21, tablet: 20 };

/** Sets the screen's bottom inset, and waits until the page has it. */
async function inset(page: Page, bottom: number) {
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("Emulation.setSafeAreaInsetsOverride", { insets: { bottom, bottomMax: bottom } });
  await expect
    .poll(() =>
      pageFrame(page).evaluate(() => {
        const probe = document.body.appendChild(document.createElement("div"));
        probe.style.cssText = "position:fixed;height:env(safe-area-inset-bottom,0px)";
        const { height } = probe.getBoundingClientRect();
        probe.remove();
        return height;
      }),
    )
    .toBe(bottom);
}

/** How far over the frame's bottom edge something ends. */
const under = (on: Locator) => on.evaluate((e) => innerHeight - e.getBoundingClientRect().bottom);

/** The room under it without an inset, and with one. */
async function both(page: Page, on: Locator, bottom: number) {
  await inset(page, 0);
  const without = await under(on);
  await inset(page, bottom);
  return { without, more: (await under(on)) - without };
}

for (const [what, size, bottom] of [
  ["upright", UPRIGHT, INSET.upright],
  ["sideways", SIDEWAYS, INSET.sideways],
] as const) {
  const at: Opts = { ...size, touch: true, link: "w1" };

  test(`${what}: the bar under a card ends over the home indicator, and at the keyboard with one up`, async ({ page }) => {
    const { frame } = await open(page, at);
    const bar = (await loaded(frame)).locator("[data-card-bar]");
    const ask = bar.getByRole("button", { name: "Ask the Build orchestrator" });
    const { without, more } = await both(page, ask, bottom);
    expect(more).toBe(bottom);
    // its surface still reaches the edge of the screen
    expect(await under(bar)).toBe(0);

    await tap(page, ask);
    await expect(frame.locator("[data-sheet]")).toBeVisible();
    // as aoe does: the frame ends where the keyboard begins, the inset included (PluginPageView.tsx)
    await page.locator("#page").evaluate((f, keys) => (f.style.marginBottom = `${keys}px`), keysOf(size));
    await expect.poll(() => under(ask)).toBe(without);
    await page.locator("#page").evaluate((f) => (f.style.marginBottom = ""));
    await frame.locator("[data-sheet]").getByRole("button", { name: "Cancel" }).click();
    await expect.poll(() => under(ask)).toBe(without + bottom);
  });

  test(`${what}: a picture's words end over the home indicator`, async ({ page }) => {
    const { frame } = await open(page, { ...at, link: "w3" });
    await (await loaded(frame)).getByRole("button", { name: /: view full size$/ }).first().click();
    const words = frame.locator("[data-media-full] > :last-child > :first-child");
    const { without, more } = await both(page, words, bottom);
    expect(without + more).toBeGreaterThan(bottom);
  });
}

const boxes: [string, Opts, (f: FrameLocator) => Promise<Locator>][] = [
  ["a desk's cards", {}, async (f) => f.getByRole("navigation", { name: "Cards" })],
  ["all desks", { desk: null }, async (f) => f.getByRole("main", { name: "All desks" })],
  ["Manage desks", { desk: "manage" }, async (f) => f.getByRole("main", { name: "Manage desks" })],
  [
    "the instructions",
    {},
    async (f) => {
      await (await deskPage(f)).getByRole("button", { name: "Instructions" }).click();
      return f.getByRole("article", { name: "Desk instructions" });
    },
  ],
];
for (const [what, o, find] of boxes)
  test(`${what}: the last line can be scrolled over the home indicator`, async ({ page }) => {
    const { frame } = await open(page, { ...SIDEWAYS, touch: true, ...o });
    const box = await find(frame);
    const end = async () => {
      await box.evaluate((e) => e.scrollTo(0, e.scrollHeight));
      expect(await box.evaluate((e) => e.scrollTop), "it scrolls").toBeGreaterThan(0);
      return under(box.locator(":scope > :last-child"));
    };
    await inset(page, 0);
    const without = await end();
    await inset(page, INSET.sideways);
    expect((await end()) - without).toBe(INSET.sideways);
  });

test("sideways: the desk page's buttons end over the home indicator", async ({ page }) => {
  const { frame } = await open(page, { ...SIDEWAYS, height: 260, touch: true });
  expect((await both(page, (await deskPage(frame)).getByRole("button", { name: "Pause" }), INSET.sideways)).more).toBe(INSET.sideways);
});

test("a tablet: the boxes end over the home indicator, not a gap and an inset", async ({ page }) => {
  const { frame } = await open(page, { width: 1024, height: 768, touch: true, link: "w1" });
  const { without, more } = await both(page, await loaded(frame), INSET.tablet);
  expect(without + more).toBe(INSET.tablet);
});
