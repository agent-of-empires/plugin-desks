// The phone layout on a real aoe: new work as a message from the list, the card's buttons and
// reply box, Not now with a reply (the orchestrator parks it and starts nothing), and a message
// about the item answered on the item's feed.
import { expect, test } from "@playwright/test";
import { hostSessions, openDesk, shot, until } from "./rig";

const KEY = "w2";
const NOTE = "After the resize fix lands.";

test("phone: new work as a message, Not now with a reply, a message about the item", async ({ page }) => {
  const { frame, errors } = await openDesk(page);
  const sessions = hostSessions().length;

  const talk = frame.getByRole("region", { name: "Desk conversation" });
  await talk.getByRole("textbox", { name: "Message the orchestrator" }).fill("Add a dark theme: https://github.com/acme/widgets/issues/8");
  await talk.getByRole("button", { name: "Send" }).click();
  await until(KEY, (it) => it.state === "open" && it.card?.n === 1, "a Start card");
  await frame.getByRole("navigation", { name: "Cards" }).locator(`[data-key="${KEY}"]`).click();

  // the card's buttons fit the phone, as tap targets
  const ask = frame.getByRole("region", { name: "Your answer" });
  const start = ask.getByRole("button", { name: "Start", exact: true });
  await start.scrollIntoViewIfNeeded();
  await expect(start).toBeVisible();
  expect((await start.boundingBox())!.height).toBeGreaterThanOrEqual(44);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await shot(page, "phone-1-start");

  // Not now with a reply: the orchestrator parks it, says so on its feed, and starts nothing
  await ask.getByRole("textbox", { name: /^Reply on / }).fill(NOTE);
  await shot(page, "phone-2-reply");
  await ask.getByRole("button", { name: "Not now", exact: true }).click();
  const parked = await until(KEY, (it) => it.stage === "parked" && !it.card, "parked");
  expect(parked.history?.[0]).toMatchObject({ closed: "answered", answer: { button: "Not now", text: NOTE } });
  expect(parked.history?.[0].reports?.[0].text).toContain(NOTE);
  expect(hostSessions().length).toBe(sessions);

  // a message about the item, answered on its feed
  await frame.getByRole("navigation", { name: "Cards" }).locator(`[data-key="${KEY}"]`).click();
  const box = frame.getByRole("textbox", { name: "Message the orchestrator about this item" });
  await box.fill("Pick it up after 1.29.");
  await frame.locator(`[data-message="${KEY}"]`).getByRole("button", { name: "Send" }).click();
  await until(KEY, (it) => (it.feed || []).some((f) => f.by === "orch" && f.text === "Noted: Pick it up after 1.29."), "the reply");
  await expect(frame.getByRole("main", { name: "Card" })).toContainText("Noted: Pick it up after 1.29.");
  await shot(page, "phone-3-parked");
  expect(errors).toEqual([]);
});
