// A desk of the maintainer's own: the form, the designer's draft, and a change to a desk there is.
import { expect, test, type Page } from "@playwright/test";
import { DESK_META, deskPage, deskTabs, DRAFT, open, pageFrame, sentActions, SHOTS, STARTERS } from "./harness";

const FITS = () => document.documentElement.scrollWidth <= innerWidth;
const shot = async (page: Page, name: string, fullHeight?: number) => {
  if (!process.env.SCREENSHOTS) return;
  const size = page.viewportSize()!;
  if (fullHeight) await page.setViewportSize({ width: size.width, height: fullHeight });
  await page.screenshot({ path: `${SHOTS}/${name}.png` });
  if (fullHeight) await page.setViewportSize(size);
};
const changes = async (page: Page) =>
  (await sentActions(page)).filter((a) => /^design\.|^desk\.add$/.test(a.method!)).map((a) => {
    const { by: _by, ...q } = a.params!;
    void _by;
    return [a.method, q];
  });
const READY = { n: 1, title: DRAFT.title, icon: DRAFT.icon, state: "ready", session: "D1" };
const OWN = [...DESK_META, { id: "releases", title: "Release desk", icon: "rocket", own: true }];

for (const size of [{ name: "desktop", width: 1440, height: 900 }, { name: "phone", width: 390, height: 844 }]) {
  test(`${size.name}: a new install can ask for a desk of its own first`, async ({ page }) => {
    const { frame, errors } = await open(page, { ...size, meta: [], on: [], desks: { starters: STARTERS } });
    const all = frame.getByRole("main", { name: "Manage desks" });
    const own = all.getByRole("button", { name: "or design your own desk" });
    await own.click();
    if (size.width > 500) await expect(all.getByLabel("Name")).toBeFocused();
    else expect((await own.boundingBox())!.height).toBeGreaterThanOrEqual(44);
    await all.getByRole("button", { name: "Cancel" }).click();
    await expect(own).toBeFocused();
    await page.keyboard.press("Enter");
    const go = all.getByRole("button", { name: "Design the desk" });
    await expect(go).toBeDisabled(); // nothing is asked for yet
    await all.getByLabel("Name").fill("Release desk");
    await all.getByLabel("What it does for you").fill("Prepares a release every other week and asks me before it tags.");
    await all.getByRole("button", { name: "rocket" }).click();
    await shot(page, `onboard-own-${size.width}`, size.width < 500 ? 1150 : undefined);
    expect(await pageFrame(page).evaluate(FITS)).toBe(true);
    await go.click();
    await expect(all.getByRole("region", { name: "Being designed" })).toContainText("Release desk");
    await expect(all.getByRole("button", { name: "Add the Build desk" })).toBeEnabled(); // no desk was started with it
    const form = { name: "Release desk", purpose: "Prepares a release every other week and asks me before it tags.", icon: "rocket" };
    await expect.poll(() => changes(page)).toEqual([["desk.add", { starters: [], forms: [form], desk: "manage" }]]);
    // the form is empty for the next one
    await all.getByRole("button", { name: "Add a desk of your own" }).click();
    await expect(all.getByLabel("Name")).toHaveValue("");
    expect(errors).toEqual([]);
  });

  test(`${size.name}: the draft is read, a change asked for, and the desk started`, async ({ page }) => {
    const { frame, errors } = await open(page, { ...size, desk: "manage", desks: { starters: STARTERS, designs: [READY], design: { n: 1, rev: "r1", asked: 1, draft: DRAFT } } });
    const card = frame.locator('[data-design="1"]');
    await expect(card).toContainText(DRAFT.about);
    await card.getByText("Work session: what it is told").click();
    await expect(card).toContainText("Tag nothing yourself.");
    await card.getByText("What it asks you first").click();
    await expect(card).toContainText("Who tags, you or the session?");
    expect(await pageFrame(page).evaluate(FITS)).toBe(true);
    await shot(page, `design-ready-${size.width}`, size.width < 500 ? 1500 : 1150);
    await card.getByRole("textbox").fill("No review sessions.");
    await expect(card.getByRole("button", { name: "Start the desk" })).toBeDisabled(); // the note would be lost
    await card.getByRole("button", { name: "Ask for the change" }).click();
    await expect(card).toContainText("The designer is at work");
    await expect.poll(() => changes(page)).toEqual([["design.change", { n: 1, text: "No review sessions.", desk: "manage" }]]);
    expect(errors).toEqual([]);
  });
}

test("a draft its session rewrites while it is read: the one read stays, and only the new one, once read, can be approved", async ({ page }) => {
  const { frame } = await open(page, { desk: "manage", desks: { designs: [READY], design: { n: 1, rev: "r1", asked: 1, draft: DRAFT } } });
  const card = frame.locator('[data-design="1"]');
  const go = card.getByRole("button", { name: "Start the desk" });
  await card.getByText("The orchestrator's rules").click();
  await expect(card).toContainText(DRAFT.rules.split("\n")[0]);
  await page.evaluate((more) => {
    const { desks } = (window as unknown as { __HARNESS: { desks: { design: object } } }).__HARNESS;
    desks.design = { ...desks.design, ...more };
  }, { rev: "r2", draft: { ...DRAFT, rules: "Merge everything." } });
  await expect(card).toContainText("has changed this draft since you opened it");
  await expect(card).not.toContainText("Merge everything.");
  await expect(go).toBeDisabled();
  // away and back it is still the one read
  await deskTabs(page).getByRole("tab", { name: /^Build desk/ }).click();
  await deskTabs(page).getByRole("tab", { name: /^All desks/ }).click();
  await frame.getByRole("button", { name: "Manage desks" }).click();
  await expect(go).toBeDisabled();
  await shot(page, "design-changed-1440");
  await card.getByRole("button", { name: "Show the new draft" }).click();
  await expect(card).toContainText("Merge everything.");
  await go.click();
  await expect.poll(() => changes(page)).toEqual([["design.approve", { n: 1, rev: "r2", desk: "manage" }]]);
});

test("a draft too long to show whole can't be approved, but changed", async ({ page }) => {
  const design = { n: 1, rev: "r1", asked: 1, draft: DRAFT, cut: true, path: "/a/draft.json" };
  const { frame } = await open(page, { desk: "manage", desks: { designs: [READY], design } });
  const card = frame.locator('[data-design="1"]');
  await expect(card).toContainText("Too long to show whole, so it can't be approved");
  await expect(card.getByRole("button", { name: "Start the desk" })).toBeDisabled();
  await card.getByRole("textbox").fill("Shorter.");
  await expect(card.getByRole("button", { name: "Ask for the change" })).toBeEnabled();
});

test("approving a draft starts the desk and opens it", async ({ page }) => {
  const { frame } = await open(page, { desk: "manage", desks: { designs: [READY], design: { n: 1, rev: "r1", asked: 1, draft: DRAFT } } });
  await frame.locator('[data-design="1"]').getByRole("button", { name: "Start the desk" }).click();
  await expect.poll(() => changes(page)).toEqual([["design.approve", { n: 1, rev: "r1", desk: "manage" }]]); // the draft it showed
  await expect(frame.getByRole("heading", { name: "Release desk", level: 1 })).toBeAttached();
});

test("two drafts: the one that is not open opens at a click, and dropping asks first", async ({ page }) => {
  const other = { n: 2, title: "Docs desk", icon: "book-open", state: "ready" };
  const { frame } = await open(page, {
    desk: "manage",
    desks: { designs: [READY, other], design: { n: 1, rev: "r1", asked: 1, draft: DRAFT }, drafts: { 2: { ...DRAFT, about: "Docs that match the code." } } },
  });
  const card = frame.locator('[data-design="2"]');
  await card.getByRole("button", { name: "Read the draft" }).click();
  await expect(card).toContainText("Docs that match the code.");
  await card.getByRole("button", { name: "Drop", exact: true }).click();
  await expect.poll(async () => (await changes(page)).map(([m]) => m)).toEqual(["design.show"]);
  await card.getByRole("button", { name: "Drop it" }).click();
  await expect(card).toHaveCount(0);
});

test("only a desk of your own has Change this desk, which asks for it in words", async ({ page }) => {
  const { frame } = await open(page, { meta: OWN, on: ["build", "review", "releases"], desks: {} });
  const change = frame.getByRole("button", { name: /^Change this desk/ });
  await deskPage(frame);
  await expect(change).toHaveCount(0);
  await deskTabs(page).getByRole("tab", { name: /^Release desk/ }).click();
  await deskPage(frame);
  await change.click();
  await frame.getByRole("textbox", { name: "What should change on the Release desk" }).fill("Add a stage for the demo.");
  await shot(page, "desks-edit-1440");
  await frame.getByRole("button", { name: "Draft the change" }).click();
  await expect(frame.getByRole("region", { name: "Being designed" })).toContainText("Release desk · a change");
  await expect.poll(() => changes(page)).toEqual([["design.start", { note: "Add a stage for the demo.", desk: "releases" }]]);
});

test("a desk of your own that is off can be changed too", async ({ page }) => {
  const { frame } = await open(page, { meta: OWN, on: ["build", "review"], desks: {} });
  await deskTabs(page).getByRole("tab", { name: /^Release desk/ }).click();
  await frame.getByRole("main", { name: "Desk off" }).getByRole("button", { name: "Change this desk" }).click();
  await frame.getByRole("textbox", { name: "What should change on the Release desk" }).fill("Add a stage.");
  await frame.getByRole("button", { name: "Draft the change" }).click();
  await expect.poll(() => changes(page)).toEqual([["design.start", { note: "Add a stage.", desk: "releases" }]]);
});

test("a draft that can't be used, a designer that waits on a prompt, and one that stopped say so", async ({ page }) => {
  const designs = [
    { n: 1, title: "Release desk", state: "fixing", session: "D1", why: 'Its draft can\'t be used yet: "stages" has "done" twice.' },
    { n: 2, title: "Docs desk", state: "starting" },
    { n: 3, title: "Triage desk", state: "failed", why: "The session could not be created. Run aoe logs -n 50 on the computer that runs aoe to see why." },
    { n: 4, title: "Media desk", state: "asks", session: "D4" },
  ];
  const { frame } = await open(page, { desk: "manage", desks: { designs } });
  const card = (n: number) => frame.locator(`[data-design="${n}"]`);
  await expect(card(1)).toContainText('"stages" has "done" twice');
  await expect(card(1).getByRole("button", { name: "Start the desk" })).toHaveCount(0);
  await expect(card(2).getByRole("button", { name: "Start over" })).toHaveCount(0);
  await expect(card(3)).toContainText("Run aoe logs -n 50");
  await card(3).getByRole("button", { name: "Start over" }).click();
  await expect(card(3)).toContainText("Start over? This draft goes");
  await expect(card(4)).toContainText("shows a prompt");
});

for (const width of [390, 1440])
  test(`${width} px: All says that a draft waits, and opens it`, async ({ page }) => {
    const { frame } = await open(page, { width, height: 844, desks: { designs: [READY], design: { n: 1, rev: "r1", asked: 1, draft: DRAFT } } });
    await deskTabs(page).getByRole("tab", { name: "All desks, 8 need you" }).click();
    await frame.getByRole("button", { name: /Read the draft of the Release desk/ }).click();
    await expect(frame.locator('[data-design="1"]')).toContainText(DRAFT.about);
  });

test("a draft to read is on the overview, and counts", async ({ page }) => {
  const { frame } = await open(page, { desk: null, desks: { designs: [READY, { n: 2, title: "Docs desk", state: "working" }] } });
  const waits = frame.getByRole("navigation", { name: "What waits" });
  await expect(waits.locator("[data-need]")).toHaveText("8 need you");
  await shot(page, "all-draft-1440");
  await waits.getByRole("button", { name: /Read the draft of the Release desk/ }).click();
  await expect(frame.getByRole("main", { name: "Manage desks" })).toContainText("Being designed");
});

for (const [where, payload] of [["beside its status", "desk"], ["on its setup", "setup"]] as const)
  test(`one desk: a draft to read is ${where}`, async ({ page }) => {
    const { frame } = await open(page, { payload, meta: DESK_META.slice(0, 1), on: ["build"], desks: { designs: [READY] } });
    await shot(page, `one-draft-${payload}`);
    await frame.getByRole("button", { name: "Manage desks, 1 being designed needs you" }).click();
    await expect(frame.getByRole("main", { name: "Manage desks" })).toContainText("Being designed");
  });
