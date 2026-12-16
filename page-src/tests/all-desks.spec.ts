// The page on all the desks: the choice on a new install, then adding, removing and bringing back.
import { expect, test, type Page } from "@playwright/test";
import { DESK_META, open, pageFrame, sentActions, SHOTS, STARTERS } from "./harness";

const PHONE = { width: 390, height: 844 };
const FITS = () => document.documentElement.scrollWidth <= innerWidth;
const shot = async (page: Page, name: string) => {
  if (process.env.SCREENSHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png` });
};
const NEW = { meta: [], on: [], desks: { open: "desks", starters: STARTERS } };
const changes = async (page: Page) =>
  (await sentActions(page)).filter((a) => ["desk.add", "desk.remove", "desk.restore"].includes(a.method!)).map((a) => {
    const { by: _by, ...q } = a.params!;
    void _by;
    return [a.method, q];
  });

for (const size of [{ name: "desktop", width: 1440, height: 900 }, { name: "phone", ...PHONE }]) {
  test(`${size.name}: a new install asks which desks, and goes on to the first one chosen`, async ({ page }) => {
    const { frame, errors } = await open(page, { ...size, ...NEW });
    const all = frame.getByRole("main", { name: "All desks" });
    await expect(all.getByRole("heading", { name: "Choose your desks" })).toBeVisible();
    const build = all.getByRole("checkbox", { name: /Build desk/ });
    const review = all.getByRole("checkbox", { name: /Review desk/ });
    await expect(build).toBeChecked();
    await expect(review).toBeChecked();
    await shot(page, `onboard-${size.width}`);
    await build.uncheck();
    await review.uncheck();
    await expect(all.getByRole("button", { name: /^Start/ })).toBeDisabled();
    await review.check();
    await all.getByRole("button", { name: "Start the desk" }).click();
    await expect(frame.getByRole("heading", { name: "Review desk", level: 1 })).toBeAttached();
    expect(await changes(page)).toEqual([["desk.add", { starters: ["review"], desk: "desks" }]]);
    expect(await pageFrame(page).evaluate(FITS)).toBe(true);
    expect(errors).toEqual([]);
  });

  test(`${size.name}: Manage desks removes a desk after saying what stays, and brings it back`, async ({ page }) => {
    const { frame, errors } = await open(page, { ...size, desks: { starters: STARTERS, counts: { build: [5, 2] } } });
    if (size.name === "phone") await frame.getByRole("button", { name: /^Desk status/ }).click();
    await frame.getByRole("button", { name: "Manage desks" }).click();
    const all = frame.getByRole("main", { name: "All desks" });
    await expect(all.getByRole("heading", { name: "Manage desks" })).toBeVisible();
    await all.getByRole("button", { name: "Remove the Build desk" }).click();
    const ask = all.locator("[data-confirm]");
    await expect(ask).toContainText("Its orchestrator session is archived.");
    await expect(ask).toContainText("Its 5 open cards wait with it. Its 2 work sessions keep running");
    expect(await changes(page)).toEqual([]); // asked first
    await shot(page, `desks-remove-${size.width}`);
    await ask.getByRole("button", { name: "Remove" }).click();
    const removed = all.getByRole("region", { name: "Removed" });
    await expect(removed).toContainText("Build desk");
    await expect(all.getByRole("region", { name: "Your desks" })).not.toContainText("Build desk");
    await expect(all.getByRole("checkbox", { name: /Build desk/ })).not.toBeChecked();
    await shot(page, `desks-removed-${size.width}`);
    expect(await pageFrame(page).evaluate(FITS)).toBe(true);
    await removed.getByRole("button", { name: "Bring back the Build desk" }).click();
    await expect(frame.getByRole("heading", { name: "Build desk", level: 1 })).toBeAttached();
    expect(await changes(page)).toEqual([["desk.remove", { desk: "build" }], ["desk.restore", { folder: "build-20261210-140500", desk: "desks" }]]);
    expect(errors).toEqual([]);
  });
}

test("a refused click says why, and the choice stays", async ({ page }) => {
  const { frame } = await open(page, { ...NEW, extra: { allRefused: "Refused: Choose desks from the dashboard, signed in." } });
  await frame.getByRole("button", { name: "Start 2 desks" }).click();
  await expect(frame.getByText("Refused: Choose desks")).toBeVisible();
  await expect(frame.getByRole("button", { name: "Start 2 desks" })).toBeEnabled();
});

test("until aoe says whether the install is new, there is nothing to choose", async ({ page }) => {
  const { frame } = await open(page, { ...NEW, desks: { ...NEW.desks, wait: "aoe has not said yet whether desks were set up here before." } });
  await expect(frame.getByText("aoe has not said yet")).toBeVisible();
  await expect(frame.getByRole("checkbox")).toHaveCount(0);
});

test("a desk whose place is taken can't come back yet", async ({ page }) => {
  const removed = [{ ...DESK_META[0], folder: "build-20261201-090000", at: "20261201-090000" }];
  const { frame } = await open(page, { desk: "desks", desks: { starters: STARTERS, removed } });
  await expect(frame.getByRole("button", { name: "Bring back the Build desk" })).toBeDisabled();
});
