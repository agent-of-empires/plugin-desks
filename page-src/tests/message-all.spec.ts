// The message to all desks, on All: who gets it before it goes, what became of the last one, and a send that failed.
// SCREENSHOTS=1 writes pictures to ../screenshots.
import { mkdirSync } from "node:fs";
import { expect, test, type FrameLocator, type Page } from "@playwright/test";
import { DESK_META, open, pageFrame, sentActions, SHOTS, tap } from "./harness";

const META = [...DESK_META, { id: "docs", title: "Docs desk", icon: "book-open" }, { id: "releases", title: "Release desk", icon: "rocket" }];
const DESKS = { meta: META, on: ["build", "review", "docs"], desk: null, desks: { state: { docs: "paused" } } };
const SIZES = [
  { name: "phone", width: 390, height: 844, touch: true },
  { name: "desktop", width: 1440, height: 900, touch: false },
];
const TEXT = "New model today: keep plans short, and run the full tests once, at the end.";
const part = (f: FrameLocator) => f.getByRole("region", { name: "Message to all desks" });
const last = (f: FrameLocator) => part(f).locator("[data-last-message]");
const box = (f: FrameLocator) => part(f).getByRole("textbox");
const sent = async (page: Page) => (await sentActions(page)).filter((a) => a.method === "message.all").map((a) => a.params!);
const change = (page: Page, desks: object) =>
  page.evaluate((x) => Object.assign((window as unknown as { __HARNESS: { desks: object } }).__HARNESS.desks, x), desks);

async function shot(page: Page, name: string) {
  if (!process.env.SCREENSHOTS) return;
  mkdirSync(SHOTS, { recursive: true });
  await page.waitForTimeout(250);
  await page.screenshot({ path: `${SHOTS}/${name}.png` });
}

for (const size of SIZES)
  test(`${size.name}: a message goes to every desk that is on, and each shows when it read it`, async ({ page }) => {
    const { frame, errors } = await open(page, { ...size, ...DESKS });
    const button = part(frame).getByRole("button", { name: "Message all desks" });
    if (size.touch) {
      expect((await button.boundingBox())!.height).toBeGreaterThanOrEqual(44);
      await tap(page, button);
      await tap(page, box(frame));
      const sheet = frame.locator("[data-sheet]").getByRole("dialog");
      await sheet.getByRole("textbox").fill(TEXT);
      await sheet.getByRole("button", { name: "Done" }).click();
    } else {
      await button.click();
      await expect(box(frame)).toBeFocused();
      await box(frame).fill(TEXT);
    }
    await expect(part(frame)).toContainText("Not on, won't get it: Release desk");
    await expect(part(frame)).toContainText("Paused, gets it on resume: Docs desk");
    await shot(page, `message-all-write-${size.width}`);
    await part(frame).getByRole("button", { name: "Send to 3 desks" }).click();
    await expect(box(frame)).toHaveCount(0);
    expect(await sent(page)).toEqual([{ text: TEXT, by: expect.any(String), desk: "all" }]);
    await expect(last(frame)).toContainText(TEXT);
    await expect(last(frame)).toContainText("Not read yet: Build desk, Review desk");
    await expect(last(frame)).toContainText("Paused, gets it on resume: Docs desk");
    await change(page, { read: ["build"] });
    await expect(last(frame)).toContainText("Read: Build desk");
    await expect(last(frame)).toContainText("Not read yet: Review desk");
    await shot(page, `message-all-${size.width}`);
    await change(page, { read: ["build", "review", "docs"], state: {} });
    await expect(last(frame)).toContainText("Read by all 3 desks");
    expect(await pageFrame(page).evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    await button.click();
    await expect(box(frame)).toHaveValue("");
    expect(errors).toEqual([]);
  });

test("a refused send says why in place and keeps the text", async ({ page }) => {
  const { frame } = await open(page, { ...SIZES[1], ...DESKS, desks: { messageRefused: "Refused: sign in first.", messageLate: 1500 } });
  await part(frame).getByRole("button", { name: "Message all desks" }).click();
  await box(frame).fill(TEXT);
  await box(frame).press("Control+Enter");
  await box(frame).press("Escape"); // closed before the answer came: it opens again to say why
  await expect(box(frame)).toHaveCount(0);
  await frame.getByRole("list", { name: "Needs you" }).getByRole("button").first().click();
  const reply = frame.getByRole("main", { name: "Card" }).getByRole("textbox", { name: /^Reply on/ });
  await reply.click();
  await expect(part(frame).getByRole("alert")).toHaveText("Refused: sign in first.");
  await expect(reply).toBeFocused(); // and takes no word meant for the card
  await expect(box(frame)).toHaveValue(TEXT);
  await expect(last(frame)).toHaveCount(0);
  await change(page, { messageRefused: "" });
  await part(frame).getByRole("button", { name: "Send to 3 desks" }).click();
  await expect(last(frame)).toContainText(TEXT);
  await expect(part(frame).getByRole("button", { name: "Message all desks" })).toBeFocused();
  const [a, b] = await sent(page);
  expect(b.by).not.toBe(a.by); // answered, so it is another try
});

test("with no answer the text stays as it is, the next try is the same message, and a late answer counts", async ({ page }) => {
  test.setTimeout(60_000);
  const { frame } = await open(page, { ...SIZES[1], ...DESKS, desks: { mute: true } });
  await part(frame).getByRole("button", { name: "Message all desks" }).click();
  await box(frame).fill(TEXT);
  await part(frame).getByRole("button", { name: "Send to 3 desks" }).click();
  await expect(part(frame).getByRole("alert")).toContainText("The desks have not answered yet", { timeout: 25_000 });
  await expect(box(frame)).toHaveValue(TEXT);
  await expect(box(frame)).not.toBeEditable(); // other words would go out beside these
  await change(page, { mute: false });
  await part(frame).getByRole("button", { name: "Send to 3 desks" }).click();
  await expect(last(frame)).toContainText(TEXT);
  const [a, b] = await sent(page);
  expect(b.by).toBe(a.by);

  await change(page, { mute: true });
  await part(frame).getByRole("button", { name: "Message all desks" }).click();
  await box(frame).fill("Another one");
  await part(frame).getByRole("button", { name: "Send to 3 desks" }).click();
  await expect(part(frame).getByRole("alert")).toBeVisible({ timeout: 25_000 });
  await change(page, { named: { [(await sent(page))[2].by as string]: "" } });
  await expect(box(frame)).toHaveCount(0, { timeout: 10_000 });
});

test("what is typed stays while a card is open, and nothing goes out with no desk on or on a read-only page", async ({ page }) => {
  const { frame } = await open(page, { ...SIZES[1], ...DESKS });
  await part(frame).getByRole("button", { name: "Message all desks" }).click();
  await box(frame).fill("Half a message");
  await frame.getByRole("list", { name: "Needs you" }).getByRole("button").first().click();
  await expect(box(frame)).toHaveValue("Half a message");
  // All comes back with the text and without the focus: Ctrl+Enter meant for a card must not send it
  await frame.getByRole("tab", { name: /Review desk/ }).click();
  await expect(part(frame)).toHaveCount(0);
  await frame.getByRole("tab", { name: /^All/ }).click();
  await expect(box(frame)).toHaveValue("Half a message");
  await expect(box(frame)).not.toBeFocused();
  await change(page, { on: [] });
  await expect(part(frame).getByRole("button", { name: "No desk is on" })).toBeDisabled();
  const other = await open(await page.context().newPage(), { ...SIZES[1], ...DESKS, readOnly: true });
  await expect(part(other.frame).getByRole("button", { name: "Message all desks" })).toBeDisabled();
});
