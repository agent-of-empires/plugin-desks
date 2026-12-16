// Opens the built page in harness/host.html, framed and sandboxed as the dashboard frames a
// plugin page, with a payload from harness/fixtures.ts.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, type FrameLocator, type Page } from "@playwright/test";
import { FULL, MEDIA, payloadFor, PLUGIN, REVIEW_FULL, reviewPayload, type PayloadName } from "../harness/fixtures";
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
  /** "review" or "review.<item>"; one without a dot is an item of the Build desk */
  link?: string | null;
  theme?: "dark" | "light";
  width?: number;
  height?: number;
  /** a touch screen; default: a frame as narrow as a phone's */
  touch?: boolean;
  readOnly?: boolean;
  data?: { payload: Payload; full: Record<string, Item> };
  /** more harness fields: focusDelay, answerDelay, details, rules, goneSessions, split */
  extra?: Record<string, unknown>;
  /** the desk the page is opened on, as a link to it does; null: none, so the overview; default "build" */
  desk?: string | null;
  /** aoe draws the page's tabs in its own header */
  headerTabs?: boolean;
  /** every desk there is; default DESK_META */
  meta?: { id: string; title: string; icon: string }[];
  /** more of the harness's desks: state, fit */
  desks?: Record<string, unknown>;
  /** which desks are on; default both */
  on?: string[];
  /** desks that are not on because they can't start, and why */
  held?: Record<string, { why: string; turnOn: boolean }>;
};

export const DESK_META = [
  { id: "build", title: "Build desk", icon: "hammer" },
  { id: "review", title: "Review desk", icon: "git-pull-request" },
];

/** The starters, as a new install offers them. */
export const STARTERS = [
  { ...DESK_META[0], about: "Ideas, issues and any other job to done, through the sessions its orchestrator runs or takes on." },
  { ...DESK_META[1], about: "The PRs and issues that need you, each with a review session's draft." },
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
  const width = o.width || 1440;
  await page.setViewportSize({ width, height: o.height || 844 });
  if (o.touch ?? width < 480) {
    // as the hasTouch option does, so one file can test a phone and a desktop
    const cdp = await page.context().newCDPSession(page);
    await cdp.send("Emulation.setTouchEmulationEnabled", { enabled: true });
  }
  const data = o.data ?? { payload: payloadFor(o.payload || "desk"), full: structuredClone(FULL) };
  const meta = o.meta ?? DESK_META;
  const desk = o.desk === undefined ? (meta.length ? "build" : null) : o.desk;
  const link = !o.link ? desk : o.link.includes(".") || meta.some((x) => x.id === o.link) ? o.link : `build.${o.link}`;
  const harness = {
    media: MEDIA,
    ...data,
    instructions: { text: INSTRUCTIONS_TEXT, default: "", custom: true },
    theme: THEMES[o.theme || "dark"],
    ctx: { pluginId: PLUGIN, link, readOnly: !!o.readOnly, headerTabs: !!o.headerTabs },
    review: { payload: reviewPayload(), full: structuredClone(REVIEW_FULL) },
    desks: { meta, on: o.on ?? ["build", "review"], held: o.held, ...o.desks },
    ...(o.extra || {}),
  };
  await page.addInitScript((h) => {
    (window as unknown as { __HARNESS: unknown }).__HARNESS = h;
  }, harness);
  await page.goto("/host.html");
  const frame = page.frameLocator("#page");
  const h1 = link && link !== "manage" ? meta.find((x) => x.id === link.split(".")[0])!.title : link ? "Manage desks" : meta.length > 1 ? "All desks" : (meta[0]?.title ?? "Manage desks");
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

type Opened = { openSession?: string; newTab?: boolean };
/** The sessions the page asked for: in its place or the split pane, or in a browser tab. */
export const opened = (page: Page, tab = false) =>
  page.evaluate(
    (tab) =>
      (window as unknown as { __actions: Opened[] }).__actions
        .filter((a) => a.openSession && !!a.newTab === tab)
        .map((a) => a.openSession),
    tab,
  );

/** The open desk's menu, under its status at the top of the cards. */
export async function menu(frame: FrameLocator) {
  await frame.getByRole("button", { name: /^Desk status/ }).click();
  return frame.getByRole("dialog", { name: "Desk status" });
}

export const card = (frame: FrameLocator) => frame.getByRole("main", { name: "Card" });

/** The card, loaded in full. */
export async function loaded(frame: FrameLocator) {
  await expect(card(frame).getByText("Loading the full card…")).toHaveCount(0);
  return card(frame);
}

export const pageFrame = (page: Page) => page.frames().find((f) => f.url().includes("desk.html"))!;
