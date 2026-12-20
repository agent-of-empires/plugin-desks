// Another name for a desk: from its tab (right click, or press and hold) and from its status menu.
// SCREENSHOTS=1 writes pictures to ../screenshots.
import { expect, test, type Page } from "@playwright/test";
import { actions, loaded, menu, open, SHOTS, tap } from "./harness";

const shot = async (page: Page, name: string) => {
  if (process.env.SCREENSHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png` });
};
const PHONE = { width: 390, height: 844, touch: true };

test("desktop: a right click on a tab renames the desk in place; a name that is taken says so there", async ({ page }) => {
  const { frame, errors } = await open(page, { link: "w1" });
  await loaded(frame);
  const tab = frame.getByRole("tab", { name: /^Review desk/ });
  await tab.click({ button: "right" });
  await shot(page, "rename-menu-1440");
  await frame.getByRole("button", { name: "Rename" }).click();
  const box = frame.getByRole("textbox", { name: "Another name for the Review desk" });
  await expect(box).toBeFocused();
  await page.keyboard.type("build DESK"); // over the name, which is selected
  await page.keyboard.press("Enter");
  await expect(frame.getByText("Another desk has that name.")).toBeVisible();
  await shot(page, "rename-taken-1440");
  await page.keyboard.press("Escape");
  await expect(box).toHaveCount(0);
  expect(await actions(page, "desk.rename", "review")).toEqual([]);
  await tab.click({ button: "right" });
  await frame.getByRole("button", { name: "Rename" }).click();
  await expect(box).toHaveValue("Review desk");
  await page.keyboard.type("Second look");
  await page.keyboard.press("Enter");
  await expect(frame.getByRole("tab", { name: /^Second look/ })).toBeVisible();
  await expect(box).toHaveCount(0);
  await expect(frame.getByRole("tab", { selected: true })).toContainText("Build desk"); // no desk was opened
  expect(await actions(page, "desk.rename", "review")).toEqual([{ name: "Second look" }]);
  expect(errors).toEqual([]);
});

test("phone: a tab pressed and held, and the status menu; a refusal of the worker stays in place", async ({ page }) => {
  const { frame, errors } = await open(page, { ...PHONE, link: "w1", desks: { renameRefused: "Another desk has that name." } });
  await loaded(frame);
  const at = (await frame.getByRole("tab", { name: /^Review desk/ }).boundingBox())!;
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x: at.x + at.width / 2, y: at.y + at.height / 2 }] });
  const rename = frame.getByRole("button", { name: "Rename" });
  await expect(rename).toBeVisible();
  await cdp.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
  await shot(page, "rename-menu-390");
  await expect(frame.getByRole("tab", { selected: true })).toContainText("Build desk"); // the finger that held it opened nothing
  await tap(page, rename);
  const sheet = frame.locator("[data-sheet]");
  await expect(sheet.getByRole("textbox")).toBeFocused();
  await shot(page, "rename-sheet-390");
  await sheet.getByRole("textbox").fill("Second look");
  await tap(page, sheet.getByRole("button", { name: "Save" }));
  await expect(sheet).toHaveCount(0);
  await expect(frame.getByText("Another desk has that name.")).toBeVisible();
  await expect(frame.getByRole("textbox", { name: /^Another name/ })).toHaveValue("Second look");
  await shot(page, "rename-refused-390");
  await page.evaluate(() => delete (window as unknown as { __HARNESS: { desks: { renameRefused?: string } } }).__HARNESS.desks.renameRefused);
  await tap(page, frame.getByRole("button", { name: "Save" }));
  await expect(frame.getByRole("tab", { name: /^Second look/ })).toBeVisible();
  await expect(frame.getByRole("textbox", { name: /^Another name/ })).toHaveCount(0);
  await tap(page, frame.getByRole("button", { name: "Cards" }));
  await expect((await menu(frame)).getByRole("button", { name: "Rename" })).toBeVisible();
  await shot(page, "rename-status-390");
  expect(errors).toEqual([]);
});
