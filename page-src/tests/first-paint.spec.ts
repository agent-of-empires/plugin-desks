// The first paint: before the inlined bundle (~500 KB of script and its stylesheet) arrives, the
// frame shows the dashboard theme's surface, never the browser's white canvas: the head's script
// sends `ready` and paints the theme push. aoe's theme does not follow the device's.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, test, type Page } from "@playwright/test";
import { FULL, payloadFor, PLUGIN } from "../harness/fixtures";
import { served } from "./harness";

const here = (p: string) => fileURLToPath(new URL(p, import.meta.url));
const THEMES = JSON.parse(readFileSync(here("../harness/aoe-themes.json"), "utf8"));
const HOST = readFileSync(here("../harness/host.html"), "utf8");
const PAGE = process.env.FIRST_PAINT_PAGE || here("../../page/desk.html");
const SHOTS = process.env.FIRST_PAINT_SHOTS;
const PAGE_CSP =
  "sandbox allow-scripts allow-downloads; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:";

/** The page's colour at a point of a screenshot, read back through a canvas. */
async function pixel(page: Page, png: Buffer, x: number, y: number) {
  const blank = await page.context().newPage();
  const rgb = await blank.evaluate(
    async ({ src, x, y }) => {
      const img = new Image();
      img.src = src;
      await img.decode();
      const c = document.createElement("canvas");
      c.width = img.width;
      c.height = img.height;
      const g = c.getContext("2d")!;
      g.drawImage(img, 0, 0);
      return [...g.getImageData(x, y, 1, 1).data.slice(0, 3)];
    },
    { src: `data:image/png;base64,${png.toString("base64")}`, x, y },
  );
  await blank.close();
  return rgb;
}

const hex = (h: string) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));

for (const theme of ["dark", "light"] as const)
for (const os of ["dark", "light"] as const)
  for (const width of [1440, 390])
    test(`first paint, ${theme} dashboard on a ${os} device ${width}: the theme's surface before the bundle`, async ({ page }) => {
      await page.emulateMedia({ colorScheme: os });
      await page.setViewportSize({ width, height: 844 });
      const phone = width < 480;
      if (phone) await (await page.context().newCDPSession(page)).send("Emulation.setTouchEmulationEnabled", { enabled: true });
      const html = served(readFileSync(PAGE, "utf8"));
      // the document as far as a slow link has delivered it: up to the bundle
      const head = html.slice(0, html.indexOf('<script type="module"'));
      await page.route("http://desk.test/host.html", (r) => r.fulfill({ contentType: "text/html", body: HOST }));
      await page.route("http://desk.test/desk.html", (r) =>
        r.fulfill({ contentType: "text/html", headers: { "content-security-policy": PAGE_CSP }, body: head }),
      );
      const h = { payload: payloadFor("desk"), full: FULL, theme: THEMES[theme], ctx: { pluginId: PLUGIN, link: "w1", readOnly: false } };
      await page.addInitScript((x) => ((window as unknown as { __HARNESS: unknown }).__HARNESS = x), h);
      await page.goto("/host.html");
      await expect.poll(() => page.frames().some((f) => f.url().includes("desk.html"))).toBe(true);
      await page.waitForTimeout(300);
      const png = await page.screenshot({ path: SHOTS ? `${SHOTS}/first-paint-${theme}-${os}-os-${width}.png` : undefined });
      const want = hex(THEMES[theme].cssVars[phone ? "--color-surface-900" : "--color-surface-950"]);
      const got = await pixel(page, png, Math.floor(width / 2), 400);
      for (let i = 0; i < 3; i++) expect(Math.abs(got[i] - want[i]), `rgb ${got} vs ${want}`).toBeLessThanOrEqual(2);
    });

test("on a phone the page has aoe's colour there before any theme arrives", async ({ page }) => {
  await (await page.context().newCDPSession(page)).send("Emulation.setTouchEmulationEnabled", { enabled: true });
  await page.setViewportSize({ width: 390, height: 844 });
  const html = readFileSync(PAGE, "utf8");
  await page.route("http://desk.test/desk.html", (r) => r.fulfill({ contentType: "text/html", body: html.slice(0, html.indexOf('<script type="module"')) }));
  await page.goto("/desk.html");
  expect(await page.evaluate(() => getComputedStyle(document.documentElement).backgroundColor)).toBe("rgb(31, 31, 31)");
});
