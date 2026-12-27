// Files on a question and a reply: the button in the box, paste and drop, what waits in the box, what goes wrong, and what is
// still there after the page is loaded anew. The worker's side is played by harness/host.html.
import { expect, test, type FrameLocator, type Page } from "@playwright/test";
import { FULL, payloadFor } from "../harness/fixtures";
import { actions, card, loaded, open, pageFrame, SHOTS, tap, uploads, type Opts } from "./harness";
import { SIDEWAYS, UPRIGHT } from "./iphone";

const WORDS = "The button overlaps the title on my phone. Can you fix it?";
const LOG = { name: "build.log", mimeType: "text/plain", buffer: Buffer.from("step 3 failed\n") };
const phone: Opts = { ...UPRIGHT, extra: { strip: true } };
const shot = (page: Page, name: string) => process.env.SCREENSHOTS && page.screenshot({ path: `${SHOTS}/${name}.png` });

/** A picture like a phone's screenshot, drawn by the browser. */
async function picture(page: Page, name = "shot.png", w = 1179, h = 2556, type = "image/png") {
  const b = await page.evaluate(
    ([w, h, type]) => {
      const c = Object.assign(document.createElement("canvas"), { width: w, height: h });
      const x = c.getContext("2d")!;
      const box = (color: string, ...at: [number, number, number, number]) => ((x.fillStyle = color), x.fillRect(...at.map((n, i) => n * [w, h][i % 2]) as [number, number, number, number]));
      box("#f4f6f8", 0, 0, 1, 1);
      box("#2b3a4a", 0, 0, 1, 0.12);
      for (let i = 0; i < 6; i++) box("#c9d3dc", 0.06, 0.2 + i * 0.1, 0.88, 0.07);
      box("#e07a1f", 0.4, 0.08, 0.5, 0.08);
      return c.toDataURL(type).split(",")[1];
    },
    [w, h, type] as const,
  );
  return { name, mimeType: type, buffer: Buffer.from(b, "base64") };
}
const choose = (box: ReturnType<FrameLocator["locator"]>, files: { name: string; mimeType: string; buffer: Buffer }[]) => box.locator('input[type="file"]').setInputFiles(files);
const set = (page: Page, h: object) => page.evaluate((h) => Object.assign((window as never as { __HARNESS: object }).__HARNESS, h), h);

async function askSheet(page: Page, frame: FrameLocator) {
  await tap(page, frame.getByRole("button", { name: "Ask the Build orchestrator" }));
  return frame.locator("[data-sheet]").getByRole("dialog");
}

/** Where the button, the text and the files are: in the box's frame, the button at its lower left, nothing over the text. */
async function inFrame(box: ReturnType<FrameLocator["locator"]>, side = false) {
  const at = async (l: ReturnType<FrameLocator["locator"]>) => (await l.boundingBox())!;
  const add = box.getByRole("button", { name: "Attach files" });
  const [frame, button, text] = [await at(add.locator("xpath=../..")), await at(add), await at(box.getByRole("textbox"))];
  expect(button.x - frame.x).toBeLessThan(6);
  expect(frame.y + frame.height - button.y - button.height).toBeLessThan(6);
  const apart = (a: typeof text, b: typeof text) => a.x + a.width <= b.x + 1 || b.x + b.width <= a.x + 1 || a.y + a.height <= b.y + 1 || b.y + b.height <= a.y + 1;
  expect(apart(button, text)).toBe(true);
  for (const t of await box.locator("[data-tile]").all()) {
    const tile = await at(t);
    expect(apart(tile, text) && apart(tile, button)).toBe(true);
    expect(tile.x >= frame.x && tile.y >= frame.y && tile.x + tile.width <= frame.x + frame.width && tile.y + tile.height <= frame.y + frame.height).toBe(true);
    if (!side) expect(tile.y + tile.height).toBeLessThanOrEqual(button.y + 1);
  }
  return { frame, button, text };
}

const LONG = Array.from({ length: 14 }, (_, i) => `Line ${i + 1} of a long text that goes on to the edge of the box and past it`).join("\n");

test("the button is at the lower left in every box, also under long text and with files", async ({ page }) => {
  const { frame } = await open(page, { link: "w1" });
  const main = await loaded(frame);
  await main.getByRole("button", { name: "Ask about this card" }).click();
  for (const name of ["ask", "ask-about"]) {
    const box = main.locator(`[data-${name}]`);
    const text = box.getByRole("textbox", { name: name === "ask" ? /^Reply on / : /^Your question about / });
    const one = box.locator("[data-attach]");
    await text.click();
    const first = await inFrame(one);
    await text.fill(LONG);
    await inFrame(one);
    await choose(box, [await picture(page), LOG]);
    await expect(box.locator("[data-tile=ready]")).toHaveCount(2);
    await inFrame(one);
    // in sight, also where the bar of the answer may not grow
    await expect(one.getByRole("button", { name: "Attach files" })).toBeInViewport({ ratio: 1 });
    await shot(page, `attach-long-${name}-1440`);
    await text.fill("");
    // from the right: a second press at once where another button slid in counts as a double click
    for (const n of ["build.log", "shot.png"]) await box.getByRole("button", { name: `Remove ${n}` }).click();
    await expect(box.locator("[data-tile]")).toHaveCount(0);
    await text.click();
    expect((await inFrame(one)).frame.height).toBeCloseTo(first.frame.height, 0);
  }
});

for (const speech of [true, false])
  test(`desktop: a reply box has the button only while it is in use, ${speech ? "with" : "without"} a microphone`, async ({ page }) => {
    const { frame, errors } = await open(page, { link: "w1", extra: speech ? { speech: {} } : {} });
    const main = await loaded(frame);
    const box = main.locator("[data-ask]");
    const text = box.getByRole("textbox", { name: /^Reply on / });
    const add = box.getByRole("button", { name: "Attach files" });
    const mic = box.getByRole("button", { name: "Dictate" });
    const around = box.locator("[data-attach]");
    const title = main.getByRole("heading", { level: 3 });
    const at = () => around.boundingBox();
    await expect(add).toBeHidden();
    await expect(mic).toHaveCount(speech ? 1 : 0);
    await shot(page, `plus-closed-${speech}-1440`);
    const shut = await at();
    await text.click();
    await expect(add).toBeVisible();
    await shot(page, `plus-open-${speech}-1440`);
    expect(await at()).toEqual(shut);
    // the window to choose files takes the focus from the page's window, not from the box in it
    const chooser = page.waitForEvent("filechooser");
    await add.click();
    const got = await chooser;
    await text.evaluate((e) => (e.dispatchEvent(new FocusEvent("blur")), e.dispatchEvent(new FocusEvent("focusout", { bubbles: true }))));
    await expect(text).toBeFocused();
    await page.waitForTimeout(100); // it would be drawn by now
    await expect(add).toBeVisible();
    await got.setFiles([LOG]);
    await expect(box.locator("[data-tile=ready]")).toHaveCount(1);
    await text.click();
    const used = await at();
    await title.click();
    await expect(add).toBeHidden();
    await expect(box.locator("[data-tile=ready]")).toBeVisible();
    expect(await at()).toEqual(used); // nothing under the pointer moves
    await shot(page, `plus-closed-file-${speech}-1440`);
    // by keyboard the last file of a closed box leaves the focus in it
    await box.getByRole("button", { name: "Remove build.log" }).focus();
    await page.keyboard.press("Enter");
    await expect(text).toBeFocused();
    await expect(add).toBeVisible();
    expect(errors).toEqual([]);
  });

test("desktop: a reply that no longer fits its line as the list is dragged wider gets its buttons under it, once", async ({ page }) => {
  const { frame } = await open(page, { link: "w1", width: 1000 });
  const main = await loaded(frame);
  const text = main.getByRole("textbox", { name: "Reply on widgets#74" });
  await text.click();
  const at = async () => [(await text.boundingBox())!, (await main.getByRole("button", { name: "Attach files" }).boundingBox())!];
  const beside = async () => at().then(([line, add]) => add.y < line.y + line.height);
  // as many words as the line takes, in whichever font there is
  let words = "Keep it";
  for (let more = words; await beside(); more += " so") {
    words = more;
    await text.fill(`${more} so`);
  }
  await text.fill("");
  await text.fill(words);
  expect(await beside()).toBe(true);
  await pageFrame(page).evaluate(() => {
    const w = window as never as { turns: number };
    w.turns = 0;
    new MutationObserver((all) => (w.turns += all.length)).observe(document.querySelector("[data-reply], main textarea")!.parentElement!.parentElement!, { attributes: true, attributeFilter: ["class"] });
  });
  const edge = (await frame.getByRole("separator", { name: "Resize the card list" }).boundingBox())!;
  await page.mouse.move(edge.x + edge.width / 2, edge.y + 200);
  await page.mouse.down();
  await page.mouse.move(edge.x + 250, edge.y + 200, { steps: 10 });
  await page.mouse.up();
  await expect(async () => {
    const [tall, under] = await at();
    expect(under.y).toBeGreaterThanOrEqual(tall.y + tall.height - 1);
  }).toPass({ timeout: 3000 });
  expect(await pageFrame(page).evaluate(() => (window as never as { turns: number }).turns)).toBe(1); // it does not flip back and forth
});

test("phone: the button is in the sheet, not in the box on the card, which keeps its files", async ({ page }) => {
  const { frame, errors } = await open(page, { ...phone, link: "w1", extra: { strip: true, speech: {} } });
  const box = (await loaded(frame)).locator("[data-ask]");
  const add = (of: typeof box) => of.getByRole("button", { name: "Attach files" });
  await expect(add(box)).toBeHidden();
  await expect(box.getByRole("button", { name: "Dictate" })).toBeVisible();
  await shot(page, "plus-closed-390");
  await tap(page, box.getByRole("textbox", { name: /^Reply on / }));
  const sheet = frame.locator("[data-sheet]").getByRole("dialog");
  await expect(add(sheet)).toBeVisible();
  await shot(page, "plus-open-390");
  const chooser = page.waitForEvent("filechooser");
  await tap(page, add(sheet));
  await (await chooser).setFiles([LOG, await picture(page)]);
  await expect(sheet.locator("[data-tile=ready]")).toHaveCount(2);
  await expect(add(sheet)).toBeVisible();
  await tap(page, sheet.getByRole("button", { name: "Done" }));
  await expect(sheet).toHaveCount(0);
  await expect(box.locator("[data-tile=ready]")).toHaveCount(2);
  // a look at a picture does not open the box
  await tap(page, box.getByRole("button", { name: "View shot.png" }));
  await tap(page, frame.getByRole("dialog", { name: "shot.png" }).locator("[data-media-close]"));
  await expect(add(box)).toBeHidden();
  await shot(page, "plus-closed-file-390");
  expect(errors).toEqual([]);
});

test("phone: in the sheet nothing moves while the text grows, and beside the button is still the text", async ({ page }) => {
  const { frame } = await open(page, phone);
  const sheet = await askSheet(page, frame);
  const first = await inFrame(sheet);
  await sheet.getByRole("textbox").fill(LONG);
  expect(await inFrame(sheet)).toEqual(first);
  await shot(page, "attach-long-390");
  await page.mouse.click(first.frame.x + first.frame.width / 2, first.button.y + 22);
  await expect(sheet.getByRole("textbox")).toBeFocused();
});

test("phone: over the keyboard, which leaves a frame wider than high, the text has the whole width", async ({ page }) => {
  const { frame } = await open(page, { ...phone, extra: { strip: true, speech: {} } });
  const sheet = await askSheet(page, frame);
  await page.setViewportSize({ width: 390, height: 474 });
  await pageFrame(page).waitForFunction(() => innerHeight < innerWidth);
  await sheet.getByRole("textbox").fill(LONG);
  const { frame: box, text } = await inFrame(sheet);
  expect(text.x - box.x).toBeLessThan(6);
  expect(box.x + box.width - text.x - text.width).toBeLessThan(6);
  const mic = (await sheet.getByRole("button", { name: "Dictate" }).boundingBox())!;
  expect(mic.y).toBeGreaterThanOrEqual(text.y + text.height - 1);
});

test("phone: a question with a picture and a log; Send waits for them, a tap shows the picture", async ({ page }) => {
  const { frame, errors } = await open(page, phone);
  const sheet = await askSheet(page, frame);
  await shot(page, "attach-empty-390");
  const add = sheet.getByRole("button", { name: "Attach files" });
  const chooser = page.waitForEvent("filechooser");
  await tap(page, add);
  const got = await chooser;
  expect(got.isMultiple()).toBe(true);
  await sheet.getByRole("textbox").fill(WORDS);
  await set(page, { attachHeld: true });
  await got.setFiles([await picture(page), LOG]);
  const send = sheet.getByRole("button", { name: "Send" });
  await expect(sheet.locator("[data-attach-line]")).toHaveText(/^Uploading 1 of 2, \d+%\. Send waits for it\.$/);
  await expect(send).toBeDisabled();
  await shot(page, "attach-uploading-390");
  await page.waitForFunction(() => "__letGo" in window); // a slice is on its way
  await set(page, { attachHeld: false });
  await page.evaluate(() => (window as never as { __letGo: () => void }).__letGo());
  await expect(send).toBeEnabled();
  await expect(sheet.locator("[data-tile=ready]")).toHaveCount(2);
  await shot(page, "attach-ready-390");
  await inFrame(sheet);
  for (const b of [add, sheet.getByRole("button", { name: "Remove shot.png" })]) {
    const { width, height } = (await b.boundingBox())!;
    expect(Math.min(width, height)).toBeGreaterThanOrEqual(44);
  }
  await tap(page, sheet.getByRole("button", { name: "View shot.png" }));
  const viewer = frame.getByRole("dialog", { name: "shot.png" });
  await expect(viewer.locator("[data-media-big]")).toBeVisible();
  await shot(page, "attach-view-390");
  await tap(page, viewer.locator("[data-media-close]"));
  await expect(sheet.getByRole("textbox")).toHaveValue(WORDS);
  const ids = (await uploads(page)).filter((u) => !u.at).map((u) => u.upload);
  await tap(page, send);
  await expect(sheet).toHaveCount(0);
  await expect.poll(() => actions(page, "ask")).toEqual([{ text: WORDS, files: ids }]);
  await askSheet(page, frame);
  await expect(sheet.locator("[data-tile]")).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("phone on its side: the files are beside the text, and both stay in sight", async ({ page }) => {
  const { frame } = await open(page, { ...phone, ...SIDEWAYS, touch: true });
  const sheet = await askSheet(page, frame);
  await choose(sheet, [await picture(page), LOG, { ...LOG, name: "b.log" }, { ...LOG, name: "c.log" }]);
  await expect(sheet.locator("[data-tile=ready]")).toHaveCount(4);
  await shot(page, "attach-ready-844");
  const s = (await sheet.boundingBox())!;
  await inFrame(sheet, true);
  for (const b of await sheet.locator("[data-tile], textarea").all()) {
    const at = (await b.boundingBox())!;
    expect(at.y + at.height).toBeLessThanOrEqual(s.y + s.height);
    expect(at.x + at.width).toBeLessThanOrEqual(s.x + s.width);
  }
  expect((await sheet.getByRole("textbox").boundingBox())!.width).toBeGreaterThan(300);
});

test("a file that does not arrive keeps its place and the text; Retry sends it, without choosing it again", async ({ page }) => {
  test.slow(); // it tries by itself for some seconds first
  const { frame } = await open(page, phone);
  await set(page, { attachLost: true });
  const sheet = await askSheet(page, frame);
  await sheet.getByRole("textbox").fill(WORDS);
  await choose(sheet, [await picture(page), LOG]);
  await expect(sheet.getByRole("alert")).toContainText("shot.png and 1 more did not arrive.", { timeout: 30_000 });
  await shot(page, "attach-failed-390");
  await expect(sheet.getByRole("button", { name: "Send" })).toBeDisabled();
  await set(page, { attachLost: false });
  await tap(page, sheet.getByRole("button", { name: "Retry" }));
  await expect(sheet.locator("[data-tile=ready]")).toHaveCount(2);
  await expect(sheet.getByRole("alert")).toHaveCount(0);
  await expect(sheet.getByRole("textbox")).toHaveValue(WORDS);
  await expect(sheet.getByRole("button", { name: "Send" })).toBeEnabled();
});

test("the text and the files are still there after the page is loaded anew, and after Cancel", async ({ page }) => {
  const { frame } = await open(page, phone);
  const sheet = await askSheet(page, frame);
  await sheet.getByRole("textbox").fill(WORDS);
  await choose(sheet, [await picture(page)]);
  await expect(sheet.locator("[data-tile=ready]")).toHaveCount(1);
  await tap(page, sheet.getByRole("button", { name: "Cancel" }));
  await askSheet(page, frame);
  await expect(sheet.getByRole("textbox")).toHaveValue(WORDS);
  await expect.poll(async () => (await actions(page, "draft.set")).at(-1)).toMatchObject({ box: "ask build", text: WORDS, files: [{ name: "shot.png" }] });
  await page.reload();
  await expect(frame.getByRole("heading", { name: "Build desk", level: 1 })).toBeAttached();
  await askSheet(page, frame);
  await expect(sheet.getByRole("textbox")).toHaveValue(WORDS);
  await expect(sheet.getByRole("button", { name: "View shot.png" })).toBeVisible();
  await tap(page, sheet.getByRole("button", { name: "Send" }));
  await expect.poll(async () => (await actions(page, "ask"))[0]).toMatchObject({ text: WORDS, files: [expect.stringMatching(/^[0-9a-f]{32}$/)] });
});

test("phone: words typed in a reply's sheet are kept while its camera is open", async ({ page }) => {
  const { frame } = await open(page, { ...phone, link: "w1" });
  const main = await loaded(frame);
  await tap(page, main.getByRole("textbox", { name: /^Reply on / }));
  const sheet = frame.locator("[data-sheet]").getByRole("dialog");
  await sheet.getByRole("textbox").fill("Like th");
  const chooser = page.waitForEvent("filechooser");
  await tap(page, sheet.getByRole("button", { name: "Attach files" }));
  await chooser;
  await expect.poll(async () => (await actions(page, "draft.set")).at(-1)).toMatchObject({ box: "reply build w1@2", text: "Like th" });
  await page.reload();
  await expect((await loaded(frame)).getByRole("textbox", { name: /^Reply on / })).toHaveValue("Like th");
});

test("what is not taken says so by name, and the rest is added", async ({ page }) => {
  const { frame } = await open(page, { link: "w1" });
  const main = await loaded(frame);
  await main.getByRole("button", { name: "Ask about this card" }).click();
  const box = main.locator("[data-ask-about]");
  await box.getByRole("textbox").fill("Look:");
  await choose(box, [{ name: "app.zip", mimeType: "application/zip", buffer: Buffer.from("PK\x03\x04\x00\x00") }, { name: "big.pdf", mimeType: "application/pdf", buffer: Buffer.alloc(10 * 1024 * 1024 + 1, "%PDF-") }, LOG]);
  const said = box.getByRole("alert");
  await expect(said).toContainText("big.pdf was not added: it is larger than 10 MB.");
  await expect(said).toContainText("app.zip was not added: only pictures, PDFs and text files can be attached.");
  await expect(box.locator("[data-tile=ready]")).toHaveCount(1);
  await choose(box, ["1", "2", "3", "4"].map((n) => ({ ...LOG, name: `${n}.log` })));
  await expect(said).toHaveText("4 files at most in one message: 4.log and what came after it was not added.");
  await expect(box.locator("[data-tile=ready]")).toHaveCount(4);
  await shot(page, "attach-refused-1440");
  await expect(box.getByRole("textbox")).toHaveValue("Look:");
});

test("desktop: a picture pasted or dropped goes with the answer; removing by key keeps the focus there", async ({ page }) => {
  const { frame, errors } = await open(page, { link: "w1" });
  const main = await loaded(frame);
  const reply = main.getByRole("textbox", { name: /^Reply on / });
  const file = await picture(page, "image.png", 40, 30);
  const give = (on: "paste" | "drop" | "dragover", text = "", to = "textarea[data-reply]") =>
    pageFrame(page).evaluate(
      ({ on, b, text, to }) => {
        const data = new DataTransfer();
        data.items.add(new File([Uint8Array.from(atob(b), (c) => c.charCodeAt(0))], "image.png", { type: "image/png" }));
        if (text) data.setData("text/plain", text);
        const el = document.querySelector(to)!;
        const e = on === "paste" ? new ClipboardEvent(on, { clipboardData: data, bubbles: true, cancelable: true }) : new DragEvent(on, { dataTransfer: data, bubbles: true, cancelable: true });
        el.dispatchEvent(e);
        return e.defaultPrevented;
      },
      { on, b: file.buffer.toString("base64"), text, to },
    );
  const tiles = card(frame).locator("[data-tile=ready]");
  expect(await give("paste", "a table's text")).toBe(false); // the browser pastes the text
  expect(await give("paste")).toBe(true);
  await expect(tiles).toHaveCount(1);
  await give("dragover");
  await expect(main.locator("[data-attach][data-over]")).toHaveCount(1);
  await shot(page, "attach-drop-1440");
  await give("drop");
  await expect(tiles).toHaveCount(2);
  await expect(main.locator("[data-over]")).toHaveCount(0);
  // beside a box it opens nothing, also after another box was opened and closed
  const ask = main.getByRole("button", { name: "Ask about this card" });
  await ask.click();
  await main.locator("[data-ask-about]").getByRole("button", { name: "Cancel" }).click();
  await expect(main.locator("[data-ask-about]")).toHaveCount(0);
  expect(await give("drop", "", "body")).toBe(true);
  await expect(tiles).toHaveCount(2);
  const x = main.getByRole("button", { name: "Remove image.png" });
  await x.first().focus();
  await page.keyboard.press("Enter");
  await expect(x).toHaveCount(1);
  await expect(x).toBeFocused();
  await reply.fill("Like this?");
  await shot(page, "attach-reply-1440");
  await main.getByRole("button", { name: "Submit" }).click();
  await expect.poll(() => actions(page, "answer")).toEqual([{ key: "w1", card: 2, text: "Like this?", files: [expect.stringMatching(/^[0-9a-f]{32}$/)] }]);
  expect(errors).toEqual([]);
});

test("a large photo is made smaller and drawn anew, without the place the camera wrote into it", async ({ page }) => {
  const { frame } = await open(page, { link: "w1" });
  const main = await loaded(frame);
  const photo = await picture(page, "IMG_1.JPG", 4032, 3024, "image/jpeg");
  const exif = Buffer.concat([Buffer.from([0xff, 0xe1, 0, 24]), Buffer.from("Exif\0\0GPSLatitude 52.5")]);
  photo.buffer = Buffer.concat([photo.buffer.subarray(0, 2), exif, photo.buffer.subarray(2)]);
  await choose(main.locator("[data-ask]"), [photo]);
  await expect(main.locator("[data-tile=ready]")).toHaveCount(1);
  const sent = await page.evaluate(() => Object.values(JSON.parse(sessionStorage.getItem("harness-uploads")!)) as { name: string; b: string }[]);
  expect(sent[0].name).toBe("IMG_1.jpg");
  const bytes = Buffer.from(sent[0].b, "base64");
  expect(bytes.includes("GPSLatitude")).toBe(false);
  const size = await page.evaluate(async (b) => {
    const i = Object.assign(new Image(), { src: `data:image/jpeg;base64,${b}` });
    await i.decode();
    return [i.naturalWidth, i.naturalHeight];
  }, sent[0].b);
  expect(size[0] * size[1]).toBeLessThanOrEqual(4_000_000);
  expect(size[0] * size[1]).toBeGreaterThan(3_900_000);
});

test("what was sent shows its files in the updates, and a picture opens", async ({ page }) => {
  const shotOf = await picture(page);
  const full = structuredClone(FULL);
  const files = [
    { id: "a".repeat(32), name: "shot.png", type: "image/png", size: shotOf.buffer.length },
    { id: "b".repeat(32), name: "build.log", type: "text/plain", size: 14 },
  ];
  full.w1.feed!.push({ at: "2026-12-10T13:45:00Z", by: "you", text: WORDS, ask: true, card: 2, files });
  const { frame, errors } = await open(page, { ...phone, link: "w1", data: { payload: payloadFor("desk"), full }, extra: { strip: true, files: { [files[0].id]: shotOf.buffer.toString("base64") } } });
  await loaded(frame);
  const line = frame.locator("[data-feed][data-ask]");
  await expect(line.locator("[data-sent-files] li")).toHaveText(["shot.png", "build.log"]);
  await line.scrollIntoViewIfNeeded();
  await shot(page, "attach-sent-390");
  await tap(page, line.getByRole("button", { name: "View shot.png" }));
  await expect(frame.getByRole("dialog", { name: "shot.png" }).locator("[data-media-big]")).toBeVisible();
  // newer updates put a line with a log alone in its place
  await page.evaluate((log) => {
    const h = (window as never as { __HARNESS: { full: typeof FULL; payload: { ctx: { rev: number }; focus: object } } }).__HARNESS;
    const at = h.full.w1.feed!.findIndex((e) => e.files);
    h.full.w1.feed!.splice(at + 1, 0, ...["46", "47", "48"].map((m) => ({ at: `2026-12-10T13:${m}:00Z`, by: "you" as const, text: "And this?", ask: true, files: [{ ...log, id: m.repeat(16) }] })));
    h.payload.focus = structuredClone(h.full.w1);
    h.payload.ctx.rev++;
  }, files[1]);
  await expect(line.last()).toContainText("And this?");
  await expect(frame.getByRole("dialog")).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("a card replaced while a reply is written: the old words and files stay on the new one, to use or remove", async ({ page }) => {
  const { frame, errors } = await open(page, { ...phone, link: "w1" });
  const main = await loaded(frame);
  const reply = main.locator("[data-reply]");
  const replace = (n: number, how: object = { closed: "replaced" }) =>
    page.evaluate(({ n, how }) => {
      const h = (window as never as { __HARNESS: { full: Record<string, { card: { n: number }; history: object[] }>; payload: { ctx: { rev: number }; focus: object } } }).__HARNESS;
      const it = h.full.w1;
      it.history = [...it.history, { n: it.card.n, body: "Before", ...how }];
      it.card.n = n;
      h.payload.focus = structuredClone(it);
      h.payload.ctx.rev++;
    }, { n, how });
  await tap(page, reply);
  const sheet = frame.locator("[data-sheet]").getByRole("dialog");
  await sheet.getByRole("textbox").fill(WORDS);
  await tap(page, sheet.getByRole("button", { name: "Done" }));
  await choose(main.locator("[data-ask]"), [await picture(page), LOG]);
  await expect(main.locator("[data-tile=ready]")).toHaveCount(2);
  await replace(3);
  const old = main.locator("[data-left-over]");
  await expect(old).toContainText(WORDS);
  await expect(old.locator("[data-tile=ready]")).toHaveCount(2);
  await expect(reply).toHaveValue("");
  await old.scrollIntoViewIfNeeded();
  await shot(page, "attach-left-over-390");
  await tap(page, old.getByRole("button", { name: "Use them" }));
  await expect(old).toHaveCount(0);
  await expect(reply).toHaveValue(WORDS);
  await expect(main.locator("[data-tile=ready]")).toHaveCount(2);
  await replace(4, { closed: "answered", answer: { button: "Merge", label: "ready" } }); // the press sent none of it
  await tap(page, old.getByRole("button", { name: "Remove", exact: true }));
  await expect(old).toHaveCount(0);
  await expect(main.locator("[data-tile]")).toHaveCount(0);
  await expect(reply).toHaveValue("");
  expect(errors).toEqual([]);
});

test("a dashboard nobody signed in to says why it takes no file", async ({ page }) => {
  const { frame } = await open(page, { link: "w1", extra: { notSignedIn: true } });
  const main = await loaded(frame);
  await choose(main.locator("[data-ask]"), [LOG]);
  await expect(main.locator("[data-ask]").getByRole("alert")).toContainText("build.log did not arrive: files need a signed-in dashboard.");
});

test("a small low phone: a reply has room for its words beside its buttons", async ({ page }) => {
  const { frame } = await open(page, { ...phone, width: 320, height: 568, link: "w1", extra: { strip: true, speech: {} } });
  const text = (await loaded(frame)).getByRole("textbox", { name: /^Reply on / });
  expect((await text.boundingBox())!.width).toBeGreaterThan(150);
});
