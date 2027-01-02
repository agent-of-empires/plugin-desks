// Where a card's text and its answer stand: the text always whole; the buttons at the foot, on a desktop in one
// place for every card, never out of sight; and no click that lands on something
// else than it was meant for.
import { expect, test, type Page } from "@playwright/test";
import { kindsData } from "../harness/cardKinds";
import { FULL, payloadFor } from "../harness/fixtures";
import { PICTURES } from "../harness/pictures";
import { actions, loaded, open, openReply, pageFrame, pick, tap, toReply, toSend, writeReply } from "./harness";
import { iphone, keysOf } from "./iphone";

const shot = (page: Page, name: string) => process.env.OUT && page.screenshot({ path: `${process.env.OUT}/${name}.png` });
const PHONE = { width: 390, height: 844 };
const DESKTOP = { width: 1440, height: 900 };
/** Nothing of the card is under its bar once it is scrolled to its end. */
const lastLineClear = (page: Page) =>
  pageFrame(page).evaluate(() => {
    const pane = document.querySelector("main .scroll-box")!;
    pane.scrollTop = pane.scrollHeight;
    const texts = [...document.querySelectorAll("[data-body], [data-form]")].at(-1)!;
    return document.querySelector("[data-answer-bar]")!.getBoundingClientRect().top - texts.getBoundingClientRect().bottom;
  });

test("desktop: the buttons are in one place for every card and stay while it scrolls", async ({ page }) => {
  const { frame } = await open(page, { ...DESKTOP, link: "short", data: kindsData() });
  const main = await loaded(frame);
  const first = main.locator("[data-actions] button").first();
  const places = [];
  for (const [key, label] of [["short", "Merge"], ["long", "Approve plan"]]) {
    await frame.locator(`nav [data-key="${key}"]`).click();
    await expect(first).toHaveText(label);
    const { x, y } = (await first.boundingBox())!;
    places.push([x, y]);
  }
  expect(places[1]).toEqual(places[0]);
  await main.locator("[data-body]").evaluate((e) => e.scrollIntoView({ block: "end" }));
  expect((await first.boundingBox())!.y).toBe(places[0][1]);
  await openReply(main);
  const [note, ways] = [(await main.locator("[data-reply]").boundingBox())!, (await frame.getByRole("button", { name: "Ask about this card" }).boundingBox())!];
  expect(note.y + note.height).toBeLessThanOrEqual(places[0][1]);
  expect(ways.y - places[0][1]).toBeLessThan(80);
  expect(await lastLineClear(page)).toBeGreaterThanOrEqual(0);
});

test("desktop: a double click answers one card once, and neither its Undo nor the next card takes the second click", async ({ page }) => {
  const { frame } = await open(page, { ...DESKTOP, link: "short", data: kindsData(), extra: { hold: 2000 } });
  const main = await loaded(frame);
  const box = (await main.getByRole("button", { name: "Merge" }).boundingBox())!;
  await page.mouse.dblclick(box.x + 20, box.y + 16, { delay: 30 });
  await expect(frame.locator("[data-given]")).toBeVisible();
  await expect(main.getByRole("heading", { level: 3 })).not.toContainText("ratatui");
  await shot(page, "sent-desktop");
  expect(await actions(page, "answer")).toHaveLength(1);
  expect(await actions(page, "undo")).toEqual([]);
});

test("phone: a pick goes on to the next question, and after the last one Send sends once", async ({ page }) => {
  const { frame } = await open(page, { ...PHONE, link: "three", data: kindsData(), extra: { hold: 60_000 } });
  const main = await loaded(frame);
  await expect(main.locator('[data-option="Push now"]')).toBeInViewport({ ratio: 1 });
  await page.waitForTimeout(500);
  await tap(page, main.locator('[data-option="Push now"]'));
  await expect(main.locator('[data-question="q2"]')).toBeVisible();
  await page.waitForTimeout(450);
  await shot(page, "phone-question");
  await pick(main, "q2", "The session");
  await pick(main, "q3", "lint");
  const submit = main.getByRole("button", { name: "Send 3 answers" });
  await expect(submit).toBeInViewport({ ratio: 1 });
  await shot(page, "phone-answered");
  await tap(page, submit);
  await expect(frame.getByRole("button", { name: "Undo" })).toBeInViewport({ ratio: 1 });
  await shot(page, "phone-sent");
  expect(await actions(page, "answer")).toHaveLength(1);
  await page.waitForTimeout(500);
  await tap(page, frame.getByRole("button", { name: "Undo" }));
  await expect(submit).toBeEnabled();
});

for (const [name, size, theme] of [["phone", { ...PHONE, touch: true }, "light"], ["sideways", { width: 844, height: 390, touch: true }, "dark"], ["low desktop window", { width: 1440, height: 480, touch: false }, "dark"]] as const)
  test(`${name}: a long outdated card starts at its top with its whole text, its buttons in view and none of its text under them`, async ({ page }) => {
    const { frame, errors } = await open(page, { ...size, theme, link: "stale", data: kindsData(["short", "stale", "three"]) });
    const main = await loaded(frame);
    const approve = main.getByRole("button", { name: "Approve plan" });
    await expect(approve).toBeInViewport({ ratio: 1 });
    await expect(main.locator("[data-outdated]")).toBeInViewport({ ratio: 1 });
    await expect(main.locator("[data-answer-bar]")).toHaveAttribute("data-held");
    await expect(main.getByRole("button", { name: /^Show all/ })).toHaveCount(0);
    const [top, shown, all, room] = await main.locator("[data-body]").evaluate((e) => {
      const pane = e.closest(".scroll-box")!;
      return [pane.scrollTop, e.clientHeight, e.scrollHeight, pane.clientHeight];
    });
    expect(top).toBe(0);
    expect(shown).toBe(all);
    expect(shown).toBeGreaterThan(room);
    await expect(approve).toBeInViewport({ ratio: 1 });
    await shot(page, `${name}-stale-all`);
    expect(await lastLineClear(page)).toBeGreaterThanOrEqual(0);
    expect(errors).toEqual([]);
  });

test("phone, keyboard open: the reply is written in the sheet over the keys, and the buttons are there again after Done", async ({ page }) => {
  await iphone(page);
  const { frame } = await open(page, { ...PHONE, link: "long", data: kindsData() });
  const main = await loaded(frame);
  await page.waitForTimeout(500);
  await tap(page, toReply(main));
  const sheet = frame.locator("[data-sheet]").getByRole("dialog");
  const box = (await sheet.boundingBox())!;
  expect(box.y + box.height).toBeLessThanOrEqual(PHONE.height - keysOf(PHONE));
  await sheet.getByRole("textbox").fill("Put step 5 first. ".repeat(12).trim());
  await shot(page, "keyboard");
  await sheet.getByRole("button", { name: "Done" }).click();
  await expect(main.getByRole("button", { name: "Send reply only" })).toBeInViewport({ ratio: 1 });
  await expect(main.getByRole("button", { name: "Approve plan" })).toBeInViewport({ ratio: 1 });
  await page.waitForTimeout(300);
  await shot(page, "reply-written");
});

test("desktop: typing a reply leaves the card where it was scrolled to, and a question leaves it some room", async ({ page }) => {
  const { frame } = await open(page, { width: 360, height: 700, touch: false, link: "three", data: kindsData() });
  const main = await loaded(frame);
  const pane = main.locator(".scroll-box");
  await pick(main, "q1", "Push now");
  await expect(main.locator('[data-question="q2"] legend')).toBeInViewport({ ratio: 1 });
  // the bar leaves the card a third of a low window
  const [bar, room] = await pane.evaluate((e) => [e.querySelector<HTMLElement>("[data-answer-bar]")!.offsetHeight, e.clientHeight]);
  expect(bar).toBeLessThan((room * 2) / 3);
  // in a font with wide letters the hint is longer than the box
  await pageFrame(page).addStyleTag({ content: "textarea { letter-spacing: 1px }" });
  const reply = await openReply(main);
  const top = await pane.evaluate((e) => ((e.scrollTop = 150), e.scrollTop));
  await reply.pressSequentially("Yes.");
  expect(await pane.evaluate((e) => e.scrollTop)).toBe(top);
});

test("sideways: every button is whole on the screen, also with a reply written", async ({ page }) => {
  const { frame } = await open(page, { width: 844, height: 390, touch: true, link: "long", data: kindsData() });
  const main = await loaded(frame);
  await writeReply(main, "Step 5 first.");
  await expect(main.locator("[data-actions] button")).toHaveCount(4);
  for (const b of await main.locator("[data-actions] button").all()) await expect(b).toBeInViewport({ ratio: 1 });
});

test("desktop: an opened picture lies over everything, the list and the notes beside the card too", async ({ page }) => {
  const data = kindsData();
  data.full.pics.context = FULL.w1.context;
  const { frame } = await open(page, { ...DESKTOP, link: "pics", data });
  await (await loaded(frame)).locator("[data-media-item] button").first().click();
  await expect(frame.locator("[data-media-full]")).toBeVisible();
  const over = await pageFrame(page).evaluate(() => {
    const at = [];
    for (let x = 20; x < innerWidth; x += 60) for (let y = 20; y < innerHeight; y += 60) at.push(!!document.elementFromPoint(x, y)?.closest('[role="dialog"]'));
    return at.every(Boolean);
  });
  expect(over).toBe(true);
});

for (const [name, size] of [["a sideways phone", { width: 844, height: 390, touch: true }], ["a low desktop window", { width: 360, height: 700, touch: false }]] as const)
  test(`${name}: once sent, Undo is in sight, wherever the card was scrolled to`, async ({ page }) => {
    const { frame } = await open(page, { ...size, link: "three", data: kindsData(), extra: { hold: 60_000 } });
    const main = await loaded(frame);
    await pick(main, "q1", "Push now");
    await pick(main, "q2", "The session");
    await pick(main, "q3", "lint");
    await writeReply(main, "After the demo, and tell grace once it is up.");
    await main.locator("[data-body]").evaluate((e) => e.scrollIntoView({ block: "end" }));
    await main.getByRole("button", { name: "Send 3 answers" }).click();
    await expect(frame.getByRole("button", { name: "Undo" })).toBeInViewport({ ratio: 1 });
  });

test("a small phone: a long question with a note can be read from its start", async ({ page }) => {
  const data = kindsData();
  const q = data.full.three.card!.questions![0];
  q.text = "Why it matters, in many words. ".repeat(10).trim();
  q.options = ["One", "Two", "Three", "Four"].map((label) => ({ label, text: "What it means, and what it costs, in a line or two of its own." }));
  const { frame } = await open(page, { width: 320, height: 460, touch: true, link: "three", data });
  const main = await loaded(frame);
  await writeReply(main, "A note.");
  const pane = main.locator(".scroll-box");
  await pane.evaluate((e) => (e.scrollTop = e.scrollHeight));
  await main.locator("[data-answer-bar]").evaluate((e) => (e.scrollTop = 0));
  const [top, start] = [(await pane.boundingBox())!.y, (await main.locator("[data-form-at]").boundingBox())!.y];
  expect(start).toBeGreaterThanOrEqual(top);
  await main.locator("[data-next]").scrollIntoViewIfNeeded();
  await expect(main.locator("[data-next]")).toBeInViewport({ ratio: 1 });
  // the card's own text stays readable over it, to its last line
  await pane.evaluate((e) => (e.scrollTop = 0));
  const over = async () => (await main.locator("[data-answer-bar]").boundingBox())!.y;
  expect((await over()) - top).toBeGreaterThan(60);
  await pane.evaluate((e) => (e.scrollTop = Math.ceil(e.querySelector("[data-body]")!.getBoundingClientRect().bottom - e.querySelector("[data-answer-bar]")!.getBoundingClientRect().top)));
  const text = (await main.locator("[data-body]").boundingBox())!;
  expect(text.y + text.height).toBeLessThanOrEqual(await over());
  expect(text.y + text.height).toBeGreaterThan(top);
});

test("a page that only reads shows every question", async ({ page }) => {
  const data = kindsData();
  data.payload.focus = structuredClone(data.full.three); // it asks for none itself
  const { frame } = await open(page, { ...DESKTOP, link: "three", data, readOnly: true });
  const main = await loaded(frame);
  await expect(main.locator("[data-question]")).toHaveCount(3);
  await expect(main.locator("[data-actions] button")).toHaveCount(0); // and none that is always off
});

test("desktop: a card whose only picture is gone is one column", async ({ page }) => {
  const data = kindsData();
  const media = { key: "pics", items: [{ kind: "file" as const, name: "gone.png", why: "its file is gone" }] };
  const { frame } = await open(page, { ...DESKTOP, link: "pics", data, extra: { media: { pics: media } } });
  const main = await loaded(frame);
  await expect(main.getByText("its file is gone")).toBeVisible();
  const [body, card] = [(await main.locator("[data-body]").boundingBox())!, (await main.locator("article").boundingBox())!];
  expect(body.x - card.x).toBeLessThan(40);
});

test("phone: a reply stays with its card when a link opens another desk's card of the same key and number", async ({ page }) => {
  const other = { ...structuredClone(FULL.w2), title: "Another desk's card" };
  const { frame } = await open(page, { width: 390, height: 844, link: "w2" });
  const main = await loaded(frame);
  await page.evaluate((o) => {
    const { payload, full } = (window as unknown as { __HARNESS: { review: { payload: { items: unknown[] }; full: Record<string, unknown> } } }).__HARNESS.review;
    full.w2 = o;
    payload.items.unshift(o);
  }, other);
  const follow = (to: string) => page.evaluate((link) => (window as unknown as { __push(e: string, d: unknown): void }).__push("link", { link }), to);
  await main.locator("[data-write]").click();
  const box = frame.locator("[data-sheet]").getByRole("textbox");
  await box.fill("Only for the");
  await follow("review.w2");
  await expect(main.getByRole("heading", { level: 3 })).toHaveText("Another desk's card");
  await box.fill("Only for the first desk.");
  await frame.locator("[data-sheet]").getByRole("button", { name: "Done" }).click();
  await expect(main.locator("[data-reply]")).toHaveCount(0);
  await follow("build.w2");
  await expect(main.locator("[data-reply]")).toHaveValue("Only for the first desk.");
});

test("a low wide window: the files under a picture scroll", async ({ page }) => {
  const data = kindsData();
  const file = (i: number) => ({ kind: "file" as const, name: `log-${i}.txt`, caption: "What this log shows, in many words. ".repeat(5).trim() });
  const media = { ...PICTURES, key: "pics", items: [PICTURES.items[0], file(1), file(2), file(3)] };
  const { frame } = await open(page, { width: 1440, height: 420, link: "pics", data, extra: { media: { pics: media } } });
  const main = await loaded(frame);
  await expect(main.locator("[data-media-item] img")).toBeVisible();
  const [last, foot] = [main.locator("[data-media-item=file]").last(), main.locator("footer")];
  await last.scrollIntoViewIfNeeded();
  await expect(last).toBeInViewport({ ratio: 0.9 });
  expect((await last.boundingBox())!.y).toBeLessThan((await foot.boundingBox())!.y);
  expect((await main.locator("[data-pictures]").boundingBox())!.height).toBeGreaterThan(60);
});

const sheetOf = (page: Page) => page.frameLocator("#page").locator("[data-sheet]").getByRole("dialog");

test("phone: a reply that is there is cleared and written anew, and Cancel brings the old one back", async ({ page }) => {
  const { frame } = await open(page, { ...PHONE, link: "short", data: kindsData() });
  const main = await loaded(frame);
  const box = main.locator("[data-reply]");
  await writeReply(main, "First words.");
  await tap(page, box);
  const field = sheetOf(page).getByRole("textbox");
  await field.fill("");
  await field.fill("Other words.");
  await sheetOf(page).getByRole("button", { name: "Done" }).click();
  await expect(box).toHaveValue("Other words.");
  await tap(page, box);
  await field.fill("");
  await sheetOf(page).getByRole("button", { name: "Cancel" }).click();
  await expect(box).toHaveValue("Other words.");
});

test("phone: Reply and Done without a word leave the card as it was, and the button with it", async ({ page }) => {
  const { frame } = await open(page, { ...PHONE, link: "three", data: kindsData() });
  const main = await loaded(frame);
  for (const typed of [[], ["x", ""]]) {
    await tap(page, main.locator("[data-write]"));
    for (const t of typed) await sheetOf(page).getByRole("textbox").fill(t);
    await sheetOf(page).getByRole("button", { name: "Done" }).click();
    await expect(sheetOf(page)).toHaveCount(0);
    await expect(main.locator("[data-write]")).toBeVisible();
    await expect(main.locator("[data-reply]")).toHaveCount(0);
  }
});

test("phone: Other right after an option keeps its question and takes its words", async ({ page }) => {
  const { frame } = await open(page, { ...PHONE, link: "three", data: kindsData() });
  const main = await loaded(frame);
  const q = main.locator('[data-question="q1"]');
  await q.locator('[data-option="Push now"]').evaluate((option) => {
    const press = (e: Element) => {
      e.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true, pointerType: "touch" }));
      e.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, detail: 1 }));
    };
    press(option);
    setTimeout(() => press(document.querySelector('[data-question="q1"] [data-option="Other"] label')!), 80);
  });
  const field = sheetOf(page).getByRole("textbox");
  await field.fill("After lunch");
  await page.waitForTimeout(400); // longer than a pick waits
  await sheetOf(page).getByRole("button", { name: "Done" }).click();
  await expect(q.getByRole("textbox")).toHaveValue("After lunch");
});

test("an own answer that is too long says so on the last step too", async ({ page }) => {
  const { frame } = await open(page, { ...DESKTOP, link: "three", data: kindsData() });
  const main = await loaded(frame);
  await main.locator('[data-question="q1"] [data-option="Other"] label').click();
  await main.locator('[data-question="q1"]').getByRole("textbox").fill("x".repeat(20_007));
  await toSend(main);
  await expect(main.getByRole("alert")).toContainText("7 too many");
  await main.locator('[data-change="q1"]').click();
  await main.locator('[data-question="q1"]').getByRole("textbox").fill("Shorter.");
  await toSend(main);
  await expect(main.getByRole("alert")).toHaveCount(0);
});

test("a page that only reads says what the card's sessions do, with no Diff and no Terminal", async ({ page }) => {
  const data = { payload: payloadFor("desk"), full: structuredClone(FULL) };
  data.full.w1.panes = ["diff", "terminal", "agent"];
  data.payload.focus = structuredClone(data.full.w1);
  data.payload.sessions!.push({ id: "sess-r1", key: "w1", role: "review", state: "archived", archived: true });
  const { frame } = await open(page, { ...DESKTOP, link: "w1", data, readOnly: true });
  const main = await loaded(frame);
  await main.getByRole("button", { name: "Context" }).click();
  await expect(main.locator("[data-session-state]")).toHaveText(["Work session: idle", "Review session: archived"]);
  await expect(main.getByRole("tab")).toHaveCount(0);
  await expect(main.getByRole("region", { name: "Context" }).getByText("Loading")).toHaveCount(0);
});
