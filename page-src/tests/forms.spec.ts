// The question form, the task card and Your tasks, on a desktop and a phone: Submit waits for
// an answer to every question, the keyboard walks the form, tap targets are large on a phone,
// and a task's command can be copied.
import { expect, test } from "@playwright/test";
import { actions, card, loaded, open, pageFrame } from "./harness";

const PHONE = { width: 390, height: 844 };
const SIZES = [
  { name: "desktop", width: 1440, height: 844 },
  { name: "phone", ...PHONE },
];

for (const size of SIZES) {
  test(`${size.name}: Submit waits for every question, then sends each answer and the note`, async ({ page }) => {
    const { frame, errors } = await open(page, { payload: "forms", link: "w13", width: size.width, height: size.height });
    const main = await loaded(frame);
    const submit = main.getByRole("button", { name: "Submit" });
    await expect(submit).toBeDisabled();
    await expect(main.locator("[data-form-left]")).toHaveText("Answer each question to submit: Push, Who, Checks left.");
    await expect(main.locator('[data-question="q1"] [data-option]').first()).toHaveAttribute("data-option", "Push now");
    await main.getByRole("radio", { name: /Push now/ }).check();
    await main.getByRole("radio", { name: /^You/ }).check();
    await main.getByRole("checkbox", { name: /^lint/ }).check();
    await main.getByRole("checkbox", { name: /^e2e/ }).check();
    await expect(main.locator("[data-form-left]")).toHaveCount(0);
    await expect(submit).toBeEnabled();
    if (size.name === "phone") {
      // one column; every option a full tap target
      for (const o of await main.locator("[data-option]").all()) {
        const b = (await o.boundingBox())!;
        expect(b.height).toBeGreaterThanOrEqual(44);
      }
      const other = main.getByRole("textbox", { name: "Push: your own answer" });
      expect(await other.evaluate((e) => getComputedStyle(e).fontSize)).toBe("16px");
      await main.getByRole("button", { name: "Add a note" }).click();
      await frame.locator('[data-note-sheet="open"] textarea').fill("Rebase first.");
      await frame.locator('[data-note-sheet="open"]').getByRole("button", { name: "Done" }).click();
    } else {
      await main.getByRole("button", { name: "Add a note" }).click();
      await main.getByRole("textbox", { name: /Note on/ }).fill("Rebase first.");
    }
    await submit.click();
    await expect.poll(async () => (await actions(page, "decide")).at(-1)).toMatchObject({
      key: "w13",
      action: "submit",
      reason: "Rebase first.",
      answers: { q1: { picks: ["Push now"] }, q2: { picks: ["You"] }, q3: { picks: ["lint", "e2e"] } },
    });
    // the queue moves on; the answered card shows its questions, read only
    await expect(card(frame).getByRole("heading", { level: 3 })).not.toContainText("Ship the theme fix");
    if (size.name === "phone") await card(frame).getByRole("button", { name: "Back to the cards" }).click();
    await frame.locator('nav [data-key="w13"]').click();
    await expect((await loaded(frame)).locator('[data-form="read"]')).toBeVisible();
    const w = await pageFrame(page).evaluate(() => document.scrollingElement!.scrollWidth);
    expect(w, "no sideways scroll").toBeLessThanOrEqual(size.width);
    expect(errors).toEqual([]);
  });

  test(`${size.name}: tasks sit under Your tasks; Can't do it sends with its note`, async ({ page }) => {
    const { frame } = await open(page, { payload: "forms", width: size.width, height: size.height });
    const tasks = frame.getByRole("region", { name: "Your tasks" });
    await expect(tasks.locator('[data-key="w14"]')).toBeVisible();
    await expect(frame.getByRole("region", { name: "Needs you" }).locator('[data-key="w14"]')).toHaveCount(0);
    await tasks.locator('[data-key="w14"]').click();
    const main = await loaded(frame);
    const steps = main.getByRole("region", { name: "Steps" });
    await expect(steps.locator("[data-command] pre")).toHaveText(["grok login", "grok whoami"]);
    await expect(steps.getByRole("button", { name: "Copy grok login" })).toBeVisible();
    if (size.name === "phone") {
      await expect(main.locator("[data-actions] [data-lead] button")).toHaveText("Done");
      await main.getByRole("button", { name: "Add a note" }).click();
      await frame.locator('[data-note-sheet="open"] textarea').fill("No phone with me.");
      await frame.locator('[data-note-sheet="open"]').getByRole("button", { name: "Done" }).click();
      await main.locator("[data-actions]").getByRole("button", { name: "More" }).click();
      await frame.getByRole("dialog", { name: "More actions" }).getByRole("button", { name: "Can't do it" }).click();
    } else {
      await main.getByRole("button", { name: "Add a note" }).click();
      await main.getByRole("textbox", { name: /Note on/ }).fill("No phone with me.");
      await main.getByRole("button", { name: "Can't do it" }).click();
    }
    await expect.poll(async () => (await actions(page, "decide")).at(-1)).toMatchObject({ key: "w14", action: "cant", reason: "No phone with me." });
  });
}

test("the keyboard walks the form: Tab to a question, arrows pick, Space ticks, Ctrl+Enter submits", async ({ page }) => {
  const { frame } = await open(page, { payload: "forms", link: "w13" });
  const main = await loaded(frame);
  await main.getByRole("radio", { name: /Push now/ }).focus();
  await page.keyboard.press("ArrowDown");
  await expect(main.getByRole("radio", { name: /Not yet/ })).toBeChecked();
  await page.keyboard.press("Tab");
  await page.keyboard.press("Tab");
  await page.keyboard.press("Space");
  await expect(main.getByRole("radio", { name: /^The session/ })).toBeChecked();
  await main.getByRole("checkbox", { name: /^unit/ }).focus();
  await page.keyboard.press("Space");
  await page.keyboard.press("Control+Enter");
  await expect.poll(async () => (await actions(page, "decide")).at(-1)).toMatchObject({
    action: "submit",
    answers: { q1: { picks: ["Not yet"] }, q2: { picks: ["The session"] }, q3: { picks: ["unit"] } },
  });
});

test("an item's updates show on its card, newest first", async ({ page }) => {
  const { frame } = await open(page, { payload: "forms", link: "w9" });
  const ups = (await loaded(frame)).getByRole("region", { name: /Updates/ });
  await expect(ups.locator("[data-update]")).toHaveCount(3);
  await expect(ups.locator("[data-update]").first()).toContainText("CI is green");
});
