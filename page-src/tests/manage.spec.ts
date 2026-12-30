// Manage desks: the choice on a new install, then adding, removing and bringing back.
import { expect, test, type Page } from "@playwright/test";
import { DESK_META, deskTabs, open, pageFrame, sentActions, SHOTS, STARTERS } from "./harness";

const PHONE = { width: 390, height: 844 };
const FITS = () => document.documentElement.scrollWidth <= innerWidth;
const shot = async (page: Page, name: string) => {
  if (process.env.SCREENSHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png` });
};
const NEW = { meta: [], on: [], desks: { starters: STARTERS } };
const changes = async (page: Page) =>
  (await sentActions(page)).filter((a) => ["desk.add", "desk.remove", "desk.restore"].includes(a.method!)).map((a) => {
    const { by: _by, ...q } = a.params!;
    void _by;
    return [a.method, q];
  });

for (const size of [{ name: "desktop", width: 1440, height: 900 }, { name: "phone", ...PHONE }]) {
  test(`${size.name}: a new install asks which desks, and goes on to the first one chosen`, async ({ page }) => {
    const { frame, errors } = await open(page, { ...size, ...NEW });
    const all = frame.getByRole("main", { name: "Manage desks" });
    await expect(all.getByRole("heading", { name: "Choose your desks" })).toBeVisible();
    const build = all.getByRole("checkbox", { name: /Build desk/ });
    const review = all.getByRole("checkbox", { name: /Review desk/ });
    await expect(build).toBeChecked();
    await expect(review).toBeChecked();
    await expect(all.locator('[data-starter="build"]')).toContainText("Plan for CSV exportNeeds you");
    await shot(page, `onboard-${size.width}`);
    await build.uncheck();
    await review.uncheck();
    await expect(all.getByRole("button", { name: /^Start/ })).toBeDisabled();
    await review.check();
    await all.getByRole("button", { name: "Start the desk" }).click();
    await expect(frame.getByRole("heading", { name: "Review desk", level: 1 })).toBeAttached();
    expect(await changes(page)).toEqual([["desk.add", { starters: ["review"], desk: "manage" }]]);
    expect(await pageFrame(page).evaluate(FITS)).toBe(true);
    expect(errors).toEqual([]);
  });

  test(`${size.name}: one Agent field, above Start or in the form for a desk of your own, goes with what is added`, async ({ page }) => {
    const { frame, errors } = await open(page, { ...size, ...NEW });
    const all = frame.getByRole("main", { name: "Manage desks" });
    const field = all.getByRole("button", { name: /^Agent/ });
    await expect(field).toHaveText(/Default: claude$/);
    await expect(field).toHaveAttribute("aria-expanded", "false");
    await field.click();
    const agents = all.getByRole("group", { name: "Orchestrator agents" });
    const models = all.getByRole("group", { name: "Orchestrator models" });
    await models.getByRole("button", { name: "Opus" }).click();
    await expect(field).toHaveText(/claude · Opus$/);
    await agents.getByRole("button", { name: "pi", exact: true }).click(); // another agent has other models
    await expect(field).toHaveText(/pi$/);
    await models.getByRole("button", { name: "aoe large" }).click();
    await expect(field).toHaveText(/pi · aoe large$/);
    await shot(page, `agent-open-${size.width}`);
    expect(await pageFrame(page).evaluate(FITS)).toBe(true);
    await all.getByRole("button", { name: "or design your own desk" }).click();
    await expect(field).toHaveCount(1);
    await expect(all.locator("[data-new]").getByRole("button", { name: /^Agent/ })).toHaveText(/pi · aoe large$/);
    await shot(page, `agent-form-${size.width}`);
    await all.getByRole("button", { name: "Cancel" }).click();
    await expect(field).toHaveText(/pi · aoe large$/);
    await all.getByRole("button", { name: "Start 2 desks" }).click();
    await expect.poll(() => changes(page)).toEqual([["desk.add", { starters: ["build", "review"], agent: "pi", model: "aoe-large", desk: "manage" }]]);
    expect(errors).toEqual([]);
  });

  test(`${size.name}: Escape closes the Agent field and goes back to its row; without the default's name it says Default`, async ({ page }) => {
    const { frame } = await open(page, { ...size, ...NEW, extra: { choices: [{ agents: "failed", models: "failed", base: null }] } });
    const field = frame.getByRole("button", { name: /^Agent/ });
    await field.click();
    await expect(frame.getByText("The list of agents could not be read.")).toBeVisible();
    await expect(field).toHaveText(/orchestrators\. .*Default$/);
    await expect(frame.locator("[data-runs-on]")).not.toContainText(/claude|the agent's own/);
    await frame.getByRole("group", { name: "Orchestrator models" }).getByRole("button", { name: "Default" }).focus();
    await page.keyboard.press("Escape");
    await expect(field).toHaveAttribute("aria-expanded", "false");
    await expect(field).toBeFocused();
  });

  test(`${size.name}: an add takes its agent and model along, and leaves others chosen meanwhile`, async ({ page }) => {
    const { frame } = await open(page, { ...size, meta: [DESK_META[1], { id: "docs", title: "Docs desk", icon: "rocket", own: true }], on: ["review"], desk: "review", desks: { starters: STARTERS }, extra: { changeDelay: 600 } });
    const toManage = async () => {
      await deskTabs(page).getByRole("tab", { name: /^All/ }).click();
      await frame.getByRole("button", { name: "Manage desks" }).click();
    };
    await toManage();
    const all = frame.getByRole("main", { name: "Manage desks" });
    const field = all.getByRole("button", { name: /^Agent/ });
    const models = all.getByRole("group", { name: "Orchestrator models" });
    await field.click();
    await all.getByRole("group", { name: "Orchestrator agents" }).getByRole("button", { name: "pi", exact: true }).click();
    await models.getByRole("button", { name: "aoe large" }).click();
    await all.getByRole("button", { name: "Add a desk of your own" }).click();
    await all.getByLabel("Name").fill("Release desk");
    await all.getByLabel("What it does for you").fill("Prepares a release.");
    await field.click();
    await all.getByRole("button", { name: "Design the desk" }).click();
    await models.getByRole("button", { name: "aoe free" }).click(); // before the add is answered
    await expect(all.getByLabel("Name")).toHaveCount(0);
    await expect(field).toHaveText(/pi · aoe free$/);
    await all.getByRole("button", { name: "Add the Build desk" }).click();
    await expect(frame.getByRole("heading", { name: "Build desk", level: 1 })).toBeAttached();
    await toManage();
    await all.getByRole("button", { name: "Add a desk of your own" }).click();
    await expect(field).toHaveText(/Default: claude$/);
    expect((await changes(page)).map(([, q]) => (q as { model?: string }).model)).toEqual(["aoe-large", "aoe-free"]);
  });

  test(`${size.name}: a row has one status, and its menu pauses the desk and opens its settings`, async ({ page }) => {
    const { frame, errors } = await open(page, { ...size, desk: "manage", desks: { starters: STARTERS } });
    const row = frame.locator('[data-desk="build"]');
    await expect(row.locator("[data-status]")).toHaveText(/^\d+ needs? you$/);
    await expect(row).toContainText(STARTERS[0].about);
    const more = row.getByRole("button", { name: "More for the Build desk" });
    const menu = frame.getByRole("menu", { name: "More for the Build desk" });
    await more.focus();
    await page.keyboard.press("Enter");
    await expect(menu.getByRole("menuitem")).toHaveText(["Pause desk", "Desk settings", "Remove desk…"]);
    await expect(menu.getByRole("menuitem", { name: "Pause desk" })).toBeFocused();
    await shot(page, `manage-menu-${size.width}`);
    await page.keyboard.press("?"); // the page's shortcuts stay quiet in it
    await expect(frame.getByRole("dialog", { name: "Keyboard shortcuts" })).toHaveCount(0);
    await page.keyboard.press("ArrowUp");
    await expect(menu.getByRole("menuitem", { name: "Remove desk…" })).toBeFocused();
    await page.keyboard.press("Escape");
    await expect(menu).toHaveCount(0);
    await expect(more).toBeFocused();
    await more.click();
    await menu.getByRole("menuitem", { name: "Pause desk" }).click();
    await expect.poll(async () => (await sentActions(page)).filter((a) => a.method === "desk.pause").map((a) => a.params)).toMatchObject([{ paused: true, desk: "build" }]);
    await more.click();
    expect(await pageFrame(page).evaluate(FITS)).toBe(true);
    await menu.getByRole("menuitem", { name: "Desk settings" }).click();
    await expect(frame.getByRole("main", { name: "This desk" })).toBeVisible();
    expect(errors).toEqual([]);
  });

  test(`${size.name}: Manage desks removes a desk after saying what stays, and brings it back`, async ({ page }) => {
    const { frame, errors } = await open(page, { ...size, desks: { starters: STARTERS, counts: { build: [5, 2] } } });
    await deskTabs(page).getByRole("tab", { name: /^All desks/ }).click();
    await frame.getByRole("button", { name: "Manage desks" }).click();
    const all = frame.getByRole("main", { name: "Manage desks" });
    await expect(all.getByRole("heading", { name: "Manage desks" })).toBeVisible();
    await all.getByRole("button", { name: "More for the Build desk" }).click();
    await frame.getByRole("menuitem", { name: "Remove desk…" }).click();
    const ask = all.locator("[data-confirm]");
    await expect(ask.getByRole("button", { name: "Cancel" })).toBeFocused();
    await expect(ask).toContainText("Its orchestrator session is archived.");
    await expect(ask).toContainText("Its 5 open cards wait with it. Its 2 work sessions keep running");
    expect(await changes(page)).toEqual([]); // asked first
    await shot(page, `desks-remove-${size.width}`);
    await ask.getByRole("button", { name: "Remove" }).click();
    const removed = all.getByRole("region", { name: "Removed" });
    await expect(removed).toContainText("Build desk");
    await expect(all.getByRole("region", { name: "Your desks" })).not.toContainText("Build desk");
    await expect(all.getByRole("button", { name: "Add the Build desk" })).toBeEnabled();
    await expect(all.getByRole("button", { name: "Add the Review desk" })).toHaveCount(0);
    await shot(page, `desks-removed-${size.width}`);
    expect(await pageFrame(page).evaluate(FITS)).toBe(true);
    await removed.getByRole("button", { name: "Bring back the Build desk" }).click();
    await expect(frame.getByRole("heading", { name: "Build desk", level: 1 })).toBeAttached();
    expect(await changes(page)).toEqual([["desk.remove", { desk: "build" }], ["desk.restore", { folder: "build-20261210-140500", desk: "manage" }]]);
    expect(errors).toEqual([]);
  });
}

for (const [width, from] of [[1440, 24], [900, 24], [390, 12]])
  test(`at ${width}px the page starts ${from}px in, and is at most 720px wide`, async ({ page }) => {
    const { frame } = await open(page, { width, height: 844, desk: "manage", desks: { starters: STARTERS } });
    const box = (await frame.getByRole("region", { name: "Your desks" }).boundingBox())!;
    const at = (await page.locator("iframe").first().boundingBox())!;
    expect(box.x - at.x).toBe(from);
    expect(box.width).toBeLessThanOrEqual(720);
    if (width === 1440) expect(box.width).toBe(720);
  });

test("a refused click says why, and the choice stays", async ({ page }) => {
  const { frame } = await open(page, { ...NEW, extra: { allRefused: "Refused: Choose desks from the dashboard, signed in." } });
  await frame.getByRole("button", { name: "Start 2 desks" }).click();
  await expect(frame.getByText("Refused: Choose desks")).toBeVisible();
  await expect(frame.getByRole("button", { name: "Start 2 desks" })).toBeEnabled();
});

test("a new install's tick says that a desk removed before starts empty", async ({ page }) => {
  const removed = [{ ...DESK_META[0], folder: "build-20261201-090000", at: "20261201-090000" }];
  const { frame } = await open(page, { meta: [], on: [], desks: { starters: STARTERS, removed } });
  await expect(frame.getByRole("checkbox", { name: "Build desk" })).toHaveAccessibleDescription(`${STARTERS[0].about} Starts empty. Bring the removed one back to keep its cards.`);
});

test("a desk whose place is taken can't come back yet", async ({ page }) => {
  const removed = [{ ...DESK_META[0], folder: "build-20261201-090000", at: "20261201-090000" }];
  const { frame } = await open(page, { desk: "manage", desks: { starters: STARTERS, removed } });
  await expect(frame.getByRole("button", { name: "Bring back the Build desk" })).toBeDisabled();
});

test("a missing starter is added from its row, and Build your own opens and closes its form in place", async ({ page }) => {
  const { frame } = await open(page, { desk: "manage", meta: DESK_META.slice(0, 1), on: ["build"], desks: { starters: STARTERS } });
  const add = frame.getByRole("region", { name: "Add a desk" });
  const own = add.getByRole("button", { name: "Add a desk of your own" });
  await expect(add.getByRole("listitem")).toHaveCount(2);
  await own.click();
  await expect(add.getByLabel("Name")).toBeFocused();
  await expect(add.getByRole("button", { name: "Design the desk" })).toBeDisabled();
  await page.keyboard.type("Release");
  await add.getByRole("button", { name: "Cancel" }).click();
  await expect(add.getByLabel("Name")).toHaveCount(0);
  await expect(own).toBeFocused();
  await own.click();
  await expect(add.getByLabel("Name")).toHaveValue("Release"); // Cancel closes the form and keeps the words
  await add.getByRole("button", { name: "Add the Review desk" }).click();
  await expect(frame.getByRole("heading", { name: "Review desk", level: 1 })).toBeAttached();
  expect(await changes(page)).toEqual([["desk.add", { starters: ["review"], desk: "manage" }]]);
});
