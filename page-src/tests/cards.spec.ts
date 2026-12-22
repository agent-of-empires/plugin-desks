// The one card kind, on a desktop and a phone, dark and light: a form, the
// buttons the orchestrator named, or a reply alone, with a reply box always; what was sent and
// Undo; the item's updates; no desk-wide conversation; the
// closed cards of a done item. Each checks what the page sent, word for word.
import { expect, test, type FrameLocator, type Page } from "@playwright/test";
import { FULL, payloadFor } from "../harness/fixtures";
import { actions, card, loaded, open, pageFrame } from "./harness";

const SIZES = [
  { name: "desktop", width: 1440, height: 844 },
  { name: "phone", width: 390, height: 844 },
];

/** Nothing runs off the side, and on a phone every control in the card is a 44px target. */
async function fits(page: Page, frame: FrameLocator, phone: boolean) {
  const w = await pageFrame(page).evaluate(() => document.scrollingElement!.scrollWidth);
  expect(w, "no sideways scroll").toBeLessThanOrEqual(phone ? 390 : 1440);
  if (!phone) return;
  const small = await card(frame)
    .locator("article button:visible, article textarea:visible, article summary:visible")
    .evaluateAll((l) => l.filter((e) => e.getBoundingClientRect().height < 44).map((e) => e.textContent || e.tagName));
  expect(small, "44px tap targets").toEqual([]);
}

/** The phone's list screen, or the desktop's list beside the card. */
async function toList(frame: FrameLocator, phone: boolean) {
  if (phone && (await card(frame).isVisible())) await card(frame).getByRole("button", { name: "Back to the cards" }).click();
  return frame.getByRole("navigation", { name: "Cards" });
}

for (const size of SIZES)
  for (const theme of ["dark", "light"] as const) {
    const phone = size.name === "phone";
    const o = { theme, width: size.width, height: size.height };

    test(`${size.name} ${theme}: a form, a reply box and Submit; Submit sends answer; then what was sent, and Undo`, async ({ page }) => {
      const { frame, errors } = await open(page, { ...o, link: "w1" });
      const main = await loaded(frame);
      const ask = main.getByRole("region", { name: "Your answer" });
      await expect(ask.locator("[data-question=q1] [data-option]")).toHaveText([/^Push now/, /^Not yet/, /^Other/]);
      await expect(ask.getByRole("textbox", { name: /Reply on/ })).toHaveAttribute("placeholder", "Reply in your own words (optional)");
      const submit = main.locator("[data-actions]").getByRole("button", { name: "Submit" });
      await expect(submit).toBeDisabled();
      await ask.locator('[data-question=q1] [data-option="Push now"]').click();
      await ask.locator('[data-question=q2] [data-option="You"]').click();
      await ask.locator("[data-question=q3] [data-option=unit]").click();
      await ask.getByRole("textbox", { name: /Reply on/ }).fill("After the demo.");
      await fits(page, frame, phone);
      await submit.click();
      await expect
        .poll(() => actions(page, "answer"))
        .toEqual([{ key: "w1", card: 2, answers: { q1: { picks: ["Push now"] }, q2: { picks: ["You"] }, q3: { picks: ["unit"] } }, text: "After the demo." }]);
      // the next row opens, though w6 has waited longer; the answered item waits under In progress with Sent
      await expect(main.getByRole("heading", { level: 3 })).toContainText(FULL.w2.title!);
      const nav = await toList(frame, phone);
      await expect(nav.locator('[data-key="w1"] [data-chip]')).toHaveText("Sent");
      await nav.locator('[data-key="w1"]').click();
      const sent = card(frame).getByRole("region", { name: "Your answer" });
      await expect(sent.locator("[data-sent-answer]")).toHaveText(["PushPush now", "WhoYou", "Checksunit"]);
      await expect(sent.locator("[data-sent-text]")).toHaveText("Your words: After the demo.");
      await sent.getByRole("button", { name: "Undo" }).click();
      await expect.poll(() => actions(page, "undo")).toEqual([{ key: "w1" }]);
      await expect(card(frame).getByRole("button", { name: "Submit" })).toBeVisible();
      expect(errors).toEqual([]);
    });

    test(`${size.name} ${theme}: buttons the orchestrator named, the recommended one first and filled, the reply goes with a click`, async ({ page }) => {
      const { frame, errors } = await open(page, { ...o, link: "w2" });
      const main = await loaded(frame);
      const row = main.locator("[data-actions]");
      await expect(row.getByRole("button")).toHaveText(["Approve plan", "Send back", "Drop"]);
      await expect(row.getByRole("button").first()).toHaveAttribute("data-primary", "true");
      const [fill, plain] = await row.getByRole("button").evaluateAll((l) => l.slice(0, 2).map((b) => getComputedStyle(b).backgroundColor));
      expect(fill).not.toBe(plain);
      await main.getByRole("textbox", { name: /Reply on/ }).fill("Split step 2 in two.");
      await fits(page, frame, phone);
      await row.getByRole("button", { name: "Send back" }).click();
      await expect.poll(() => actions(page, "answer")).toEqual([{ key: "w2", card: 1, button: "Send back", text: "Split step 2 in two." }]);
      expect(errors).toEqual([]);
    });

    test(`${size.name} ${theme}: a body alone; Send needs words`, async ({ page }) => {
      const { frame, errors } = await open(page, { ...o, link: "w3" });
      const main = await loaded(frame);
      const reply = main.getByRole("textbox", { name: /Reply on/ });
      await expect(reply).toHaveAttribute("placeholder", "Write your reply");
      const send = main.locator("[data-actions]").getByRole("button", { name: "Send" });
      await expect(send).toBeDisabled();
      await reply.fill("The scroll jumps once.");
      await fits(page, frame, phone);
      await send.click();
      await expect.poll(() => actions(page, "answer")).toEqual([{ key: "w3", card: 3, text: "The scroll jumps once." }]);
      expect(errors).toEqual([]);
    });

    test(`${size.name} ${theme}: the item's updates, read-only, without what History shows`, async ({ page }) => {
      const { frame, errors } = await open(page, { ...o, link: "w1" });
      const main = await loaded(frame);
      const ups = main.getByRole("region", { name: "Updates" });
      await expect(ups.locator("[data-feed]")).toHaveText([/^You.*Check the sidebar too/, /^Orchestrator.*Told the session/]);
      await ups.scrollIntoViewIfNeeded();
      await fits(page, frame, phone);
      // the card's reply is the only box
      await expect(main.locator("textarea")).toHaveCount(1);
      expect(errors).toEqual([]);
    });

    test(`${size.name} ${theme}: the list starts with the cards, no desk-wide conversation`, async ({ page }) => {
      const { frame, errors } = await open(page, { ...o, link: "w1" });
      await loaded(frame);
      const nav = await toList(frame, phone);
      await expect(nav.getByRole("region", { name: "Needs you" })).toBeVisible();
      await expect(nav.getByRole("region", { name: "Desk conversation" })).toHaveCount(0);
      await expect(nav.getByRole("textbox")).toHaveCount(0);
      const w = await pageFrame(page).evaluate(() => document.scrollingElement!.scrollWidth);
      expect(w).toBeLessThanOrEqual(size.width);
      expect(errors).toEqual([]);
    });

    test(`${size.name} ${theme}: a done item's closed cards read in full`, async ({ page }) => {
      const { frame, errors } = await open(page, { ...o, link: "w11" });
      const main = await loaded(frame);
      await expect(main.locator("[data-result]")).toHaveText("Merged as 4d5e6f7.");
      const h = main.getByRole("region", { name: "History" });
      await expect(h.locator("[data-record]")).toHaveCount(3);
      const two = h.locator('[data-record="2"]');
      await expect(two.locator("[data-record-answer]")).toHaveText("Draft: No");
      await expect(two.locator("[data-record-text]")).toHaveText("Ready for review.");
      await expect(two.locator("[data-report]")).toContainText("Opened #40.");
      await expect(two.getByText("Open the PR?")).toBeVisible();
      await fits(page, frame, phone);
      expect(errors).toEqual([]);
    });
  }

for (const [name, size] of [["a low window", { width: 640, height: 650, touch: false }], ["a phone", { width: 390, height: 844, touch: true }]] as const)
  test(`${name}: an opened context scrolls with the card and pushes no answer out`, async ({ page }) => {
    const full = structuredClone(FULL);
    full.w1.title = "A title that needs three lines here, since it says where, when and why the border of the sidebar is drawn in the colour of another theme, and since when";
    full.w1.context!.now = "One more line of what is happening. ".repeat(30);
    const { frame } = await open(page, { ...size, link: "w1", data: { payload: payloadFor("desk"), full } });
    const main = await loaded(frame);
    await main.getByRole("button", { name: "Context" }).click();
    await expect(main.locator("[data-actions]").getByRole("button", { name: "Submit" })).toBeInViewport({ ratio: 1 });
    const at = (await main.getByRole("region", { name: "Context" }).boundingBox())!;
    await page.mouse.move(at.x + 40, at.y + 40);
    await page.mouse.wheel(0, 120);
    await expect.poll(() => main.locator(".scroll-box").first().evaluate((e) => e.scrollTop)).toBeGreaterThan(50);
  });

// the page's frame in aoe at 1280, 1440 and 1920, with its sidebar open; then beside a session, the list over the card
for (const [width, beside] of [[996, false], [1156, true], [1636, true], [640, false], [360, false]] as const)
  test(`${width}px: the answer stays in view over a long card, and ${beside ? "what there is to know is beside it" : "all of it is in one column"}`, async ({ page }) => {
    const { frame, errors } = await open(page, { width, height: 800, touch: false, link: "w1" });
    const main = await loaded(frame);
    const row = main.locator("[data-actions]");
    const submit = row.getByRole("button", { name: "Submit" });
    await expect(submit).toBeInViewport({ ratio: 1 });
    await main.locator(".scroll-box").first().evaluate((el) => (el.scrollTop = el.scrollHeight));
    await expect(submit).toBeInViewport({ ratio: 1 });
    await expect(main.getByRole("textbox", { name: /Reply on/ })).toBeInViewport({ ratio: 1 });
    await expect(main.getByRole("complementary", { name: "About the item" })).toHaveCount(beside ? 1 : 0);
    const context = main.getByRole("button", { name: "Context" });
    await expect(context).toHaveCount(beside ? 0 : 1);
    if (!beside) await context.click();
    const [body, ctx] = [(await main.locator("[data-body]").boundingBox())!, (await main.getByRole("region", { name: "Context" }).boundingBox())!];
    expect(ctx.x > body.x + body.width).toBe(beside);
    await expect(submit).toBeInViewport({ ratio: 1 });
    expect(await pageFrame(page).evaluate(() => document.scrollingElement!.scrollWidth)).toBeLessThanOrEqual(width);
    expect(errors).toEqual([]);
  });
