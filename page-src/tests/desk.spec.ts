// Every scene on a desktop and a phone, dark and light: the page fills the frame without
// scrolling itself, nothing runs off its edge, the card's filled button scrolls into view
// within the card, and nothing logs an error. SCREENSHOTS=1 writes a picture of each to ../screenshots.
import { mkdirSync } from "node:fs";
import { expect, test } from "@playwright/test";
import { SCENES } from "../harness/fixtures";
import { card, deskTabs, open, pageFrame, sentActions, SHOTS } from "./harness";

/** The frame aoe gives a page: the browser window minus the dashboard's top bar (56px), and a phone. */
const SIZES = [
  { name: "1440x844", width: 1440, height: 900 - 56 },
  { name: "1280x744", width: 1280, height: 800 - 56 },
  { name: "390x844", width: 390, height: 844 },
];

for (const scene of SCENES)
  for (const theme of ["dark", "light"] as const)
    for (const size of SIZES.filter((z) => (theme === "dark" ? z.name !== "1280x744" : z.name === "1280x744")))
      test(`${scene.name} ${theme} ${size.name}: one screen, nothing sideways`, async ({ page }) => {
        const { frame, errors } = await open(page, { payload: scene.payload, link: scene.link, theme, width: size.width, height: size.height });
        const phone = size.width < 720;
        if (scene.link === "instructions") {
          const doc = frame.getByRole("article", { name: "Desk instructions" });
          await expect(doc).toContainText("How the desk works for me.");
          expect(await doc.evaluate((e) => getComputedStyle(e).overflowY), "the text scrolls inside itself").toBe("auto");
        } else if (["setup", "noproject", "nostart"].includes(scene.name)) {
          await expect(frame.getByRole("main", { name: "Desk setup" }).getByRole("heading", { level: 2 })).toHaveText("Build desk");
          if (phone) for (const b of await frame.locator("[data-setup] button").all()) expect((await b.boundingBox())!.height).toBeGreaterThanOrEqual(44);
        } else if (!scene.link) {
          if (phone) {
            await expect(frame.getByRole("navigation", { name: "Cards" })).toBeVisible();
            await expect(frame.getByRole("main", { name: "Desk home" })).toBeHidden();
          } else {
            const home = frame.getByRole("main", { name: "Desk home" });
            await expect(home.getByRole("heading", { level: 2 })).toHaveText(/^((Nothing needs you|\d+ cards? needs? you)\.)$/);
          }
        } else {
          const main = card(frame);
          await expect(main).toBeVisible();
          await expect(main.getByText("Loading the full card…")).toHaveCount(0);
          const prim = main.locator('[data-primary="true"]');
          if (await prim.count()) {
            await prim.first().scrollIntoViewIfNeeded();
            await expect(prim.first()).toBeInViewport();
            if (phone) expect((await prim.first().boundingBox())!.height).toBeGreaterThanOrEqual(44);
          }
          await expect(main.getByRole("heading", { level: 3 })).not.toBeEmpty();
        }
        if (scene.name === "warnings") await expect(frame.getByRole("region", { name: "Warnings" })).toBeVisible();
        const f = pageFrame(page);
        const m = await f.evaluate(() => ({
          w: document.scrollingElement!.scrollWidth,
          h: document.scrollingElement!.scrollHeight,
          vw: innerWidth,
          vh: innerHeight,
        }));
        expect(m.w, "no sideways scroll").toBeLessThanOrEqual(m.vw);
        expect(m.h, "the page never scrolls itself").toBeLessThanOrEqual(m.vh);
        if (process.env.SCREENSHOTS) {
          mkdirSync(SHOTS, { recursive: true });
          await page.screenshot({ path: `${SHOTS}/${scene.name}-${theme}-${size.name}.png` });
        }
        expect(errors).toEqual([]);
      });

test("the theme's surface paints the page", async ({ page }) => {
  const { frame } = await open(page, { theme: "light" });
  await expect(frame.getByRole("navigation", { name: "Cards" })).toBeVisible();
  const bg = await pageFrame(page).evaluate(() => getComputedStyle(document.documentElement).getPropertyValue("--color-surface-950").trim());
  expect(bg).not.toBe("");
});

test("the desk's page turns notifications about new cards on and off", async ({ page }) => {
  const { frame } = await open(page);
  await frame.getByRole("button", { name: /^Desk status/ }).click();
  const box = frame.getByRole("switch", { name: /^Notifications/ });
  await expect(box).not.toBeChecked();
  await box.click();
  await expect(box).toBeEnabled();
  await expect(box).toBeChecked();
  await box.click();
  await expect(box).toBeEnabled();
  await expect(box).not.toBeChecked();
  const sent = (await sentActions(page)).filter((a) => a.method === "notify.set");
  expect(sent.map((a) => a.params)).toEqual([
    { on: true, desk: "build" },
    { on: false, desk: "build" },
  ]);
});

test("the desk's page sets the orchestrator agent and model after a confirm", async ({ page }) => {
  const { frame } = await open(page);
  await frame.getByRole("button", { name: /^Desk status/ }).click();
  const view = frame.getByRole("main", { name: "This desk" });
  const agent = view.getByRole("textbox", { name: "Orchestrator agent" });
  const model = view.getByRole("textbox", { name: "Orchestrator model" });
  await expect(view.getByText(/Now: claude/)).toBeVisible();
  await agent.fill("pi");
  await model.fill("aoe-free");
  await view.getByRole("button", { name: "Save orchestrator session" }).click();
  expect((await sentActions(page)).filter((a) => a.method === "orch.set")).toEqual([]);
  await view.getByRole("button", { name: "Change the session" }).click();
  await expect(view.getByText(/Now: pi \/ aoe-free/)).toBeVisible();
  const sent = (await sentActions(page)).filter((a) => a.method === "orch.set");
  expect(sent.map((a) => a.params)).toEqual([{ agent: "pi", model: "aoe-free", base: {}, desk: "build" }]);
});

test("the desk's page keeps a label beside the Agent and Model inputs at 390px", async ({ page }) => {
  const { frame } = await open(page, { width: 390, height: 844 });
  await frame.getByRole("button", { name: /^Desk status/ }).click();
  const view = frame.getByRole("main", { name: "This desk" });
  for (const name of ["Agent", "Model"]) {
    const label = await view.getByText(name, { exact: true }).boundingBox();
    const input = await view.getByRole("textbox", { name: `Orchestrator ${name.toLowerCase()}` }).boundingBox();
    expect(label!.width, `${name}'s label keeps the room for its words`).toBeGreaterThanOrEqual(80);
    expect(label!.x + label!.width, `${name}'s label does not run under the input`).toBeLessThanOrEqual(input!.x + 1);
  }
});

for (const size of [{ name: "wide", width: 1280, height: 800 }, { name: "phone", width: 390, height: 844 }])
  test(`${size.name}: when notifications come, for all desks and for one`, async ({ page }) => {
    const { frame, errors } = await open(page, size);
    const shot = async (name: string) => {
      if (process.env.SCREENSHOTS) await page.screenshot({ path: `${SHOTS}/${name}-${size.name}.png` });
    };
    await frame.getByRole("button", { name: /^Desk status/ }).click();
    const own = frame.getByRole("combobox", { name: "When this desk's notifications come" });
    await expect(own).toHaveCount(0); // its switch is off
    await frame.getByRole("switch", { name: /^Notifications/ }).click();
    await own.selectOption("Right away");
    await own.selectOption("Every 2 hours"); // past the first, as an arrow key goes: only the last one is sent
    const sentNow = async () => (await sentActions(page)).filter((a) => a.method === "notify.every").length;
    await expect.poll(sentNow).toBe(1);
    await expect(own).toHaveValue("120");
    await shot("batch-desk");
    await own.selectOption("null");
    await deskTabs(page).getByRole("tab", { name: /^All desks/ }).click(); // before it is sent: the page stays where it went
    await expect.poll(sentNow).toBe(2);
    await frame.getByRole("button", { name: "Manage desks" }).click();
    const all = frame.getByRole("combobox", { name: "When notifications come" });
    await all.selectOption("Every 30 minutes");
    await expect.poll(sentNow).toBe(3);
    await expect(all).toHaveValue("30");
    await shot("batch-all");
    expect(await pageFrame(page).evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    const sent = (await sentActions(page)).filter((a) => a.method === "notify.every").map((a) => [a.params!.desk, a.params!.every]);
    expect(sent).toEqual([["build", 120], ["build", null], ["manage", 30]]);
    expect(errors).toEqual([]);
  });
