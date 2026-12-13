// A card's review session: its Open button and a failure beside it.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, test, type Page } from "@playwright/test";
import { FULL, L, payloadFor } from "../harness/fixtures";

const here = (p: string) => fileURLToPath(new URL(p, import.meta.url));
const THEMES = JSON.parse(readFileSync(here("../harness/aoe-themes.json"), "utf8"));
const HOST = readFileSync(here("../harness/host.html"), "utf8");
const PAGE_CSP =
  "sandbox allow-scripts allow-downloads; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:";

async function open(page: Page, o: { goneSessions?: string[]; width?: number; link?: string }) {
  await page.route("http://desk.test/host.html", (r) => r.fulfill({ contentType: "text/html", body: HOST }));
  await page.route("http://desk.test/desk.html", (r) =>
    r.fulfill({
      contentType: "text/html",
      headers: { "content-security-policy": PAGE_CSP, "cache-control": "no-store" },
      body: readFileSync(here("../../page/desk.html"), "utf8"),
    }),
  );
  await page.setViewportSize({ width: o.width || 1440, height: 844 });
  const payload = payloadFor("desk");
  const harness = {
    payload,
    full: FULL,
    goneSessions: o.goneSessions || [],
    instructions: { text: "", default: "", custom: false, max: 32768 },
    theme: THEMES.dark,
    ctx: { pluginId: "dev.njbrake.review-desk", link: o.link || L("17"), readOnly: false },
  };
  await page.addInitScript((h) => {
    (window as unknown as { __HARNESS: unknown }).__HARNESS = h;
  }, harness);
  await page.goto("/host.html");
  const frame = page.frameLocator("#page");
  const main = frame.getByRole("main", { name: "Card" });
  await expect(main.getByText("Loading the full card…")).toHaveCount(0);
  return { frame, main };
}

for (const width of [1440, 375])
  test(`${width}: an Open review session that fails says why beside the button`, async ({ page }) => {
    const { main } = await open(page, { goneSessions: ["sess-17"], width });
    // in the card header beside the author and head; on a phone in the card's top bar
    const scope = width < 720 ? main.locator("[data-card-bar]") : main.locator("article header");
    const btn = scope.getByRole("button", { name: "Open review session" });
    await btn.click();
    const err = scope.getByRole("alert").filter({ hasText: "Couldn't open it" });
    await expect(err).toHaveText("Couldn't open it: No session sess-17 in this profile.");
    if (width < 720) {
      // on a phone, in full on its own line under the bar: beside the button it would crowd
      // out the position and the arrows
      const b = (await btn.boundingBox())!;
      const e = (await err.boundingBox())!;
      expect(e.y, "under the bar").toBeGreaterThanOrEqual(b.y + b.height);
      for (const name of ["Back to the cards", "Previous card", "Next card"])
        await expect(scope.getByRole("button", { name })).toBeInViewport({ ratio: 1 });
      await expect(scope.getByText(/^1 of \d+$/)).toHaveCSS("white-space", "nowrap");
      await page.screenshot({ path: fileURLToPath(new URL("../../screenshots/phone-session-open-failed-after-dark-375.png", import.meta.url)) });
      return;
    }
    // beside the button: on its line, just before it
    const b = (await btn.boundingBox())!;
    const e = (await err.boundingBox())!;
    expect(Math.abs(e.y + e.height / 2 - (b.y + b.height / 2)), "on the button's line").toBeLessThan(6);
    expect(b.x - (e.x + e.width), "right before the button").toBeLessThan(16);
    expect(b.x - (e.x + e.width)).toBeGreaterThanOrEqual(0);
  });
