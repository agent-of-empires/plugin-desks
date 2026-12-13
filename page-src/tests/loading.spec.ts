// Opening a card: the buttons never flash grey. Before the card's detail lands they keep
// their look but do nothing (nothing posts unseen) and the draft area shows a skeleton; the
// detail arrives within one action round trip, or at once when it was prefetched.
import { readFileSync, mkdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, test, type Page } from "@playwright/test";
import { FULL, L, payloadFor } from "../harness/fixtures";

const here = (p: string) => fileURLToPath(new URL(p, import.meta.url));
const THEMES = JSON.parse(readFileSync(here("../harness/aoe-themes.json"), "utf8"));
const HOST = readFileSync(here("../harness/host.html"), "utf8");
const SHOTS = here("../../screenshots/loading");
const PAGE_CSP =
  "sandbox allow-scripts allow-downloads; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:";

async function open(page: Page, o: { focusDelay: number; details?: boolean; link?: string }) {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.route("http://desk.test/host.html", (r) => r.fulfill({ contentType: "text/html", body: HOST }));
  await page.route("http://desk.test/desk.html", (r) =>
    r.fulfill({
      contentType: "text/html",
      headers: { "content-security-policy": PAGE_CSP },
      body: readFileSync(here("../../page/desk.html"), "utf8"),
    }),
  );
  const h = {
    payload: payloadFor("desk"),
    full: FULL,
    focusDelay: o.focusDelay,
    details: !!o.details,
    theme: THEMES.dark,
    ctx: { pluginId: "dev.njbrake.review-desk", link: o.link ?? L("17"), readOnly: false },
  };
  await page.addInitScript((x) => ((window as unknown as { __HARNESS: unknown }).__HARNESS = x), h);
  await page.goto("/host.html");
  const frame = page.frameLocator("#page");
  await expect(frame.getByRole("main", { name: "Card" }).locator("article")).toBeVisible();
  return { frame, errors };
}

test.use({ viewport: { width: 1440, height: 844 } });

test("while the detail loads a click posts nothing: its button says the card is loading", async ({ page }) => {
  const { frame, errors } = await open(page, { focusDelay: 1500 });
  const main = frame.getByRole("main", { name: "Card" });
  const approve = main.locator("[data-actions]").getByRole("button", { name: /^Approve/ }).first();
  await expect(approve).toBeVisible();
  if (process.env.SCREENSHOTS) {
    mkdirSync(SHOTS, { recursive: true });
    await page.screenshot({ path: `${SHOTS}/${process.env.SHOT_TAG || "after"}-loading-1440.png` });
  }
  if (process.env.SHOT_TAG === "before") return;
  const decides = () =>
    page.evaluate(() => (window as unknown as { __actions: { method?: string }[] }).__actions.filter((a) => a.method === "decide"));
  // not greyed and no spinner: the bar says the card is loading
  expect(await approve.evaluate((b) => (b as HTMLButtonElement).disabled)).toBe(false);
  expect(await approve.evaluate((b) => getComputedStyle(b).opacity)).toBe("1");
  await expect(main.locator("[data-click-status]")).toHaveText("Loading the card…");
  await expect(main.getByRole("status", { name: "Loading the full card" })).toBeVisible();
  // a click now is ignored: nothing posts unseen, and the button says why
  const label = (await approve.getAttribute("aria-label")) || (await approve.innerText());
  await approve.click();
  await expect(approve).toContainText("Loading the card…");
  // the push lands: the draft replaces the skeleton, the button is itself again, nothing was sent
  await expect(main.getByRole("status", { name: "Loading the full card" })).toHaveCount(0);
  await expect(approve).not.toContainText("Loading the card…");
  await expect(approve).toContainText(label.split(" and ")[0]);
  await page.waitForTimeout(500);
  expect(await decides()).toEqual([]);
  if (process.env.SCREENSHOTS) await page.screenshot({ path: `${SHOTS}/after-loaded-1440.png` });
  expect(errors).toEqual([]);
});

test("the detail is applied within one action round trip, not the next poll", async ({ page }) => {
  // the worker's push lands right after the action is acknowledged; the poll interval is 3s
  const { frame } = await open(page, { focusDelay: 50 });
  const main = frame.getByRole("main", { name: "Card" });
  const approve = main.locator("[data-actions]").getByRole("button", { name: /^Approve/ });
  await approve.waitFor();
  const t0 = Date.now();
  // well under the 3s poll: the page reads the push right after the action is acknowledged
  await expect(main.getByText("Loading the full card…")).toHaveCount(0, { timeout: 1000 });
  await expect(approve).toBeEnabled({ timeout: 1 });
  expect(Date.now() - t0).toBeLessThan(1000);
});

test("a prefetched neighbour opens with working buttons at once", async ({ page }) => {
  const { frame } = await open(page, { focusDelay: 400, details: true });
  const main = frame.getByRole("main", { name: "Card" });
  await expect(main.getByText("Loading the full card…")).toHaveCount(0);
  await frame.locator("body").press("j");
  await expect(main.locator("article")).not.toHaveAttribute("aria-label", "PR #17");
  // no wait for a push: the detail came with the last one
  await expect(main.getByText("Loading the full card…")).toHaveCount(0, { timeout: 200 });
  for (const b of await main.locator("[data-actions] button").all()) {
    expect(await b.getAttribute("aria-disabled")).not.toBe("true");
    expect(await b.evaluate((x) => (x as HTMLButtonElement).disabled)).toBe(false);
  }
});
