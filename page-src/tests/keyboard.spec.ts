// On a phone the keyboard covers the lower half of the page, which the page cannot see: a tap on a text field opens a
// sheet over it at the top (src/components/TextSheet.tsx). iphone.ts plays what iOS does with the window meanwhile.
import { readdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, test, type FrameLocator, type Locator, type Page } from "@playwright/test";
import { FULL, payloadFor } from "../harness/fixtures";
import type { Item } from "../src/types";
import { DESK_META, deskPage, deskTabs, DRAFT, drafts, loaded, open, type Opts, pageFrame, pick, sentActions, STARTERS, tap, toReply } from "./harness";
import { iphone, keysOf, SIDEWAYS, typed, UPRIGHT } from "./iphone";

const TEXT = 'textarea, input:not([type="checkbox"], [type="radio"], [type="file"]), [contenteditable]';

const OWN = { id: "releases", title: "Release desk", icon: "rocket", own: true };
const labelled = (key: string): Item => ({ ...FULL[key], card: { ...FULL[key].card!, labels: ["docs"] } as Item["card"] });

/** Picks Other in the card's first question, which opens its field. */
const ownFields = async (frame: FrameLocator) => {
  const main = await loaded(frame);
  await main.locator('[data-option="Other"] label input').check();
  return main;
};

/** Every place in the source with a text field, by its label, and where the page shows it. */
const PLACES: { on: string; fields: (string | RegExp)[]; opts: Opts; to?: (frame: FrameLocator) => Promise<unknown> }[] = [
  { on: "a card's questions", fields: [/: your own answer$/], opts: { link: "w1" }, to: ownFields },
  { on: "a card that takes a reply alone", fields: [/^Reply on/], opts: { link: "w3" } },
  {
    on: "a new desk's form", fields: ["Name", "What it does for you"],
    opts: { desk: "manage", desks: { starters: STARTERS } },
    to: (frame) => frame.getByRole("button", { name: "Add a desk of your own" }).click(),
  },
  { on: "a desk with no project", fields: ["Folder of a project"], opts: { payload: "noproject" } },
  {
    on: "a change to a desk", fields: [/^What should change/],
    opts: { desk: "releases", meta: [...DESK_META, OWN], on: ["build", "review", "releases"] },
    to: async (frame) => (await deskPage(frame)).getByRole("button", { name: /^Change this desk/ }).click(),
  },
  {
    on: "a designer's draft", fields: [/^Ask for a change/],
    opts: { desk: "manage", desks: { designs: [{ ...OWN, n: 1, state: "ready" }], design: { n: 1, rev: "r1", asked: 1, draft: DRAFT } } },
  },
  {
    on: "the desk's page: a model for its orchestrator",
    fields: ["Search models", /^The model's name/],
    opts: { extra: { strip: true, choices: [{ models: Array.from({ length: 9 }, (_, i) => ({ id: `m-${i}`, name: `Model ${i}` })) }] } },
    to: async (frame) => {
      const view = await deskPage(frame);
      await view.getByRole("button", { name: /^Model/ }).click();
      await view.getByRole("button", { name: "Other…" }).click();
    },
  },
  {
    on: "another name for a desk", fields: [/^Another name/], opts: { desks: { renameRefused: "Another desk has that name." } },
    to: async (frame) => {
      await (await deskPage(frame)).getByRole("button", { name: /^Name/ }).click();
      await frame.locator("[data-sheet]").getByRole("textbox").fill("Workshop");
      await frame.locator("[data-sheet]").getByRole("button", { name: "Save" }).click();
      await frame.getByText("Another desk has that name.").waitFor();
    },
  },
  {
    on: "a message to the desks", fields: ["Your message to the desks"], opts: { desk: null },
    to: async (frame) => {
      await frame.getByRole("button", { name: "More for all desks" }).click();
      await frame.getByRole("menuitem", { name: "Message all desks" }).click();
    },
  },
  {
    on: "a label's cards", fields: ["Reply to the ticked cards"],
    opts: { desk: null, data: { payload: payloadFor("desk"), full: { ...FULL, w1: labelled("w1"), w2: labelled("w2") } } },
    to: (frame) => frame.locator("[data-label=docs]").click(),
  },
];

/** A foldable phone, unfolded on its side and folded. */
const OPENED = { width: 951, height: 620 };
const CLOSED = { width: 466, height: 678 };
const PHONE = { ...UPRIGHT, extra: { strip: true } };
const sheet = (frame: FrameLocator) => frame.locator("[data-sheet]").getByRole("dialog");
const drawn = (page: Page) => pageFrame(page).evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
/** Every pane's scroll position. */
const scrolls = (page: Page) =>
  pageFrame(page).evaluate(() => [...document.querySelectorAll("#root *")].filter((e) => e.scrollHeight > e.clientHeight).map((e) => e.scrollTop));

/** Turns the phone, and waits until the page has drawn itself anew. */
async function turn(page: Page, size: typeof UPRIGHT) {
  await page.setViewportSize(size);
  await pageFrame(page).waitForFunction((w) => innerWidth === w, size.width);
  await drawn(page);
}

/** The whole sheet shows over the keyboard. */
async function clear(frame: FrameLocator, size: typeof UPRIGHT, what: string) {
  const line = size.height - keysOf(size);
  for (const part of [sheet(frame), sheet(frame).getByRole("textbox"), sheet(frame).getByRole("button", { name: "Done" })]) {
    const b = (await part.boundingBox())!;
    expect(b.y, what).toBeGreaterThanOrEqual(0);
    expect(b.y + b.height, what).toBeLessThanOrEqual(line);
  }
  expect((await sheet(frame).getByRole("textbox").boundingBox())!.height, `${what}: room for a line`).toBeGreaterThanOrEqual(40);
}

test("the walk below has every text field of the page", () => {
  const src = fileURLToPath(new URL("../src/", import.meta.url));
  const inSource = readdirSync(src, { recursive: true, encoding: "utf8" })
    .filter((f) => /(?<!\.test|TextSheet|SpokenField)\.tsx$/.test(f))
    .flatMap((f) => readFileSync(src + f, "utf8").match(/<(?:input|textarea|SpokenField)\b[\s\S]*?\/>|contentEditable/g) || [])
    .filter((tag) => !/type=("checkbox"|"radio"|"file"|"time"|\{type\})/.test(tag));
  // + the question box under a card, on a desktop only (a phone asks from the card bar, in the sheet: ask.spec.ts),
  // the box that asks a desk (the phone's is the sheet: ask.spec.ts too),
  // and a drafted reply's box: a phone edits it in the sheet from its Edit button (below)
  expect(inSource, "a text field was added or removed: change PLACES").toHaveLength(PLACES.flatMap((p) => p.fields).length + 3);
});

for (const { on, fields, opts, to } of PLACES)
  test(`${on}: a tap on a text field opens a sheet over the keyboard, and its text goes back`, async ({ page }) => {
    const { frame, errors } = await open(page, { ...PHONE, ...opts });
    await to?.(frame);
    for (const name of fields) await expect(frame.getByLabel(name).first()).toBeVisible();
    const all = frame.locator(`#root :is(${TEXT})`);
    for (let i = 0; i < (await all.count()); i++) {
      const field = all.nth(i);
      const name = (await field.getAttribute("aria-label")) || `field ${i + 1}`;
      await field.evaluate((e) => e.scrollIntoView({ block: "end" }));
      const was = await field.inputValue();
      const at = await scrolls(page);
      await tap(page, field);
      const box = sheet(frame).getByRole("textbox");
      await expect(box, name).toBeFocused();
      await expect(box).toHaveValue(was);
      await clear(frame, UPRIGHT, name);
      await turn(page, SIDEWAYS);
      await clear(frame, SIDEWAYS, `${name}, the phone on its side`);
      await turn(page, UPRIGHT);
      await clear(frame, UPRIGHT, `${name}, upright again`);
      // to the pixel, which turning can round
      const now = await scrolls(page);
      expect(now.map((y, i) => (Math.abs(y - at[i]) > 1 ? y : at[i])), `${name}: nothing scrolls behind the sheet`).toEqual(at);
      // a number is the one field that takes no words
      const text = (await field.getAttribute("type")) === "number" ? "7" : "owner/name";
      await box.fill("half a thought");
      await tap(page, sheet(frame).getByRole("button", { name: "Cancel" }));
      await expect(sheet(frame)).toHaveCount(0);
      await expect(field, `${name}: Cancel`).toHaveValue(was);
      await tap(page, field);
      await box.fill(text);
      await tap(page, sheet(frame).getByRole("button", { name: "Done" }));
      await expect(sheet(frame)).toHaveCount(0);
      await expect(field, `${name}: Done`).toHaveValue(text);
    }
    expect(errors).toEqual([]);
  });

test("a drafted reply: Edit opens the sheet over the keyboard with its text, and Done puts the text back", async ({ page }) => {
  const { frame, errors } = await open(page, { ...PHONE, link: "w20", payload: "replies" });
  const list = await drafts(await loaded(frame));
  await tap(page, list.locator("[data-reply-edit='1']"));
  const box = sheet(frame).getByRole("textbox");
  await expect(box).toBeFocused();
  await expect(box).toHaveValue("Fixed in abc1234: the cache now keys on the profile.");
  await clear(frame, UPRIGHT, "Reply 1");
  await box.fill("Fixed in abc1234.");
  await tap(page, sheet(frame).getByRole("button", { name: "Done" }));
  await expect(sheet(frame)).toHaveCount(0);
  await expect(list.locator("[data-reply-text='1']")).toHaveText("Fixed in abc1234.");
  expect(errors).toEqual([]);
});

for (const reads of ["at focus", "after a frame"] as const)
  for (const lock of [true, false])
    test(`typing an answer on an iPhone moves nothing (iOS reads the place ${reads}, aoe's lock ${lock ? "on" : "off"})`, async ({ page }) => {
      await iphone(page, { reads, lock });
      const { frame } = await open(page, { ...PHONE, link: "w1" });
      const main = await loaded(frame);
      await pick(main, "q1", "Push now");
      await pick(main, "q2", "You");
      const other = main.locator('[data-question="q3"]').getByRole("checkbox", { name: "Other" });
      await other.evaluate((e) => e.scrollIntoView({ block: "end" }));
      await tap(page, other);
      const { opened, typing, pans } = await typed(page, "Lint.");
      expect(opened, "one place since the keyboard is up").toHaveLength(1);
      expect(opened[0].y).toBeGreaterThanOrEqual(0);
      expect(opened[0].bottom, "over the keyboard").toBeLessThanOrEqual(UPRIGHT.height - keysOf(UPRIGHT));
      expect(typing, "the same place at every key").toEqual(opened);
      expect(pans, "iOS had no reason to scroll the window").toEqual([]);
    });

test("a multi question: the sheet has its words, Enter puts the answer in, and Other is ticked beside the picks", async ({ page }) => {
  const { frame } = await open(page, { ...PHONE, link: "w1" });
  const main = await loaded(frame);
  await pick(main, "q1", "Push now");
  await pick(main, "q2", "You");
  const q = main.locator('[data-question="q3"]');
  await tap(page, q.getByRole("checkbox", { name: "lint" }));
  await expect(q.getByLabel("Checks: your own answer")).toHaveCount(0);
  await tap(page, q.getByRole("checkbox", { name: "Other" }));
  await expect(sheet(frame).getByText("Which checks should run first?")).toBeVisible();
  await page.keyboard.type("the new one");
  await page.keyboard.press("Enter");
  await expect(sheet(frame)).toHaveCount(0);
  await expect(q.getByLabel("Checks: your own answer")).toHaveValue("the new one");
  await expect(q.getByRole("checkbox", { name: "Other" })).toBeChecked();
  await expect(q.getByRole("checkbox", { name: "lint" })).toBeChecked();
});

test("a text written for a card that is gone meanwhile stays in the sheet", async ({ page }) => {
  const { frame } = await open(page, { ...PHONE, link: "w1" });
  await tap(page, toReply(await loaded(frame)));
  await page.keyboard.type("Looks good.");
  await page.evaluate(() => {
    const { full, payload } = (window as unknown as { __HARNESS: { full: Record<string, Item>; payload: { focus: Item; ctx: { rev: number } } } }).__HARNESS;
    full.w1 = { ...full.w1, card: { ...full.w1.card!, n: 3 } };
    payload.focus = structuredClone(full.w1);
    payload.ctx.rev += 1;
  });
  await expect(frame.locator("[data-left-over]")).toBeAttached();
  await tap(page, sheet(frame).getByRole("button", { name: "Done" }));
  await expect(sheet(frame).getByText(/no longer on the page/)).toBeVisible();
  await expect(sheet(frame).getByRole("textbox")).toHaveValue("Looks good.");
  await expect(frame.locator("[data-reply]")).toHaveCount(0);
});

test("a frame that gets shorter for the keyboard keeps the sheet whole", async ({ page }) => {
  const { frame } = await open(page, { ...PHONE, link: "w1" });
  await tap(page, toReply(await loaded(frame)));
  await page.setViewportSize({ width: 390, height: 500 });
  await drawn(page);
  const b = (await sheet(frame).boundingBox())!;
  expect(b.y + b.height).toBeLessThanOrEqual(500);
  expect(b.height).toBeGreaterThan(300);
});

for (const [on, opts] of [["a desk", { link: "w1" }], ["All", { desk: null }]] as [string, Opts][])
  test(`a wide foldable on its side, ${on}: the keyboard leaves the box that is typed in, and its text`, async ({ page }) => {
    const OPEN = { width: 951, height: 620 }; // an iPhone Duo's, unfolded
    const keyboard = async (up: boolean) => {
      await page.setViewportSize({ ...OPEN, height: up ? 330 : OPEN.height });
      await pageFrame(page).waitForFunction((low) => innerHeight < 500 === low, up);
      await drawn(page);
    };
    const { frame, errors } = await open(page, { ...OPEN, touch: true, ...opts });
    const main = await loaded(frame);
    await tap(page, main.getByRole("button", { name: /^Ask about/ }));
    const ask = main.getByRole("textbox", { name: /^Your question about/ });
    await expect(ask).toBeFocused();
    await keyboard(true);
    await expect(ask).toBeFocused();
    await page.keyboard.type("Why now?");
    await expect(ask).toHaveValue("Why now?");
    await expect(ask).toBeInViewport({ ratio: 1 });
    await tap(page, main.getByRole("button", { name: "Cancel" }));
    await keyboard(false);

    const reply = main.getByRole("textbox", { name: /^Reply on/ });
    await tap(page, toReply(main));
    await keyboard(true);
    await page.keyboard.type("Looks good.");
    await tap(page, sheet(frame).getByRole("button", { name: "Done" }));
    await expect(sheet(frame)).toHaveCount(0);
    await keyboard(false);
    await expect(reply).toHaveValue("Looks good.");
    expect(errors).toEqual([]);
  });

for (const [on, opts] of [["a desk", { link: "w1" }], ["All", { desk: null }]] as [string, Opts][])
  for (const keys of [0, 290])
    for (const [way, from, to] of [["folded", OPENED, CLOSED], ["unfolded", CLOSED, OPENED]] as const)
      test(`${on}: a phone ${way} while typing${keys ? ", the keyboard up," : ""} keeps Ask and the reply open`, async ({ page }) => {
        const size = (s: typeof OPENED, up: number) => turn(page, { ...s, height: s.height - up });
        const { frame, errors } = await open(page, { ...from, touch: true, ...opts });
        if (on === "All" && from === CLOSED) await tap(page, frame.locator("[data-key]").first());
        const main = await loaded(frame);

        await tap(page, main.getByRole("button", { name: /^Ask / }));
        const ask = frame.locator("[data-ask-about], [data-sheet]").getByRole("textbox");
        await size(from, keys);
        await page.keyboard.type("Why ");
        await frame.locator("[data-ask-about], [data-sheet]").locator('input[type="file"]').setInputFiles({ name: "notes.txt", mimeType: "text/plain", buffer: Buffer.from("notes") });
        await expect(frame.getByRole("button", { name: /^Remove notes/ })).toBeVisible();
        await ask.focus();
        await size(to, keys);
        await expect(ask).toBeFocused();
        await page.keyboard.type("now?");
        await expect(ask).toHaveValue("Why now?");
        await expect(ask).toBeInViewport({ ratio: 1 });
        await expect(frame.getByRole("button", { name: /^Remove notes/ })).toBeVisible();
        await tap(page, frame.getByRole("button", { name: "Send", exact: true }).and(frame.locator("[data-ask-about] *, [data-sheet] *")));
        await expect(ask).toHaveCount(0);
        await expect.poll(async () => (await sentActions(page)).filter((a) => a.method === "ask").map((a) => a.params?.text)).toEqual(["Why now?"]);
        await size(from, 0);

        const reply = main.getByRole("textbox", { name: /^Reply on/ });
        await tap(page, toReply(main));
        await size(from, keys);
        await page.keyboard.type("Looks ");
        await size(to, keys);
        await expect(sheet(frame).getByRole("textbox")).toBeFocused();
        await page.keyboard.type("good.");
        await tap(page, sheet(frame).getByRole("button", { name: "Done" }));
        await expect(sheet(frame)).toHaveCount(0);
        await size(to, 0);
        await expect(reply).toHaveValue("Looks good.");
        // the layout is the new size's again
        await expect(frame.locator("[data-card-bar]")).toHaveCount(to === CLOSED ? 1 : 0);
        expect(errors).toEqual([]);
      });

for (const [where, opts] of [["beside the list", { link: "w1" }], ["on All", { desk: null }]] as [string, Opts][])
  test(`a phone folded with the box that asks a desk open, ${where}, keeps the box in view`, async ({ page }) => {
    const { frame } = await open(page, { ...OPENED, touch: true, ...opts });
    await loaded(frame);
    await tap(page, frame.getByRole("button", { name: "Ask the Build orchestrator" }));
    await turn(page, CLOSED);
    const ask = frame.getByRole("textbox", { name: "Your question to the Build orchestrator" });
    await expect(ask).toBeFocused();
    await expect(ask).toBeInViewport({ ratio: 1 });
  });

test("All on a wide touch screen: what waits stays beside the card with the keyboard up", async ({ page }) => {
  const { frame, errors } = await open(page, { ...OPENED, touch: true, desk: null });
  const main = await loaded(frame);
  await tap(page, toReply(main));
  await turn(page, { ...OPENED, height: 330 });
  await expect(main).toBeVisible();
  await expect(frame.getByRole("navigation", { name: "What waits" })).toBeVisible();
  expect(errors).toEqual([]);
});

test("a reply typed beside the list as the phone is folded: its card is what shows after Done", async ({ page }) => {
  const { frame } = await open(page, { ...OPENED, touch: true, link: "w1" });
  const main = await loaded(frame);
  const reply = frame.getByRole("textbox", { name: "Reply on widgets#74" });
  // back on a desk the list is the view, with the card beside it; the desk that is left shows its own box until then
  await deskTabs(page).getByRole("tab", { name: /^Review desk/ }).click();
  await expect(main.getByRole("heading", { level: 3 })).not.toContainText(FULL.w1.title!);
  await deskTabs(page).getByRole("tab", { name: /^Build desk/ }).click();
  await expect(main.getByRole("heading", { level: 3 })).toContainText(FULL.w1.title!);
  await tap(page, toReply(main));
  await turn(page, CLOSED);
  await page.keyboard.type("Looks good.");
  await tap(page, sheet(frame).getByRole("button", { name: "Done" }));
  await expect(sheet(frame)).toHaveCount(0);
  await expect(reply).toHaveValue("Looks good.");
  await expect(reply).toBeVisible();
});

for (const [what, size, act] of [
  ["a click on a desktop", { width: 1440, height: 420 }, (_: Page, on: Locator) => on.click()],
  ["a click in a small window on a desktop", { width: 600, height: 420 }, (_: Page, on: Locator) => on.click()],
  ["a Tab on a phone's hardware keyboard", UPRIGHT, async (page: Page, on: Locator) => {
    await on.evaluate((e) => e.closest("[data-option]")!.querySelector("input")!.focus());
    await page.keyboard.press("Tab");
  }],
] as const)
  test(`${what} types in the field itself, and moves nothing`, async ({ page }) => {
    const { frame } = await open(page, { ...size, link: "w1" });
    const field = (await ownFields(frame)).getByLabel(/: your own answer$/).last();
    await field.evaluate((e) => e.scrollIntoView({ block: "end" }));
    const before = await field.boundingBox();
    await act(page, field);
    await expect(field).toBeFocused();
    await page.keyboard.type("Yes");
    await expect(field).toHaveValue("Yes");
    await expect(sheet(frame)).toHaveCount(0);
    await drawn(page);
    expect(await field.boundingBox()).toEqual(before);
  });
