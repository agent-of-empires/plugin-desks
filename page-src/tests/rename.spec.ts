// Another name for a desk, on its own page. SCREENSHOTS=1 writes pictures to ../screenshots.
import { expect, test, type FrameLocator, type Page } from "@playwright/test";
import { actions, deskPage, deskTabs, loaded, open, SHOTS, tap } from "./harness";

const shot = async (page: Page, name: string) => {
  if (process.env.SCREENSHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png` });
};
const PHONE = { width: 390, height: 844, touch: true };
const nameRow = (frame: FrameLocator) => frame.getByRole("main", { name: "This desk" }).getByRole("button", { name: /^Name/ }).click();
const start = async (frame: FrameLocator) => {
  await deskPage(frame);
  await nameRow(frame);
};
const allowed = (page: Page) =>
  page.evaluate(() => delete (window as unknown as { __HARNESS: { desks: { renameRefused?: string } } }).__HARNESS.desks.renameRefused);

test("desktop: Name on the desk's page; a name that is taken says so there", async ({ page }) => {
  const { frame, errors } = await open(page, { link: "w1" });
  await loaded(frame);
  await start(frame);
  const box = frame.getByRole("textbox", { name: "Another name for the Build desk" });
  await expect(box).toBeFocused();
  await page.keyboard.type("review DESK"); // over the name, which is selected
  await page.keyboard.press("Enter");
  await expect(frame.getByText("Another desk has that name.")).toBeVisible();
  await shot(page, "rename-taken-1440");
  await page.keyboard.press("Escape");
  await expect(box).toHaveCount(0);
  expect(await actions(page, "desk.rename")).toEqual([]);
  await nameRow(frame);
  await expect(box).toHaveValue("Build desk");
  await page.keyboard.type("Workshop");
  await page.keyboard.press("Enter");
  await expect(deskTabs(page).getByRole("tab", { selected: true })).toContainText("Workshop");
  await expect(box).toHaveCount(0);
  expect(await actions(page, "desk.rename")).toEqual([{ name: "Workshop", by: expect.any(String) }]);
  expect(errors).toEqual([]);
});

test("phone: a refusal of the worker stays in place", async ({ page }) => {
  const { frame, errors } = await open(page, { ...PHONE, desks: { renameRefused: "Another desk has that name." } });
  await start(frame);
  const sheet = frame.locator("[data-sheet]");
  await expect(sheet.getByRole("textbox")).toBeFocused();
  await shot(page, "rename-sheet-390");
  await sheet.getByRole("textbox").fill("Workshop");
  await tap(page, sheet.getByRole("button", { name: "Save" }));
  await expect(sheet).toHaveCount(0);
  await expect(frame.getByText("Another desk has that name.")).toBeVisible();
  await expect(frame.getByRole("textbox", { name: /^Another name/ })).toHaveValue("Workshop");
  await shot(page, "rename-refused-390");
  await allowed(page);
  await tap(page, frame.getByRole("button", { name: "Save", exact: true }));
  await expect(deskTabs(page).getByRole("tab", { name: /^Workshop/ })).toBeVisible();
  await expect(frame.getByRole("textbox", { name: /^Another name/ })).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("Ctrl+Enter in the name saves the name and answers no card", async ({ page }) => {
  const { frame } = await open(page, { link: "w2" });
  await loaded(frame);
  await start(frame);
  await page.keyboard.type("Workshop");
  await page.keyboard.press("Control+Enter");
  await expect(deskTabs(page).getByRole("tab", { name: /^Workshop/ })).toBeVisible();
  expect(await actions(page, "answer")).toEqual([]);
});

test("a late answer is for the name it was sent with, not for the next one typed", async ({ page }) => {
  const { frame } = await open(page, { link: "w1", desks: { renameLate: 1500, renameRefused: "Refused late." } });
  await loaded(frame);
  await start(frame);
  await page.keyboard.type("First");
  await page.keyboard.press("Enter");
  await frame.getByRole("button", { name: "Cancel" }).click();
  await nameRow(frame);
  await page.keyboard.type("Second");
  await page.waitForFunction(() => (window as unknown as { __HARNESS: { desks: { named?: object } } }).__HARNESS.desks.named);
  await page.waitForTimeout(1500); // the page has read it by now
  const box = frame.getByRole("textbox", { name: /^Another name/ });
  await expect(box).toHaveValue("Second");
  await expect(frame.getByText("Refused late.")).toHaveCount(0);
  await allowed(page);
  await box.press("Enter");
  await expect(box).toHaveCount(0);
  await expect(deskTabs(page).getByRole("tab", { name: /^Second/ })).toBeVisible();
});

test("a desk that is not in the part of the list the page has is renamed too", async ({ page }) => {
  const { frame } = await open(page, { link: "w1", desks: { fit: 1, from: 1 } });
  await loaded(frame);
  await start(frame);
  const box = frame.getByRole("textbox", { name: /^Another name/ });
  await page.keyboard.type("Workshop");
  await page.keyboard.press("Enter");
  await expect(box).toHaveCount(0, { timeout: 5000 });
  expect(await actions(page, "desk.rename")).toEqual([{ name: "Workshop", by: expect.any(String) }]);
});
