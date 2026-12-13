// Milestone 1 end to end on a real aoe: a new install turns the Build desk on from the Desks
// page, then an issue number typed in the New work box becomes a merged PR. The fake orchestrator (scripts/e2e/fake_claude.py) carries out each click through
// the desk's commands and starts the work session with a real `aoe add` on a build/ branch.
import { readdirSync, readFileSync } from "node:fs";
import { dirname } from "node:path";
import { expect, test, type FrameLocator } from "@playwright/test";
import { hostSessions, item, openDesk, REPO, rigSh, shot, STATE, store, until, writes } from "./rig";

const KEY = "w1";
const NOTE = "Say in the body that the theme picker keeps the color too.";

/** Open the item from the list: after a click the page moves on to the next card. */
const openItem = async (frame: FrameLocator) => {
  await frame.getByRole("navigation", { name: "Cards" }).locator(`[data-key="${KEY}"]`).click();
  await expect(frame.getByRole("main", { name: "Card" }).locator("article")).toBeVisible();
};

/** A button of the open card's own row (the list has none). */
const press = async (frame: FrameLocator, name: string) => {
  const b = frame.locator("[data-actions]").getByRole("button", { name, exact: true }).first();
  await expect(b).toBeEnabled();
  await b.click();
};

test("a new install turns the Build desk on from the Desks page", async ({ page }) => {
  const { frame, errors } = await openDesk(page, undefined, "desk");
  // no desk is on: the chooser fills the page, and nothing has started
  const chooser = frame.getByRole("main", { name: "Choose desks" });
  await expect(chooser.getByRole("heading", { name: "Which desks do you want?" })).toBeVisible();
  expect(hostSessions()).toEqual([]);
  await shot(page, "desktop-0-chooser");
  await chooser.locator('[data-choice="build"] input').check();
  await chooser.getByRole("button", { name: "Turn on" }).click();
  // the Build orchestrator starts, and (the fake one) sets the desk up at once
  await expect.poll(() => { try { const s = store(); return !!s.instructions && (s.watch || []).includes(REPO); } catch { return false; } },
    { timeout: 120_000, intervals: [1000] }).toBe(true);
  expect(hostSessions().map((s) => s.title)).toEqual(["Build orchestrator"]);
  await expect(frame.getByRole("navigation", { name: "Desks" }).locator('[data-desk="build"]')).toBeVisible();
  expect(errors).toEqual([]);
});

test("an issue number becomes a merged PR: Start, Approve plan, Open PR with a note, Merge", async ({ page }) => {
  const { frame, errors } = await openDesk(page, undefined, "desk");
  await frame.getByRole("navigation", { name: "Desks" }).locator('[data-desk="build"]').click();

  // New work: the issue number; the orchestrator writes its Start card
  await frame.getByRole("textbox", { name: "New work" }).fill("7");
  await frame.getByRole("region", { name: "New work" }).getByRole("button", { name: "Add" }).click();
  const started = await until(KEY, (it) => it.card?.kind === "start", "a Start card");
  expect(started.stage).toBe("start");
  // the Desks Home lists it, and its row opens the card in the Build desk
  await frame.getByRole("navigation", { name: "Desks" }).getByRole("button", { name: /^Home: 1 need you/ }).click();
  await frame.locator(`[data-home-row="build:${KEY}"]`).click();
  await expect(frame.getByRole("main", { name: "Card" }).locator("article")).toContainText("Widgets lose their color on resize");
  await shot(page, "desktop-1-start");

  // Start: a real aoe session on its own build/ branch, its plan back as a Plan card
  await press(frame, "Start");
  const planned = await until(KEY, (it) => it.card?.kind === "plan", "the session's Plan card");
  expect(planned.branch).toMatch(/^build\//);
  const sid = planned.session!;
  const host = hostSessions().find((s) => s.id === sid);
  expect(host, `aoe has session ${sid}`).toBeTruthy();
  const branch = rigSh(`git -C "$(aoe list --json | python3 -c 'import json,sys; print(next(s["path"] for s in json.load(sys.stdin) if s["id"] == "${sid}"))')" branch --show-current`).trim();
  expect(branch).toBe(planned.branch);
  expect(store().sessions[sid]?.key).toBe(KEY);
  await openItem(frame);
  await expect(frame.getByText("Find where resize resets the style.")).toBeVisible();
  await shot(page, "desktop-2-plan");

  // Approve plan: the answer lands in the session's own folder
  await press(frame, "Approve plan");
  const results = JSON.parse(readFileSync(`${STATE}/results.json`, "utf8"))[KEY];
  const answers = `${dirname(results.plan)}/answers`;
  await expect.poll(() => { try { return readdirSync(answers).length; } catch { return 0; } }, { timeout: 60_000 }).toBeGreaterThan(0);
  expect(readdirSync(answers).map((f) => readFileSync(`${answers}/${f}`, "utf8")).join("\n")).toMatch(/approved/i);

  // Open PR with a note: the posted body follows the note
  await until(KEY, (it) => it.card?.kind === "pr", "the Open PR card");
  await openItem(frame);
  await expect(frame.getByText("Keep the widget color on resize (#7)")).toBeVisible();
  await frame.getByRole("button", { name: "Add a note" }).click();
  await frame.getByRole("textbox", { name: /^Note on / }).fill(NOTE);
  await shot(page, "desktop-3-pr-note");
  await press(frame, "Open PR");
  await expect.poll(() => writes().filter((w) => w.method === "POST" && w.path.endsWith("/pulls")).length, { timeout: 60_000 }).toBe(1);
  const pr = writes().find((w) => w.method === "POST")!.body!;
  expect(pr.head).toBe(planned.branch);
  expect(pr.body).toContain("Fixes #7.");
  expect(pr.body).toContain(NOTE);

  // Merge: the PR merges at the head the card showed; the next read ends the item and the
  // orchestrator purges its session
  const merging = await until(KEY, (it) => it.card?.kind === "merge", "the Merge card");
  expect(merging.pr).toBe(101);
  await openItem(frame);
  await expect(frame.locator("[data-actions]").getByRole("button", { name: "Merge", exact: true }).first()).toBeVisible();
  await shot(page, "desktop-4-merge");
  await press(frame, "Merge");
  await expect.poll(() => writes().filter((w) => w.method === "MERGE").length, { timeout: 60_000 }).toBe(1);
  expect(writes().find((w) => w.method === "MERGE")!.path).toBe("repos/acme/widgets/pulls/101/merge");
  const done = await until(KEY, (it) => it.state === "done", "the item done");
  expect(done.history?.map((h) => h.label).filter(Boolean)).toEqual(["Start", "Approve plan", "Open PR", "Merge"]);
  await expect.poll(() => hostSessions().some((s) => s.id === sid), { timeout: 90_000 }).toBe(false);
  await expect.poll(() => sid in store().sessions, { timeout: 30_000 }).toBe(false);
  // Home lists it under Ended lately (the list's Done group starts folded)
  await frame.getByRole("navigation", { name: "Cards" }).locator(`[data-key="home"]`).click();
  await expect(frame.getByRole("region", { name: "Ended lately" })).toContainText("Keep the widget color on resize");
  await shot(page, "desktop-5-done");

  expect(item(KEY)?.result || "").not.toMatch(/fail/i);
  expect(errors).toEqual([]);
});
