// The list beside the open card, the desk's status, the warnings and the Instructions view, on a
// desktop. SCREENSHOTS=1 writes pictures of the instructions' change to ../screenshots.
import { readFileSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";
import { FULL, GROUPED, RULES_NOW, RULES_VERSIONS, deskPayload, groupedPayload, parkedPayload, payloadFor } from "../harness/fixtures";
import { actions, card, deskPage, deskTabs, loaded, open, opened, toSession } from "./harness";

const shot = (page: Page, name: string) =>
  process.env.SCREENSHOTS ? page.screenshot({ path: `../screenshots/${name}.png` }) : undefined;

test("the list sits beside the open card", async ({ page }) => {
  const { frame } = await open(page, { link: "w1" });
  const nav = (await frame.getByRole("navigation", { name: "Cards" }).boundingBox())!;
  const main = (await card(frame).boundingBox())!;
  expect(main.x).toBeGreaterThan(nav.x + nav.width - 1);
  expect(Math.abs(main.y - nav.y)).toBeLessThan(40);
});

test("groups: Needs you, In progress with the stage on each row, Done folded", async ({ page }) => {
  const { frame } = await open(page);
  const need = frame.getByRole("list", { name: "Needs you" });
  await expect(need.locator("[data-key]")).toHaveCount(5);
  const wait = frame.getByRole("region", { name: "In progress" });
  await expect(wait.getByRole("group")).toHaveCount(0);
  await expect(wait.locator("[data-job-status]")).toHaveText([/^Idea · /, /^Sent .+ ago: /, /^Build · /, /^Review · /, /^Sent .+ ago: Merge$/]);
  const done = frame.getByRole("region", { name: "Done" });
  await expect(done.locator("[data-key]")).toHaveCount(0);
  await done.getByRole("button", { name: /Done/ }).click();
  await expect(done.locator("[data-key]")).toHaveCount(2);
  await expect(done.locator('[data-key="w12"]')).toContainText("Dropped: out of scope.");
  await expect.poll(() => actions(page, "folds.set")).toEqual([{ folded: { done: false } }]);
});

test("Done: the worker's omitted cards show by count, list on a click, and open one", async ({ page }) => {
  const p = deskPayload();
  p.items = p.items!.filter((it) => it.group !== "done");
  p.omitted = 1;
  p.omittedDone = 1;
  const { frame } = await open(page, {
    data: { payload: p, full: structuredClone(FULL) },
    extra: { done: [{ key: "w12", title: FULL.w12.title, result: "Dropped: out of scope.", closedAt: "2026-12-10T08:00:00Z" }] },
  });
  const done = frame.getByRole("region", { name: "Done" });
  await done.getByRole("button", { name: /Done/ }).click();
  await expect(done.getByRole("button", { name: "Show 1 more" })).toBeVisible();
  await done.getByRole("button", { name: "Show 1 more" }).click();
  const more = done.getByRole("list", { name: "More done" });
  await expect(more.locator('[data-way="w12"]')).toContainText(FULL.w12.title!);
  await shot(page, "done-omitted");
  await more.getByRole("button", { name: /Rewrite the TUI/ }).click();
  // the worker then sends the item with the focus, as state.build keeps the focused item in the list
  await expect.poll(() => actions(page, "focus")).toContainEqual({ key: "w12" });
});

for (const size of [{ name: "desktop", width: 1440, height: 900 }, { name: "phone", width: 390, height: 844 }])
  test(`${size.name}: Waiting and Queued are groups of their own, folded`, async ({ page }) => {
    const { frame } = await open(page, {
      width: size.width, height: size.height,
      data: { payload: groupedPayload(), full: Object.fromEntries(GROUPED.map((k) => [k, structuredClone(FULL[k])])) },
    });
    const heads = frame.getByRole("navigation", { name: "Cards" }).getByRole("heading", { level: 2 });
    await expect(heads).toHaveText(["In progress2", "Waiting2", "Queued1", "Parked1", "Done1· 1 today"]);
    const waiting = frame.getByRole("region", { name: "Waiting" });
    await expect(waiting.locator("[data-key]")).toHaveCount(0);
    await shot(page, `groups-${size.width}`);
    await waiting.getByRole("button", { name: /Waiting/ }).click();
    await expect(waiting.locator("[data-key]")).toHaveCount(2);
    await expect.poll(() => actions(page, "folds.set")).toEqual([{ folded: { waiting: false } }]);
  });

test("Parked is its own group, folded, and an open card on a parked item stays in Needs you", async ({ page }) => {
  const keys = ["w31", "w8", "w32", "w30", "w11"];
  const { frame } = await open(page, {
    link: "w31",
    data: { payload: parkedPayload("w31"), full: Object.fromEntries(keys.map((k) => [k, structuredClone(FULL[k])])) },
  });
  const park = frame.getByRole("region", { name: "Parked" });
  await expect(park.locator("[data-key]")).toHaveCount(0);
  await expect(frame.getByRole("list", { name: "Needs you" }).locator("[data-key]")).toHaveCount(1);
  await expect(frame.getByRole("region", { name: "In progress" }).locator('[data-key="w30"]')).toHaveCount(0);
  await expect(card(frame).locator("[data-watch]")).toHaveText(
    "PR #141 · The desk: make the changes robin asked for",
  );
  await park.getByRole("button", { name: /Parked/ }).click();
  await expect(park.locator('[data-key="w30"]')).toBeVisible();
  await expect.poll(() => actions(page, "folds.set")).toEqual([{ folded: { park: false } }]);
});

test("a row: ref, title, stage, author and the orchestrator's note; Sent for an answer not read yet", async ({ page }) => {
  const { frame } = await open(page);
  const w2 = frame.locator('nav [data-key="w2"]');
  await expect(w2.locator("b")).toHaveText("#52"); // every row is of one repository
  await expect(w2).toContainText(FULL.w2.title!);
  await expect(w2).toContainText(`Plan · grace· ${FULL.w2.note}`);
  await expect(frame.locator('nav [data-key="w4"] [data-job-status]')).toHaveText(/^Sent/);
  await expect(frame.locator('nav [data-key="w6"] b')).toHaveText("w6");
});

test("a row shows the last answer and when it was given, also after it was read", async ({ page }) => {
  const { frame } = await open(page);
  await expect(frame.locator('nav [data-key="w8"] [data-job-status]')).toContainText(/Answered .+ ago: Approve plan/);
  await expect(frame.locator('nav [data-key="w4"] [data-job-status]')).toHaveText(/^Sent .+ ago: Merge$/);
  const done = frame.getByRole("region", { name: "Done" });
  await done.getByRole("button", { name: /Done/ }).click();
  await expect(done.locator('[data-key="w11"]')).not.toContainText("Answered"); // ended: history keeps it
});

test("arrows move through the list", async ({ page }) => {
  const { frame } = await open(page, { link: "w1" });
  await loaded(frame);
  await frame.locator('nav [data-key="w1"]').focus();
  await page.keyboard.press("ArrowDown");
  await expect(card(frame).getByRole("heading", { level: 3 })).toContainText(FULL.w2.title!);
});

test("the home: what happened last, what ended and what is set aside, beside the list", async ({ page }) => {
  const { frame } = await open(page, { payload: "quiet" });
  const home = frame.getByRole("main", { name: "Desk home" });
  await expect(frame.locator("[data-need]")).toHaveText("Nothing needs you");
  await expect(home.getByRole("region", { name: "Latest" })).toContainText(FULL.w8.title!);
  await expect(home.getByRole("region", { name: "Ended lately" })).toContainText(FULL.w11.title!);
  expect(await frame.locator("html").evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
  await home.getByRole("region", { name: "Ended lately" }).getByRole("button").first().click();
  await expect(card(frame).getByRole("heading", { level: 3 })).toContainText(FULL.w11.title!);
});

test("an empty desk: the home says how work comes in", async ({ page }) => {
  const { frame } = await open(page, { payload: "empty" });
  await expect(frame.getByRole("main", { name: "Desk home" }).locator("[data-empty]")).toContainText("Ask the orchestrator for new work");
});

test("set up: one card from the start to the questions keeps the focus, says each state once, and opens the session", async ({ page }) => {
  const { frame } = await open(page, { payload: "starting" });
  const at = (step: object) =>
    page.evaluate((x) => {
      const p = (window as never as { __HARNESS: { payload: { ctx: { rev: number; step: object } } } }).__HARNESS.payload;
      p.ctx = { ...p.ctx, rev: p.ctx.rev + 1, step: x };
    }, step);
  const card = frame.locator("[data-setup]");
  const said = card.getByRole("status");
  await expect(frame.getByRole("navigation", { name: "Cards" })).toHaveCount(0); // it is the whole page
  await expect(said).toHaveText("Starting the orchestrator.");
  await card.getByRole("button", { name: "Starting…" }).focus();
  await at({ state: "starting", since: new Date(Date.now() - 40_000).toISOString(), session: "orch-2" });
  await expect(said).toHaveText("Taking longer than usual.");
  await expect(card.getByRole("button", { name: "Open its Session" })).toBeFocused();
  await at({ state: "failed", reason: "It broke", hint: "mend it", project: true, folders: [] });
  await expect(said).toContainText("The orchestrator didn't start: It broke.");
  await expect(card).toBeFocused(); // its button is gone
  await at({ state: "ready", session: "orch-2", took: 18 });
  await expect(said).toHaveText("The orchestrator is ready for your answers.");
  await expect(card.getByRole("listitem").nth(1)).toHaveText("Orchestrator started0:18");
  await expect(card).toBeFocused();
  await page.keyboard.press("Tab");
  await page.keyboard.press("Enter");
  await expect.poll(() => opened(page)).toEqual(["orch-2"]);
});

test("set up: with no project a chosen folder starts the orchestrator, and its start counts", async ({ page }) => {
  const { frame, errors } = await open(page, { width: 390, height: 844, touch: true, payload: "noproject" });
  const card = frame.locator("[data-setup]");
  await expect(card).toContainText("The desk has no project to start sessions in.");
  await expect(frame.getByRole("alert")).toHaveCount(0); // the card's status says it
  await shot(page, "setup-noproject-phone");
  await card.getByRole("textbox").fill("src");
  await card.getByRole("button", { name: "Use this folder" }).click();
  await expect(card).toContainText("Type the whole path");
  await card.getByRole("button", { name: "Use /home/alice/src/docs" }).click();
  await expect(card.getByRole("listitem").nth(1)).toHaveText(/^Starting the orchestrator0:0[1-9]$/);
  expect(await actions(page, "project.add")).toEqual([{ path: "src" }, { path: "/home/alice/src/docs" }]);
  expect(errors).toEqual([]);
});

test("set up: why the orchestrator didn't start, and Retry", async ({ page }) => {
  const { frame } = await open(page, { payload: "failed" });
  const card = frame.locator("[data-setup]");
  await expect(card.getByRole("status")).toContainText("An on_create hook of aoe failed.");
  await expect(card).toContainText("Run aoe logs -n 50 on the computer that runs aoe to see why.");
  await shot(page, "setup-failed");
  await expect(frame.getByRole("button", { name: "Retry", exact: true })).toHaveCount(1);
  const copy = card.getByRole("button", { name: "Copy log" });
  await copy.click();
  await expect(copy).toContainText("Copied");
  await expect(copy).toBeFocused();
  await card.getByRole("button", { name: "Remove desk…" }).click();
  await expect(card).toContainText("Remove the Build desk?");
  await card.getByRole("button", { name: "Cancel" }).click();
  await expect(card.getByRole("button", { name: "Remove desk…" })).toBeFocused();
  await card.getByRole("button", { name: "Retry" }).click();
  await expect(card).toContainText("Usually under 30 seconds.");
});

test("set up: the next failure doesn't ask again whether to remove the desk, and leaves the focus", async ({ page }) => {
  const { frame } = await open(page, { payload: "failed" });
  const card = frame.locator("[data-setup]");
  const at = (step: object) =>
    page.evaluate((x) => {
      const p = (window as never as { __HARNESS: { payload: { ctx: { rev: number; step: object } } } }).__HARNESS.payload;
      p.ctx = { ...p.ctx, rev: p.ctx.rev + 1, step: x };
    }, step);
  await card.getByRole("button", { name: "Remove desk…" }).click();
  await expect(card.locator("[data-confirm]")).toBeVisible();
  const settings = frame.getByRole("button", { name: "Desk settings" });
  await settings.focus();
  await at({ state: "starting", since: new Date().toISOString() });
  await expect(card).toHaveAttribute("data-setup", "starting");
  await at({ state: "failed", reason: "It broke" });
  await expect(card).toHaveAttribute("data-setup", "failed");
  await expect(card.locator("[data-confirm]")).toHaveCount(0);
  await expect(settings).toBeFocused();
});

test("set up: with several desks, one that has cards leads to its setup from its list", async ({ page }) => {
  const p = payloadFor("desk");
  p.ctx = { ...p.ctx!, setup: true, step: payloadFor("failed").ctx!.step };
  const { frame } = await open(page, { data: { payload: p, full: FULL } });
  await expect(frame.getByRole("main", { name: "Card" })).toBeVisible();
  await expect(frame.locator("[data-setup]")).toHaveCount(0);
  const home = frame.getByRole("button", { name: "Home Set up" });
  await shot(page, "setup-with-cards");
  await home.click();
  await expect(frame.locator('[data-setup="failed"]')).toBeVisible();
  await expect(home).toHaveAttribute("aria-current", "true");
  await shot(page, "setup-with-cards-home");
});

for (const width of [1440, 390])
  test(`set up: ${width} px: the question to remove a desk goes when another desk opens`, async ({ page }) => {
    const p = payloadFor("quiet"); // with items, so the card is on the home, or over a phone's list
    p.ctx = { ...p.ctx!, setup: true, step: payloadFor("failed").ctx!.step };
    const { frame } = await open(page, { width, data: { payload: p, full: FULL }, extra: { review: { payload: structuredClone(p), full: FULL } } });
    const card = frame.locator('[data-setup="failed"]');
    const other = async (name: string) => {
      await deskTabs(page).getByRole("tab", { name: new RegExp(`^${name}`) }).click();
      await expect(frame.getByRole("heading", { name, level: 1 })).toBeAttached();
      await expect(card).toBeVisible();
    };
    await other("Review desk"); // both are read, so the next switch waits for nothing
    await other("Build desk");
    await card.getByRole("button", { name: "Remove desk…" }).click();
    await expect(card.locator("[data-confirm]")).toBeVisible();
    await other("Review desk");
    await expect(card.locator("[data-confirm]")).toHaveCount(0);
  });

test("set up: a chosen folder without git gets one quiet line, while it starts and once it is ready", async ({ page }) => {
  const note = "scratch is not a git repository: sessions work directly in the folder, without branches or a diff view.";
  for (const state of ["starting", "ready"] as const) {
    const p = payloadFor("setup");
    p.ctx!.step = { state, note, ...(state === "ready" ? { session: p.orch!.session! } : { since: new Date().toISOString() }) };
    const { frame } = await open(await page.context().newPage(), { data: { payload: p, full: {} } });
    await expect(frame.locator(`[data-setup="${state}"]`)).toContainText(note);
  }
});

test("set up: a paused desk promises no other try, and one of an older worker, which sends no step, opens its session", async ({ page }) => {
  const paused = payloadFor("failed");
  paused.ctx!.step = { state: "failed", reason: "The session could not be created.", paused: true };
  const { frame } = await open(page, { data: { payload: paused, full: {} } });
  await expect(frame.locator("[data-setup]")).toContainText("it tries once more when you resume it");
  await expect(frame.locator("[data-setup]")).not.toContainText("by itself soon");
  for (const name of ["setup", "noproject"] as const) {
    const p = payloadFor(name);
    p.ctx!.paused = "2026-12-10T13:00:00Z";
    const { frame: at } = await open(await page.context().newPage(), { data: { payload: p, full: {} } });
    await expect(at.locator("[data-setup]").getByRole("button", { name: "Resume" })).toHaveCount(1);
    await expect(at.locator("[data-setup]").getByRole("button", { name: name === "setup" ? "Answer questions" : "Use this folder" })).toBeVisible();
  }
  const older = payloadFor("setup");
  delete older.ctx!.step;
  const { frame: other } = await open(await page.context().newPage(), { data: { payload: older, full: {} } });
  await expect(other.locator("[data-setup]").getByRole("button", { name: "Answer questions" })).toBeEnabled();
});

test("Pause and Resume", async ({ page }) => {
  const { frame } = await open(page);
  const bar = await deskPage(frame);
  await bar.getByRole("button", { name: "Pause", exact: true }).click();
  // busy until the push shows it paused
  await expect(bar.getByRole("button", { name: "Resume", exact: true })).not.toHaveAttribute("aria-busy", "true");
  await bar.getByRole("button", { name: "Resume", exact: true }).click();
  await expect(bar.getByRole("button", { name: "Pause", exact: true })).not.toHaveAttribute("aria-busy", "true");
  expect(await actions(page, "desk.pause")).toEqual([{ paused: true }, { paused: false }]);
});

test("the status details, and the orchestrator's session", async ({ page }) => {
  const { frame } = await open(page, { payload: "thinking" });
  const status = frame.getByRole("button", { name: /Desk status: Orchestrator thinking/ });
  await status.click();
  await expect(frame.getByRole("main", { name: "This desk" })).toContainText("2, started");
  await expect(frame.locator("nav [aria-current]")).toHaveCount(0); // one thing is open
  await status.click(); // and back to the card
  await expect(card(frame)).toBeVisible();
  await status.click();
  await toSession(frame).last().click(); // in the bar of the desk's page
  await expect.poll(() => opened(page)).toEqual(["orch-2"]);
});

test("warnings: Retry on a stopped orchestrator in the banner, the rest on the desk's page", async ({ page }) => {
  const { frame } = await open(page, { payload: "warnings" });
  const w = frame.getByRole("region", { name: "Warnings" });
  await expect(w.getByRole("listitem").first()).toContainText("Orchestrator stopped: create_failed");
  await expect(w.getByRole("listitem")).toHaveCount(1);
  await frame.getByRole("button", { name: "2 disks low. Details" }).click();
  const details = frame.getByRole("main", { name: "This desk" });
  await expect(w).toHaveCount(0); // the reason and Retry are on the page, once
  await expect(details).toContainText("Disk low: 12 GB free, no new work sessions");
  await details.getByRole("button", { name: "Retry" }).click();
  await expect.poll(() => actions(page, "orch.retry")).toEqual([{}]);
  await expect(details.getByRole("button", { name: "Retry" })).toHaveCount(0);
});

test("a phone on its side: a desk's page longer than the screen scrolls to its last line", async ({ page }) => {
  const { frame } = await open(page, { payload: "warnings", width: 844, height: 390, touch: true });
  await frame.locator("[data-warning-badge]").click();
  const details = frame.getByRole("main", { name: "This desk" });
  const last = details.getByRole("button", { name: "Turn off" });
  await expect(last).not.toBeInViewport({ ratio: 1 });
  await details.hover();
  await page.mouse.wheel(0, 2000); // as a person does: a script can scroll what is only clipped
  await expect(last).toBeInViewport({ ratio: 1 });
});

for (const width of [1440, 390])
  test(`at ${width} px the sandbox disk's badge is as small as the other disk's, and one badge holds both`, async ({ context }) => {
    const disk = { freeGB: 12, floorGB: 40, low: true };
    const sandboxDisk = { freeGB: 9, floorGB: 15, low: true, runtime: "Docker" };
    const seen: { height: number; top: number; list: number }[] = [];
    for (const [words, low] of [["12 GB free", { disk }], ["9 GB free", { sandboxDisk }], ["2 disks low", { disk, sandboxDisk }]] as const) {
      const page = await context.newPage();
      const payload = payloadFor("thinking");
      payload.status = { ...payload.status, ...low };
      const { frame } = await open(page, { width, data: { payload, full: {} } });
      const badge = frame.locator("[data-warning-badge]");
      await expect(badge).toHaveText(words);
      await expect(badge).toHaveCount(1);
      await expect(frame.getByRole("region", { name: "Warnings" })).toHaveCount(0);
      const box = (await badge.boundingBox())!; // not its width: that depends on the machine's font
      seen.push({ height: box.height, top: box.y, list: (await frame.getByRole("navigation", { name: "Cards" }).boundingBox())!.y });
      await page.close();
    }
    expect(seen[1]).toEqual(seen[0]);
    expect(seen[2]).toEqual(seen[0]);
  });

test("Instructions: the text, History with a version's change, Restore", async ({ page }) => {
  const rules = [
    { id: 1, at: "2026-12-10T10:00:00Z", by: "orchestrator", kind: "orchestrator", why: "First draft", text: "Old rules.", diff: "+Old rules." },
    { id: 2, at: "2026-12-10T12:00:00Z", by: "orchestrator", kind: "orchestrator", why: "Three sessions, as asked", text: "x", diff: "-Old rules.\n+New rules." },
  ];
  const { frame } = await open(page, { link: "instructions", extra: { rules } });
  const view = frame.getByRole("main", { name: "Instructions" });
  await expect(view.getByRole("article", { name: "Desk instructions" })).toContainText("How the desk works for me.");
  await view.getByRole("button", { name: "History" }).click();
  const hist = view.getByRole("complementary", { name: "History" });
  await hist.getByText("First draft").click();
  await expect(hist.getByLabel("Change")).toContainText("Old rules.");
  await hist.getByRole("button", { name: "Restore this version" }).click();
  await expect.poll(() => actions(page, "instructions.restore")).toEqual([{ id: 1 }]);
  await expect(view.getByText("Restored. The orchestrator reads them in its next turn.")).toBeVisible();
  await view.getByRole("button", { name: "Change with the orchestrator" }).click();
  await expect.poll(() => opened(page)).toEqual(["orch-2"]);
  await frame.getByRole("button", { name: "Back to this desk" }).click();
  await expect(frame.getByRole("navigation", { name: "Cards" })).toBeVisible();
});

for (const size of [{ name: "desktop", width: 1440 }, { name: "phone", width: 390 }])
  test(`${size.name}: the instructions' History shows a change, its why and the text before it, with no notice`, async ({ page }) => {
    const { frame } = await open(page, {
      link: "w2", width: size.width, data: { payload: payloadFor("desk"), full: structuredClone(FULL) },
      extra: { rules: RULES_VERSIONS, instructions: { text: RULES_NOW, default: "", custom: true } },
    });
    await expect(frame.getByRole("region", { name: "Warnings" })).toHaveCount(0);
    if (size.name === "phone") await card(frame).getByRole("button", { name: "Back to the cards" }).click();
    await (await deskPage(frame)).getByRole("button", { name: "Instructions" }).click();
    const view = frame.getByRole("main", { name: "Instructions" });
    await shot(page, `instructions-${size.name}`);
    const open_ = view.getByRole("button", { name: "History" });
    await expect(open_.getByText("History").filter({ visible: true })).toHaveCount(1); // its name, not the icon alone
    await open_.click();
    const hist = view.getByRole("complementary", { name: "History" });
    await hist.getByRole("button", { name: /Draft PRs without asking/ }).click();
    await expect(hist.getByLabel("Change")).toContainText("open a draft PR without asking");
    await expect(hist.getByRole("button", { name: /^A desk command/ }).first()).toBeVisible();
    await expect(hist.getByRole("button", { name: /^The page/ })).toBeVisible();
    await shot(page, `instructions-change-${size.name}`);
    await hist.getByRole("button", { name: "Show the text before" }).click();
    const doc = view.getByRole("article", { name: "Desk instructions" });
    await expect(doc).toContainText("Not in use.");
    await expect(doc).toContainText("Open a PR or merge only after my answer.");
    await shot(page, `instructions-before-${size.name}`);
    await doc.getByRole("button", { name: "Back to the change" }).click();
    await expect(hist.getByLabel("Change")).toBeVisible();
    await expect(view.getByText("Not in use.")).toHaveCount(0);
    await expect.poll(() => actions(page, "focus")).toContainEqual({ key: "instructions", version: 4, before: true });
  });

for (const size of [{ name: "desktop", width: 1440 }, { name: "phone", width: 390 }])
  test(`${size.name}: Download saves the instructions shown, byte for byte: the ones in use, then the text before a change`, async ({ page }) => {
    const now = `${RULES_NOW}\n\n- Größe & <b>90 %</b> \u2713\n\n`;
    const { frame, errors } = await open(page, {
      link: "instructions", width: size.width, extra: { rules: RULES_VERSIONS, instructions: { text: now, default: "", custom: true } },
    });
    const view = frame.getByRole("main", { name: "Instructions" });
    const download = async () => {
      const [file] = await Promise.all([page.waitForEvent("download"), view.getByRole("button", { name: "Download as Markdown" }).click()]);
      return [file.suggestedFilename(), readFileSync(await file.path(), "utf8")];
    };
    await expect(view.getByRole("article")).toContainText("Größe");
    await shot(page, `instructions-download-${size.name}`);
    expect(await download()).toEqual(["build-desk-instructions.md", now]);

    await view.getByRole("button", { name: "History" }).click();
    await view.getByRole("button", { name: /Draft PRs without asking/ }).click();
    // on a phone the change has the text's place: nothing on screen to save
    await expect(view.getByRole("button", { name: "Download as Markdown" })).toHaveCount(size.name === "phone" ? 0 : 1);
    await view.getByRole("button", { name: "Show the text before" }).click();
    await expect(view.getByRole("article")).toContainText("Not in use.");
    // the change's time, on this machine's clock
    const at = new Date(RULES_VERSIONS[3].at);
    const [month, day, hour, minute] = [at.getMonth() + 1, at.getDate(), at.getHours(), at.getMinutes()].map((n) => String(n).padStart(2, "0"));
    expect(await download()).toEqual([`build-desk-instructions-before-${at.getFullYear()}-${month}-${day}-${hour}${minute}.md`, RULES_VERSIONS[2].text]);
    expect(errors).toEqual([]);
  });

test("warnings: the orchestrator stalled on a usage limit, with the way to it", async ({ page }) => {
  const payload = payloadFor("desk");
  payload.orch = { ...payload.orch, stall: { kind: "quota", line: "You can't use your Claude subscription with this tool right now.", at: "2026-12-10T13:59:00Z" } };
  const { frame } = await open(page, { data: { payload, full: structuredClone(FULL) } });
  const w = frame.getByRole("region", { name: "Warnings" });
  await expect(w).toContainText("Orchestrator stalled on a usage or billing limit");
  await w.getByRole("button", { name: "Orchestrator" }).click();
  await expect.poll(() => opened(page)).toEqual(["orch-2"]);
});
