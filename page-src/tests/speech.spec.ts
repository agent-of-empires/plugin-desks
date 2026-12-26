// Dictation: aoe records and the page writes what it hears into the text box whose microphone was pressed. The test
// plays the Speech server (__heard in harness/host.html).
import { expect, test, type Page } from "@playwright/test";
import { actions, loaded, open, SHOTS, tap } from "./harness";
import type { Item } from "../src/types";
import { UPRIGHT } from "./iphone";

const heard = (page: Page, state: string, text: string, more = {}) =>
  page.evaluate(([s, t, m]) => (window as unknown as { __heard: (...a: unknown[]) => void }).__heard(s, t, m), [state, text, more] as const);
/** The orchestrator puts a new card in w2's place; the harness moves the page's revision with it. */
const replaceCard = (page: Page) =>
  page.evaluate(() => {
    const { full, payload } = (window as unknown as { __HARNESS: { full: Record<string, Item>; payload: { focus: Item; ctx: { rev: number } } } }).__HARNESS;
    full.w2 = { ...full.w2, card: { ...full.w2.card!, n: 2 } };
    payload.focus = structuredClone(full.w2);
    payload.ctx.rev += 1;
  });
/** Once the new words have faded in. */
async function shot(page: Page, name: string) {
  if (!process.env.SCREENSHOTS) return;
  await page.waitForTimeout(400);
  await page.screenshot({ path: `${SHOTS}/${name}.png` });
}

test("desktop: a reply is spoken into its box, and its buttons wait for the final text", async ({ page }) => {
  const { frame, errors } = await open(page, { width: 1440, height: 900, link: "w1", extra: { speech: {} } });
  const main = await loaded(frame);
  const reply = main.getByRole("textbox", { name: /^Reply on/ });
  const send = main.locator('[data-primary="true"]');
  await reply.scrollIntoViewIfNeeded();
  await shot(page, "speech-desktop-reply");
  await reply.fill("Yes,");
  await expect(send).toBeEnabled();
  await main.locator("[data-ask]").getByRole("button", { name: "Dictate" }).click();
  const stop = page.getByRole("button", { name: "Stop dictating" });
  await expect(stop).toBeVisible();
  await heard(page, "recording", "but run the tests on the work tree", { settled: 17 });
  await expect(reply).toHaveValue("Yes, but run the tests on the work tree");
  await expect(send).toBeDisabled();
  await shot(page, "speech-desktop");
  await stop.click();
  await heard(page, "done", "but run the tests on the worktree first.");
  await expect(reply).toHaveValue("Yes, but run the tests on the worktree first.");
  await send.click();
  await expect.poll(async () => (await actions(page, "answer"))[0]?.text).toBe("Yes, but run the tests on the worktree first.");
  expect(errors).toEqual([]);
});

test("desktop: a held answer has the dictated words, Undo brings them back, and u spoken over takes nothing back", async ({ page }) => {
  const { frame, errors } = await open(page, { width: 1440, height: 900, link: "w1", extra: { hold: 60_000, speech: {} } });
  const main = await loaded(frame);
  const reply = main.getByRole("textbox", { name: /^Reply on/ });
  const dictate = async (within: string, words: string) => {
    await main.locator(within).getByRole("button", { name: "Dictate" }).click();
    await expect(page.getByRole("button", { name: "Stop dictating" })).toBeVisible();
    await heard(page, "done", words);
  };
  const send = main.locator('[data-primary="true"]');
  await dictate("[data-ask]", "Tests first.");
  await send.click();
  await frame.locator("[data-given]").getByRole("button", { name: "Undo" }).click({ delay: 450 });
  await expect(reply).toHaveValue("Tests first.");
  await dictate("[data-ask]", "Then merge.");
  await send.click();
  await expect.poll(async () => (await actions(page, "answer")).map((a) => a.text)).toEqual(["Tests first.", "Tests first. Then merge."]);
  await expect(frame.locator("[data-given]")).toBeVisible();

  await main.getByRole("button", { name: "Ask about this card" }).click();
  await main.locator("[data-ask-about]").getByRole("button", { name: "Dictate" }).click();
  await page.getByRole("button", { name: "Stop dictating" }).focus();
  await page.keyboard.press("u");
  await heard(page, "done", "Why?");
  await expect(main.getByRole("textbox", { name: /^Your question about / })).toHaveValue("Why?");
  expect((await actions(page, "undo")).length).toBe(1);
  expect(errors).toEqual([]);
});

test("phone: the microphone opens the text sheet and records, and Done waits for the final text", async ({ page }) => {
  const { frame, errors } = await open(page, { ...UPRIGHT, link: "w1", extra: { strip: true, speech: {} } });
  const reply = (await loaded(frame)).getByRole("textbox", { name: /^Reply on/ });
  await reply.evaluate((e) => e.scrollIntoView({ block: "center" }));
  await shot(page, "speech-phone-reply");
  await tap(page, frame.locator("[data-ask]").getByRole("button", { name: "Dictate" }));
  const sheet = frame.locator("[data-sheet]").getByRole("dialog");
  await expect(page.getByRole("button", { name: "Stop dictating" })).toBeVisible();
  await heard(page, "recording", "run the tests on the work tree", { settled: 13 });
  await expect(sheet.getByRole("textbox")).toHaveValue("run the tests on the work tree");
  await shot(page, "speech-phone");
  await tap(page, sheet.getByRole("button", { name: "Done" }));
  await expect(sheet).toBeVisible();
  await heard(page, "done", "Run the tests on the worktree.");
  await expect(sheet).toHaveCount(0);
  await expect(reply).toHaveValue("Run the tests on the worktree.");
  expect(errors).toEqual([]);
});

for (const { how, act } of [
  { how: "Stop, and then the shortcut sends the question", act: "stop" },
  { how: "Escape brings the old text back", act: "escape" },
])
  test(`desktop, by keyboard in a question about a card: ${how}, never the card's button`, async ({ page }) => {
    const { frame, errors } = await open(page, { width: 1440, height: 900, link: "w2", extra: { speech: {} } });
    const main = await loaded(frame);
    await main.getByRole("button", { name: "Ask about this card" }).click();
    const box = main.getByRole("textbox", { name: /^Your question about / });
    await box.fill("Why?");
    await page.keyboard.press("Tab"); // Attach files
    await page.keyboard.press("Tab");
    await page.keyboard.press("Enter");
    const stop = page.getByRole("button", { name: "Stop dictating" });
    await expect(stop).toBeVisible();
    await expect(box).toBeFocused();
    await heard(page, "recording", "And why now");
    await expect(box).toHaveValue("Why? And why now");
    await page.keyboard.press("Control+Enter"); // not while words are to come
    if (act === "escape") {
      await page.keyboard.press("Escape");
      await expect(box).toHaveValue("Why?");
    } else {
      await stop.focus();
      await page.keyboard.press("Enter");
      await heard(page, "done", "And why now?");
      await expect(box).toHaveValue("Why? And why now?");
    }
    await expect(box).toBeFocused();
    await page.keyboard.press("Control+Enter");
    await expect.poll(async () => (await actions(page, "ask")).map((a) => a.text)).toEqual([act === "stop" ? "Why? And why now?" : "Why?"]);
    expect(await actions(page, "answer")).toEqual([]);
    expect(errors).toEqual([]);
  });

test("desktop, by mouse: in a draft come back to, the words go to its end; Escape ends only the recording", async ({ page }) => {
  const { frame, errors } = await open(page, { width: 1440, height: 900, link: "w1", extra: { speech: {} } });
  const reply = (await loaded(frame)).getByRole("textbox", { name: /^Reply on/ });
  await reply.fill("Yes, tests first.");
  await frame.getByRole("button", { name: "Next card" }).first().click();
  await expect(reply).toHaveValue("");
  await frame.getByRole("button", { name: "Previous card" }).first().click();
  await expect(reply).toHaveValue("Yes, tests first.");
  await frame.locator("[data-ask]").getByRole("button", { name: "Dictate" }).click();
  await expect(page.getByRole("button", { name: "Stop dictating" })).toBeVisible();
  await heard(page, "recording", "Then merge");
  await expect(reply).toHaveValue("Yes, tests first. Then merge");
  await page.keyboard.press("Escape");
  await expect(reply).toHaveValue("Yes, tests first.");

  // the desk's own question box is a popover, which Escape closes
  await frame.getByRole("button", { name: "Ask the Build orchestrator" }).click();
  const question = frame.getByRole("dialog").getByRole("textbox");
  await question.fill("Old");
  await frame.getByRole("dialog").getByRole("button", { name: "Dictate" }).click();
  await expect(page.getByRole("button", { name: "Stop dictating" })).toBeVisible();
  await heard(page, "recording", "wrong words");
  await expect(question).toHaveValue("Old wrong words");
  await page.keyboard.press("Escape");
  await expect(question).toHaveValue("Old");
  await page.keyboard.press("Escape");
  await expect(question).toHaveCount(0);

  // opened again it has the focus, and still the words go to its end; a click puts the cursor where it is made
  await frame.getByRole("button", { name: "Ask the Build orchestrator" }).click();
  await expect(question).toBeFocused();
  await frame.getByRole("dialog").getByRole("button", { name: "Dictate" }).click();
  await expect(page.getByRole("button", { name: "Stop dictating" })).toBeVisible();
  await heard(page, "done", "and new");
  await expect(question).toHaveValue("Old and new");
  await page.keyboard.press("Escape");
  await reply.click({ position: { x: 7, y: 16 } });
  expect(await reply.evaluate((e: HTMLTextAreaElement) => e.selectionStart)).toBeLessThan(3);
  expect(errors).toEqual([]);
});

for (const phone of [false, true])
  test(`${phone ? "phone, the text sheet" : "desktop, a question"}: the box hides its own cursor while words come; then it stands after them, or after Cancel where it was`, async ({ page }) => {
    const { frame, errors } = await open(page, { ...(phone ? UPRIGHT : { width: 1440, height: 900 }), link: "w2", extra: { strip: phone, speech: {} } });
    await loaded(frame);
    if (phone) await tap(page, frame.locator("[data-ask]").getByRole("textbox", { name: /^Reply on/ }));
    else await frame.getByRole("button", { name: "Ask the Build orchestrator" }).click();
    const at = frame.getByRole("dialog");
    const box = at.getByRole("textbox");
    // in its own color, as an iPhone paints it: Chromium gives it the text's, which is transparent meanwhile
    await box.evaluate((e) => e.style.setProperty("color", "red", "important"));
    const cursor = () => box.evaluate((e: HTMLTextAreaElement) => [getComputedStyle(e).caretColor === "rgba(0, 0, 0, 0)" ? "hidden" : "shown", e.value.slice(0, e.selectionStart), e.value.slice(e.selectionStart, e.selectionEnd)]);
    const dictate = async () => {
      const mic = at.getByRole("button", { name: "Dictate" });
      await (phone ? tap(page, mic) : mic.click());
      await expect(page.getByRole("button", { name: "Stop dictating" })).toBeVisible();
    };
    await box.fill("Yes, merge it.");
    await box.evaluate((e: HTMLTextAreaElement) => e.setSelectionRange(5, 10));
    await dictate();
    await heard(page, "recording", "rebase and");
    expect((await cursor())[0]).toBe("hidden");
    await heard(page, "finishing", "rebase and");
    expect((await cursor())[0]).toBe("hidden");
    const cancel = page.getByRole("button", { name: "Cancel dictation" });
    await (phone ? tap(page, cancel) : cancel.click());
    await expect.poll(cursor).toEqual(["shown", "Yes, ", "merge"]);
    await dictate();
    await heard(page, "recording", "rebase and");
    await heard(page, "done", "rebase");
    await expect(box).toHaveValue("Yes, rebase it.");
    await expect.poll(cursor).toEqual(["shown", "Yes, rebase", ""]);
    expect(errors).toEqual([]);
  });

test("desktop: the final text takes no focus from a field outside the page", async ({ page }) => {
  const { frame } = await open(page, { width: 1440, height: 900, link: "w1", extra: { speech: {} } });
  const main = await loaded(frame);
  await main.locator("[data-ask]").getByRole("button", { name: "Dictate" }).click();
  await expect(page.getByRole("button", { name: "Stop dictating" })).toBeVisible();
  await main.getByRole("heading", { name: "Ship the theme fix" }).click();
  await page.evaluate(() => document.body.appendChild(document.createElement("input")).focus());
  await heard(page, "done", "Yes.");
  await expect(main.getByRole("textbox", { name: /^Reply on/ })).toHaveValue("Yes.");
  await page.keyboard.type("x");
  expect(await page.evaluate(() => document.querySelector("input")!.value)).toBe("x");
});

test("desktop: with a question open, the shortcut from outside its box never answers the card; back in the page it sends", async ({ page }) => {
  const { frame } = await open(page, { width: 1440, height: 900, link: "w2", extra: { speech: {} } });
  const main = await loaded(frame);
  await main.getByRole("button", { name: "Ask about this card" }).click();
  await main.getByRole("textbox", { name: /^Your question about / }).fill("Why?");
  await page.keyboard.press("Tab"); // Attach files
  await page.keyboard.press("Tab");
  await page.keyboard.press("Enter");
  await page.getByRole("button", { name: "Stop dictating" }).focus();
  await heard(page, "recording", "This way");
  await page.evaluate(() => document.body.appendChild(document.createElement("input")).focus());
  await heard(page, "done", "This way?");
  await expect(page.getByRole("button", { name: "Stop dictating" })).toHaveCount(0);
  await page.locator("#page").focus();
  await page.keyboard.press("Control+Enter");
  await expect.poll(async () => (await actions(page, "ask")).map((a) => a.text)).toEqual(["Why? This way?"]);

  await main.getByRole("button", { name: "Ask about this card" }).click();
  await main.getByRole("textbox", { name: /^Your question about / }).evaluate((e: HTMLElement) => e.blur());
  await page.keyboard.press("Control+Enter");
  await main.getByRole("button", { name: "Cancel" }).focus();
  await page.keyboard.press("Control+Enter");
  expect(await actions(page, "answer")).toEqual([]);
  // the card's own answer still goes
  await main.getByRole("textbox", { name: /^Reply on/ }).fill("Fine.");
  await page.keyboard.press("Control+Enter");
  await expect.poll(async () => (await actions(page, "answer")).length).toBe(1);
});

test("phone with a keyboard: in a one-line field's sheet, Enter on a button presses it and is not Done", async ({ page }) => {
  const { frame } = await open(page, { ...UPRIGHT, link: "w1", extra: { strip: true, speech: {} } });
  await tap(page, (await loaded(frame)).locator('[data-question="q3"]').getByRole("checkbox", { name: "Other" }));
  const sheet = frame.locator("[data-sheet]").getByRole("dialog");
  await sheet.getByRole("button", { name: "Dictate" }).press("Enter");
  await expect(page.getByRole("button", { name: "Stop dictating" })).toBeVisible();
  await heard(page, "recording", "wrong");
  await page.getByRole("button", { name: "Cancel dictation" }).press("Enter");
  await expect(sheet.getByRole("textbox")).toHaveValue("");
  await expect(sheet).toBeVisible();
});

test("phone with a keyboard: while the sheet records, its keys never answer the card", async ({ page }) => {
  const { frame } = await open(page, { ...UPRIGHT, link: "w2", extra: { strip: true, speech: {} } });
  await tap(page, (await loaded(frame)).locator("[data-ask]").getByRole("button", { name: "Dictate" }));
  const sheet = frame.locator("[data-sheet]").getByRole("dialog");
  await expect(page.getByRole("button", { name: "Stop dictating" })).toBeVisible();
  await heard(page, "recording", "do not merge");
  await page.keyboard.press("Escape");
  await expect(sheet.getByRole("textbox")).toHaveValue("");
  await expect(sheet).toBeVisible();
  await page.keyboard.press("Control+Enter");
  await expect(sheet).toHaveCount(0);
  expect(await actions(page, "answer")).toEqual([]);
});

test("a refused start says why, and leaves the text and the microphone", async ({ page }) => {
  const { frame } = await open(page, { width: 1440, height: 900, link: "w1", extra: { speech: { refused: "A recording is already running." } } });
  const ask = (await loaded(frame)).locator("[data-ask]");
  await ask.getByRole("textbox", { name: /^Reply on/ }).fill("Yes.");
  await ask.getByRole("button", { name: "Dictate" }).click();
  await expect(ask.getByRole("alert")).toHaveText("A recording is already running.");
  await expect(ask.getByRole("textbox", { name: /^Reply on/ })).toHaveValue("Yes.");
  await expect(ask.getByRole("button", { name: "Dictate" })).toBeEnabled();
});

test("desktop: the arrow of aoe's row sends the reply alone once the final text is in; a card with questions has none", async ({ page }) => {
  const { frame, errors } = await open(page, { width: 1440, height: 900, link: "w2", extra: { speech: {} } });
  const main = await loaded(frame);
  const reply = main.getByRole("textbox", { name: /^Reply on/ });
  await reply.fill("Yes,");
  await main.locator("[data-ask]").getByRole("button", { name: "Dictate" }).click();
  await heard(page, "recording", "but run the tests");
  await page.getByRole("button", { name: "Stop and send" }).click();
  expect(await actions(page, "answer")).toEqual([]);
  await heard(page, "failed", "but run the tests", { why: "The Speech server is busy." });
  await expect(reply).toHaveValue("Yes, but run the tests");
  await page.getByRole("button", { name: "Close" }).click();
  await expect(main.locator("[data-ask]").getByRole("button", { name: "Dictate" })).toBeVisible();
  expect(await actions(page, "answer")).toEqual([]);

  // by key: a second click at once in the same place is taken for a double click
  await main.locator("[data-ask]").getByRole("button", { name: "Dictate" }).press("Enter");
  await heard(page, "recording", "first");
  await page.getByRole("button", { name: "Stop and send" }).click();
  await heard(page, "done", "first.");
  await expect.poll(async () => (await actions(page, "answer")).map((a) => [a.text, a.button])).toEqual([["Yes, but run the tests first.", undefined]]);

  await frame.getByRole("button", { name: /Ship the theme fix/ }).first().click();
  await main.locator("[data-ask]").getByRole("button", { name: "Dictate" }).click();
  await expect(page.getByRole("button", { name: "Stop dictating" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Stop and send" })).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("phone: the arrow of a reply waits for its file: the sheet stays, and says so", async ({ page }) => {
  const { frame } = await open(page, { ...UPRIGHT, link: "w2", extra: { strip: true, speech: {}, attachHeld: true } });
  await tap(page, (await loaded(frame)).getByRole("textbox", { name: /^Reply on/ }));
  const sheet = frame.locator("[data-sheet]").getByRole("dialog");
  const arrow = async (words: string) => {
    await tap(page, sheet.getByRole("button", { name: "Dictate" }));
    await heard(page, "recording", words);
    await tap(page, page.getByRole("button", { name: "Stop and send" }));
    await heard(page, "done", words);
  };
  await sheet.locator('input[type="file"]').setInputFiles({ name: "build.log", mimeType: "text/plain", buffer: Buffer.from("step 3 failed") });
  await page.waitForFunction(() => "__letGo" in window);
  await arrow("Look at this.");
  await expect(sheet.getByRole("textbox")).toHaveValue("Look at this.");
  await expect(sheet.locator("[data-attach-line]")).toContainText("Send waits for it.");
  await page.evaluate(() => {
    const w = window as never as { __HARNESS: { attachHeld: boolean }; __letGo: () => void };
    w.__HARNESS.attachHeld = false;
    w.__letGo();
  });
  await expect(sheet.locator("[data-tile=ready]")).toHaveCount(1);
  await arrow("Thanks.");
  await expect(sheet).toHaveCount(0);
  await expect.poll(() => actions(page, "answer")).toMatchObject([{ text: "Look at this. Thanks.", files: [expect.any(String)] }]);
});

test("phone: the arrow sends the reply straight from the text sheet, and a question too", async ({ page }) => {
  const { frame, errors } = await open(page, { ...UPRIGHT, link: "w2", extra: { strip: true, speech: {} } });
  const main = await loaded(frame);
  await tap(page, main.getByRole("textbox", { name: /^Reply on/ }));
  const sheet = frame.locator("[data-sheet]").getByRole("dialog");
  await tap(page, sheet.getByRole("button", { name: "Dictate" }));
  await heard(page, "recording", "run the tests");
  await tap(page, page.getByRole("button", { name: "Stop and send" }));
  await expect(sheet).toBeVisible();
  await heard(page, "done", "Run the tests.");
  await expect(sheet).toHaveCount(0);
  await expect.poll(async () => (await actions(page, "answer")).map((a) => a.text)).toEqual(["Run the tests."]);

  // its own Send, not a field's: a question
  await tap(page, frame.getByRole("button", { name: /^Ask/ }).first());
  await tap(page, sheet.getByRole("button", { name: "Dictate" }));
  await heard(page, "recording", "why");
  await tap(page, page.getByRole("button", { name: "Stop and send" }));
  await heard(page, "done", "Why?");
  await expect.poll(async () => (await actions(page, "ask")).map((a) => a.text)).toEqual(["Why?"]);
  await expect(sheet).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("desktop: aoe's row lies on the strip in the box as it grows, and at the bottom while the strip is covered", async ({ page }) => {
  const { frame } = await open(page, { width: 1440, height: 900, link: "w2", extra: { speech: {} } });
  const main = await loaded(frame);
  await main.locator("[data-ask]").getByRole("button", { name: "Dictate" }).click();
  const row = page.locator("#row");
  const same = async () => {
    const [a, b] = [await row.boundingBox(), await main.locator("[data-row]").boundingBox()];
    // either may not be drawn yet
    return !!a && !!b && Math.max(Math.abs(a.x - b.x), Math.abs(a.y - b.y), Math.abs(a.width - b.width)) < 1;
  };
  await expect.poll(same).toBe(true);
  const height = async () => (await main.locator("[data-reply]").boundingBox())!.height;
  const first = await height();
  await heard(page, "recording", "run the tests ".repeat(30));
  await expect.poll(same).toBe(true);
  expect(await height()).toBeGreaterThan(first);
  await frame.locator("body").evaluate((b) => b.insertAdjacentHTML("beforeend", '<div id="over" style="position:fixed;inset:0;z-index:99"></div>'));
  await expect(row).toHaveAttribute("data-on", "page");
  await frame.locator("#over").evaluate((e) => e.remove());
  await expect(row).toHaveAttribute("data-on", "box");
  await expect.poll(same).toBe(true);
});

test("desktop: a question spoken about a card waits in its box when another card came before the last words", async ({ page }) => {
  const { frame, errors } = await open(page, { width: 1440, height: 900, link: "w2", extra: { speech: {} } });
  const main = await loaded(frame);
  await main.getByRole("button", { name: "Ask about this card" }).click();
  const box = main.getByRole("textbox", { name: /^Your question about / });
  const ask = async (words: string, meanwhile?: () => Promise<void>) => {
    const arrow = page.getByRole("button", { name: "Stop and send" });
    await main.locator("[data-ask-about]").getByRole("button", { name: "Dictate" }).press("Enter");
    await expect(arrow).toBeVisible();
    await heard(page, "recording", words);
    await arrow.click();
    await meanwhile?.();
    await heard(page, "done", words);
  };
  await ask("Why?", async () => {
    await main.locator("[data-reply=w2]").evaluate((e) => e.setAttribute("data-was", "card 1"));
    await replaceCard(page);
    await expect(main.locator("[data-reply=w2]:not([data-was])")).toBeVisible();
  });
  await expect(box).toHaveValue("Why?");
  await ask("And why now?");
  await expect.poll(async () => (await actions(page, "ask")).map((a) => [a.card, a.text])).toEqual([[2, "Why? And why now?"]]);
  expect(errors).toEqual([]);
});

test("phone: words spoken for a card never answer the one that came in its place", async ({ page }) => {
  const { frame } = await open(page, { ...UPRIGHT, link: "w2", extra: { strip: true, speech: {} } });
  await tap(page, (await loaded(frame)).getByRole("textbox", { name: /^Reply on/ }));
  const sheet = frame.locator("[data-sheet]").getByRole("dialog");
  await tap(page, sheet.getByRole("button", { name: "Dictate" }));
  await heard(page, "recording", "approve it");
  await tap(page, page.getByRole("button", { name: "Stop and send" }));
  await frame.locator("[data-reply=w2]").evaluate((e) => e.setAttribute("data-was", "card 1"));
  await replaceCard(page);
  await expect(frame.locator("[data-reply=w2]")).toHaveCount(1);
  await expect(async () => expect(await frame.locator("[data-reply=w2]").getAttribute("data-was")).toBe(null)).toPass();
  await heard(page, "done", "Approve it.");
  await expect(sheet).toContainText("This field is no longer on the page");
  expect(await actions(page, "answer")).toEqual([]);
});
