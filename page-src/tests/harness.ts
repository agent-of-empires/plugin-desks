// Opens the built page in harness/host.html, framed and sandboxed as the dashboard frames a
// plugin page, with a payload from harness/fixtures.ts.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, type FrameLocator, type Locator, type Page } from "@playwright/test";
import { FULL, MEDIA, payloadFor, PLUGIN, REVIEW_FULL, reviewPayload, type PayloadName } from "../harness/fixtures";
import { FILES, PICTURES } from "../harness/pictures";
import type { DeskDraft, Item, Payload } from "../src/types";

const here = (p: string) => fileURLToPath(new URL(p, import.meta.url));
export const THEMES = JSON.parse(readFileSync(here("../harness/aoe-themes.json"), "utf8"));
const HOST = readFileSync(here("../harness/host.html"), "utf8");
/** aoe's web/public/plugin-page-bridge.js at f0d235e411, unchanged. */
const BRIDGE = readFileSync(here("../harness/plugin-page-bridge.js"), "utf8");
const BRIDGE_TAG = /<script\s+src="\/plugin-page-bridge\.js"><\/script>/;
/** The page as aoe serves it: its script in place of the tag. */
export function served(html: string) {
  if (!BRIDGE_TAG.test(html)) throw new Error("the page has no tag for aoe's script");
  return html.replace(BRIDGE_TAG, () => `<script>${BRIDGE}</script>`);
}
export const SHOTS = here("../../screenshots");

// The host's headers for a page (plugin-api.md "Pages"): sandboxed, inline script and style only.
const PAGE_CSP =
  "sandbox allow-scripts allow-downloads allow-popups allow-popups-to-escape-sandbox; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; media-src data: blob:";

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
  /** an aoe from before its page script, which leaves the tag as it is */
  oldAoe?: boolean;
  /** more harness fields: focusDelay, answerDelay, details, rules, goneSessions, split, strip */
  extra?: Record<string, unknown>;
  /** the desk the page is opened on, as a link to it does; null: none, so the overview; default "build" */
  desk?: string | null;
  /** aoe lets the page load https images; default: as the manifest asks */
  webImages?: boolean;
  /** every desk there is; default DESK_META */
  meta?: { id: string; title: string; icon: string; own?: boolean }[];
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
  { ...DESK_META[0], about: "Ideas, issues and other jobs, done through the sessions its orchestrator runs or takes on.", examples: [["Dark mode for settings", "Working"], ["Plan for CSV export", "Needs you"], ["Fix the login redirect", "Queued"]] },
  { ...DESK_META[1], about: "The PRs and issues that need you, each with a review session's draft.", examples: [["#41 Faster search", "Working"], ["#38 Draft review to read", "Needs you"], ["#44 Update the docs", "Queued"]] },
];

/** What a designer hands back, for a release desk. */
export const DRAFT: DeskDraft = {
  title: "Release desk",
  icon: "rocket",
  about: "A release every other week, from what was merged to the tag.",
  stages: [
    { id: "collect", label: "Collect" },
    { id: "notes", label: "Notes" },
    { id: "check", label: "Check" },
    { id: "tag", label: "Tag" },
    { id: "done", label: "Done" },
  ],
  roles: [
    {
      name: "work",
      brief: "You prepare a release of {repo} for {maintainer}.\n\nCollect what was merged since the last tag, draft the notes in notes.md, and write notes.json when they can be read. Tag nothing yourself.",
      branch: "release/{slug}",
      files: [{ name: "notes", urgent: true }, { name: "question", urgent: true }, { name: "done", urgent: false }],
    },
    { name: "review", brief: "Read the notes against the merged PRs and say what is missing in review.json.", branch: "", files: [{ name: "review", urgent: true }] },
  ],
  rules: "- One item is one release, keyed by its version.\n- The notes come to the maintainer on a card before anything is tagged.\n- A failed build on the release branch is a card at once.",
  setup: ["1. Which repositories does the desk release? acme/widgets and acme/docs were named.\n2. How often, and on which day?\n3. Who tags, you or the session?", "- the repositories and their release branches\n- the rhythm\n- who tags"],
};

const WEB_IMAGES = /^web_images = true$/m.test(readFileSync(here("../../aoe-plugin.toml"), "utf8"));

export async function open(page: Page, o: Opts = {}) {
  const webImages = o.webImages ?? WEB_IMAGES;
  // what a click opens beside the desk
  await page.context().route(/^(?!http:\/\/desk\.test\/(host|desk)\.html)https?:/, (r) => r.fulfill({ contentType: "text/html", body: "" }));
  const errors: string[] = [];
  page.on("console", (m) => {
    if (m.type() === "error" || m.type() === "warning") errors.push(`${m.type()}: ${m.text()}`);
  });
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  await page.route("http://desk.test/host.html", (r) => r.fulfill({ contentType: "text/html", body: HOST }));
  await page.route("http://desk.test/desk.html", (r) =>
    r.fulfill({
      contentType: "text/html",
      headers: { "content-security-policy": (webImages ? PAGE_CSP.replace("img-src", "img-src https:") : PAGE_CSP), "cache-control": "no-store" },
      body: (o.oldAoe ? String : served)(readFileSync(here("../../page/desk.html"), "utf8")),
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
    ctx: { pluginId: PLUGIN, link, readOnly: !!o.readOnly, webImages },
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

/** Every action the page sent with the bridge, as sent, but for draft.open: each page that opens sends it, and it changes no desk. */
export const sentActions = (page: Page) =>
  page.evaluate(() => (window as unknown as { __actions: { method?: string; params?: Record<string, unknown> }[] }).__actions.filter((a) => a.method && a.method !== "draft.open"));

type Request = { name: string; desk: string; id: string; at: number };
const everyRequest = (page: Page) => page.evaluate(() => (window as unknown as { __requests: object[] }).__requests);
/** Every worker call the page made with the bridge's `request`, but for the files attached and the kept drafts. */
export const requests = async (page: Page) => (await everyRequest(page)).filter((r) => !("upload" in r || "drafts" in r)) as Request[];
/** Every slice of an attached file. */
export const uploads = async (page: Page) => (await everyRequest(page)).filter((r) => "upload" in r) as { upload: string; at: number }[];

/** What the page sent with the action bridge call, by method, for one desk (by default the
 *  build desk), without the desk param. */
export const actions = async (page: Page, method: string, desk = "build") =>
  (await sentActions(page))
    .filter((a) => a.method === method && a.params?.desk === desk)
    .map((a) => {
      const { desk: _desk, ...rest } = a.params || {};
      void _desk;
      if (method === "ask") delete rest.id; // random
      return rest;
    });

/** The sessions the page opened: in its place or the split pane, or in a browser tab. */
export const opened = async (page: Page, tab = false) =>
  tab
    ? page.context().pages().map((p) => /\/session\/(.+)$/.exec(p.url())?.[1]).filter((id) => id !== undefined)
    : page.evaluate(() =>
        (window as unknown as { __actions: { openSession?: string }[] }).__actions.filter((a) => a.openSession).map((a) => a.openSession),
      );

/** The desks' tabs, which aoe draws in its own header. */
export const deskTabs = (page: Page) => page.getByRole("tablist", { name: "Desks" });

/** The open desk's own page, from its status at the top of the cards. */
export async function deskPage(frame: FrameLocator) {
  await frame.getByRole("button", { name: /^Desk status/ }).click();
  return frame.getByRole("main", { name: "This desk" });
}

/** The ways to the orchestrator's session: beside the desk's status, and in the bar of the desk's own page. */
export const toSession = (frame: FrameLocator) =>
  frame.getByRole("button", { name: /^Open the .* orchestrator$/ });

/** A finger's tap, on an `open` with touch: the tap of Playwright's own needs a context that has it. */
export async function tap(page: Page, on: Locator) {
  await on.scrollIntoViewIfNeeded();
  const box = (await on.boundingBox())!;
  const cdp = await page.context().newCDPSession(page);
  const touchPoints = [{ x: box.x + box.width / 2, y: box.y + box.height / 2 }];
  await cdp.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints });
  await cdp.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
  await cdp.detach();
}

export const card = (frame: FrameLocator) => frame.getByRole("main", { name: "Card" });

/** The card, loaded in full. */
export async function loaded(frame: FrameLocator) {
  await expect(card(frame).getByText("Loading the full card…")).toHaveCount(0);
  return card(frame);
}

export const pageFrame = (page: Page) => page.frames().find((f) => f.url().includes("desk.html"))!;

/** What a finger presses for a reply: the button under the card, or the box once that shows. */
export const toReply = (main: Locator) => main.locator("[data-write], textarea[data-reply]");

/** The reply's box on a desktop, opened by its button where the card starts without it. */
export async function openReply(main: Locator) {
  const box = main.locator("textarea[data-reply]");
  await expect(toReply(main)).toHaveCount(1);
  if (!(await box.count())) await main.locator("[data-write]").click();
  await expect(box).toBeVisible();
  return box;
}

/** Writes a reply as the maintainer does: in its box, or on a touch screen in the text sheet. */
export async function writeReply(main: Locator, text: string) {
  const box = main.locator("textarea[data-reply]");
  await expect(toReply(main)).toHaveCount(1);
  if (await box.count()) return box.fill(text);
  await main.locator("[data-write]").click();
  const sheet = main.page().frameLocator("#page").locator("[data-sheet]").getByRole("dialog");
  await expect(sheet.or(box)).toBeVisible();
  if (await box.count()) return box.fill(text);
  await sheet.getByRole("textbox").fill(text);
  await sheet.getByRole("button", { name: "Done" }).click();
  await expect(box).toHaveValue(text);
}

/** Answers the question that shows, and waits until a press counts on the next step (AnswerBar.tsx takes no second one at once). */
export async function pick(main: Locator, id: string, ...labels: string[]) {
  const q = main.locator(`[data-question="${id}"]`);
  for (const l of labels) await q.locator(`[data-option="${l}"]`).click();
  if (await q.locator('input[type="checkbox"]').count()) await main.locator("[data-next]").click();
  await expect(q).toHaveCount(0);
  await main.page().waitForTimeout(450);
}

/** Past the questions that are left, to the step that sends. */
export async function toSend(main: Locator) {
  const next = main.locator("[data-next]");
  while (await next.count()) {
    await next.click();
    await main.page().waitForTimeout(450); // so soon after, a press would be the second one of a double click
  }
}

/** The card's session, opened from the one button for it: in the context, which has a button where there is no room beside the card. */
export async function openSession(main: Locator) {
  const context = main.getByRole("button", { name: "Context" });
  if (await context.count()) await context.click();
  await main.getByRole("button", { name: "Open the session" }).click();
}

/** Card w1 with pictures, which on a wide page have a column of their own. */
export function withPictures(): Pick<Opts, "data" | "extra"> {
  const full = structuredClone(FULL);
  full.w1.card!.media = PICTURES.items!.length;
  return { data: { payload: payloadFor("desk"), full }, extra: { media: { w1: { ...PICTURES, key: "w1" } }, files: FILES } };
}

/** A card's drafts, opened: they start folded. */
export async function drafts(main: Locator, name: "Drafted replies" | "Drafted review" = "Drafted replies") {
  const list = main.getByRole("region", { name });
  await list.locator("summary").click();
  return list;
}

/** Changes a drafted part's text as the maintainer does: Edit, then the text sheet (a phone) or the box (a mouse). */
export async function editReply(frame: FrameLocator, list: Locator, i: number, text: string) {
  await list.locator(`[data-reply-edit='${i}']`).click();
  const sheet = frame.locator("[data-sheet]").getByRole("dialog");
  if (await sheet.count()) {
    await sheet.getByRole("textbox").fill(text);
    await sheet.getByRole("button", { name: "Done" }).click();
  } else {
    await list.locator(`[data-reply-body='${i}']`).fill(text);
    await list.locator(`[data-reply-body='${i}']`).blur();
  }
}
