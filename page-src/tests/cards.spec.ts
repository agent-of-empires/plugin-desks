// The card view on a desktop, against harness/host.html's stand-in for the worker's page
// handlers: buttons and notes, choices, switches, media, refusals, cut cards, Undo, Bring back.
import { expect, test } from "@playwright/test";
import { deskPayload, FULL } from "../harness/fixtures";
import { actions, card, loaded, open, opened } from "./harness";

test("the card shows only the payload's words: link, title, stage, kind, head, body", async ({ page }) => {
  const { frame } = await open(page, { link: "w3" });
  const main = await loaded(frame);
  await expect(main.getByRole("heading", { level: 3 })).toContainText("Sidebar keeps its scroll on refresh");
  await expect(main.getByRole("link", { name: "widgets#44" })).toHaveAttribute("href", FULL.w3.url!);
  // the stage once; the demo was sent back once, so this is its second round
  await expect(main.locator("[data-stage]")).toHaveText("Demo 2");
  await expect(main.locator("[data-kind-label]")).toHaveCount(0);
  await expect(main.locator("[data-head]")).toContainText("c3d4e5f");
  await expect(main.locator("[data-body]")).toContainText("lands on the same row");
});

test("the header adds the card kind only when it is not the stage's own", async ({ page }) => {
  const { frame } = await open(page, { link: "w2" });
  const main = await loaded(frame);
  await expect(main.locator("[data-stage]")).toHaveText("Build");
  await expect(main.locator("[data-kind-label]")).toHaveText("· Decision");
  const plan = card(await (await open(page, { link: "w1" })).frame);
  await expect(plan.locator("[data-stage]")).toHaveText("Plan");
  await expect(plan.locator("[data-kind-label]")).toHaveCount(0);
});

test("history numbers a kind's rounds in order, newest first", async ({ page }) => {
  const full = structuredClone(FULL);
  full.w3.history!.push({ kind: "demo", n: 3, action: "send_back", note: "Still jumps once.", at: "2026-12-10T13:00:00Z" });
  const { frame } = await open(page, { link: "w3", data: { payload: deskPayload(), full } });
  const main = await loaded(frame);
  await expect(main.locator("[data-stage]")).toHaveText("Demo 3");
  await main.locator("[data-history] summary").click();
  await expect(main.locator("[data-history] li > p > span:first-child")).toHaveText(["Demo 2", "Demo", "Plan"]);
});

test("a long body folds past 600 characters under more", async ({ page }) => {
  const { frame } = await open(page, { link: "w1" });
  const main = await loaded(frame);
  await expect(main.locator("[data-body]")).not.toContainText("Why this order");
  await main.getByRole("button", { name: "more", exact: true }).click();
  await expect(main.locator("[data-body]")).toContainText("Why this order");
});

test("Approve plan queues it with the ticks; the queue moves on; Undo brings it back", async ({ page }) => {
  const { frame } = await open(page, { link: "w1" });
  const main = await loaded(frame);
  const row = main.locator("[data-row]");
  await expect(row.getByRole("button").first()).toHaveText("Approve plan");
  await main.getByRole("checkbox", { name: /docs page/ }).check();
  await main.getByRole("button", { name: "Approve plan" }).click();
  await expect.poll(() => actions(page, "decide")).toEqual([
    { key: "w1", action: "approve_plan", reason: "", seen: { updatedAt: FULL.w1.updatedAt, head7: "" }, ticks: ["t1", "t2"] },
  ]);
  // w1 left Needs you: the next one there shows
  await expect(main.getByRole("heading", { level: 3 })).toContainText(FULL.w2.title!);
  const w1 = frame.locator('nav [data-key="w1"]');
  await expect(w1.locator("[data-chip]")).toHaveText("Queued");
  await w1.click();
  await expect(main.getByText("Queued: Approve plan.")).toBeVisible();
  await main.getByRole("button", { name: "Undo" }).click();
  await expect(main.getByRole("button", { name: "Approve plan" })).toBeVisible();
  expect((await actions(page, "decide")).at(-1)).toMatchObject({ key: "w1", action: "undo" });
});

test("a button that requires a note asks for it first, then sends it", async ({ page }) => {
  const { frame } = await open(page, { link: "w1" });
  const main = await loaded(frame);
  await main.getByRole("button", { name: "Send back with note" }).click();
  await expect(main.getByText("Write your note first.")).toBeVisible();
  const box = main.getByRole("textbox", { name: "Note on widgets#52" });
  await expect(box).toBeFocused();
  await box.fill("Move the signature check into step 1.");
  await main.getByRole("button", { name: "Send back with note" }).click();
  await expect.poll(async () => (await actions(page, "decide")).at(-1)).toMatchObject({
    key: "w1",
    action: "send_back",
    reason: "Move the signature check into step 1.",
  });
});

test("Ctrl+Enter presses the recommended button", async ({ page }) => {
  const { frame } = await open(page, { link: "w3" });
  const main = await loaded(frame);
  await main.locator("[data-body]").click();
  await page.keyboard.press("Control+Enter");
  await expect.poll(async () => (await actions(page, "decide")).at(-1)).toMatchObject({ key: "w3", action: "demo_ok", seen: { head7: "c3d4e5f" } });
});

test("choices sit side by side, the pick marked; a choice button sends its choice", async ({ page }) => {
  const { frame } = await open(page, { link: "w2" });
  const main = await loaded(frame);
  const opts = main.getByRole("region", { name: "Options" });
  const [a, b] = [opts.locator('[data-choice="json"]'), opts.locator('[data-choice="toml"]')];
  const [ba, bb] = [(await a.boundingBox())!, (await b.boundingBox())!];
  expect(Math.abs(ba.y - bb.y), "one row").toBeLessThan(2);
  expect(bb.x).toBeGreaterThan(ba.x);
  await expect(a.getByText("Recommended")).toBeVisible();
  await expect(main.getByRole("button", { name: "Pick Keep JSON" })).toHaveAttribute("data-primary", "true");
  await main.getByRole("button", { name: "Pick Move to TOML" }).click();
  await expect.poll(async () => (await actions(page, "decide")).at(-1)).toMatchObject({ action: "pick", choice: "toml" });
  // picked from Needs you, the queue moved on; open it again from In progress
  await expect(frame.locator('nav [data-key="w2"] [data-chip]')).toHaveText("Queued");
  await frame.locator('nav [data-key="w2"]').click();
  await expect(main.getByText("Queued: Pick: Move to TOML.")).toBeVisible();
});

test("a switch button stays off until its switch is on", async ({ page }) => {
  const { frame } = await open(page, { link: "w5" });
  const main = await loaded(frame);
  const admin = main.getByRole("button", { name: "Admin merge" });
  await expect(admin).toBeDisabled();
  await main.getByRole("switch", { name: /Merge past branch protection: required review from CODEOWNERS/ }).check();
  await expect(admin).toBeEnabled();
  await admin.click();
  await expect.poll(async () => (await actions(page, "decide")).at(-1)).toMatchObject({ action: "merge_admin", switches: { merge_admin: true } });
});

test("set aside buttons sit under More", async ({ page }) => {
  const { frame } = await open(page, { link: "w5" });
  const main = await loaded(frame);
  const row = main.locator("[data-row]");
  await expect(row.getByRole("button", { name: "Drop" })).toHaveCount(0);
  await row.getByRole("button", { name: "More" }).click();
  const menu = main.getByRole("menu", { name: "More actions" });
  await expect(menu.getByRole("menuitem", { name: "Drop", exact: true })).toBeVisible();
  await expect(menu.getByRole("menuitem", { name: "Drop and close the PR" })).toBeVisible();
});

test("media: images inline, a video as its poster with caption, link and why; no video element", async ({ page }) => {
  const { frame } = await open(page, { link: "w3" });
  const main = await loaded(frame);
  const m = main.getByRole("region", { name: "Images and videos" });
  await expect(m.getByRole("img", { name: "The sidebar after the third refresh" })).toHaveAttribute("src", /^data:image\/png/);
  await expect(m.getByRole("img", { name: "A frame of Three refreshes" })).toBeVisible();
  await expect(m.getByText("the page cannot play video; open the recording")).toBeVisible();
  await expect(m.getByRole("button", { name: /Copy https:\/\/github.com\/user-attachments/ })).toBeVisible();
  await expect(m.getByText("trace.json")).toBeVisible();
  await expect(frame.locator("video")).toHaveCount(0);
  await m.getByRole("button", { name: /view full size/ }).click();
  await expect(frame.getByRole("dialog", { name: "The sidebar after the third refresh" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(frame.getByRole("dialog")).toHaveCount(0);
});

test("a failed card shows the refusal verbatim, its shown texts and its history", async ({ page }) => {
  const { frame } = await open(page, { link: "w4" });
  const main = await loaded(frame);
  await expect(main.getByRole("alert")).toContainText(FULL.w4.result!);
  await expect(main.locator('[data-shown="title"] [data-plain]')).toHaveText("Capture tmux scrollback in 4 KiB chunks");
  await expect(main.locator('[data-shown="body"] strong')).toHaveText("4 KiB chunks");
  await main.getByText("History").click();
  await expect(main.locator("[data-history]")).toContainText("Demo ok");
});

test("the history lists closed cards with notes and results", async ({ page }) => {
  const { frame } = await open(page, { link: "w3" });
  const main = await loaded(frame);
  await main.getByText("History").click();
  const h = main.locator("[data-history]");
  await expect(h).toContainText("Send back");
  await expect(h).toContainText("Your note: The header overlaps on a narrow window.");
  await expect(h).toContainText("Fixed in two commits.");
  await expect(h).toContainText("Plan");
});

test("a card that changed since it was read: the worker's refusal shows", async ({ page }) => {
  const { frame } = await open(page, { link: "w3" });
  const main = await loaded(frame);
  // the worker's copy moved on, the page's has not yet
  await page.evaluate(() => {
    const h = (window as unknown as { __HARNESS: { full: Record<string, { updatedAt: string }> } }).__HARNESS;
    h.full.w3.updatedAt = "2026-12-10T14:30:00Z";
  });
  await main.getByRole("button", { name: "Looks right" }).click();
  await expect(main.getByText("The card changed since you read it; read it again before you click.")).toBeVisible();
});

test("a card cut to fit refuses clicks and says to open the session", async ({ page }) => {
  const full = structuredClone(FULL);
  full.w1.card!.cut = true;
  const { frame } = await open(page, { link: "w1", data: { payload: deskPayload(), full } });
  const main = card(frame);
  await expect(main.getByText(/cut to fit the page; open the session to read it/).first()).toBeVisible();
  await expect(main.getByRole("button", { name: "Approve plan" })).toBeDisabled();
});

test("a set aside item offers Bring back", async ({ page }) => {
  const { frame } = await open(page, { link: "w10" });
  const main = await loaded(frame);
  await main.getByRole("button", { name: "Bring back" }).click();
  await expect(main.getByRole("button", { name: "Start" })).toBeVisible();
  expect((await actions(page, "decide")).at(-1)).toMatchObject({ key: "w10", action: "bring_back" });
});

test("Open session opens the item's session", async ({ page }) => {
  const { frame } = await open(page, { link: "w1" });
  const main = await loaded(frame);
  await main.locator("header").getByRole("button", { name: "Open session" }).click();
  await expect.poll(() => opened(page)).toEqual(["sess-w1"]);
});

test("read-only: no focus, buttons off", async ({ page }) => {
  // a read-only page sends no focus: the item is in full only when the worker had it focused
  const { frame } = await open(page, { link: "w1", readOnly: true, data: { payload: deskPayload("w1"), full: structuredClone(FULL) } });
  await expect(card(frame).getByRole("button", { name: "Approve plan" })).toBeDisabled();
  expect(await actions(page, "focus")).toEqual([]);
});

test("until the full card is here: the skeleton and no buttons, then the card's buttons", async ({ page }) => {
  const { frame } = await open(page, { link: "w3", extra: { focusDelay: 1200 } });
  const main = card(frame);
  await expect(main.getByRole("status", { name: "Loading the full card" })).toBeVisible();
  await expect(main.getByRole("button", { name: "Looks right" })).toHaveCount(0);
  await expect(main.getByRole("button", { name: "Looks right" })).toBeVisible();
  await expect(main.getByRole("status", { name: "Loading the full card" })).toHaveCount(0);
  await main.getByRole("button", { name: "Looks right" }).click();
  await expect.poll(async () => (await actions(page, "decide")).length).toBe(1);
});
