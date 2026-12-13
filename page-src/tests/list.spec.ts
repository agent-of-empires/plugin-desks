// The list beside the open card, the New work box, the top bar, the warnings and the
// Instructions view, on a desktop.
import { expect, test } from "@playwright/test";
import { FULL } from "../harness/fixtures";
import { actions, card, loaded, open, opened } from "./harness";

test("the list sits beside the open card", async ({ page }) => {
  const { frame } = await open(page, { link: "w1" });
  const nav = (await frame.getByRole("navigation", { name: "Cards" }).boundingBox())!;
  const main = (await card(frame).boundingBox())!;
  expect(main.x).toBeGreaterThan(nav.x + nav.width - 1);
  expect(Math.abs(main.y - nav.y)).toBeLessThan(40);
});

test("groups: Needs you, In progress by stage with set aside last, Done folded", async ({ page }) => {
  const { frame } = await open(page);
  const need = frame.getByRole("region", { name: "Needs you" });
  await expect(need.locator("[data-key]")).toHaveCount(5);
  const wait = frame.getByRole("region", { name: "In progress" });
  await expect(wait.getByRole("group")).toHaveText([/^Idea/, /^Build/, /^Review/, /^Set aside/]);
  await expect(wait.getByRole("group", { name: "Build" }).locator("[data-key]")).toHaveCount(2);
  const done = frame.getByRole("region", { name: "Done" });
  await expect(done.locator("[data-key]")).toHaveCount(0);
  await done.getByRole("button", { name: /Done/ }).click();
  await expect(done.locator("[data-key]")).toHaveCount(2);
  await expect.poll(() => actions(page, "folds.set")).toEqual([{ folded: { done: false } }]);
});

test("a row: ref, title, state chip, stage, author and the orchestrator's note", async ({ page }) => {
  const { frame } = await open(page);
  const w4 = frame.locator('nav [data-key="w4"]');
  await expect(w4.locator("[data-ref]")).toHaveText("widgets#21");
  await expect(w4).toContainText(FULL.w4.title!);
  await expect(w4.locator("[data-chip]")).toHaveText("Failed");
  await expect(w4.locator("[data-stage]")).toHaveText("Open PR");
  await expect(w4.locator("[data-row-note]")).toHaveText(FULL.w4.note!);
  await expect(frame.locator('nav [data-key="w1"] [data-author]')).toHaveText("grace");
  await expect(frame.locator('nav [data-key="w6"] [data-chip]')).toHaveText("Queued");
  await expect(frame.locator('nav [data-key="w7"] [data-chip]')).toHaveText("Working");
  await expect(frame.locator('nav [data-key="w8"] [data-ref]')).toHaveText("w8");
});

test("arrows move through the list", async ({ page }) => {
  const { frame } = await open(page, { link: "w4" });
  await loaded(frame);
  await frame.locator('nav [data-key="w4"]').focus();
  await page.keyboard.press("ArrowDown");
  await expect(card(frame).getByRole("heading", { level: 3 })).toContainText(FULL.w1.title!);
});

test("New work: the box sends intake, the new item shows under Idea, the box clears", async ({ page }) => {
  const { frame } = await open(page);
  const box = frame.getByRole("textbox", { name: "New work" });
  await expect(box).toHaveAttribute("placeholder", "An idea, an issue number or an issue URL");
  await box.fill("Show the sandbox image size in the session list");
  await frame.getByRole("region", { name: "New work" }).getByRole("button", { name: "Add" }).click();
  await expect.poll(() => actions(page, "intake")).toEqual([{ text: "Show the sandbox image size in the session list" }]);
  await expect(frame.getByText("Added w13; the orchestrator writes its card.")).toBeVisible();
  await expect(box).toHaveValue("");
  const idea = frame.getByRole("region", { name: "In progress" }).getByRole("group", { name: "Idea" });
  await expect(idea.locator('[data-key="w13"]')).toContainText("Show the sandbox image size");
  await idea.locator('[data-key="w13"]').click();
  await expect(card(frame).getByRole("region", { name: "What you asked for" })).toContainText("Show the sandbox image size in the session list");
});

test("New work: an empty box sends nothing", async ({ page }) => {
  const { frame } = await open(page);
  await expect(frame.getByRole("region", { name: "New work" }).getByRole("button", { name: "Add" })).toBeDisabled();
});

test("no New work box on a desk that takes none", async ({ page }) => {
  const { frame } = await open(page, { payload: "nointake" });
  await expect(frame.getByRole("navigation", { name: "Cards" })).toBeVisible();
  await expect(frame.getByRole("textbox", { name: "New work" })).toHaveCount(0);
});

test("the home: what needs you, what the orchestrator carries out, what is in progress", async ({ page }) => {
  const { frame } = await open(page, { payload: "quiet" });
  const home = frame.getByRole("main", { name: "Desk home" });
  await expect(home.getByRole("heading", { level: 2 })).toHaveText("Nothing needs you.");
  await expect(home.getByRole("region", { name: "With the orchestrator" })).toContainText(FULL.w6.title!);
  await expect(home.getByRole("region", { name: "Build" })).toContainText(FULL.w9.title!);
  await expect(home.getByRole("region", { name: "Set aside" })).toContainText(FULL.w10.title!);
  await home.getByRole("button", { name: /Reply to erin/ }).click();
  await expect(card(frame).getByText("Queued: Post reply.")).toBeVisible();
});

test("an empty desk: the home says how work comes in", async ({ page }) => {
  const { frame } = await open(page, { payload: "empty" });
  await expect(frame.getByRole("main", { name: "Desk home" }).locator("[data-empty]")).toContainText("Add new work");
});

test("set up: the orchestrator's session opens from the home", async ({ page }) => {
  const { frame } = await open(page, { payload: "setup" });
  await frame.getByRole("main", { name: "Desk home" }).getByRole("button", { name: "Set up with the orchestrator" }).click();
  await expect.poll(() => opened(page)).toEqual(["orch-2"]);
});

test("Pause and Resume", async ({ page }) => {
  const { frame } = await open(page);
  const bar = frame.getByRole("toolbar", { name: "Desk controls" });
  await bar.getByRole("button", { name: "Pause", exact: true }).click();
  // busy until the push shows it paused
  await expect(bar.getByRole("button", { name: "Resume", exact: true })).not.toHaveAttribute("aria-busy", "true");
  await bar.getByRole("button", { name: "Resume", exact: true }).click();
  await expect(bar.getByRole("button", { name: "Pause", exact: true })).not.toHaveAttribute("aria-busy", "true");
  expect(await actions(page, "desk.pause")).toEqual([{ paused: true }, { paused: false }]);
});

test("the status details, and the orchestrator's session", async ({ page }) => {
  const { frame } = await open(page, { payload: "thinking" });
  await frame.getByRole("button", { name: /Desk status: Orchestrator thinking/ }).click();
  await expect(frame.getByRole("dialog", { name: "Desk status" })).toContainText("Session 2");
  await page.keyboard.press("Escape");
  await frame.getByRole("button", { name: "Open orchestrator" }).click();
  await expect.poll(() => opened(page)).toEqual(["orch-2"]);
});

test("warnings: worst first, Retry on a stopped orchestrator", async ({ page }) => {
  const { frame } = await open(page, { payload: "warnings" });
  const w = frame.getByRole("region", { name: "Warnings" });
  await expect(w.getByRole("listitem").first()).toContainText("Orchestrator stopped: create_failed");
  await expect(w).toContainText("GitHub read failed for acme/widgets: HTTP 502 from GitHub");
  await expect(w).toContainText("Disk low: 12 GB free, no new sessions");
  await expect(w).toContainText("GitHub quota low");
  await w.getByRole("button", { name: "Retry" }).click();
  await expect.poll(() => actions(page, "orch.retry")).toEqual([{}]);
  await expect(w.getByText(/Orchestrator stopped/)).toHaveCount(0);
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
  // back to the cards
  await frame.getByRole("button", { name: "Instructions" }).click();
  await expect(frame.getByRole("navigation", { name: "Cards" })).toBeVisible();
});
