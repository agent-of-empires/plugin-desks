// The one card kind and the message boxes, on a desktop and a phone, dark and light: a form, the
// buttons the orchestrator named, or a reply alone, with a reply box always; what was sent and
// Undo; the item's conversation and its message box; the desk's conversation and its box; the
// closed cards of a done item. Each checks what the page sent, word for word.
import { expect, test, type FrameLocator, type Page } from "@playwright/test";
import { FULL } from "../harness/fixtures";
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
      const submit = ask.getByRole("button", { name: "Submit" });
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
      // the queue moves on; the answered item waits under In progress with Sent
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

    test(`${size.name} ${theme}: the item's conversation and its message box`, async ({ page }) => {
      const { frame, errors } = await open(page, { ...o, link: "w1" });
      const main = await loaded(frame);
      const talk = main.getByRole("region", { name: "Conversation" });
      await expect(talk.locator("[data-feed]")).toHaveText([
        /^Orchestrator.*About card 1Started the session/,
        /^You.*Check the sidebar too/,
        /^Orchestrator.*Told the session/,
      ]);
      const box = main.getByRole("textbox", { name: "Message the orchestrator about this item" });
      await box.fill("Push it after the demo.");
      await fits(page, frame, phone);
      await main.locator('[data-message="w1"]').getByRole("button", { name: "Send" }).click();
      await expect.poll(() => actions(page, "message")).toEqual([{ key: "w1", text: "Push it after the demo." }]);
      await expect(box).toHaveValue("");
      // newest last
      await expect(talk.locator("[data-feed]").last()).toHaveText(/^You.*Push it after the demo\.$/);
      expect(errors).toEqual([]);
    });

    test(`${size.name} ${theme}: the desk's conversation above the list, and its message box`, async ({ page }) => {
      const { frame, errors } = await open(page, { ...o, link: "w1" });
      await loaded(frame);
      const nav = await toList(frame, phone);
      const talk = nav.getByRole("region", { name: "Desk conversation" });
      const first = (await nav.getByRole("region", { name: "Needs you" }).boundingBox())!;
      expect((await talk.boundingBox())!.y).toBeLessThan(first.y);
      const shown = phone ? 2 : 3;
      await expect(talk.locator("[data-feed]:visible")).toHaveCount(shown);
      await expect(talk.locator("[data-feed]:visible").last()).toContainText("Two cards need you: w1 and w2.");
      await talk.getByText(`${5 - shown} earlier`).click();
      await expect(talk.locator("[data-feed]:visible")).toHaveCount(5);
      const box = talk.getByRole("textbox", { name: "Message the orchestrator" });
      await expect(box).toHaveAttribute("placeholder", "Ask for new work, a change, or anything else");
      await box.fill("Look at the flaky CI on widgets.");
      if (phone) await talk.getByRole("button", { name: "Send" }).click();
      else await box.press("Enter");
      await expect.poll(() => actions(page, "message")).toEqual([{ text: "Look at the flaky CI on widgets." }]);
      await expect(talk.locator("[data-feed]").last()).toHaveText(/^You.*Look at the flaky CI on widgets\.$/);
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
      await expect(two).toContainText("You answered: Draft: No");
      await expect(two).toContainText("Your words: Ready for review.");
      await expect(two.locator("[data-report]")).toContainText("Opened #40.");
      await two.getByText("The card").click();
      await expect(two.getByText("Open the PR?")).toBeVisible();
      await fits(page, frame, phone);
      expect(errors).toEqual([]);
    });
  }
