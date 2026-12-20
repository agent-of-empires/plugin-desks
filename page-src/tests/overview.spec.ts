// All: what waits on every desk and the desks, where the page starts with more than one; the way from card to card
// over them, beside what waits where the frame is wide; and the tabs in aoe's own header where it takes them. SCREENSHOTS=1 writes pictures to ../screenshots.
import { mkdirSync } from "node:fs";
import { expect, test, type FrameLocator, type Page } from "@playwright/test";
import { FULL, REVIEW_FULL, RM, RP } from "../harness/fixtures";
import { QUIET_LINES } from "../src/quietLines";
import { actions, card, DESK_META, loaded, open, opened, pageFrame, sentActions, SHOTS, toSession } from "./harness";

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
/** The wide frame's column, and its desks' boxes beside it. */
const column = (f: FrameLocator) => f.getByRole("navigation", { name: "What waits" });
const boxes = (f: FrameLocator) => all(f).locator("[data-box]");
const onAll = (f: FrameLocator) => expect(f.getByRole("tab", { selected: true })).toContainText("All");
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
      await expect(all(frame).getByRole("heading", { level: 2 })).toHaveText(`${count} need you`);
      await expect(needs(frame)).toHaveCount(count);
      if (n > 2) {
        await expect(needs(frame).nth(0)).toContainText("Set up the Release desk");
        await expect(needs(frame).nth(1)).toContainText("The Docs and translations desk stoppedIts sign-in expired");
      }
      if (n === 12) await expect(needs(frame).nth(2)).toContainText("Redirect them, or let them go?"); // waits the longest
      const list = all(frame).getByRole("list", { name: "Desks" }).locator("[data-desk]");
      await expect(list).toHaveCount(n);
      await expect(list.nth(0)).toContainText(/Build desk.*Idle.*under way/);
      await expect(frame.getByRole("tab", { selected: true })).toHaveText(`All${count}`);
      if (size.touch) for (const b of await needs(frame).all()) expect((await b.boundingBox())!.height).toBeGreaterThanOrEqual(44);
      expect(await fits(page)).toBe(true);
      expect((await sentActions(page)).map((a) => a.method)).toEqual([]); // there is nothing to ask the worker for
      await shot(page, `all-${n}-${size.width}`);
      await list.nth(1).click();
      await title(frame, META[1].title);
      await expect(frame.getByRole("tab", { selected: true })).toContainText(META[1].title);
      expect(errors).toEqual([]);
    });

for (const size of WIDE)
  for (const n of [2, 5, 12])
    test(`${size.name}, ${n} desks: what waits in a column, and beside it what is in progress, a box per desk`, async ({ page }) => {
      const { frame, errors } = await open(page, { ...size, ...desks(n), desk: null });
      const count = n === 2 ? 7 : n === 5 ? 9 : 10;
      await expect(column(frame).getByRole("heading", { level: 2 })).toHaveText(`Needs you ${count}`);
      await expect(needs(frame)).toHaveCount(count);
      if (n > 2) {
        await expect(needs(frame).nth(0)).toContainText("Set up the Release desk");
        await expect(needs(frame).nth(1)).toContainText("The Docs and translations desk stoppedIts sign-in expired");
      }
      await expect(boxes(frame)).toHaveCount(n);
      const build = all(frame).getByRole("region", { name: "Build desk" });
      await expect(build.locator("[data-desk]")).toContainText(/Build desk.*Idle.*Open desk/);
      await expect(build.locator('[data-way="w8"]')).toContainText(FULL.w8.title!);
      await expect(build.locator("[data-done]")).toContainText(`Done today: ${FULL.w11.title}`);
      // the boxes are beside the column, use the frame to its right edge, and lie over no other
      const left = (await column(frame).boundingBox())!;
      const at = await Promise.all((await boxes(frame).all()).map(async (b) => (await b.boundingBox())!));
      expect(Math.min(...at.map((x) => x.x))).toBeGreaterThanOrEqual(left.x + left.width);
      expect(Math.max(...at.map((x) => x.x + x.width))).toBeGreaterThan(size.width - 24);
      for (const [i, a] of at.entries())
        for (const b of at.slice(i + 1)) expect(a.x + a.width <= b.x || b.x + b.width <= a.x || a.y + a.height <= b.y || b.y + b.height <= a.y).toBe(true);
      if (size.touch) for (const b of await needs(frame).all()) expect((await b.boundingBox())!.height).toBeGreaterThanOrEqual(44);
      expect(await fits(page)).toBe(true);
      expect((await sentActions(page)).map((a) => a.method)).toEqual([]);
      await shot(page, `all-${n}-${size.width}`);
      await all(frame).getByRole("region", { name: META[1].title }).locator("[data-desk]").click();
      await title(frame, META[1].title);
      await expect(frame.getByRole("tab", { selected: true })).toContainText(META[1].title);
      expect(errors).toEqual([]);
    });

for (const size of [...NARROW, ...WIDE])
  test(`${size.name}: each desk is asked in one click, with a way to its session, and stays on All`, async ({ page }) => {
    const { frame, errors } = await open(page, { ...size, ...desks(5), desk: null });
    // nine wait: on a narrow frame the desks start folded
    if (size.width < 720) for (const m of META.slice(0, 5)) await all(frame).getByRole("button", { name: `Show the ${m.title}` }).click();
    else await expect(all(frame).locator("[data-orch]")).toHaveCount(5);
    for (const name of ["Build", "Review", "Docs and translations"]) {
      const b = all(frame).getByRole("button", { name: `Ask the ${name} orchestrator` });
      const box = (await b.boundingBox())!;
      if (size.touch) expect(Math.min(box.width, box.height)).toBeGreaterThanOrEqual(44);
      await b.click();
      await expect(frame.getByRole("textbox")).toBeFocused();
      expect(await fits(page)).toBe(true);
      if (name === "Review") await shot(page, `all-ask-${size.name}`);
      await toSession(frame).click();
    }
    await expect.poll(() => opened(page)).toEqual(["orch-2", "orch-review", "orch-docs"]);
    expect(await opened(page, true)).toEqual([]);
    expect(await sentActions(page)).toEqual([]);
    expect(await fits(page)).toBe(true);
    await title(frame, "All desks");
    expect(errors).toEqual([]);
  });

test("desktop: 1 to 9 ask a desk's orchestrator, also beside a card, but not from its reply box", async ({ page }) => {
  const { frame } = await open(page, { ...DESKTOP, ...desks(12), desk: null });
  await frame.getByRole("tab", { name: /^All desks/ }).click(); // a key reaches the frame that was clicked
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
  await frame.locator('[data-key="build:w3"]').click();
  await expect(column(frame).locator("[data-orch]")).toHaveCount(12);
  const reply = (await loaded(frame)).getByRole("textbox").last();
  await reply.fill("");
  await reply.press("1");
  await expect(reply).toHaveValue("1");
  await column(frame).getByRole("heading", { level: 2 }).click();
  await page.keyboard.press("1");
  await expect(column(frame).locator("[data-ask-desk]")).toHaveAttribute("data-ask-desk", "build");
  // on a desk the digits do nothing
  await frame.getByRole("tab", { name: /^Review desk/ }).click();
  await page.keyboard.press("1");
  await expect(box).toHaveCount(0);
  await frame.getByRole("tab", { name: /^All desks/ }).click();
  await page.keyboard.press("2");
  await expect(box).toHaveAttribute("data-ask-desk", "review");
  expect(await opened(page)).toEqual([]);
});

for (const width of [390, 1024])
  test(`${width} px: the compile line fits with long words, on All and on a desk of it, and a build opens its item`, async ({ page }) => {
    const at = "2026-12-10T10:00:00Z";
    const row = { desk: "build", from: "Build desk", what: LONG, at, minutes: 40, go: LONG.slice(0, 80), base: "abc1234" };
    const line = { now: [{ ...row, key: "w8", started: at, until: at }], next: [{ ...row, idle: true, turn: at }], wait: 9, more: 8, asks: ["S1", "S2"].map((session) => ({ ...row, session, text: LONG })) };
    const { frame } = await open(page, { width, height: 900, desk: null, desks: { line } });
    const lane = frame.getByRole("region", { name: "Compile line" });
    await expect(lane).toContainText("+8 more");
    for (const s of ["S1", "S2"]) await expect(lane.locator(`[data-lane$=":${s}"]`)).toHaveCount(1); // one item, a row each
    expect(await fits(page)).toBe(true);
    await lane.getByRole("button").first().click();
    await expect(card(frame)).toContainText("w8");
    await frame.getByRole("tab", { name: /Build desk/ }).click();
    await expect(lane).toBeVisible();
    await frame.getByRole("tab", { name: /Review desk/ }).click();
    await expect(lane).toHaveCount(0);
  });

test("nothing waits: the column says so in a line, and the progress stays", async ({ page }) => {
  const { frame } = await open(page, { ...DESKTOP, desk: null, on: ["review"], payload: "quiet", meta: DESK_META });
  await card(frame).waitFor({ state: "detached" });
  await frame.locator('[data-key^="review:"]').first().click();
  for (const key of [RP, RM]) {
    await expect(card(frame)).toContainText(REVIEW_FULL[key].title!);
    await page.waitForTimeout(1000); // its buttons take no click meant for the card before
    await card(frame).getByRole("button", { name: REVIEW_FULL[key].card!.buttons![0].label }).click();
  }
  await expect(column(frame)).toContainText("Nothing needs you.");
  expect(QUIET_LINES).toContain(await column(frame).getByText("Nothing needs you.").locator("+ p").innerText());
  await expect(needs(frame)).toHaveCount(0);
  await expect(boxes(frame)).toHaveCount(2);
  await shot(page, "all-none-1440");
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
  await frame.getByRole("tab", { name: /^Review desk/ }).click();
  await frame.getByRole("navigation", { name: "Cards" }).locator(`[data-key="${RM}"]`).click();
  await card(frame).getByRole("region", { name: "Your answer" }).getByRole("button", { name: "Undo" }).click();
  await expect(card(frame).getByRole("button", { name: REVIEW_FULL[RM].card!.buttons![0].label })).toBeEnabled();
  expect(await actions(page, "undo", "review")).toEqual([{ key: RM }]);
  expect(errors).toEqual([]);
});

test("desktop: a card opens beside what waits, then the next one from any desk; Close stays on All", async ({ page }) => {
  const { frame, errors } = await open(page, { ...DESKTOP, desk: null });
  const was = (await needs(frame).nth(1).boundingBox())!;
  await needs(frame).nth(1).click();
  const main = await loaded(frame);
  await expect(main).toContainText(REVIEW_FULL[RM].title!);
  await onAll(frame);
  await title(frame, "All desks");
  await expect(marked(frame)).toHaveAttribute("data-key", `review:${RM}`);
  expect(await needs(frame).nth(1).boundingBox()).toEqual(was); // the column does not move
  expect((await main.boundingBox())!.x).toBeGreaterThan(was.x + was.width);
  await expect(column(frame).getByRole("list", { name: "Desks" }).locator("[data-desk]")).toHaveCount(2);
  await shot(page, "all-card-1440");
  await main.getByRole("button", { name: REVIEW_FULL[RM].card!.buttons![0].label }).click();
  await expect(marked(frame)).toHaveAttribute("data-key", /^build:/);
  await onAll(frame);
  await expect(frame.getByText(/^Sent to the/)).toHaveCount(0);
  await card(frame).getByRole("button", { name: "Close the card" }).click();
  await expect(boxes(frame)).toHaveCount(2);
  await expect(marked(frame)).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("desktop: the keys go through what waits, and Escape closes the card but not from its reply box or a picture", async ({ page }) => {
  const { frame } = await open(page, { ...DESKTOP, desk: null });
  const keys = await needs(frame).evaluateAll((l) => l.map((x) => (x as HTMLElement).dataset.key));
  await column(frame).getByRole("heading", { level: 2 }).click(); // a key reaches the frame that was clicked
  await page.keyboard.press("ArrowDown");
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
  await expect(boxes(frame)).toHaveCount(2);
  // the draft is the desk's: there too
  await frame.getByRole("tab", { name: /^Build desk/ }).click();
  await frame.getByRole("navigation", { name: "Cards" }).locator('[data-key="w3"]').click();
  await expect((await loaded(frame)).getByRole("textbox").last()).toHaveValue("half a thought");
});

test("desktop: a link opens its card on its desk, and Back from a card on All the progress", async ({ page }) => {
  const { frame } = await open(page, { ...DESKTOP, desk: null });
  const link = (to: string | null) => page.evaluate((x) => (window as unknown as { __push: (e: string, d: object) => void }).__push("link", { link: x }), to);
  await frame.locator('[data-key="build:w2"]').click();
  await onAll(frame);
  await link(null);
  await expect(boxes(frame)).toHaveCount(2);
  await link("build.w2");
  await title(frame, "Build desk");
  await expect(card(frame)).toContainText(FULL.w2.title!);
  await expect(card(frame).getByRole("button", { name: "Close the card" })).toHaveCount(0);
});

test("aoe's split view beside the page: the card goes on in the narrow frame, and is on All again after it", async ({ page }) => {
  const { frame, errors } = await open(page, { width: 1300, height: 900, desk: null, extra: { split: { on: true, side: "beside", width: 650 } } });
  await frame.locator('[data-key="build:w2"]').click();
  const main = await loaded(frame);
  await main.getByRole("textbox").last().fill("half a thought");
  await main.getByRole("button", { name: "Ask the Build orchestrator" }).first().click();
  await toSession(main).click();
  await expect(frame.getByRole("navigation", { name: "Cards" })).toBeVisible();
  await title(frame, "Build desk");
  await expect(card(frame).getByRole("textbox").last()).toHaveValue("half a thought");
  expect(await fits(page)).toBe(true);
  await page.evaluate(() => (window as unknown as { __select: (id: null) => void }).__select(null));
  await expect(marked(frame)).toHaveAttribute("data-key", "build:w2");
  await onAll(frame);
  await expect(card(frame).getByRole("textbox").last()).toHaveValue("half a thought");
  expect(errors).toEqual([]);
});

test("desktop, read-only: a card opens beside what waits and asks the worker for nothing; a desk it did not send stays shut", async ({ page }) => {
  const { frame } = await open(page, { ...DESKTOP, desk: null, readOnly: true, extra: { crowded: ["build"] } });
  await expect(frame.locator('[data-key="build:w2"]')).toBeDisabled();
  await expect(all(frame).getByRole("region", { name: "Build desk" }).getByRole("button")).toBeDisabled();
  await expect(all(frame).locator('[data-way="w8"]')).toBeVisible(); // its lines came all the same
  await needs(frame).nth(1).click();
  await expect(card(frame)).toContainText(REVIEW_FULL[RM].title!);
  await onAll(frame);
  expect(await sentActions(page)).toEqual([]);
});

const LONG = "A title that goes on and on, with averyveryverylongwordthathasnospaceinitatallandgoeson ".repeat(3);
for (const theme of ["dark", "light"] as const)
  for (const width of [1024, 1280, 1440, 1920])
    test(`${width} px, ${theme}, 12 desks, long titles: nothing runs out of its column or box`, async ({ page }) => {
      const way = Object.fromEntries(META.slice(2).map((m, i) => [m.id, { way: (i % 5) + 3, first: LONG }]));
      const progress = Object.fromEntries(
        META.slice(2).map((m, i) => [m.id, {
          rows: Array.from({ length: (i % 4) + 1 }, (_, k) => ({ key: `w${k}`, title: LONG, stage: "A stage with a rather long name", note: LONG, live: k % 2 === 0 })),
          done: { n: 5, titles: [LONG, LONG, LONG] },
        }]),
      );
      const d = desks(12);
      const meta = d.meta.map((m, i) => (i === 3 ? { ...m, title: LONG.slice(0, 80) } : m));
      const waiting = Array.from({ length: 20 }, (_, i) => ({ desk: "docs", key: `x${i}`, title: LONG, ask: LONG, at: "2026-12-01T10:00:00Z" }));
      const { frame } = await open(page, { width, height: 900, theme, meta, on: d.on, desk: null, desks: { way, progress, waiting } });
      await expect(boxes(frame)).toHaveCount(12);
      expect(await fits(page)).toBe(true);
      const wide = await pageFrame(page).evaluate(() =>
        [...document.querySelectorAll("[data-box], [data-way], nav[aria-label='What waits'], nav[aria-label='What waits'] li")]
          .filter((e) => {
            const r = e.getBoundingClientRect();
            return [...e.querySelectorAll("*")].some((x) => x.getBoundingClientRect().right > r.right + 1 && !x.closest(".sr-only"));
          }).length);
      expect(wide).toBe(0);
      await shot(page, `all-long-${width}-${theme}`);
      await frame.locator(`[data-key="build:w2"]`).click();
      const row = (await marked(frame).boundingBox())!;
      const main = (await card(frame).boundingBox())!;
      expect(row.x + row.width).toBeLessThanOrEqual(main.x);
      expect(main.width).toBeGreaterThan(width / 2);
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
  await frame.locator("[data-sheet]").getByText("Anything else").click();
  await toSession(frame).click();
  await expect.poll(() => opened(page)).toHaveLength(1);
  await bar.getByRole("button", { name: "Back to all desks" }).click();
  await title(frame, "All desks");
  // from the desk's own list, back leads there
  await frame.getByRole("tab", { name: /^Build desk/ }).click();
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
    progress: { releases: { rows: ["Collect", "Notes", "Check", "Tag", "Tell"].map((t) => ({ key: t, title: t, stage: "Work", live: true })), done: { n: 1, titles: ["Plan"] } } },
    waiting: [1, 2].map((i) => ({ desk: "docs", key: `x${i}`, title: `Page ${i}`, at: "2026-12-01T10:00:00Z", ask: "Read it?" })),
  },
};

test("phone: a folded box counts every late item, also those it has no row for", async ({ page }) => {
  const rows = ["Collect", "Notes", "Check", "Tag"].map((t) => ({ key: t, title: t, stage: "Work", late: "2026-12-14T09:00:00Z" }));
  const { frame } = await open(page, {
    ...NARROW[0], desk: null,
    desks: { ...two.desks, way: { releases: { way: 4, first: "Collect", late: 4 } }, progress: { releases: { rows } }, waiting: [1, 2, 3, 4, 5, 6].map((i) => ({ ...two.desks.waiting[0], key: `x${i}` })) },
    meta: two.meta, on: two.on,
  });
  await expect(all(frame).getByRole("region", { name: "Release desk" })).toContainText("4 late · 4 under way");
});

test("phone, two cards wait: a box per desk with three of its jobs and its actions; Pause asks, with Cancel under the finger", async ({ page }) => {
  const { frame, errors } = await open(page, { ...NARROW[0], ...two, desk: null });
  const box = all(frame).getByRole("region", { name: "Release desk" });
  await expect(box.locator("[data-way]")).toHaveCount(3);
  await expect(box.locator("[data-more-way]")).toHaveText("+2 more");
  await expect(box.locator("[data-done]")).toHaveText("Done today: Plan");
  for (const b of await all(frame).getByRole("button").all()) {
    const at = (await b.boundingBox())!;
    expect(Math.min(at.width, at.height), await b.innerText()).toBeGreaterThanOrEqual(44);
  }
  await shot(page, "all-two-390");
  const pause = box.getByRole("button", { name: "Pause the Release desk" });
  const at = (await pause.boundingBox())!;
  await pause.click();
  await shot(page, "all-pause-390");
  const cancel = (await box.getByRole("button", { name: "Cancel" }).boundingBox())!;
  expect(cancel.x).toBeLessThan(at.x);
  expect(cancel.x + cancel.width).toBeGreaterThanOrEqual(at.x + at.width - 1);
  await box.getByRole("button", { name: "Pause desk" }).click();
  await box.getByRole("button", { name: "Resume the Release desk" }).click();
  await expect(pause).toBeVisible();
  expect(await actions(page, "desk.pause", "releases")).toEqual([{ paused: true }, { paused: false }]);
  await title(frame, "All desks");
  expect(errors).toEqual([]);
});

test("narrow, many cards wait: every card shows over the folded desks, and a key asks one", async ({ page }) => {
  const { frame } = await open(page, { ...NARROW[1], desk: null });
  await expect(needs(frame)).toHaveCount(7);
  await expect(all(frame).locator("[data-actions], [data-way]")).toHaveCount(0);
  await all(frame).getByRole("heading", { level: 2 }).click(); // a key reaches the frame that was clicked
  await page.keyboard.press("2");
  await page.keyboard.type("What waits?");
  await page.keyboard.press("Control+Enter");
  await expect(all(frame).getByRole("region", { name: "Review desk" }).getByRole("status")).toContainText("Sent.");
});

test("phone, nothing waits: a line under the heading that stays while it is looked at", async ({ page }) => {
  const { frame } = await open(page, { ...PHONE, touch: true, desk: null, on: [] });
  const line = frame.getByRole("heading", { name: "Nothing needs you" }).locator("+ p");
  const first = await line.innerText();
  expect(QUIET_LINES).toContain(first);
  await page.waitForTimeout(3300); // past a poll
  await expect(line).toHaveText(first);
  await shot(page, "all-none-390");
});

test("a card of a desk the worker had no room for is there once the worker sent it", async ({ page }) => {
  const { frame } = await open(page, { desk: null, extra: { crowded: ["build"], openDelay: 400 } });
  await frame.locator('[data-key="build:w2"]').click();
  await onAll(frame);
  await expect(card(frame)).toContainText("Loading");
  await harness(page, { crowded: [] });
  await expect(card(frame)).toContainText(FULL.w2.title!);
});

for (const size of [NARROW[0], WIDE[1]])
  test(`${size.name}, one desk: no tabs and no All, its own page is the overview`, async ({ page }) => {
    const { frame } = await open(page, { ...size, meta: DESK_META.slice(0, 1), on: ["build"], desk: null });
    await title(frame, "Build desk");
    await expect(frame.getByRole("tablist")).toHaveCount(0);
    await expect(frame.getByRole("navigation", { name: "Cards" })).toBeVisible();
    await shot(page, `one-desk-${size.width}`);
    await frame.getByRole("button", { name: /^Desk status/ }).click();
    await frame.getByRole("button", { name: "Manage desks" }).click();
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
  const header = (page: Page) => page.locator("#header").getByRole("tab");
  const sent = (page: Page) => page.evaluate(() => (window as unknown as { __tabs: { tabs: { id: string }[]; selected: string }[] }).__tabs);

  test("the page has no bar of its own, sends them, and follows a pick, also of the open one", async ({ page }) => {
    const { frame, errors } = await open(page, { ...desks(5), desk: null, headerTabs: true });
    await expect(frame.locator("[data-tabs]")).toHaveCount(0);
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
    await frame.getByRole("button", { name: "Add or manage desks" }).click();
    await title(frame, "Manage desks");
    expect((await sent(page)).at(-1)!.selected).toBe("all");
    await header(page).first().click(); // the way back
    await title(frame, "All desks");
    await harness(page, { desks: { ...(await page.evaluate(() => (window as unknown as { __HARNESS: { desks: object } }).__HARNESS.desks)), on: ["review"] } });
    await expect(header(page).nth(1)).toHaveText("Build desk"); // off: a changed list is sent again
    expect(errors).toEqual([]);
  });

  test("they work read-only", async ({ page }) => {
    const { frame } = await open(page, { desk: null, readOnly: true, headerTabs: true });
    await header(page).nth(2).click();
    await title(frame, "Review desk");
    await expect(header(page).nth(2)).toHaveAttribute("aria-selected", "true");
  });

  test("one desk is a heading; an aoe that refuses them leaves them to the page", async ({ page }) => {
    await open(page, { meta: DESK_META.slice(0, 1), on: ["build"], headerTabs: true });
    await expect(header(page)).toHaveText(["Build desk"]);
    const { frame } = await open(page, { desk: null, headerTabs: true, extra: { tabsRefused: true } });
    await expect(frame.getByRole("tablist", { name: "Desks" }).getByRole("tab")).toHaveCount(3);
  });
});
