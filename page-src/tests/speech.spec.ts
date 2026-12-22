// Dictation: aoe records and the page writes what it hears into the text box whose microphone was pressed. The test
// plays the Speech server (__heard in harness/host.html).
import { expect, test, type Page } from "@playwright/test";
import { actions, loaded, open, SHOTS, tap } from "./harness";
import { UPRIGHT } from "./iphone";

const levels = Array.from({ length: 90 }, (_, i) => (i > 70 ? 0.05 : Math.abs(Math.sin(i / 3) * Math.cos(i / 7))));
const heard = (page: Page, state: string, text: string, more = {}) =>
  page.evaluate(([s, t, m]) => (window as unknown as { __heard: (...a: unknown[]) => void }).__heard(s, t, m), [state, text, more] as const);
/** Once the new words have faded in. */
async function shot(page: Page, name: string) {
  if (!process.env.SCREENSHOTS) return;
  await page.waitForTimeout(400);
  await page.screenshot({ path: `${SHOTS}/${name}.png` });
}

test("desktop: a reply is spoken into its box, and its buttons wait for the final text", async ({ page }) => {
  const { frame, errors } = await open(page, { width: 1440, height: 900, link: "w1", extra: { speech: { levels } } });
  const main = await loaded(frame);
  const reply = main.getByRole("textbox", { name: /^Reply on/ });
  const send = main.locator('[data-primary="true"]');
  await reply.scrollIntoViewIfNeeded();
  await shot(page, "speech-desktop-reply");
  await reply.fill("Yes,");
  await expect(send).toBeEnabled();
  await main.locator("[data-ask]").getByRole("button", { name: "Dictate" }).click();
  const stop = main.getByRole("button", { name: "Stop dictating" });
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
  const { frame, errors } = await open(page, { width: 1440, height: 900, link: "w1", extra: { hold: 60_000, speech: { levels } } });
  const main = await loaded(frame);
  const reply = main.getByRole("textbox", { name: /^Reply on/ });
  const dictate = async (within: string, words: string) => {
    await main.locator(within).getByRole("button", { name: "Dictate" }).click();
    await expect(main.getByRole("button", { name: "Stop dictating" })).toBeVisible();
    await heard(page, "done", words);
  };
  const send = main.locator('[data-primary="true"]');
  const sent = main.getByRole("region", { name: "Your answer" });
  await dictate("[data-ask]", "Tests first.");
  await send.click();
  await expect(sent.locator("[data-hold-left]")).toBeVisible();
  await expect(sent).toContainText("Tests first.");
  await sent.getByRole("button", { name: "Undo" }).click();
  await expect(reply).toHaveValue("Tests first.");
  await dictate("[data-ask]", "Then merge.");
  await send.click();
  await expect.poll(async () => (await actions(page, "answer")).map((a) => a.text)).toEqual(["Tests first.", "Tests first. Then merge."]);

  await main.getByRole("button", { name: "Ask about this card" }).click();
  await main.locator("[data-ask-about]").getByRole("button", { name: "Dictate" }).click();
  await main.getByRole("button", { name: "Stop dictating" }).focus();
  await page.keyboard.press("u");
  await heard(page, "done", "Why?");
  await expect(main.getByRole("textbox", { name: /^Your question about / })).toHaveValue("Why?");
  expect((await actions(page, "undo")).length).toBe(1);
  expect(errors).toEqual([]);
});

test("phone: the microphone opens the text sheet and records, and Done waits for the final text", async ({ page }) => {
  const { frame, errors } = await open(page, { ...UPRIGHT, link: "w1", extra: { strip: true, speech: { levels } } });
  const reply = (await loaded(frame)).getByRole("textbox", { name: /^Reply on/ });
  await reply.evaluate((e) => e.scrollIntoView({ block: "center" }));
  await shot(page, "speech-phone-reply");
  await tap(page, frame.locator("[data-ask]").getByRole("button", { name: "Dictate" }));
  const sheet = frame.locator("[data-sheet]").getByRole("dialog");
  await expect(sheet.getByRole("button", { name: "Stop dictating" })).toBeVisible();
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
    const { frame, errors } = await open(page, { width: 1440, height: 900, link: "w2", extra: { speech: { levels } } });
    const main = await loaded(frame);
    await main.getByRole("button", { name: "Ask about this card" }).click();
    const box = main.getByRole("textbox", { name: /^Your question about / });
    await box.fill("Why?");
    await page.keyboard.press("Tab");
    await page.keyboard.press("Enter");
    const stop = main.getByRole("button", { name: "Stop dictating" });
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
    }
    await expect(box).toBeFocused();
    await page.keyboard.press("Control+Enter");
    await expect.poll(async () => (await actions(page, "ask")).map((a) => a.text)).toEqual([act === "stop" ? "Why? And why now?" : "Why?"]);
    expect(await actions(page, "answer")).toEqual([]);
    expect(errors).toEqual([]);
  });

test("desktop, by mouse: in a draft come back to, the words go to its end; Escape ends only the recording", async ({ page }) => {
  const { frame, errors } = await open(page, { width: 1440, height: 900, link: "w1", extra: { speech: { levels } } });
  const reply = (await loaded(frame)).getByRole("textbox", { name: /^Reply on/ });
  await reply.fill("Yes, tests first.");
  await frame.getByRole("button", { name: "Next card" }).first().click();
  await expect(reply).toHaveValue("");
  await frame.getByRole("button", { name: "Previous card" }).first().click();
  await expect(reply).toHaveValue("Yes, tests first.");
  await frame.locator("[data-ask]").getByRole("button", { name: "Dictate" }).click();
  await expect(frame.getByRole("button", { name: "Stop dictating" })).toBeVisible();
  await heard(page, "recording", "Then merge");
  await expect(reply).toHaveValue("Yes, tests first. Then merge");
  await page.keyboard.press("Escape");
  await expect(reply).toHaveValue("Yes, tests first.");

  // the desk's own question box is a popover, which Escape closes
  await frame.getByRole("button", { name: "Ask the Build orchestrator" }).click();
  const question = frame.getByRole("dialog").getByRole("textbox");
  await question.fill("Old");
  await frame.getByRole("dialog").getByRole("button", { name: "Dictate" }).click();
  await expect(frame.getByRole("dialog").getByRole("button", { name: "Stop dictating" })).toBeVisible();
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
  await expect(frame.getByRole("dialog").getByRole("button", { name: "Stop dictating" })).toBeVisible();
  await heard(page, "done", "and new");
  await expect(question).toHaveValue("Old and new");
  await page.keyboard.press("Escape");
  await reply.click({ position: { x: 14, y: 16 } });
  expect(await reply.evaluate((e: HTMLTextAreaElement) => e.selectionStart)).toBeLessThan(3);
  expect(errors).toEqual([]);
});

for (const phone of [false, true])
  test(`${phone ? "phone, the text sheet" : "desktop, a question"}: the box hides its own cursor while words come; then it stands after them, or after Cancel where it was`, async ({ page }) => {
    const { frame, errors } = await open(page, { ...(phone ? UPRIGHT : { width: 1440, height: 900 }), link: "w2", extra: { strip: phone, speech: { levels } } });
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
      await expect(at.getByRole("button", { name: "Stop dictating" })).toBeVisible();
    };
    await box.fill("Yes, merge it.");
    await box.evaluate((e: HTMLTextAreaElement) => e.setSelectionRange(5, 10));
    await dictate();
    await heard(page, "recording", "rebase and");
    expect((await cursor())[0]).toBe("hidden");
    await heard(page, "finishing", "rebase and");
    expect((await cursor())[0]).toBe("hidden");
    const cancel = at.getByRole("button", { name: "Cancel dictation" });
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
  const { frame } = await open(page, { width: 1440, height: 900, link: "w1", extra: { speech: { levels } } });
  const main = await loaded(frame);
  await main.locator("[data-ask]").getByRole("button", { name: "Dictate" }).click();
  await expect(main.getByRole("button", { name: "Stop dictating" })).toBeVisible();
  await main.getByRole("heading", { name: "Ship the theme fix" }).click();
  await page.evaluate(() => document.body.appendChild(document.createElement("input")).focus());
  await heard(page, "done", "Yes.");
  await expect(main.getByRole("textbox", { name: /^Reply on/ })).toHaveValue("Yes.");
  await page.keyboard.type("x");
  expect(await page.evaluate(() => document.querySelector("input")!.value)).toBe("x");
});

test("desktop: with a question open, the shortcut from outside its box never answers the card; back in the page it sends", async ({ page }) => {
  const { frame } = await open(page, { width: 1440, height: 900, link: "w2", extra: { speech: { levels } } });
  const main = await loaded(frame);
  await main.getByRole("button", { name: "Ask about this card" }).click();
  await main.getByRole("textbox", { name: /^Your question about / }).fill("Why?");
  await page.keyboard.press("Tab");
  await page.keyboard.press("Enter");
  await main.getByRole("button", { name: "Stop dictating" }).focus();
  await heard(page, "recording", "This way");
  await page.evaluate(() => document.body.appendChild(document.createElement("input")).focus());
  await heard(page, "done", "This way?");
  await expect(main.getByRole("button", { name: "Stop dictating" })).toHaveCount(0);
  await page.locator("#page").focus();
  await page.keyboard.press("Control+Enter");
  await expect.poll(async () => (await actions(page, "ask")).map((a) => a.text)).toEqual(["Why? This way?"]);

  await main.getByRole("button", { name: "Ask about this card" }).click();
  await main.getByRole("textbox", { name: /^Your question about / }).evaluate((e: HTMLElement) => e.blur());
  await page.keyboard.press("Control+Enter");
  await main.getByRole("radio", { name: "This card" }).focus();
  await page.keyboard.press("Control+Enter");
  expect(await actions(page, "answer")).toEqual([]);
  // the card's own answer still goes
  await main.getByRole("textbox", { name: /^Reply on/ }).fill("Fine.");
  await page.keyboard.press("Control+Enter");
  await expect.poll(async () => (await actions(page, "answer")).length).toBe(1);
});

test("phone with a keyboard: in a one-line field's sheet, Enter on a button presses it and is not Done", async ({ page }) => {
  const { frame } = await open(page, { ...UPRIGHT, link: "w1", extra: { strip: true, speech: { levels } } });
  await tap(page, (await loaded(frame)).getByLabel("Checks: your own answer"));
  const sheet = frame.locator("[data-sheet]").getByRole("dialog");
  await sheet.getByRole("button", { name: "Dictate" }).press("Enter");
  await expect(sheet.getByRole("button", { name: "Stop dictating" })).toBeVisible();
  await heard(page, "recording", "wrong");
  await sheet.getByRole("button", { name: "Cancel dictation" }).press("Enter");
  await expect(sheet.getByRole("textbox")).toHaveValue("");
  await expect(sheet).toBeVisible();
});

test("phone with a keyboard: while the sheet records, its keys never answer the card", async ({ page }) => {
  const { frame } = await open(page, { ...UPRIGHT, link: "w2", extra: { strip: true, speech: { levels } } });
  await tap(page, (await loaded(frame)).locator("[data-ask]").getByRole("button", { name: "Dictate" }));
  const sheet = frame.locator("[data-sheet]").getByRole("dialog");
  await expect(sheet.getByRole("button", { name: "Stop dictating" })).toBeVisible();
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
