// Every scene on a desktop and a phone, dark and light: the page fills the frame without
// scrolling itself, nothing runs off its edge, the card's filled button scrolls into view
// within the card, and nothing logs an error. SCREENSHOTS=1 writes a picture of each to ../screenshots.
import { mkdirSync } from "node:fs";
import { expect, test } from "@playwright/test";
import { SCENES } from "../harness/fixtures";
import { card, open, pageFrame, sentActions, SHOTS } from "./harness";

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
        } else if (!scene.link) {
          if (phone) {
            await expect(frame.getByRole("navigation", { name: "Cards" })).toBeVisible();
            await expect(frame.getByRole("main", { name: "Desk home" })).toBeHidden();
          } else {
            const home = frame.getByRole("main", { name: "Desk home" });
            await expect(home.getByRole("heading", { level: 2 })).toHaveText(/^(Nothing needs you|\d+ cards? needs? you)\.$/);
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

test("the desk's Settings page sets the orchestrator agent and model after a confirm", async ({ page }) => {
  const { frame } = await open(page);
  await frame.getByRole("button", { name: /^Desk status/ }).click();
  await frame.getByRole("button", { name: "Settings", exact: true }).click();
  const view = frame.getByRole("main", { name: "Settings" });
  const agent = view.getByRole("textbox", { name: "Orchestrator agent" });
  const model = view.getByRole("textbox", { name: "Orchestrator model" });
  await expect(view.getByText(/Now: claude\. Blank uses the global setting/)).toBeVisible();
  await agent.fill("pi");
  await model.fill("aoe-free");
  await view.getByRole("button", { name: "Save orchestrator session" }).click();
  expect((await sentActions(page)).filter((a) => a.method === "orch.set")).toEqual([]);
  await view.getByRole("button", { name: "Change the session" }).click();
  await expect(view.getByText(/Now: pi \/ aoe-free/)).toBeVisible();
  const sent = (await sentActions(page)).filter((a) => a.method === "orch.set");
  expect(sent.map((a) => a.params)).toEqual([{ agent: "pi", model: "aoe-free", base: {}, desk: "build" }]);
});

test("the desk's Settings page turns notifications about new cards on and off", async ({ page }) => {
  const { frame } = await open(page);
  await frame.getByRole("button", { name: /^Desk status/ }).click();
  await frame.getByRole("button", { name: "Settings", exact: true }).click();
  const view = frame.getByRole("main", { name: "Settings" });
  const box = view.getByRole("switch", { name: "Notify my phone about new cards" });
  await expect(box).toHaveAttribute("aria-checked", "false");
  await box.click();
  await expect(box).toBeEnabled();
  await expect(box).toHaveAttribute("aria-checked", "true");
  await expect(frame.getByText("turn on push notifications in aoe")).toBeVisible();
  await box.click();
  await expect(box).toBeEnabled();
  await expect(box).toHaveAttribute("aria-checked", "false");
  const sent = (await sentActions(page)).filter((a) => a.method === "notify.set");
  expect(sent.map((a) => a.params)).toEqual([
    { on: true, desk: "build" },
    { on: false, desk: "build" },
  ]);
});
