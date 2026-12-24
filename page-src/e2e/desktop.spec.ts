// End to end on a real aoe: the Review desk is off and its page
// says so; on the Build desk new work typed in the orchestrator's session becomes a merged PR, and a
// question to the desk gets its answer on a card. The fake
// orchestrator (scripts/e2e/fake_claude.py) writes each card, carries out each answer with gh and
// aoe itself and reports it on the item's feed; the work session starts with a real `aoe add`.
import { readdirSync, readFileSync } from "node:fs";
import { dirname } from "node:path";
import { expect, test, type FrameLocator } from "@playwright/test";
import { definition, deskTabs, hostSessions, openDesk, PLUGIN, rigSh, shot, STATE, store, tellOrchestrator, toCards, until, viewing, writes } from "./rig";

const KEY = "w1";
const ASKED = "w2";
const QUESTION = "How many work sessions run now?";
const NOTE = "Say in the body that the theme picker keeps the color too.";

/** Open the item from the list: after an answer the page moves on to the next card, or to All. */
const openItem = async (frame: FrameLocator) => {
  await (await toCards(frame)).locator(`[data-key="${KEY}"]`).click();
  await expect(frame.getByRole("main", { name: "Card" }).locator("article")).toBeVisible();
};

/** A button of the open card's ask. */
const press = async (frame: FrameLocator, name: string) => {
  const b = frame.locator("[data-actions]").getByRole("button", { name, exact: true }).first();
  await expect(b).toBeEnabled();
  await b.click();
};

/** The card numbered n is open on the item. */
const card = (n: number, what: string) => until(KEY, (it) => it.state === "open" && it.card?.n === n, what);

test("the Review desk, off: its page says so and its commands refuse", async ({ page }) => {
  const { frame, errors } = await openDesk(page, undefined, "review");
  const off = frame.getByRole("main", { name: "Desk off" });
  await expect(off).toContainText("The Review desk is off. Its data is kept.");
  await expect(off.getByRole("button", { name: "Turn on" })).toBeEnabled();
  expect(definition("review")).toEqual({ version: 1, starter: "review", enabled: false });
  expect(definition("build")).toEqual({ version: 1, starter: "build", enabled: true });
  expect(hostSessions().map((s) => s.title)).toEqual(["Build orchestrator"]);
  const out = JSON.parse(rigSh(`aoe plugin call ${PLUGIN} review.state --params '{}'`));
  expect(out).toEqual({ ok: false, error: "The Review desk is off: nothing done. The maintainer turns it on on its page." });
  expect(JSON.parse(rigSh(`aoe plugin call ${PLUGIN} desk.state --params '{"desk": "review"}'`))).toEqual(out);
  await shot(page, "desktop-0-review-off");
  expect(errors).toEqual([]);
});

test("new work from the session becomes a merged PR: Start, Approve plan, Open PR with a reply, Merge", async ({ page }) => {
  const { frame, errors } = await openDesk(page);
  // an install from before has both desks and is not asked to choose
  const tabs = deskTabs(frame).getByRole("tab");
  await expect(tabs).toHaveText(["All", "Build desk", "Review desk"]);
  await expect(tabs.nth(2)).toHaveAccessibleName("Review desk, Off");

  // the list has no desk-wide conversation: new work is asked in the orchestrator's session; it
  // answers on the item's feed and asks on a card
  await expect(frame.getByRole("region", { name: "Desk conversation" })).toHaveCount(0);
  tellOrchestrator("New work: Fix #7, the widget color on resize.");
  const asked = await card(1, "a Start card");
  expect(asked.card?.buttons?.map((b) => b.label)).toEqual(["Start", "Not now"]);
  await openItem(frame);
  const main = frame.getByRole("main", { name: "Card" });
  await expect(main.getByRole("region", { name: "Context" })).toContainText("The maintainer asked for: Fix #7");
  await expect(main.getByRole("region", { name: "Updates" })).toContainText("On it: w1");
  await shot(page, "desktop-1-start");

  // Start: a real aoe session on its own build/ branch, its plan back as a question card
  await press(frame, "Start");
  const planned = await card(2, "the session's plan on a question card");
  expect(planned.branch).toMatch(/^build\//);
  const sid = planned.session!;
  expect(hostSessions().find((s) => s.id === sid), `aoe has session ${sid}`).toBeTruthy();
  const branch = rigSh(`git -C "$(aoe list --json | python3 -c 'import json,sys; print(next(s["path"] for s in json.load(sys.stdin) if s["id"] == "${sid}"))')" branch --show-current`).trim();
  expect(branch).toBe(planned.branch);
  expect(store().sessions[sid]?.key).toBe(KEY);
  await openItem(frame);
  await expect(frame.getByText("Find where resize resets the style.")).toBeVisible();
  // the first card's record: what was answered, and what the orchestrator reported doing
  expect(planned.history?.[0]).toMatchObject({ n: 1, closed: "answered", answer: { button: "Start" } });
  expect(planned.history?.[0].reports?.[0].text).toMatch(/^Started /);
  await shot(page, "desktop-2-plan");

  // the desk's page puts the orchestrator in aoe's split pane, which keeps it while the work session opens in
  // a browser tab, and the desk stays where it is
  const desk = frame.getByRole("button", { name: /^Desk status/ });
  const session = frame.getByRole("main", { name: "This desk" }).getByRole("button", { name: "Open orchestrator" });
  await desk.click();
  await session.click();
  const pane = page.getByTestId("plugin-page-split-title");
  await expect(pane).toHaveText("Build orchestrator");
  await expect(session).toHaveCount(0);
  await desk.click(); // back to the card
  const popup = page.waitForEvent("popup");
  await frame.getByRole("main", { name: "Card" }).getByRole("button", { name: "Open session" }).filter({ visible: true }).click();
  const tab = await popup;
  await expect(tab).toHaveURL(new RegExp(`/session/${sid}`));
  await tab.close();
  await deskTabs(frame).getByRole("tab", { name: /^All desks/ }).click();
  await expect(pane).toHaveText("Build orchestrator");
  await openItem(frame);
  await shot(page, "desktop-2-split");
  await page.getByRole("button", { name: "Close session" }).click();
  // All has the same card open, by itself
  await deskTabs(frame).getByRole("tab", { name: /^All desks/ }).click();
  await expect(frame.getByRole("navigation", { name: "What waits" }).locator("[aria-current]")).toHaveAttribute("data-key", `build:${KEY}`);
  await expect(frame.getByRole("main", { name: "Card" }).locator("article")).toBeVisible();
  await openItem(frame);

  // Approve plan, picked on the form; the answer lands in the session's own folder
  await frame.getByRole("main", { name: "Card" }).getByRole("radio", { name: /^Approve plan/ }).check();
  await press(frame, "Submit answers");
  const results = JSON.parse(readFileSync(`${STATE}/results.json`, "utf8"))[KEY];
  const answers = `${dirname(results.plan)}/answers`;
  await expect.poll(() => { try { return readdirSync(answers).length; } catch { return 0; } }, { timeout: 60_000 }).toBeGreaterThan(0);
  expect(readdirSync(answers).map((f) => readFileSync(`${answers}/${f}`, "utf8")).join("\n")).toMatch(/Approve plan/);

  // Open PR with a reply: the orchestrator posts the PR itself, its body following the reply
  await card(3, "the Open PR card");
  await openItem(frame);
  await expect(frame.getByText("The PR, as it will post")).toBeVisible();
  await frame.getByRole("textbox", { name: /^Reply on / }).fill(NOTE);
  await shot(page, "desktop-3-pr-reply");
  await press(frame, "Open PR");
  await expect.poll(() => writes().filter((w) => w.method === "POST" && w.path.endsWith("/pulls")).length, { timeout: 60_000 }).toBe(1);
  const pr = writes().find((w) => w.method === "POST")!.body!;
  expect(pr.head).toBe(planned.branch);
  expect(pr.body).toContain("Fixes #7.");
  expect(pr.body).toContain(NOTE);

  // "this one", typed in the orchestrator's session beside the page: the card open there, answered on its feed
  const merging = await card(4, "the Merge card");
  expect(merging.pr).toBe(101);
  await openItem(frame);
  await viewing(KEY);
  await desk.click();
  await session.click();
  await desk.click();
  const about = (name: string) => frame.getByRole("main", { name: "Card" }).getByText(name, { exact: true }).click();
  await about("Anything else");
  await viewing(undefined);
  await about("This card");
  await viewing(KEY);
  await page.getByRole("button", { name: "Close session" }).click();
  tellOrchestrator("This one: Squash it, please.");
  await until(KEY, (it) => (it.feed || []).some((f) => f.by === "orch" && f.text.startsWith("Noted: Squash")), "the reply on its feed");
  await expect(frame.getByRole("main", { name: "Card" })).toContainText("Noted: Squash it, please.");
  await shot(page, "desktop-4-merge");

  // Merge: re-checked, merged with gh, reported; the item ends and its session is purged
  await press(frame, "Merge");
  await expect.poll(() => writes().filter((w) => w.method === "MERGE").length, { timeout: 60_000 }).toBe(1);
  expect(writes().find((w) => w.method === "MERGE")!.path).toBe("repos/acme/widgets/pulls/101/merge");
  const done = await until(KEY, (it) => it.state === "done", "the item done");
  expect(done.history?.map((h) => h.answer?.button || "form")).toEqual(["Start", "form", "Open PR", "Merge"]);
  expect(done.history?.[2].answer?.text).toBe(NOTE);
  expect(done.history?.[3].reports?.map((r) => r.text)).toEqual(["Merged PR #101."]);
  await expect.poll(() => hostSessions().some((s) => s.id === sid), { timeout: 90_000 }).toBe(false);
  await expect.poll(() => sid in store().sessions, { timeout: 30_000 }).toBe(false);
  // the list keeps it under Done, and nothing waits on any desk
  const ended = (await toCards(frame)).getByRole("region", { name: "Done" });
  await ended.getByRole("button", { name: /Done/ }).first().click();
  await expect(ended).toContainText("Fix #7");
  await deskTabs(frame).getByRole("tab", { name: /^All desks/ }).click();
  await expect(frame.getByRole("navigation", { name: "What waits" })).toContainText("Nothing needs you");
  await shot(page, "desktop-5-done");
  expect(errors).toEqual([]);
});

test("a question from All is an item at once, and its answer a card; aoe's homepage leads to it, and Got it ends it", async ({ page }) => {
  const { frame, errors } = await openDesk(page);
  const sessions = hostSessions().length;
  await deskTabs(frame).getByRole("tab", { name: /^All desks/ }).click();
  const box = frame.getByRole("region", { name: "Build desk" });
  await frame.owner().focus(); // the clicked tab, in aoe's header, has the keys
  await frame.locator("body").press("1");
  await expect(box.getByRole("textbox")).toBeFocused();
  await page.keyboard.type(QUESTION);
  await shot(page, "ask-1-all-box");
  await page.keyboard.press("Control+Enter");
  await expect(box).toContainText("Sent. The answer comes back as a card on this desk.");
  const it = await until(ASKED, (x) => x.state === "open", "the answer's card");
  expect(it).toMatchObject({ title: QUESTION, about: QUESTION, stage: "asked", card: { n: 1, buttons: [{ label: "Got it" }] } });
  expect(it.feed?.[0]).toMatchObject({ by: "you", text: QUESTION, ask: true, answered: 1 });
  expect(hostSessions().length).toBe(sessions);

  await frame.getByRole("navigation", { name: "What waits" }).locator(`[data-key="build:${ASKED}"]`).click();
  const card = frame.getByRole("main", { name: "Card" });
  await expect(card).toContainText("0 work sessions now.");
  await expect(card.getByRole("region", { name: "Updates" })).toContainText(QUESTION);
  await expect(card.locator("[data-waits]")).toHaveCount(0);
  await shot(page, "ask-2-answer-card");

  // aoe's homepage has a row for the desk, which opens it
  await page.goto(new URL(page.url()).origin);
  const row = page.getByTestId("plugin-home-panes").getByRole("link", { name: /Build desk/ });
  await expect(row).toContainText(/needs? you/);
  await shot(page, "ask-3-homepage");
  await row.click();
  await frame.getByRole("navigation", { name: "Cards" }).locator(`[data-key="${ASKED}"]`).click();
  await card.getByRole("button", { name: "Got it" }).click();
  const done = await until(ASKED, (x) => x.state === "done", "the question done");
  expect(done.history?.map((h) => h.answer?.button)).toEqual(["Got it"]);
  expect(errors).toEqual([]);
});

test("keyboard: j/k and gg/G move the card and its focus, ? lists shortcuts, Esc leaves it", async ({ page }) => {
  const { frame, errors } = await openDesk(page);
  const done = frame.getByRole("region", { name: "Done" });
  const doneBtn = done.getByRole("button", { name: /^Done/ });
  await expect(doneBtn).toBeVisible();
  if ((await doneBtn.getAttribute("aria-expanded")) === "false") await doneBtn.click();
  const rows = frame.getByRole("navigation", { name: "Cards" }).locator("[data-key]");
  await expect(rows).toHaveCount(2);
  await rows.first().click();
  await expect(frame.getByRole("main", { name: "Card" })).toBeVisible();
  await rows.first().focus();
  await page.keyboard.press("j");
  await expect(rows.nth(1)).toBeFocused();
  await expect(rows.nth(1)).toHaveAttribute("aria-current", "true");
  await page.keyboard.press("k");
  await expect(rows.first()).toBeFocused();
  await page.keyboard.press("Shift+G");
  await expect(rows.nth(1)).toBeFocused();
  await page.keyboard.press("g");
  await page.keyboard.press("g");
  await expect(rows.first()).toBeFocused();
  await page.keyboard.type("?");
  await expect(frame.getByRole("dialog", { name: "Keyboard shortcuts" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(frame.getByRole("dialog", { name: "Keyboard shortcuts" })).toBeHidden();
  await expect(rows.first()).toBeFocused();
  await shot(page, "desktop-7-keyboard-help");
  expect(errors).toEqual([]);
});

test("the card list: dragged wider and hidden, the worker keeps both across a reload", async ({ page }) => {
  const { frame, errors } = await openDesk(page);
  const nav = frame.getByRole("navigation", { name: "Cards" });
  const edge = frame.getByRole("separator", { name: "Resize the card list" });
  const before = (await nav.boundingBox())!.width;
  const b = (await edge.boundingBox())!;
  await page.mouse.move(b.x + b.width / 2, b.y + b.height / 2);
  await page.mouse.down();
  await page.mouse.move(b.x + b.width / 2 + 120, b.y + b.height / 2, { steps: 8 });
  await page.mouse.up();
  await expect.poll(() => store().listLayout?.listWidth ?? 0, { timeout: 15_000 }).toBeGreaterThan(before + 100);
  const saved = store().listLayout!.listWidth!;
  await page.reload();
  await expect.poll(async () => Math.round((await nav.boundingBox())?.width ?? 0), { timeout: 30_000 }).toBe(saved);
  await nav.getByRole("button", { name: "Hide the card list" }).click();
  await expect.poll(() => store().listLayout?.listCollapsed, { timeout: 15_000 }).toBe(true);
  await page.reload();
  await expect(frame.getByRole("button", { name: "Show the card list" })).toBeVisible({ timeout: 30_000 });
  await expect(nav).toBeHidden();
  await shot(page, "desktop-6-list-hidden");
  await frame.getByRole("button", { name: "Show the card list" }).click();
  await expect.poll(() => store().listLayout?.listCollapsed, { timeout: 15_000 }).toBe(false);
  expect(errors).toEqual([]);
});
