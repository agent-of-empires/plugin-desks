// Opens the built page in harness/host.html, framed and sandboxed as the dashboard frames a
// plugin page, with a payload from harness/fixtures.ts.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, type FrameLocator, type Page } from "@playwright/test";
import { FULL, MEDIA, payloadFor, PLUGIN, type PayloadName } from "../harness/fixtures";
import type { Item, Payload } from "../src/types";

const here = (p: string) => fileURLToPath(new URL(p, import.meta.url));
export const THEMES = JSON.parse(readFileSync(here("../harness/aoe-themes.json"), "utf8"));
const HOST = readFileSync(here("../harness/host.html"), "utf8");
export const SHOTS = here("../../screenshots");

// The host's headers for a page (plugin-api.md "Pages"): sandboxed, inline script and style only.
const PAGE_CSP =
  "sandbox allow-scripts allow-downloads; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:";

export const INSTRUCTIONS_TEXT = [
  "How the desk works for me.",
  ...["What to work on", "Sessions", "Plans", "Demos", "PRs", "Merges"].flatMap((h) => [
    "",
    `## ${h}`,
    ...[1, 2, 3, 4].map((i) => `- ${h} rule ${i}: one short line the orchestrator wrote with you.`),
  ]),
].join("\n");

export type Opts = {
  payload?: PayloadName;
  link?: string | null;
  theme?: "dark" | "light";
  width?: number;
  height?: number;
  readOnly?: boolean;
  data?: { payload: Payload; full: Record<string, Item> };
  /** more harness fields: focusDelay, decideDelay, details, rules, goneSessions */
  extra?: Record<string, unknown>;
};

export async function open(page: Page, o: Opts = {}) {
  const errors: string[] = [];
  page.on("console", (m) => {
    if (m.type() === "error" || m.type() === "warning") errors.push(`${m.type()}: ${m.text()}`);
  });
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  await page.route("http://desk.test/host.html", (r) => r.fulfill({ contentType: "text/html", body: HOST }));
  await page.route("http://desk.test/desk.html", (r) =>
    r.fulfill({
      contentType: "text/html",
      headers: { "content-security-policy": PAGE_CSP, "cache-control": "no-store" },
      body: readFileSync(here("../../page/desk.html"), "utf8"),
    }),
  );
  await page.setViewportSize({ width: o.width || 1440, height: o.height || 844 });
  const data = o.data ?? { payload: payloadFor(o.payload || "desk"), full: structuredClone(FULL) };
  const harness = {
    media: MEDIA,
    ...data,
    instructions: { text: INSTRUCTIONS_TEXT, default: "", custom: true },
    theme: THEMES[o.theme || "dark"],
    ctx: { pluginId: PLUGIN, link: o.link ?? null, readOnly: !!o.readOnly },
    ...(o.extra || {}),
  };
  await page.addInitScript((h) => {
    (window as unknown as { __HARNESS: unknown }).__HARNESS = h;
  }, harness);
  await page.goto("/host.html");
  const frame = page.frameLocator("#page");
  await expect(frame.getByRole("heading", { name: "Build desk", level: 1 })).toBeAttached();
  return { frame, errors };
}

/** What the page sent with the action bridge call, by method. */
export const actions = (page: Page, method: string) =>
  page.evaluate(
    (m) =>
      (window as unknown as { __actions: { method?: string; params?: Record<string, unknown> }[] }).__actions
        .filter((a) => a.method === m)
        .map((a) => a.params),
    method,
  );

export const opened = (page: Page) =>
  page.evaluate(() =>
    (window as unknown as { __actions: { openSession?: string }[] }).__actions.filter((a) => a.openSession).map((a) => a.openSession),
  );

export const card = (frame: FrameLocator) => frame.getByRole("main", { name: "Card" });

/** The card, loaded in full. */
export async function loaded(frame: FrameLocator) {
  await expect(card(frame).getByText("Loading the full card…")).toHaveCount(0);
  return card(frame);
}

export const pageFrame = (page: Page) => page.frames().find((f) => f.url().includes("desk.html"))!;
