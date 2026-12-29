// Every scene on a desktop and a phone, dark and light: the page fills the frame without
// scrolling itself, nothing runs off its edge, the card's filled button scrolls into view
// within the card, and nothing logs an error. SCREENSHOTS=1 writes a picture of each to ../screenshots.
import { mkdirSync } from "node:fs";
import { expect, test } from "@playwright/test";
import { deskPayload, FULL, SCENES } from "../harness/fixtures";
import { card, deskPage, deskTabs, open, pageFrame, sentActions, SHOTS } from "./harness";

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
            await expect(frame.getByRole("main", { name: "Desk home" })).toBeVisible();
            await expect(frame.locator("[data-need]")).toHaveText("Nothing needs you");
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

for (const size of [{ width: 390, height: 844 }, { width: 1280, height: 744 }])
  test(`the desk's page chooses the orchestrator's agent and model from lists, ${size.width}px`, async ({ page }) => {
    const { frame, errors } = await open(page, size);
    const view = await deskPage(frame);
    const list = view.getByRole("group", { name: /^Orchestrator/ });
    for (const [name, what] of [["Agent", "pi"], ["Model", "aoe free"]]) {
      await view.getByRole("button", { name: new RegExp(`^${name}`) }).click();
      await expect(list.getByRole("button", { name: /^Default: / })).toHaveAttribute("aria-pressed", "true");
      for (const b of await list.getByRole("button").all()) expect((await b.boundingBox())!.height, await b.innerText()).toBeGreaterThanOrEqual(44);
      await list.getByRole("button", { name: what }).click();
      await expect(list).toHaveCount(0);
    }
    await view.getByRole("button", { name: "Save orchestrator session" }).click();
    expect((await sentActions(page)).filter((a) => a.method === "orch.set")).toEqual([]);
    await view.getByRole("button", { name: "Change the session" }).click();
    await expect(view.getByText(/Now: pi \/ aoe-free/)).toBeVisible();
    const sent = (await sentActions(page)).filter((a) => a.method === "orch.set");
    expect(sent.map((a) => a.params)).toEqual([{ agent: "pi", model: "aoe-free", base: {}, desk: "build" }]);
    expect(errors).toEqual([]);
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

test("the desk's page says to retry once after a hint that ends so itself", async ({ page }) => {
  const payload = deskPayload(null, 1, "blocked", []);
  // a new object: the fixture's orch is shared by every test of this worker
  payload.orch = { ...payload.orch!, failure: { code: "agent_auth", reason: "The orchestrator's agent is signed out.", hint: "sign in to the agent, then Retry" } };
  const { frame } = await open(page, { data: { payload, full: structuredClone(FULL) } });
  const main = await deskPage(frame);
  await expect(main.locator("[data-reason]")).toHaveText("agent_auth: The orchestrator's agent is signed out. Sign in to the agent, then retry.");
});
