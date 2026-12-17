// On a phone the keyboard covers the lower half of the page, which the page cannot see: every field that opens it
// moves clear of it (src/keyboard.ts).
import { readdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, test, type FrameLocator, type Locator, type Page } from "@playwright/test";
import { DESK_META, DRAFT, loaded, menu, open, pageFrame, STARTERS, tap, type Opts } from "./harness";

const UPRIGHT = { width: 390, height: 844 };
const SIDEWAYS = { width: 844, height: 390 };
/** where an iPhone's keyboard starts, with the bar above its keys */
const KEYS = { upright: 844 - 390, sideways: 390 - 209 };
const TEXT = 'textarea, input:not([type="checkbox"], [type="radio"]), [contenteditable]';

const OWN = { id: "releases", title: "Release desk", icon: "rocket", own: true };
const CAP = { v: 1, items: [], focus: null, orch: { status: "idle" }, sessions: [], ctx: { rev: 1, cap: 3 }, desk: { id: "build", title: "Build desk" } };

/** Every place in the source with a text field, by its label, where the page shows it, and the button that sends it. */
const PLACES: { on: string; fields: (string | RegExp)[]; send: string; opts: Opts; to?: (frame: FrameLocator) => Promise<unknown> }[] = [
  { on: "a card's questions", fields: [/: your own answer$/, /^Reply on/], send: "Submit", opts: { link: "w1" }, to: loaded },
  { on: "a card's drafted replies", fields: [/^Reply 1: /], send: "Post all", opts: { link: "w20", payload: "replies" }, to: loaded },
  {
    on: "a new desk's form", fields: ["Name", "What it does for you", /^Repositories/], send: "Design the desk",
    opts: { desk: "manage", desks: { starters: STARTERS } },
    to: (frame) => frame.getByRole("checkbox", { name: /Build your own/ }).check(),
  },
  {
    on: "a change to a desk", fields: [/^What should change/], send: "Draft the change",
    opts: { desk: "manage", meta: [...DESK_META, OWN], on: ["build", "review", "releases"] },
    to: (frame) => frame.getByRole("button", { name: "Edit the Release desk" }).click(),
  },
  {
    on: "a designer's draft", fields: [/^Ask for a change/], send: "Ask for the change",
    opts: { desk: "manage", desks: { designs: [{ ...OWN, n: 1, state: "ready" }], design: { n: 1, rev: "r1", asked: 1, draft: DRAFT } } },
  },
  { on: "a desk's menu", fields: [/^Sessions at a time/], send: "Save", opts: { data: { payload: CAP as never, full: {} } }, to: menu },
];

/** Turns the phone, and waits until the page has drawn itself anew. */
async function turn(page: Page, size: typeof UPRIGHT) {
  await page.setViewportSize(size);
  await pageFrame(page).waitForFunction((w) => innerWidth === w, size.width);
  await drawn(page);
}
const drawn = (page: Page) => pageFrame(page).evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));

async function clear(field: Locator, line: number, what: string) {
  await expect.poll(async () => {
    const b = (await field.boundingBox())!;
    return b.y >= 0 && b.y + b.height <= line ? "clear" : `from ${Math.round(b.y)} to ${Math.round(b.y + b.height)}, the keyboard starts at ${line}`;
  }, { message: what, timeout: 1500 }).toBe("clear");
}

test("the walk below has every text field of the page", () => {
  const src = fileURLToPath(new URL("../src/", import.meta.url));
  const inSource = readdirSync(src, { recursive: true, encoding: "utf8" })
    .filter((f) => /(?<!\.test)\.tsx$/.test(f))
    .flatMap((f) => readFileSync(src + f, "utf8").match(/<(?:input|textarea)\b[\s\S]*?\/>|contentEditable/g) || [])
    .filter((tag) => !/type=("checkbox"|"radio"|\{type\})/.test(tag));
  expect(inSource, "a text field was added or removed: change PLACES").toHaveLength(PLACES.flatMap((p) => p.fields).length);
});

for (const { on, fields, send, opts, to } of PLACES)
  test(`${on}: every field and its button come clear of the keyboard, and stay so when the phone is turned`, async ({ page }) => {
    const { frame } = await open(page, { ...UPRIGHT, extra: { strip: true }, ...opts });
    await to?.(frame);
    for (const name of fields) await expect(frame.getByLabel(name).first()).toBeVisible();
    const all = frame.locator(TEXT);
    for (let i = 0; i < (await all.count()); i++) {
      const field = all.nth(i);
      await field.evaluate((e) => e.scrollIntoView({ block: "end" }));
      await tap(page, field);
      await expect(field).toBeFocused();
      const name = (await field.getAttribute("aria-label")) || `field ${i + 1}`;
      await clear(field, KEYS.upright, name);
      await turn(page, SIDEWAYS);
      await clear(field, KEYS.sideways, `${name}, the phone on its side`);
      await turn(page, UPRIGHT);
      await clear(field, KEYS.upright, `${name}, upright again`);
      const button = frame.getByRole("button", { name: send, exact: true });
      await button.evaluate((e) => e.scrollIntoView({ block: "start" }));
      await clear(button, KEYS.upright, `${send}, from ${name}`);
      await field.evaluate((e) => (e as HTMLElement).blur());
    }
  });

test("a text that grows past the keyboard while it is typed stays clear of it", async ({ page }) => {
  const { frame } = await open(page, { ...UPRIGHT, extra: { strip: true }, payload: "review", link: "w34" });
  const text = (await loaded(frame)).getByRole("textbox", { name: "Review text" });
  await text.fill("Short.");
  await tap(page, text);
  for (let i = 0; i < 25; i++) await page.keyboard.press("Enter");
  await page.keyboard.type("The end.");
  await clear(text, KEYS.upright, "the review text");
  expect(await text.evaluate((e) => e.scrollHeight - e.clientHeight - e.scrollTop), "its last line shows").toBeLessThan(24);
});

for (const [what, size, act] of [
  ["a click on a desktop", { width: 1440, height: 420 }, (_: Page, on: Locator) => on.click()],
  ["a click in a small window on a desktop", { width: 600, height: 420 }, (_: Page, on: Locator) => on.click()],
  ["a Tab on a phone's hardware keyboard", UPRIGHT, async (page: Page, on: Locator) => {
    await on.evaluate((e) => e.closest("[data-option]")!.querySelector("input")!.focus());
    await page.keyboard.press("Tab");
  }],
  ["a tap on a choice", UPRIGHT, (page: Page, on: Locator) => tap(page, on.locator("xpath=preceding-sibling::label/input"))],
] as const)
  test(`${what} moves nothing`, async ({ page }) => {
    const { frame } = await open(page, { ...size, link: "w1" });
    const main = await loaded(frame);
    const field = main.getByLabel(/: your own answer$/).last();
    await field.evaluate((e) => e.scrollIntoView({ block: "end" }));
    const before = await field.boundingBox();
    await act(page, field);
    await expect(what.includes("choice") ? main.getByRole("radio", { name: "Other" }).or(main.getByRole("checkbox", { name: "Other" })).last() : field).toBeFocused();
    await drawn(page);
    expect(await field.boundingBox()).toEqual(before);
  });
