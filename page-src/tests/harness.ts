// Opens the built page in harness/host.html, framed and sandboxed as the dashboard frames a
// plugin page, with a payload from harness/fixtures.ts.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, type FrameLocator, type Page } from "@playwright/test";
import { ABOUT, FULL, MEDIA, payloadFor, PLUGIN, REVIEW_FULL, reviewPayload, type PayloadName } from "../harness/fixtures";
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
  /** more harness fields: focusDelay, decideDelay, details, rules, goneSessions, sharedStatus, homeMax */
  extra?: Record<string, unknown>;
  /** the page entry the dashboard opened: "desk" (Desks) or a desk id; default "build" */
  pageId?: string;
  /** which desks are on and who said so; default both, chosen on the page */
  desks?: { on?: string[]; from?: "setting" | "page" | null; unknown?: string[]; setup?: string[] };
};

export const DESK_META = [
  { id: "build", title: "Build desk", icon: "hammer", about: ABOUT.build },
  { id: "review", title: "Review desk", icon: "inbox", about: ABOUT.review },
];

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
    ctx: { pluginId: PLUGIN, link: o.link ?? null, readOnly: !!o.readOnly, pageId: o.pageId ?? "build" },
    review: { payload: reviewPayload(), full: structuredClone(REVIEW_FULL) },
    desks: {
      meta: DESK_META,
      on: o.desks?.on ?? ["build", "review"],
      from: o.desks?.from === undefined ? ((o.desks?.on ?? ["build", "review"]).length ? "page" : null) : o.desks.from,
      unknown: o.desks?.unknown ?? [],
      setup: o.desks?.setup ?? [],
    },
    ...(o.extra || {}),
  };
  await page.addInitScript((h) => {
    (window as unknown as { __HARNESS: unknown }).__HARNESS = h;
  }, harness);
  await page.goto("/host.html");
  const frame = page.frameLocator("#page");
  const on = harness.desks.on;
  // a deep link on the Desks page ("review.p18") opens its desk
  const linked = harness.ctx.pageId === "desk" && /^\w+\./.test(harness.ctx.link || "") ? harness.ctx.link!.split(".")[0] : null;
  const pid = linked || harness.ctx.pageId;
  const h1 = !on.length || pid === "desk" || !on.includes(pid) ? "Desks" : DESK_META.find((x) => x.id === pid)!.title;
  await expect(frame.getByRole("heading", { name: h1, level: 1 })).toBeAttached();
  return { frame, errors };
}

/** Every action the page sent with the bridge, as sent. */
export const sentActions = (page: Page) =>
  page.evaluate(() => (window as unknown as { __actions: { method?: string; params?: Record<string, unknown> }[] }).__actions.filter((a) => a.method));

/** What the page sent with the action bridge call, by method, for one desk (by default the
 *  build desk), without the desk param. */
export const actions = async (page: Page, method: string, desk = "build") =>
  (await sentActions(page))
    .filter((a) => a.method === method && a.params?.desk === desk)
    .map((a) => {
      const { desk: _desk, ...rest } = a.params || {};
      void _desk;
      return rest;
    });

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
