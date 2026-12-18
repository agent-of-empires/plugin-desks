// The phone layout on a real aoe: new work asked in the orchestrator's session, the card's buttons and
// reply box, Not now with a reply (the orchestrator parks it and starts nothing), and "this one"
// typed in its session, answered on the open item's feed.
import { expect, test } from "@playwright/test";
import { hostSessions, openDesk, shot, tellOrchestrator, toCards, until, viewing } from "./rig";

const KEY = "w2";
const NOTE = "After the resize fix lands.";

test("phone: new work from the session, Not now with a reply, then \"this one\"", async ({ page }) => {
  const { frame, errors } = await openDesk(page);
  const sessions = hostSessions().length;

  await expect(frame.getByRole("region", { name: "Desk conversation" })).toHaveCount(0);
  tellOrchestrator("New work: Add a dark theme: https://github.com/acme/widgets/issues/8");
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

  // under Parked, folded unless an earlier run opened it (the worker keeps the folds)
  const park = (await toCards(frame)).getByRole("region", { name: "Parked" });
  const fold = park.getByRole("button", { name: /^Parked/ });
  if ((await fold.getAttribute("aria-expanded")) === "false") await fold.click();
  // "this one", typed in the orchestrator's session, is the item open on the page
  await park.locator(`[data-key="${KEY}"]`).click();
  await viewing(KEY);
  tellOrchestrator("This one: Pick it up after 1.29.");
  await until(KEY, (it) => (it.feed || []).some((f) => f.by === "orch" && f.text === "Noted: Pick it up after 1.29."), "the reply");
  await expect(frame.getByRole("main", { name: "Card" })).toContainText("Noted: Pick it up after 1.29.");
  await shot(page, "phone-3-parked");
  expect(errors).toEqual([]);
});
