// All: what waits on every desk, where the page starts with more than one, and the desks: on a wide frame under nothing that
// waits, else on a narrow one; the way from card to card over them; and the tabs in aoe's own header where it takes them. SCREENSHOTS=1 writes pictures to ../screenshots.
import { mkdirSync } from "node:fs";
import { expect, test, type FrameLocator, type Locator, type Page } from "@playwright/test";
import { FULL, payloadFor, REVIEW_FULL, reviewPayload, RM, RP } from "../harness/fixtures";
import { QUIET_LINES } from "../src/quietLines";
import { actions, card, DESK_META, deskPage, deskTabs, loaded, open, opened, pageFrame, sentActions, SHOTS } from "./harness";

const PHONE = { width: 390, height: 844 };
const DESKTOP = { width: 1440, height: 900 };
const NARROW = [
  { name: "phone", ...PHONE, touch: true },
  { name: "narrow", width: 700, height: 900, touch: false },
];
const WIDE = [
  { name: "tablet", width: 768, height: 1024, touch: true },
  { name: "desktop", ...DESKTOP, touch: false },
];
const META = [
  ...DESK_META,
  { id: "releases", title: "Release desk", icon: "rocket" },
  { id: "docs", title: "Docs and translations desk", icon: "book-open" },
  ...Array.from({ length: 8 }, (_, i) => ({ id: `d${i}`, title: `Desk number ${i + 5}`, icon: "tag" })),
];
const desks = (n: number) => ({
  meta: META.slice(0, n),
  on: META.slice(0, n).map((m) => m.id),
  desks: {
    state: { releases: "setup", docs: "stopped", d0: "paused" },
    why: { docs: { why: "Its sign-in expired" } },
    waiting: [{ desk: "d1", key: "w1", num: 9, repo: "acme/site", title: "Old links on the start page", at: "2026-12-01T10:00:00Z", ask: "Redirect them, or let them go?" }],
  },
});
const all = (f: FrameLocator) => f.getByRole("main", { name: "All desks" });
const needs = (f: FrameLocator) => f.getByRole("list", { name: "Needs you" }).getByRole("button");
/** The page beside an open card. */
const column = (f: FrameLocator) => f.getByRole("navigation", { name: "What waits" });
const status = (f: FrameLocator) => f.locator("[data-need]");
/** Nothing waits on any desk. */
const CALM = { payload: "quiet" as const, extra: { review: { payload: { ...reviewPayload(), items: [] }, full: {} } } };
const calm = (n: number) => ({ ...CALM, ...desks(n), desks: {} });
const onAll = (page: Page) => expect(deskTabs(page).getByRole("tab", { selected: true })).toContainText("All");
const marked = (f: FrameLocator) => column(f).locator("[aria-current]");
const fits = (page: Page) => pageFrame(page).evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);
const title = (f: FrameLocator, name: string) => expect(f.getByRole("heading", { name, level: 1 })).toBeAttached();
const harness = (page: Page, change: object) =>
  page.evaluate((x) => Object.assign((window as unknown as { __HARNESS: object }).__HARNESS, x), change);

async function shot(page: Page, name: string) {
  if (!process.env.SCREENSHOTS) return;
  mkdirSync(SHOTS, { recursive: true });
  await page.waitForTimeout(250);
  await page.screenshot({ path: `${SHOTS}/${name}.png` });
}

for (const size of NARROW)
  for (const n of [2, 5, 12])
    test(`${size.name}, ${n} desks: the page starts on what waits on all of them, then the desks`, async ({ page }) => {
      const { frame, errors } = await open(page, { ...size, ...desks(n), desk: null });
      const count = n === 2 ? 7 : n === 5 ? 9 : 10;
      await expect(all(frame).getByRole("heading", { level: 2 })).toHaveText("Desks");
      await expect(status(frame)).toHaveText(`${count} need you`);
      await expect(needs(frame)).toHaveCount(count);
      if (n > 2) {
        await expect(needs(frame).nth(0)).toContainText("Set up the Release desk");
        await expect(needs(frame).nth(1)).toContainText("The Docs and translations desk stoppedIts sign-in expired");
      }
      if (n === 12) await expect(needs(frame).nth(2)).toContainText("Redirect them, or let them go?"); // waits the longest
      const list = all(frame).getByRole("list", { name: "Desks" }).locator("[data-desk]");
      await expect(list).toHaveCount(n);
      await expect(list.nth(0)).toContainText(/Build desk.*5 need you.*under way/);
      await expect(deskTabs(page).getByRole("tab", { selected: true })).toHaveText(`All ${count}`);
      if (size.touch) for (const b of await needs(frame).all()) expect((await b.boundingBox())!.height).toBeGreaterThanOrEqual(44);
      expect(await fits(page)).toBe(true);
      expect((await sentActions(page)).map((a) => a.method)).toEqual([]); // there is nothing to ask the worker for
      await shot(page, `all-${n}-${size.width}`);
      await list.nth(1).click();
      await title(frame, META[1].title);
      await expect(deskTabs(page).getByRole("tab", { selected: true })).toContainText(META[1].title);
      expect(errors).toEqual([]);
    });

for (const size of WIDE) {
  for (const n of [2, 12])
    test(`${size.name}, ${n} desks: the card that waits the longest is open beside what waits, with the desks under it`, async ({ page }) => {
      const { frame, errors } = await open(page, { ...size, ...desks(n), desk: null });
      const count = n === 2 ? 7 : 10;
      await expect(status(frame)).toHaveText(`${count} need you`);
      await expect(needs(frame)).toHaveCount(count);
      await expect(marked(frame)).toHaveAttribute("data-key", `review:${RP}`);
      await onAll(page);
      const under = (await column(frame).getByRole("list", { name: "Desks" }).boundingBox())!;
      expect(under.y).toBeGreaterThan((await needs(frame).last().boundingBox())!.y);
      await expect(column(frame).locator("[data-desk]")).toHaveCount(n);
      const left = (await column(frame).boundingBox())!;
      const main = (await card(frame).boundingBox())!;
      expect(main.x).toBeGreaterThanOrEqual(left.x + left.width);
      expect(main.x + main.width).toBeGreaterThan(size.width - 24);
      if (size.touch) for (const b of await needs(frame).all()) expect((await b.boundingBox())!.height).toBeGreaterThanOrEqual(44);
      expect(await fits(page)).toBe(true);
      await shot(page, `all-${n}-${size.width}`);
      expect(errors).toEqual([]);
    });

  test(`${size.name}, nothing waits: the work of each desk has the page, one under the other`, async ({ page }) => {
    const { frame, errors } = await open(page, { ...size, ...calm(5), desk: null });
    await expect(status(frame)).toHaveText("Nothing needs you");
    const rows = all(frame).getByRole("region");
    await expect(rows).toHaveCount(5);
    const build = all(frame).getByRole("region", { name: "Build desk" });
    await expect(build.locator("[data-desk]")).toContainText(/Build desk.*Waiting on \d Session/);
    await expect(build.locator('[data-way="w8"]')).toContainText(FULL.w8.title!);
    await build.getByRole("button", { name: "1 done today" }).click();
    await expect(build.getByRole("list", { name: "Done today" })).toContainText(FULL.w11.title!);
    const at = await Promise.all((await rows.all()).map(async (b) => (await b.boundingBox())!));
    for (const [i, a] of at.slice(1).entries()) expect([a.x, a.y >= at[i].y + at[i].height]).toEqual([at[i].x, true]);
    expect((await status(frame).boundingBox())!.x - (await page.locator("#page").boundingBox())!.x).toBe(24); // under aoe's first tab
    const [name, word] = await Promise.all([build.getByTitle(FULL.w8.title!), build.locator('[data-way="w8"] [data-job-status]')].map(async (x) => (await x.boundingBox())!));
    expect([word.x >= name.x + name.width, word.y < name.y + name.height]).toEqual([true, true]); // in one line
    expect(await fits(page)).toBe(true);
    expect((await sentActions(page)).map((a) => a.method)).toEqual([]); // there is nothing to ask the worker for
    await shot(page, `all-none-${size.width}`);
    await rows.nth(1).locator("[data-desk]").click();
    await title(frame, META[1].title);
    await expect(deskTabs(page).getByRole("tab", { selected: true })).toContainText(META[1].title);
    expect(errors).toEqual([]);
  });
}

test("desktop: a desk to set up and one that stopped wait with no card: they are over the desks", async ({ page }) => {
  const { frame } = await open(page, { ...DESKTOP, ...calm(5), desks: { ...desks(5).desks, waiting: [] }, desk: null });
  await expect(needs(frame)).toHaveCount(2);
  await expect(needs(frame).nth(0)).toContainText("Set up the Release desk");
  await expect(needs(frame).nth(1)).toContainText("The Docs and translations desk stoppedIts sign-in expired");
  await expect(all(frame).getByRole("region")).toHaveCount(5);
  await expect(card(frame)).toHaveCount(0);
});

for (const size of [...NARROW, ...WIDE])
  test(`${size.name}: each desk is asked in one click, and All stays`, async ({ page }) => {
    const wide = size.width >= 720;
    const { frame, errors } = await open(page, { ...size, ...(wide ? calm(5) : desks(5)), desk: null });
    // nine wait: on a narrow frame the desks start folded
    if (!wide) for (const m of META.slice(0, 5)) await all(frame).getByRole("button", { name: `Show the ${m.title}` }).click();
    else await expect(all(frame).locator("[data-orch]")).toHaveCount(5);
    for (const name of ["Build", "Review", "Docs and translations"]) {
      const b = all(frame).getByRole("button", { name: `Ask the ${name} orchestrator` });
      const box = (await b.boundingBox())!;
      if (size.touch) expect(Math.min(box.width, box.height)).toBeGreaterThanOrEqual(44);
      await b.click();
      await expect(frame.getByRole("textbox")).toBeFocused();
      expect(await fits(page)).toBe(true);
      if (name === "Review") await shot(page, `all-ask-${size.name}`);
      await frame.getByRole("button", { name: "Cancel" }).click();
    }
    expect(await sentActions(page)).toEqual([]);
    expect(await fits(page)).toBe(true);
    await title(frame, "All desks");
    expect(errors).toEqual([]);
  });

test("desktop: 1 to 9 ask a desk's orchestrator, while no card is open", async ({ page }) => {
  const { frame } = await open(page, { ...DESKTOP, ...calm(12), desk: null });
  await page.locator("#page").focus(); // a key reaches the frame that has the focus
  const box = frame.locator("[data-ask-desk]");
  for (const [k, desk] of [["2", "review"], ["9", "d4"]]) {
    await page.keyboard.press(k);
    await expect(box).toHaveAttribute("data-ask-desk", desk);
    await expect(box.getByRole("textbox")).toBeFocused();
    await expect(box.getByRole("textbox")).toHaveValue("");
    await page.keyboard.press("Escape");
    await expect(box).toHaveCount(0);
  }
  for (const k of ["0", "Control+1"]) await page.keyboard.press(k);
  await expect(box).toHaveCount(0);
  // on a desk the digits do nothing
  await deskTabs(page).getByRole("tab", { name: /^Review desk/ }).click();
  await title(frame, "Review desk");
  await page.locator("#page").focus();
  await page.keyboard.press("1");
  await expect(box).toHaveCount(0);
  await deskTabs(page).getByRole("tab", { name: /^All desks/ }).click();
  await title(frame, "All desks");
  await page.locator("#page").focus();
  await page.keyboard.press("2");
  await expect(box).toHaveAttribute("data-ask-desk", "review");
  expect(await opened(page)).toEqual([]);

  const other = await open(await page.context().newPage(), { ...DESKTOP, desk: null });
  await loaded(other.frame);
  await column(other.frame).getByRole("heading", { level: 2 }).click();
  await other.frame.locator("body").press("1");
  await expect(other.frame.locator("[data-ask-desk]")).toHaveCount(0);
});

test("after the last answer the page says so in a line, over the work", async ({ page }) => {
  const { frame } = await open(page, { ...DESKTOP, desk: null, on: ["review"], payload: "quiet", meta: DESK_META });
  for (const key of [RP, RM]) {
    await expect(card(frame)).toContainText(REVIEW_FULL[key].title!);
    await page.waitForTimeout(1000); // its buttons take no click meant for the card before
    await card(frame).getByRole("button", { name: REVIEW_FULL[key].card!.buttons![0].label }).click();
  }
  await expect(status(frame)).toHaveText("Nothing needs you");
  expect(QUIET_LINES).toContain(await all(frame).locator("header + p").innerText());
  await expect(needs(frame)).toHaveCount(0);
  await expect(all(frame).getByRole("region")).toHaveCount(2);
});

test("phone: after an answer the next card opens, whatever desk it is from, with nothing over it; the answered one is three taps from its Undo", async ({ page }) => {
  const { frame, errors } = await open(page, { ...NARROW[0], desk: null });
  await needs(frame).nth(1).click();
  await title(frame, "Review desk");
  const main = await loaded(frame);
  await expect(main).toContainText(REVIEW_FULL[RM].title!);
  await main.getByRole("button", { name: REVIEW_FULL[RM].card!.buttons![0].label }).click();
  await title(frame, "Build desk");
  await loaded(frame);
  const box = (await card(frame).locator(".scroll-box").boundingBox())!;
  expect(box.y + box.height).toBeCloseTo((await frame.locator("[data-card-bar]").boundingBox())!.y, 0);
  await expect(frame.getByText(/^Sent to the/)).toHaveCount(0);
  await shot(page, "all-next-390");
  await deskTabs(page).getByRole("tab", { name: /^Review desk/ }).click();
  await frame.getByRole("navigation", { name: "Cards" }).locator(`[data-key="${RM}"]`).click();
  await card(frame).getByRole("region", { name: "Your answer" }).getByRole("button", { name: "Undo" }).click();
  await expect(card(frame).getByRole("button", { name: REVIEW_FULL[RM].card!.buttons![0].label })).toBeEnabled();
  expect(await actions(page, "undo", "review")).toEqual([{ key: RM }]);
  expect(errors).toEqual([]);
});

test("desktop: a card opens beside what waits, then the next one from any desk, on All", async ({ page }) => {
  const { frame, errors } = await open(page, { ...DESKTOP, desk: null });
  const was = (await needs(frame).nth(1).boundingBox())!;
  await needs(frame).nth(1).click();
  const main = await loaded(frame);
  await expect(main).toContainText(REVIEW_FULL[RM].title!);
  await onAll(page);
  await title(frame, "All desks");
  await expect(marked(frame)).toHaveAttribute("data-key", `review:${RM}`);
  expect(await needs(frame).nth(1).boundingBox()).toEqual(was); // the column does not move
  expect((await main.boundingBox())!.x).toBeGreaterThan(was.x + was.width);
  await shot(page, "all-card-1440");
  await main.getByRole("button", { name: REVIEW_FULL[RM].card!.buttons![0].label }).click();
  await expect(marked(frame)).toHaveAttribute("data-key", /^build:/);
  await onAll(page);
  await expect(frame.getByText(/^Sent to the/)).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("desktop: the keys go through what waits; Escape closes a picture and leaves the card", async ({ page }) => {
  const { frame } = await open(page, { ...DESKTOP, desk: null });
  const keys = await needs(frame).evaluateAll((l) => l.map((x) => (x as HTMLElement).dataset.key));
  await column(frame).getByRole("heading", { level: 2 }).click(); // a key reaches the frame that was clicked
  await expect(marked(frame)).toHaveAttribute("data-key", keys[0]!);
  for (const k of keys.slice(1)) {
    await page.keyboard.press("ArrowDown");
    await expect(marked(frame)).toHaveAttribute("data-key", k!);
  }
  await page.keyboard.press("ArrowUp");
  await expect(marked(frame)).toHaveAttribute("data-key", keys.at(-2)!);
  await frame.locator('[data-key="build:w3"]').click();
  const reply = (await loaded(frame)).getByRole("textbox").last();
  await reply.fill("half a thought");
  for (const k of ["ArrowUp", "Escape"]) await page.keyboard.press(k);
  await expect(reply).toHaveValue("half a thought");
  await card(frame).getByRole("button", { name: /: view full size$/ }).first().click();
  await expect(frame.getByRole("dialog")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(frame.getByRole("dialog")).toHaveCount(0);
  await expect(card(frame)).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(marked(frame)).toHaveAttribute("data-key", "build:w3");
  // the draft is the desk's: there too
  await deskTabs(page).getByRole("tab", { name: /^Build desk/ }).click();
  await frame.getByRole("navigation", { name: "Cards" }).locator('[data-key="w3"]').click();
  await expect((await loaded(frame)).getByRole("textbox").last()).toHaveValue("half a thought");
});

test("desktop: a link opens its card on its desk, and aoe's Desks row what waits the longest", async ({ page }) => {
  const { frame } = await open(page, { ...DESKTOP, desk: null });
  const link = (to: string | null) => page.evaluate((x) => (window as unknown as { __push: (e: string, d: object) => void }).__push("link", { link: x }), to);
  await frame.locator('[data-key="build:w2"]').click();
  await onAll(page);
  await link(null);
  await expect(marked(frame)).toHaveAttribute("data-key", `review:${RP}`);
  await link("build.w2");
  await title(frame, "Build desk");
  await expect(card(frame)).toContainText(FULL.w2.title!);
});

test("aoe's split view beside the page: the card goes on in the narrow frame, and is on All again after it", async ({ page }) => {
  const { frame, errors } = await open(page, { width: 1300, height: 900, desk: null, extra: { split: { on: true, side: "beside", width: 650 } } });
  await frame.locator('[data-key="build:w2"]').click();
  const main = await loaded(frame);
  await main.getByRole("textbox").last().fill("half a thought");
  await page.evaluate(() => (window as unknown as { __select: (id: string) => void }).__select("orch-2"));
  await expect(frame.getByRole("button", { name: "All cards" })).toBeVisible(); // the desk's list, in a line
  await title(frame, "Build desk");
  await expect(card(frame).getByRole("textbox").last()).toHaveValue("half a thought");
  expect(await fits(page)).toBe(true);
  await page.evaluate(() => (window as unknown as { __select: (id: null) => void }).__select(null));
  await expect(marked(frame)).toHaveAttribute("data-key", "build:w2");
  await onAll(page);
  await expect(card(frame).getByRole("textbox").last()).toHaveValue("half a thought");
  expect(errors).toEqual([]);
});

test("desktop, read-only: a card opens beside what waits and asks the worker for nothing; a desk it did not send stays shut", async ({ page }) => {
  const { frame } = await open(page, { ...DESKTOP, desk: null, readOnly: true, extra: { crowded: ["build"] } });
  await expect(frame.locator('[data-key="build:w2"]')).toBeDisabled();
  await needs(frame).nth(1).click();
  await expect(card(frame)).toContainText(REVIEW_FULL[RM].title!);
  await onAll(page);
  expect(await sentActions(page)).toEqual([]);
});

const LONG = "A title that goes on and on, with averyveryverylongwordthathasnospaceinitatallandgoeson ".repeat(3);
for (const theme of ["dark", "light"] as const)
  for (const width of [1024, 1280, 1440, 1920])
    test(`${width} px, ${theme}, 12 desks, long titles: nothing runs out of its column or line`, async ({ page }) => {
      const way = Object.fromEntries(META.slice(2).map((m, i) => [m.id, { way: (i % 5) + 3, first: LONG }]));
      const progress = Object.fromEntries(
        META.slice(2).map((m, i) => [m.id, {
          rows: Array.from({ length: (i % 4) + 1 }, (_, k) => ({ key: `w${k}`, title: LONG, num: 5746, status: LONG, at: "2026-12-20T10:00:00Z", live: k % 2 === 0 })),
          done: { n: 5, rows: [1, 2, 3].map((i) => ({ key: `e${i}`, title: LONG, result: LONG })) },
        }]),
      );
      const d = desks(12);
      const meta = d.meta.map((m, i) => (i === 3 ? { ...m, title: LONG.slice(0, 80) } : m));
      const waiting = Array.from({ length: 20 }, (_, i) => ({ desk: "docs", key: `x${i}`, title: LONG, ask: LONG, at: "2026-12-20T10:00:00Z" }));
      const over = (p: Page) =>
        pageFrame(p).evaluate(() =>
          [...document.querySelectorAll("[aria-label='All desks'] section, [data-way], [aria-label='What waits'], [aria-label='What waits'] li")]
            .filter((e) => {
              const r = e.getBoundingClientRect();
              return [...e.querySelectorAll("*")].some((x) => x.getBoundingClientRect().right > r.right + 1 && !x.closest(".sr-only"));
            }).length);
      const { frame } = await open(page, { width, height: 900, theme, meta, on: d.on, desk: null, desks: { waiting } });
      await expect(needs(frame)).toHaveCount(27);
      expect([await fits(page), await over(page)]).toEqual([true, 0]);
      await shot(page, `all-long-${width}-${theme}`);
      const row = (await marked(frame).boundingBox())!;
      const main = (await card(frame).boundingBox())!;
      expect(row.x + row.width).toBeLessThanOrEqual(main.x);
      expect(main.width).toBeGreaterThan(width / 2);

      const work = await page.context().newPage();
      const none = await open(work, { width, height: 900, theme, ...calm(12), meta, desk: null, desks: { way, progress } });
      await expect(all(none.frame).getByRole("region")).toHaveCount(12);
      expect([await fits(work), await over(work)]).toEqual([true, 0]);
      await shot(work, `all-long-none-${width}-${theme}`);
    });

test("phone: the bar under the card goes over every desk, and back to where the card was opened", async ({ page }) => {
  const { frame } = await open(page, { ...PHONE, desk: null });
  await needs(frame).nth(1).click();
  const bar = frame.locator("[data-card-bar]");
  const box = (await bar.boundingBox())!;
  expect(box.y + box.height).toBeGreaterThan(PHONE.height - 2);
  await expect(bar).toContainText("2 of 7");
  await bar.getByRole("button", { name: "Next card" }).click();
  await expect(bar).toContainText("3 of 7");
  await title(frame, "Build desk");
  await bar.getByRole("button", { name: "Previous card" }).click();
  await title(frame, "Review desk");
  await bar.getByRole("button", { name: "Ask the Review orchestrator" }).click();
  await frame.locator("[data-sheet]").getByRole("button", { name: "Cancel" }).click();
  await bar.getByRole("button", { name: "Back to all desks" }).click();
  await title(frame, "All desks");
  // from the desk's own list, back leads there
  await deskTabs(page).getByRole("tab", { name: /^Build desk/ }).click();
  await frame.getByRole("navigation", { name: "Cards" }).locator('[data-key="w2"]').click();
  await bar.getByRole("button", { name: "Back to the cards" }).click();
  await title(frame, "Build desk");
  await expect(frame.getByRole("navigation", { name: "Cards" }).locator("[aria-current]")).toHaveCount(0);
});


const two = {
  meta: META.slice(2, 5),
  on: ["releases", "docs", "d0"],
  desks: {
    state: { d0: "paused" },
    way: { releases: { way: 5, first: "Collect" } },
    progress: { releases: { rows: ["Collect", "Notes", "Check", "Tag", "Tell"].map((t) => ({ key: t, title: t, status: "Work", live: true })), done: { n: 1, rows: [{ key: "Plan", title: "Plan" }] } } },
    waiting: [1, 2].map((i) => ({ desk: "docs", key: `x${i}`, title: `Page ${i}`, at: "2026-12-01T10:00:00Z", ask: "Read it?" })),
  },
};

for (const size of [NARROW[0], WIDE[1]])
  test(`${size.name}: a job opens its item, and All leads back`, async ({ page }) => {
    const { frame, errors } = await open(page, { ...size, ...calm(2), desk: null });
    const job = all(frame).locator('[data-way="w8"]').getByRole("button");
    await expect(job.locator("[data-job-status]")).toHaveText(/^Build · \d+d$/);
    if (size.touch) expect((await job.boundingBox())!.height).toBeGreaterThanOrEqual(44);
    await job.click();
    await expect(card(frame)).toContainText(FULL.w8.title!);
    if (!size.touch) await expect(column(frame).locator('[data-way="w8"] [aria-current]')).toBeVisible();
    await shot(page, `all-job-${size.width}`);
    await deskTabs(page).getByRole("tab", { name: /^All desks/ }).click();
    await expect(status(frame)).toHaveText("Nothing needs you");
    await expect(card(frame)).toHaveCount(0);
    expect(errors).toEqual([]);
  });

for (const size of [NARROW[0], WIDE[1]])
  test(`${size.name}: your messages are first, each with where its answer is, and the orchestrator opens beside Ask`, async ({ page }) => {
    const ago = (m: number) => new Date(Date.now() - m * 60_000).toISOString();
    const rows = [
      { key: "w8", title: "PRs that wait on CI", you: true, status: "You asked · answering", at: ago(3) },
      { key: "w2", title: "Old links", you: true, open: true, status: "You asked · answered in a card", at: ago(6) },
      { key: "w9", title: "Docs", status: "Build", at: ago(20) },
    ];
    const { frame, errors } = await open(page, { ...size, ...calm(2), desk: null, desks: { progress: { build: { rows, done: undefined } }, way: { build: { way: 2 } } } });
    const box = all(frame).getByRole("region", { name: "Build desk" });
    await expect(box.locator("[data-job-status]")).toHaveText(["You asked · answering · 3m", "You asked · answered in a card · 6m", "Build · 20m"]);
    await expect(box.locator("[data-you]")).toHaveCount(2);
    await expect(box.locator("[data-more-way]")).toHaveCount(0); // the one with a card is not counted as in progress
    const session = box.getByRole("button", { name: "Open the Build orchestrator" });
    const [a, b] = [(await session.boundingBox())!, (await box.locator("[data-orch]").boundingBox())!];
    expect(b.x + b.width <= a.x && Math.abs(a.y - b.y) < 2).toBe(true);
    if (size.touch) expect(Math.min(a.width, a.height)).toBeGreaterThanOrEqual(44);
    await shot(page, `all-yours-${size.width}`);
    await session.click();
    await expect.poll(() => opened(page)).toEqual(["orch-2"]);
    expect(errors).toEqual([]);
  });

test("phone: a folded box counts every late item, also those it has no row for", async ({ page }) => {
  const rows = ["Collect", "Notes", "Check", "Tag"].map((t) => ({ key: t, title: t, status: "Work", late: "2026-12-14T09:00:00Z" }));
  const { frame } = await open(page, {
    ...NARROW[0], desk: null,
    desks: { ...two.desks, way: { releases: { way: 4, first: "Collect", late: 4 } }, progress: { releases: { rows } }, waiting: [1, 2, 3, 4, 5, 6].map((i) => ({ ...two.desks.waiting[0], key: `x${i}` })) },
    meta: two.meta, on: two.on,
  });
  await expect(all(frame).getByRole("region", { name: "Release desk" })).toContainText("4 late · 4 under way");
});

for (const [width, touch] of [[1440, false], [280, false], [740, true]] as const)
  test(`${width} px${touch ? ", touch" : ""}: the open box has its buttons in one row along its lower edge`, async ({ page }) => {
    // a card is open beside the column at 740, the narrowest it gets; at 280 it has the whole frame
    const { frame } = await open(page, { width, touch, height: 900, ...(touch ? {} : calm(2)), desk: null, extra: { ...CALM.extra, speech: {} } });
    await frame.getByRole("button", { name: "Ask the Build orchestrator" }).first().click();
    const at = async (l: Locator) => (await l.boundingBox())!;
    const ask = frame.locator("[data-ask-desk]");
    const box = await at(ask.locator("[data-attach]"));
    const text = await at(ask.getByRole("textbox"));
    const row = ["Attach files", "Dictate", "Cancel", "Send"].map((name) => ask.getByRole("button", { name }));
    let end = box.x;
    for (const l of row) {
      const b = await at(l);
      expect(b.x).toBeGreaterThanOrEqual(end);
      expect(b.y).toBeGreaterThanOrEqual(text.y + text.height - 1);
      expect(b.y + b.height).toBeLessThanOrEqual(box.y + box.height);
      end = b.x + b.width;
    }
    expect(box.x + box.width - end).toBeLessThan(12);
    await shot(page, `all-composer-${width}`);
    await page.keyboard.type("Half");
    await page.keyboard.press("Escape");
    await expect(ask).toHaveCount(0);
  });

test("beside an open card, under many that wait, the Ask box opens whole, and grows with its text", async ({ page }) => {
  const { frame } = await open(page, { width: 1100, height: 700, desk: null });
  await frame.getByRole("navigation", { name: "What waits" }).getByRole("button", { name: "Ask the Build orchestrator" }).click();
  const ask = frame.locator("[data-ask-desk]");
  await expect(ask.getByRole("button", { name: "Send" })).toBeInViewport({ ratio: 1 });
  const text = ask.getByRole("textbox");
  const low = (await text.boundingBox())!.height;
  await text.fill("One more line\n".repeat(12));
  expect((await text.boundingBox())!.height).toBeGreaterThan(low);
  await expect(ask.getByRole("button", { name: "Send" })).toBeInViewport({ ratio: 1 });
});

for (const size of [...NARROW, ...WIDE])
  test(`${size.name}: one press on All opens a desk's orchestrator, or retries one that stopped`, async ({ page }) => {
    const { frame, errors } = await open(page, { ...size, ...desks(5), desk: null });
    const lines = frame.locator("[data-open-orch]");
    await expect(lines).toHaveText(["Orchestrator", "Orchestrator", "Set up", "Retry", "Orchestrator"].slice(0, await lines.count()));
    for (const b of await lines.all()) {
      const at = (await b.boundingBox())!;
      if (size.touch) expect(Math.min(at.width, at.height)).toBeGreaterThanOrEqual(44);
      expect(await b.evaluate((e) => e.scrollWidth <= e.clientWidth)).toBe(true);
    }
    const cut = (e: HTMLElement) => e.scrollWidth > e.clientWidth;
    for (const name of ["Build desk", "Review desk", "Release desk"]) expect(await frame.locator("[data-desk] b").filter({ hasText: name }).evaluate(cut)).toBe(false);
    await frame.getByRole("button", { name: "Open the Build orchestrator" }).click();
    await expect.poll(() => opened(page)).toEqual(["orch-2"]);
    await frame.getByRole("button", { name: "Retry the Docs and translations orchestrator" }).click();
    await expect.poll(async () => (await sentActions(page)).filter((a) => a.method === "orch.retry").map((a) => a.params)).toEqual([{ desk: "docs" }]);
    expect(await fits(page)).toBe(true);
    await onAll(page);
    expect(errors).toEqual([]);
  });

for (const width of [320, 360, 390, 430, 700, 1440])
  test(`${width} px: each button beside a desk has a border, and its words fit`, async ({ page }) => {
    const touch = width < 700; // the others have a mouse
    const waiting = Array.from({ length: 6 }, (_, i) => ({ desk: "build", key: `w${i}`, title: `Card ${i}`, at: "2026-12-01T10:00:00Z" })); // so many fold the desks
    for (const more of [{}, { waiting }]) {
      const o = desks(5);
      const { frame } = await open(page, { width, height: 844, touch, ...o, desks: { ...o.desks, ...more, why: { docs: { need: 12 } } }, desk: null });
      const buttons = frame.locator("[data-box]").locator("[data-orch], [data-open-orch]");
      await buttons.first().waitFor();
      await expect(buttons.filter({ hasText: /^(Ask|Orchestrator|Set up|Retry)$/ })).toHaveCount(await buttons.count());
      expect(await buttons.count()).toBeGreaterThan(5);
      for (const b of await buttons.all()) {
        await expect(b).not.toHaveCSS("border-color", "rgba(0, 0, 0, 0)");
        await expect(b).not.toHaveCSS("background-color", "rgba(0, 0, 0, 0)");
        const at = (await b.boundingBox())!;
        if (touch) expect(Math.min(at.width, at.height)).toBeGreaterThanOrEqual(44);
        expect(await b.evaluate((e) => e.scrollWidth <= e.clientWidth)).toBe(true);
      }
      for (const row of touch ? await all(frame).locator("[data-box]").all() : []) {
        const left = await row.locator("[data-orch], [data-open-orch]").first().boundingBox();
        for (const words of await row.locator("[data-desk] b, [data-desk] [data-status]").all()) {
          expect(await words.evaluate((e) => e.scrollWidth > e.clientWidth && getComputedStyle(e).display !== "inline")).toBe(false);
          const at = (await words.boundingBox())!;
          expect(at.x + at.width <= left!.x || at.y + at.height <= left!.y).toBe(true);
        }
      }
      expect(await fits(page)).toBe(true);
    }
  });

test("phone, two cards wait: a box per desk with three of its jobs, and Ask in its line", async ({ page }) => {
  const { frame, errors } = await open(page, { ...NARROW[0], ...two, desk: null });
  const box = all(frame).getByRole("region", { name: "Release desk" });
  await expect(box.locator("[data-way]")).toHaveCount(3);
  await expect(box.locator("[data-more-way]")).toHaveText("+2 more");
  await expect(box.getByRole("button")).toHaveText([/^Release desk/, "Ask", "Orchestrator", /Collect/, /Notes/, /Check/, "+2 more", "1 done today"]);
  for (const b of await all(frame).getByRole("button").all()) {
    const at = (await b.boundingBox())!;
    expect(Math.min(at.width, at.height), await b.innerText()).toBeGreaterThanOrEqual(44);
  }
  await shot(page, "all-two-390");
  await box.getByRole("button", { name: "+2 more" }).click();
  await title(frame, "Release desk");
  expect(errors).toEqual([]);
});

test("narrow, many cards wait: every card shows over the folded desks, and a key asks one", async ({ page }) => {
  const { frame } = await open(page, { ...NARROW[1], desk: null });
  await expect(needs(frame)).toHaveCount(7);
  await expect(all(frame).locator("[data-way]")).toHaveCount(0);
  await all(frame).getByRole("heading", { level: 2 }).click(); // a key reaches the frame that was clicked
  await page.keyboard.press("2");
  await page.keyboard.type("What waits?");
  await page.keyboard.press("Control+Enter");
  await expect(all(frame).getByRole("region", { name: "Review desk" }).getByRole("status")).toContainText("Sent.");
});

test("phone, nothing waits: a line under the heading that stays while it is looked at", async ({ page }) => {
  const { frame } = await open(page, { ...PHONE, touch: true, desk: null, on: [] });
  const line = all(frame).locator("header + p");
  const first = await line.innerText();
  expect(QUIET_LINES).toContain(first);
  await page.waitForTimeout(3300); // past a poll
  await expect(line).toHaveText(first);
  await shot(page, "all-none-390");
});

test("a card of a desk the worker had no room for is there once the worker sent it", async ({ page }) => {
  const { frame } = await open(page, { desk: null, extra: { crowded: ["build"], openDelay: 400 } });
  await frame.locator('[data-key="build:w2"]').click();
  await onAll(page);
  await expect(card(frame)).toContainText("Loading");
  await harness(page, { crowded: [] });
  await expect(card(frame)).toContainText(FULL.w2.title!);
});

for (const size of [NARROW[0], WIDE[1]])
  test(`${size.name}, one desk: one tab and no All, its own page is the overview`, async ({ page }) => {
    const { frame } = await open(page, { ...size, meta: DESK_META.slice(0, 1), on: ["build"], desk: null });
    await title(frame, "Build desk");
    await expect(deskTabs(page).getByRole("tab")).toHaveText(["Build desk"]);
    await expect(frame.getByRole("navigation", { name: "Cards" })).toBeVisible();
    await shot(page, `one-desk-${size.width}`);
    await (await deskPage(frame)).getByRole("button", { name: /^Manage desks/ }).click();
    await title(frame, "Manage desks");
    await frame.getByRole("main", { name: "Manage desks" }).getByRole("button", { name: "Build desk", exact: true }).click();
    await title(frame, "Build desk");
  });

test("aoe's Desks row, while the page is open on a link, leads to All", async ({ page }) => {
  const { frame } = await open(page, { link: "w2" });
  await loaded(frame);
  await page.evaluate(() => (window as unknown as { __push: (e: string, d: object) => void }).__push("link", { link: null }));
  await title(frame, "All desks");
});

test.describe("tabs in aoe's own header", () => {
  const header = (page: Page) => deskTabs(page).getByRole("tab");
  const sent = (page: Page) => page.evaluate(() => (window as unknown as { __tabs: { tabs: { id: string }[]; selected: string }[] }).__tabs);

  test("the page sends them and follows a pick, also of the open one", async ({ page }) => {
    const { frame, errors } = await open(page, { ...desks(5), desk: null });
    await expect(header(page)).toHaveText(["All 9", "Build desk 5", "Review desk 2", "Release desk", "Docs and translations desk", "Desk number 5"]);
    expect(await sent(page)).toHaveLength(1);
    await header(page).nth(1).click();
    await title(frame, "Build desk");
    await shot(page, "header-tabs-1440");
    await frame.locator('[data-key="w2"]').click();
    await header(page).nth(1).click();
    await expect(frame.locator('[data-key="w1"][aria-current]')).toBeVisible();
    expect((await sent(page)).at(-1)!.selected).toBe("build");
    await header(page).first().click();
    await frame.getByRole("button", { name: "Manage desks" }).click();
    await title(frame, "Manage desks");
    expect((await sent(page)).at(-1)!.selected).toBe("all");
    await header(page).first().click(); // the way back
    await title(frame, "All desks");
    await harness(page, { desks: { ...(await page.evaluate(() => (window as unknown as { __HARNESS: { desks: object } }).__HARNESS.desks)), on: ["review"] } });
    await expect(header(page).nth(1)).toHaveText("Build desk"); // off: a changed list is sent again
    expect(errors).toEqual([]);
  });

  test("they work read-only", async ({ page }) => {
    const { frame } = await open(page, { desk: null, readOnly: true });
    await header(page).nth(2).click();
    await title(frame, "Review desk");
    await expect(header(page).nth(2)).toHaveAttribute("aria-selected", "true");
  });

  test("one desk is a heading", async ({ page }) => {
    await open(page, { meta: DESK_META.slice(0, 1), on: ["build"] });
    await expect(header(page)).toHaveText(["Build desk"]);
  });
});

for (const size of [{ name: "desktop", width: 1440, height: 900 }, { name: "phone", width: 390, height: 844 }])
  test(`${size.name}: while every desk is still to be set up, All is a card for each`, async ({ page }) => {
    const at = (step: string, questions: number) => ({ state: "setup", step, questions, about: "What it does." });
    const desks = { why: { build: at("starting", 12), review: { ...at("failed", 0), why: "The session could not be created." } } };
    const { frame, errors } = await open(page, { ...size, desk: null, payload: "starting", desks, extra: { review: { payload: payloadFor("starting"), full: {} } } });
    const all = frame.getByRole("main", { name: "All desks" });
    await expect(all.getByRole("heading", { level: 2 })).toHaveText("2 desks added");
    await expect(all.getByRole("region", { name: "Build desk" })).toContainText("Needs setup");
    await expect(all.getByRole("region", { name: "Build desk" })).toContainText("12 questions, one at a time.");
    await expect(all.getByRole("region", { name: "Review desk" })).toContainText("Didn't start");
    await expect(all.getByRole("region", { name: "Review desk" })).toContainText("The session could not be created.");
    if (process.env.SCREENSHOTS) await page.screenshot({ path: `${SHOTS}/added-failed-${size.name}.png` });
    await expect(all.getByRole("region", { name: "Review desk" })).toContainText("A few questions, one at a time.");
    if (size.name === "phone") for (const b of await all.getByRole("button").all()) expect((await b.boundingBox())!.height).toBeGreaterThanOrEqual(44);
    expect(await pageFrame(page).evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await all.getByRole("button", { name: "Set up Review desk" }).click();
    await expect(frame.getByRole("heading", { name: "Review desk", level: 1 })).toBeAttached();
    expect(errors).toEqual([]);
  });

test("while every desk is still to be set up, All says which one waits at a prompt or is paused", async ({ page }) => {
  const row = { about: "What it does.", questions: 1 };
  const desks = { why: { build: { ...row, state: "waits" }, review: { ...row, state: "setup", step: "paused", paused: true } } };
  const { frame } = await open(page, { desk: null, payload: "starting", desks, extra: { review: { payload: payloadFor("starting"), full: {} } } });
  const all = frame.getByRole("main", { name: "All desks" });
  await expect(all.getByRole("region", { name: "Build desk" })).toContainText("Orchestrator waits");
  await expect(all.getByRole("region", { name: "Build desk" })).toContainText("1 question. You can skip it.");
  await expect(all.getByRole("region", { name: "Review desk" })).toContainText("Paused");
});

test("with the disk almost full, a banner says so on All and on a desk", async ({ page }) => {
  for (const desk of [null, "build"]) {
    const { frame, errors } = await open(page, { ...PHONE, desks: { diskLeft: 40 }, desk });
    await expect(frame.getByText("The disk is almost full (40 MB free), so Desks takes no answers right now.")).toBeInViewport();
    expect(await fits(page)).toBe(true);
    expect(errors).toEqual([]);
  }
});

test("while no pull request is read, a line says so on All and on a desk", async ({ page }) => {
  const wait = { desks: { readsWait: { until: new Date(Date.now() + 36e5).toISOString() } } };
  for (const desk of [null, "build"]) {
    const { frame, errors } = await open(page, { ...PHONE, ...wait, desk });
    await expect(frame.getByText(/^Not reading pull requests until/)).toBeInViewport();
    expect(await fits(page)).toBe(true);
    expect(errors).toEqual([]);
  }
});

test("while aoe lists none of the sessions, a line says so on All and on a desk; after a look that found none, new ones can be started", async ({ page }) => {
  const line = (f: FrameLocator) => f.locator("[data-none-listed]");
  const set = (x: object) => page.evaluate((y) => Object.assign((window as unknown as { __HARNESS: { desks: object } }).__HARNESS.desks, y), x);
  for (const desk of [null, "build"])
    for (const size of [PHONE, DESKTOP]) {
      const { frame, errors } = await open(page, { ...size, desk, desks: { noneListed: { looks: 0 } } });
      const [again, start] = ["Look again", "Start new ones"].map((name) => line(frame).getByRole("button", { name }));
      await expect(line(frame)).toContainText("aoe shows none of your sessions right now, so Desks started no new orchestrators. Your cards are safe.");
      await expect(line(frame)).toBeInViewport();
      await expect(start).toHaveCount(0);
      await again.click();
      await expect(again).toHaveAttribute("aria-busy", "true");
      await expect(start).toBeVisible();
      expect(await fits(page)).toBe(true);
      if (process.env.SCREENSHOTS) await page.screenshot({ path: `${SHOTS}/none-listed-${desk || "all"}-${size.width}.png` });
      await set({ fails: true }); // aoe did not answer: nobody knows
      await start.click();
      await expect(start).toHaveCount(0);
      await again.click();
      await set({ fails: false });
      await start.click();
      await expect(line(frame)).toHaveCount(0);
      expect((await sentActions(page)).filter((a) => a.method?.startsWith("desks.")).map((a) => a.method)).toEqual(["desks.look", "desks.start", "desks.look", "desks.start"]);
      expect(errors).toEqual([]);
    }
});

test("a look that ends while another desk is shown leaves its button free", async ({ page }) => {
  const { frame, errors } = await open(page, { ...DESKTOP, desk: null, desks: { noneListed: { looks: 0 }, mute: true } });
  const again = frame.locator("[data-none-listed]").getByRole("button", { name: "Look again" });
  await again.click();
  await expect(again).toHaveAttribute("aria-busy", "true");
  await frame.getByRole("button", { name: "Manage desks" }).click();
  await expect(frame.getByRole("main", { name: "Manage desks" })).toBeVisible();
  await expect(again).toHaveAttribute("aria-busy", "true"); // it is one for all desks
  await page.evaluate(() => Object.assign((window as unknown as { __HARNESS: { desks: object } }).__HARNESS.desks, { noneListed: { looks: 1, none: true } }));
  await expect(again).not.toHaveAttribute("aria-busy", "true");
  await deskTabs(page).getByRole("tab").first().click();
  await expect(again).not.toHaveAttribute("aria-busy", "true");
  expect(errors).toEqual([]);
});
