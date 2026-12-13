import { readFileSync, mkdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, test, type FrameLocator, type Page } from "@playwright/test";
import {
  FULL,
  FULL2,
  K,
  L,
  MEDIA,
  payloadFor,
  SCENES,
  verdictHarness,
  type PayloadName,
} from "../harness/fixtures";
import { keyOfLink } from "../src/model";
import type { Card, Payload } from "../src/types";

const here = (p: string) => fileURLToPath(new URL(p, import.meta.url));
const THEMES = JSON.parse(
  readFileSync(here("../harness/aoe-themes.json"), "utf8"),
);
const HOST = readFileSync(here("../harness/host.html"), "utf8");
const SHOTS = here("../../screenshots");
const PLUGIN = "dev.njbrake.review-desk";

// desk instructions as the Instructions view gets them: long enough to scroll
const SAMPLE_INSTRUCTIONS = [
  "How the desk works for me.",
  ...["What to watch", "What needs me", "Reviews", "Issues", "Merges", "Sessions", "Card style", "Posting style"].flatMap(
    (h) => ["", `## ${h}`, ...[1, 2, 3, 4].map((i) => `- ${h} rule ${i}: one short line the orchestrator wrote with you.`)],
  ),
].join("\n");
const INSTRUCTIONS = {
  text: SAMPLE_INSTRUCTIONS,
  default: "",
  custom: true,
  max: 32 * 1024,
};

// The host's headers for a page (plugin-api.md "Pages"): sandboxed, inline script and style only.
const PAGE_CSP =
  "sandbox allow-scripts allow-downloads; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:";

// a busy desk: a real payload with every login and the repo replaced by placeholders
const BUSY_FILE = here("../harness/fixtures-busy.json");

/** The frame aoe gives a page: the browser window minus the dashboard's top bar (56px), and a phone. */
const SIZES = [
  { name: "1440x844", width: 1440, height: 900 - 56 },
  { name: "1280x744", width: 1280, height: 800 - 56 },
  { name: "390x844", width: 390, height: 844 },
];

type Opts = {
  payload: PayloadName | "busy";
  link: string | null;
  theme: "dark" | "light";
  width: number;
  height?: number;
  readOnly?: boolean;
  /** a payload and full cards made in the test, in place of `payload`'s */
  data?: { payload: Payload; full: Record<string, Card> };
};

function busyHarness() {
  const payload = JSON.parse(readFileSync(BUSY_FILE, "utf8")) as Payload;
  // the file holds summaries and one focused card: the summaries stand in for the rest
  const full: Record<string, Card> = Object.fromEntries(
    (payload.cards || []).map((c) => [c.key, c]),
  );
  if (payload.focus) full[payload.focus.key] = payload.focus;
  payload.focus = null;
  return { payload, full };
}

async function open(page: Page, o: Opts) {
  const errors: string[] = [];
  page.on("console", (m) => {
    if (m.type() === "error" || m.type() === "warning")
      errors.push(`${m.type()}: ${m.text()}`);
  });
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  await page.route("http://desk.test/host.html", (r) =>
    r.fulfill({ contentType: "text/html", body: HOST }),
  );
  await page.route("http://desk.test/desk.html", (r) =>
    r.fulfill({
      contentType: "text/html",
      headers: {
        "content-security-policy": PAGE_CSP,
        "cache-control": "no-store",
      },
      body: readFileSync(here("../../page/desk.html"), "utf8"),
    }),
  );
  await page.setViewportSize({ width: o.width, height: o.height || 844 });
  const data =
    o.data ??
    (o.payload === "busy"
      ? busyHarness()
      : {
          payload: payloadFor(o.payload),
          full: o.payload === "multi" ? FULL2 : FULL,
        });
  const harness = {
    media: MEDIA,
    ...data,
    instructions: INSTRUCTIONS,
    theme: THEMES[o.theme],
    ctx: { pluginId: PLUGIN, link: o.link, readOnly: !!o.readOnly },
  };
  await page.addInitScript((h) => {
    (window as unknown as { __HARNESS: unknown }).__HARNESS = h;
  }, harness);
  await page.goto("/host.html");
  const frame = page.frameLocator("#page");
  await expect(
    frame.getByRole("heading", { name: "Review desk" }),
  ).toBeVisible();
  return { frame, errors, full: data.full };
}

/** One warning: the banner's line that says `text`. */
async function notice(frame: FrameLocator, text: string | RegExp) {
  return frame
    .getByRole("region", { name: "Warnings" })
    .getByRole("listitem")
    .filter({ hasText: text });
}

/** The note box: in the card header on a desktop it opens with Add a note. */
async function noteBox(frame: FrameLocator, n: string | number) {
  const box = frame.getByRole("textbox", { name: `Note to the reviewer on #${n}` });
  if (!(await box.count()))
    await frame.getByRole("button", { name: "Add a note" }).click();
  return box;
}

const pageFrame = (page: Page) =>
  page.frames().find((f) => f.url().includes("desk.html"))!;

// every scene dark on a desktop and a phone, light on one desktop size
for (const scene of SCENES) {
  for (const theme of ["dark", "light"] as const) {
    for (const size of SIZES.filter((z) => (theme === "dark" ? z.name !== "1280x744" : z.name === "1280x744"))) {
      test(`${scene.name} ${theme} ${size.name}: one screen, actions in view`, async ({
        page,
      }) => {
        const { frame, errors, full } = await open(page, {
          payload: scene.payload,
          link: scene.link,
          theme,
          width: size.width,
          height: size.height,
        });
        const phone = size.width < 720;
        const main = frame.getByRole("main", { name: "Card" });
        if (scene.payload !== "empty")
          await expect(main.getByText("Loading the full card…")).toHaveCount(0);
        if (scene.link === "instructions") {
          const doc = frame.getByRole("article", { name: "Desk instructions" });
          await expect(doc).toContainText(
            SAMPLE_INSTRUCTIONS.split("\n")
              .find((l) => /^\w/.test(l))!
              .slice(0, 30),
          );
          // the text fills the frame below the top bar and scrolls inside itself
          const b = (await doc.boundingBox())!;
          expect(b.y + b.height, "text bottom").toBeLessThanOrEqual(
            size.height + 0.5,
          );
          expect(b.height, "text height").toBeGreaterThan(
            size.height * (phone ? 0.45 : 0.6),
          );
          await expect(
            frame.getByRole("button", { name: "Change with the orchestrator" }),
          ).toBeInViewport();
          expect(
            await doc.evaluate((e) => getComputedStyle(e).overflowY),
            "the text scrolls inside itself",
          ).toBe("auto");
        } else if (phone && (!scene.link || scene.link === "home")) {
          // a phone has no home: its card list is the home
          await expect(
            frame.getByRole("navigation", { name: "Cards" }),
          ).toBeVisible();
          await expect(
            frame.getByRole("main", { name: "Desk home" }),
          ).toHaveCount(0);
          await expect(frame.locator('nav [data-key="home"]')).toHaveCount(0);
        } else if (
          scene.link === "home" ||
          scene.payload === "empty" ||
          scene.payload === "setup" ||
          scene.payload === "quiet"
        ) {
          // the home: the page opens on it when nothing needs you
          const home = frame.getByRole("main", { name: "Desk home" });
          await expect(home.getByRole("heading", { level: 2 })).toHaveText(
            /^(Nothing needs you|\d+ cards? needs? you)\.$/,
          );
          const b = (await home.boundingBox())!;
          expect(b.y + b.height, "home bottom").toBeLessThanOrEqual(
            size.height + 0.5,
          );
        } else {
          const key =
            scene.link ||
            (await main.locator("article").getAttribute("aria-label")) ||
            "";
          const card = scene.link ? full[keyOfLink(scene.link)] : null;
          if (card) {
            await expect(main.locator("article")).toContainText(
              card.kind === "ci" ? "Fork CI" : String(card.title),
            );
            if (scene.payload === "multi")
              await expect(main.locator("article")).toContainText(
                String(card.repo),
              );
            if (card.kind !== "ci")
              await expect(
                main.getByText("Loading the full card…"),
              ).toHaveCount(0);
          }
          expect(key).not.toBe("");
          // the selected card's buttons are pinned inside the frame
          const bar = main.locator("[data-actions]");
          await expect(bar).toBeVisible();
          const box = (await bar.boundingBox())!;
          expect(box.y, "action bar top").toBeGreaterThanOrEqual(0);
          expect(box.y + box.height, "action bar bottom").toBeLessThanOrEqual(
            size.height + 0.5,
          );
          // a decided card, or one being brought back, has nothing to press
          if (await bar.getByRole("button").count())
            await expect(bar.getByRole("button").first()).toBeInViewport();
        }
        if (scene.payload === "unavailable" || scene.payload === "busy")
          await expect(
            frame.getByRole("region", { name: "Warnings" }).getByRole("listitem").first(),
          ).toContainText(/Orchestrator unavailable/);
        const f = pageFrame(page);
        // one screen: no page scroll, nothing wider than the frame
        const m = await f.evaluate(() => ({
          h: document.scrollingElement!.scrollHeight,
          ih: innerHeight,
          w: document.scrollingElement!.scrollWidth,
          iw: innerWidth,
        }));
        expect(m.h, "page scroll height").toBeLessThanOrEqual(m.ih);
        expect(m.w, "page scroll width").toBeLessThanOrEqual(m.iw);
        // the theme push reached the page
        const bg = await f.evaluate(
          () => getComputedStyle(document.body).backgroundColor,
        );
        expect(bg).toBe(hexToRgb(THEMES[theme].cssVars["--color-surface-950"]));
        const shot = await page.screenshot();
        await test
          .info()
          .attach(`${scene.name}-${theme}-${size.name}.png`, {
            body: shot,
            contentType: "image/png",
          });
        if (process.env.SCREENSHOTS) {
          mkdirSync(SHOTS, { recursive: true });
          await page.screenshot({
            path: `${SHOTS}/${scene.name}-${theme}-${size.name}.png`,
          });
        }
        expect(errors).toEqual([]);
      });
    }
  }
}

test("a review decision sends decide with the ticked dismissals", async ({
  page,
}) => {
  const { frame, errors } = await open(page, {
    payload: "desk",
    link: L("17"),
    theme: "dark",
    width: 1440,
  });
  await expect(frame.getByText("Loading the full card…")).toHaveCount(0);
  await frame
    .getByRole("button", { name: "Approve and dismiss erin's review" })
    .click();
  await expect
    .poll(() =>
      page.evaluate(() =>
        (
          window as unknown as { __actions: { method?: string }[] }
        ).__actions.filter((a) => a.method === "decide"),
      ),
    )
    .toEqual([
      // #17 is blocked by a change request, so Approve goes on record over it
      // seen: the version of the card on the screen, which the worker checks before posting
      {
        method: "decide",
        params: {
          key: K("17"),
          action: "approve_over",
          reason: "",
          dismiss: ["erin"],
          seen: {
            updatedAt: FULL[K("17")].updatedAt,
            head7: FULL[K("17")].head7,
          },
        },
      },
    ]);
  expect(errors).toEqual([]);
});

for (const width of [1440, 375]) {
  test(`top bar at ${width}: no visible title, status at the left, one toolbar at the right`, async ({
    page,
  }) => {
    const { frame, errors } = await open(page, {
      payload: "desk",
      link: null,
      theme: "dark",
      width,
    });
    const bar = frame.getByRole("region", { name: "Orchestrator" });
    await expect(bar.getByRole("heading", { name: "Review desk" })).toHaveClass(
      /sr-only/,
    );
    const h = (await bar
      .getByRole("heading", { name: "Review desk" })
      .boundingBox())!;
    expect(h.width * h.height).toBeLessThanOrEqual(1); // in the accessibility tree, not on screen
    const box = (await bar.boundingBox())!;
    const chip = (await bar
      .getByRole("button", { name: /^Desk status: .*Details$/ })
      .boundingBox())!;
    expect(chip.x - box.x).toBeLessThan(20);
    const tools = bar.getByRole("toolbar", { name: "Desk controls" });
    const names = [
      /^Pause$/,
      /^Instructions/,
      /^Open orchestrator/,
    ];
    await expect(tools.getByRole("button")).toHaveCount(names.length);
    for (const [i, n] of names.entries())
      await expect(tools.getByRole("button").nth(i)).toHaveAccessibleName(n);
    const t = (await tools.boundingBox())!;
    expect(box.x + box.width - (t.x + t.width)).toBeLessThan(20);
    expect(
      Math.abs(t.y + t.height / 2 - (chip.y + chip.height / 2)),
    ).toBeLessThan(4); // one row
    if (process.env.SCREENSHOTS) {
      mkdirSync(SHOTS, { recursive: true });
      await page.screenshot({ path: `${SHOTS}/topbar-dark-${width}.png` });
    }
    expect(errors).toEqual([]);
  });
}

// the filled button is the recommended one, coloured by intent; the phone bar leads with it
const PRIMARY: {
  name: string;
  link: string;
  verdict?: "APPROVE" | "REQUEST_CHANGES" | "COMMENT";
  button: string | null;
  tone: string | null;
}[] = [
  {
    name: "approve",
    link: L("17"),
    verdict: "APPROVE",
    button: "Approve and dismiss erin's review",
    tone: "go",
  },
  // stale reviews are ticked by default only for an approval: here the test ticks erin's
  {
    name: "request-changes",
    link: L("17"),
    verdict: "REQUEST_CHANGES",
    button: "Request changes and dismiss erin's review",
    tone: "stop",
  },
  {
    name: "comment",
    link: L("17"),
    verdict: "COMMENT",
    button: "Comment",
    tone: "say",
  },
  {
    name: "merge",
    link: L("m40"),
    button: "Add to the merge queue",
    tone: "go",
  },
  { name: "issue", link: L("i52"), button: "Post reply", tone: "say" },
  { name: "stale", link: L("s33"), button: "Post nudge", tone: "say" },
  { name: "fork-ci-read-first", link: L("ci"), button: null, tone: null },
];
for (const x of PRIMARY) {
  for (const width of [1440, 375]) {
    test(`primary ${x.name} at ${width}: ${x.button ?? "none"}${x.tone ? ` (${x.tone})` : ""}`, async ({
      page,
    }) => {
      const data = x.verdict ? verdictHarness(x.verdict) : undefined;
      const { frame, errors } = await open(page, {
        payload: "desk",
        link: x.link,
        theme: "dark",
        width,
        data,
      });
      const main = frame.getByRole("main", { name: "Card" });
      await expect(frame.getByText("Loading the full card…")).toHaveCount(0);
      if (x.verdict === "REQUEST_CHANGES")
        await frame
          .getByRole("checkbox", { name: "Dismiss erin's stale review" })
          .check();
      const prim = main.locator('[data-primary="true"]');
      if (!x.button) {
        await expect(prim).toHaveCount(0);
      } else {
        await expect(prim).toHaveCount(1);
        await expect(prim).toHaveAccessibleName(x.button);
        await expect(prim).toHaveAttribute("data-tone", x.tone!);
        if (width < 720) {
          // the phone bar: the primary first, then More
          const bar = prim.locator("xpath=../..");
          await expect(bar.getByRole("button").first()).toHaveAccessibleName(
            x.button,
          );
        }
      }
      if (process.env.SCREENSHOTS) {
        mkdirSync(SHOTS, { recursive: true });
        await page.screenshot({
          path: `${SHOTS}/primary-${x.name}-dark-${width}.png`,
        });
      }
      expect(errors).toEqual([]);
    });
  }
}

/** Buttons whose label does not fit: text wider than the box, a line outside it, or under 44px tall. */
async function overflowing(page: Page, sel: string) {
  return pageFrame(page).$$eval(sel, (bs) =>
    bs
      .filter((b) => (b as HTMLElement).offsetParent !== null)
      .flatMap((b) => {
        const r = b.getBoundingClientRect();
        const range = document.createRange();
        range.selectNodeContents(b);
        const t = range.getBoundingClientRect();
        const name = b.getAttribute("aria-label") || b.textContent || "";
        const bad: string[] = [];
        if (b.scrollWidth > b.clientWidth + 1)
          bad.push(`text ${b.scrollWidth}px in a ${b.clientWidth}px box`);
        if (
          t.left < r.left - 0.5 ||
          t.right > r.right + 0.5 ||
          t.top < r.top - 0.5 ||
          t.bottom > r.bottom + 0.5
        )
          bad.push("label outside the box");
        if (r.height < 44 - 0.5) bad.push(`${r.height}px tall`);
        return bad.map((x) => `${name.trim()}: ${x}`);
      }),
  );
}

for (const x of PRIMARY) {
  test(`375: no bottom-bar or More button label overflows, ${x.name}`, async ({
    page,
  }) => {
    const data = x.verdict ? verdictHarness(x.verdict) : undefined;
    const { frame, errors } = await open(page, {
      payload: "desk",
      link: x.link,
      theme: "dark",
      width: 375,
      data,
    });
    await expect(frame.getByText("Loading the full card…")).toHaveCount(0);
    // the longest labels: every stale review ticked, so each verdict button is a combined one
    for (const t of await frame
      .getByRole("checkbox", { name: /stale review/ })
      .all())
      await t.check();
    // the bottom bar: the row holding More (found by More, not by the page's own markup)
    const bar = 'main :has(> button[aria-haspopup="dialog"]) button';
    expect(await pageFrame(page).locator(bar).count()).toBeGreaterThanOrEqual(
      2,
    );
    expect(await overflowing(page, bar)).toEqual([]);
    await frame.getByRole("button", { name: "More" }).click();
    await expect(
      frame.getByRole("dialog", { name: "More actions" }),
    ).toBeVisible();
    expect(await overflowing(page, '[role="dialog"] button')).toEqual([]);
    if (process.env.SCREENSHOTS && x.verdict === "REQUEST_CHANGES") {
      mkdirSync(SHOTS, { recursive: true });
      await page.screenshot({
        path: `${SHOTS}/primary-request-changes-more-dark-375.png`,
      });
    }
    expect(errors).toEqual([]);
  });
}

test("an orchestrator session that failed: the real error and the host's fix behind the chevron", async ({
  page,
}) => {
  const { frame, errors } = await open(page, {
    payload: "orch-failed",
    link: null,
    theme: "dark",
    width: 1440,
  });
  const banner = await notice(frame, "Orchestrator session failed");
  await expect(banner).toContainText(
    "incompatible_agent_version · started a new one",
  );
  await expect(banner).toContainText(
    "claude-agent-acp 0.99.1 installed; aoe requires >=0.103.0.",
  );
  await expect(banner).toContainText(
    "Fix: npm install -g @agentclientprotocol/claude-agent-acp@latest, or aoe acp doctor --fix.",
  );
  await expect(banner).not.toContainText("Error status");
  expect(errors).toEqual([]);
});

for (const width of [1440, 375]) {
  test(`a blocked desk at ${width}: the reason, the fix, and Retry sends one action`, async ({
    page,
  }) => {
    const { frame, errors } = await open(page, {
      payload: "orch-blocked",
      link: null,
      theme: "dark",
      width,
    });
    const banner = await notice(frame, "Orchestrator stopped");
    await expect(banner).toContainText(
      "Orchestrator stopped: incompatible_agent_version",
    );
    await expect(
      frame.getByRole("button", { name: /^Desk status: Stopped/ }),
    ).toBeVisible();
    const retry = banner.getByRole("button", { name: "Retry" });
    await retry.click();
    await expect(retry).toHaveAttribute("aria-busy", "true");
    const acts = () =>
      page.evaluate(() =>
        (
          window as unknown as { __actions: { method?: string }[] }
        ).__actions.filter((a) => a.method === "orch.retry"),
      );
    await expect.poll(acts).toHaveLength(1);
    await retry.click({ force: true });
    expect(await acts()).toHaveLength(1);
    await expect(banner).toContainText("aoe acp doctor --fix");
    await expect(banner).toContainText(
      "no new one starts until you click Retry",
    );
    if (process.env.SCREENSHOTS) {
      mkdirSync(SHOTS, { recursive: true });
      await page.screenshot({
        path: `${SHOTS}/orch-blocked-dark-${width}.png`,
      });
    }
    expect(errors).toEqual([]);
  });
}

test("a settings refusal: the refused value, where to change it, and Retry", async ({
  page,
}) => {
  const { frame, errors } = await open(page, {
    payload: "orch-settings",
    link: null,
    theme: "dark",
    width: 1440,
  });
  const banner = await notice(frame, "Orchestrator stopped");
  await expect(banner).toContainText("Orchestrator stopped: unknown_model");
  await expect(banner.getByRole("button", { name: "Retry" })).toBeVisible();
  await expect(banner).toContainText("model big-2: claude does not offer it.");
  await expect(banner).toContainText(
    "Fix: change the Orchestrator session settings on the plugin's settings page in aoe.",
  );
  await expect(banner).not.toContainText("failed the same way");
  expect(errors).toEqual([]);
});

test("no registered projects: one line", async ({ page }) => {
  const { frame, errors } = await open(page, {
    payload: "no-projects",
    link: null,
    theme: "dark",
    width: 1440,
  });
  await expect(frame.getByRole("region", { name: "Warnings" }).getByRole("listitem")).toHaveCount(1);
  await expect(
    await notice(frame, "No registered projects in this aoe profile"),
  ).toBeVisible();
  await expect(
    frame.getByRole("button", { name: /^Desk status: No projects/ }),
  ).toBeVisible();
  if (process.env.SCREENSHOTS) {
    mkdirSync(SHOTS, { recursive: true });
    await page.screenshot({ path: `${SHOTS}/no-projects-dark-1440.png` });
  }
  expect(errors).toEqual([]);
});

test("Ctrl+Enter from the note box presses the primary: Request changes on a REQUEST_CHANGES card", async ({
  page,
}) => {
  const { frame } = await open(page, {
    payload: "desk",
    link: L("17"),
    theme: "dark",
    width: 1440,
    data: verdictHarness("REQUEST_CHANGES"),
  });
  await expect(frame.getByText("Loading the full card…")).toHaveCount(0);
  await frame
    .getByRole("checkbox", { name: "Dismiss erin's stale review" })
    .check();
  await (await noteBox(frame, 17)).focus();
  await page.keyboard.press("Control+Enter");
  const decides = () =>
    page.evaluate(() =>
      (
        window as unknown as {
          __actions: {
            method?: string;
            params?: { action?: string; dismiss?: string[] };
          }[];
        }
      ).__actions
        .filter((a) => a.method === "decide")
        .map((a) => ({ action: a.params?.action, dismiss: a.params?.dismiss })),
    );
  await expect
    .poll(decides)
    .toEqual([{ action: "request_changes", dismiss: ["erin"] }]);
});

test("list rows, arrow keys, copy and open session", async ({ page }) => {
  const { frame, errors } = await open(page, {
    payload: "desk",
    link: null,
    theme: "light",
    width: 1440,
  });
  const main = frame.getByRole("main", { name: "Card" });
  await expect(main.locator("article")).toHaveAttribute("aria-label", "#17");
  // a click on the bar's empty right end: focus leaves any control, the arrow keys move the list
  await frame
    .getByRole("region", { name: "Orchestrator" })
    .click({ position: { x: 1400, y: 12 } });
  await page.keyboard.press("ArrowDown");
  await expect(main.locator("article")).toHaveAttribute(
    "aria-label",
    "Issue #52",
  );
  await page.keyboard.press("ArrowUp");
  await expect(main.locator("article")).toHaveAttribute("aria-label", "#17");
  await frame.locator('nav [data-key="acme/widgets#ci"]').click();
  await expect(
    frame.getByRole("button", { name: "Approve CI runs for 2 PRs" }),
  ).toBeVisible();
  await frame.getByRole("checkbox", { name: /#58/ }).check();
  await expect(
    frame.getByRole("button", { name: "Approve CI runs for 3 PRs" }),
  ).toBeVisible();
  await frame.locator('nav [data-key="acme/widgets#i52"]').click();
  await main.getByRole("button", { name: /^Copy https.*issues\/52$/ }).click();
  await expect(main.getByRole("button", { name: /^Copy https/ })).toContainText(
    /Copied|Press/,
  );
  await main.getByRole("button", { name: "Open review session" }).click();
  await expect
    .poll(() =>
      page.evaluate(
        () => (window as unknown as { __actions: unknown[] }).__actions,
      ),
    )
    .toContainEqual({ openSession: "sess-i52" });
  expect(errors).toEqual([]);
});

test("phone: list and card are two views with a back button", async ({
  page,
}) => {
  const { frame, errors } = await open(page, {
    payload: "desk",
    link: null,
    theme: "dark",
    width: 390,
  });
  const main = frame.getByRole("main", { name: "Card" });
  await expect(main).toBeHidden();
  await expect(frame.getByRole("navigation", { name: "Cards" })).toBeVisible();
  await frame.locator('nav [data-key="acme/widgets#m40"]').click();
  await expect(main.locator("article")).toHaveAttribute(
    "aria-label",
    "Merge #40",
  );
  await expect(frame.getByRole("navigation", { name: "Cards" })).toBeHidden();
  await main.getByRole("button", { name: "Next card" }).click();
  await expect(main.locator("article")).toHaveAttribute(
    "aria-label",
    "Stale #33",
  );
  await main.getByRole("button", { name: "Back to the cards" }).click();
  await expect(frame.getByRole("navigation", { name: "Cards" })).toBeVisible();
  expect(errors).toEqual([]);
});

test("orchestrator: note in the list, body on the card, Open orchestrator and Bring back", async ({
  page,
}) => {
  const { frame, errors } = await open(page, {
    payload: "desk",
    link: L("17"),
    theme: "dark",
    width: 1440,
  });
  const acts = () =>
    page.evaluate(
      () =>
        (window as unknown as { __actions: Record<string, unknown>[] })
          .__actions,
    );
  const main = frame.getByRole("main", { name: "Card" });
  await expect(frame.locator(`nav [data-key="${K("17")}"]`)).toContainText(
    "Only you can unblock it",
  );
  await expect(main).not.toContainText("Only you can unblock it");
  await expect(main.locator('[data-brief="orchestrator"]')).toContainText(
    "Verdict: approve",
  );
  await frame.getByRole("button", { name: "Open orchestrator" }).click();
  await expect.poll(acts).toContainEqual({ openSession: "orch-2" });
  // Done and set aside is folded until opened
  await expect(frame.locator('nav [data-key="acme/widgets#48"]')).toHaveCount(
    0,
  );
  await frame.getByRole("button", { name: /^Done and set aside/ }).click();
  await frame.locator('nav [data-key="acme/widgets#48"]').click();
  await expect(main.getByText("Loading the full card…")).toHaveCount(0);
  await main.getByRole("button", { name: "Bring back", exact: true }).click();
  await frame.locator('nav [data-key="acme/widgets:pr:64"]').click();
  await main.getByRole("button", { name: "Bring back pr #64" }).click();
  await expect
    .poll(async () => (await acts()).filter((a) => a.method === "decide"))
    .toEqual([
      {
        method: "decide",
        params: {
          key: K("48"),
          action: "bring_back",
          reason: "",
          seen: { updatedAt: FULL[K("48")].updatedAt, head7: FULL[K("48")].head7 },
        },
      },
      {
        method: "decide",
        params: {
          key: "acme/widgets:pr:64",
          action: "bring_back",
          reason: "",
          repo: "acme/widgets",
          kind: "pr",
          num: 64,
        },
      },
    ]);
  expect(errors).toEqual([]);
});

test("read-only dashboard: banner, and no actions sent", async ({ page }) => {
  const { frame, errors } = await open(page, {
    payload: "desk",
    link: L("m40"),
    theme: "dark",
    width: 1440,
    readOnly: true,
  });
  // the disabled buttons say it: no warning
  await expect(frame.getByRole("region", { name: "Warnings" })).toHaveCount(0);
  await expect(
    frame.getByRole("button", { name: "Add to the merge queue" }),
  ).toBeDisabled();
  expect(
    await page.evaluate(
      () => (window as unknown as { __actions: unknown[] }).__actions,
    ),
  ).toEqual([]);
  expect(errors).toEqual([]);
});

test("instructions: read-only, and the top bar button goes back to the cards", async ({
  page,
}) => {
  const { frame, errors } = await open(page, {
    payload: "desk",
    link: "instructions",
    theme: "dark",
    width: 1440,
  });
  await expect(
    frame.getByRole("article", { name: "Desk instructions" }),
  ).toBeVisible();
  await expect(
    frame.getByRole("main", { name: "Instructions" }).getByRole("textbox"),
  ).toHaveCount(0);
  const asks = await pageFrame(page).evaluate(() => {
    const e = new Event("beforeunload", { cancelable: true });
    dispatchEvent(e);
    return e.defaultPrevented;
  });
  expect(asks, "nothing unsaved: no unload guard").toBe(false);
  await frame.getByRole("button", { name: "Instructions" }).click();
  await expect(frame.getByRole("main", { name: "Card" })).toBeVisible();
  expect(errors).toEqual([]);
});

test("the list: Needs you and In progress open, Done and set aside folded; a fold is saved per desk; arrows skip folded groups", async ({
  page,
}) => {
  const { frame, errors } = await open(page, {
    payload: "desk",
    link: null,
    theme: "dark",
    width: 1440,
  });
  const sec = (name: RegExp) =>
    frame.locator("nav").getByRole("button", { name });
  for (const [name, open] of [
    [/^Needs you/, true],
    [/^In progress/, true],
    [/^Done and set aside/, false],
  ] as const)
    await expect(sec(name), String(name)).toHaveAttribute(
      "aria-expanded",
      String(open),
    );
  // a running review with no card yet is a row in In progress
  await expect(frame.locator('nav [data-key="run:sess-41"]')).toContainText(
    "reviewing",
  );
  await expect(frame.locator('nav [data-key="acme/widgets#9"]')).toHaveCount(0);
  // the arrows go from the last Needs you row into In progress
  const main = frame.getByRole("main", { name: "Card" });
  await frame.locator("nav [data-key]").filter({ hasText: "Fork CI" }).click();
  await frame
    .getByRole("region", { name: "Orchestrator" })
    .click({ position: { x: 1400, y: 12 } });
  await page.keyboard.press("ArrowDown");
  await expect(main.locator("article")).toHaveAttribute("aria-label", "#27");
  // opening Done and set aside is saved for the desk, and a poll keeps it open
  await sec(/^Done and set aside/).click();
  await expect
    .poll(() =>
      page.evaluate(() =>
        (
          window as unknown as {
            __actions: { method?: string; params?: unknown }[];
          }
        ).__actions
          .filter((a) => a.method === "folds.set")
          .map((a) => a.params),
      ),
    )
    .toEqual([{ folded: { done: false } }]);
  await expect(frame.locator('nav [data-key="acme/widgets#9"]')).toBeVisible();
  await page.waitForTimeout(3500);
  await expect(sec(/^Done and set aside/)).toHaveAttribute("aria-expanded", "true");
  expect(errors).toEqual([]);
});

test("two repos: rows and cards name the repository", async ({ page }) => {
  const { frame, errors } = await open(page, {
    payload: "multi",
    link: null,
    theme: "dark",
    width: 1440,
  });
  await expect(
    frame.locator('nav [data-key="acme/gadgets#i52"]'),
  ).toContainText("gadgets");
  await expect(frame.locator('nav [data-key="acme/widgets#17"]')).toContainText(
    "widgets",
  );
  await frame.locator('nav [data-key="acme/gadgets#m46"]').click();
  await expect(
    frame.getByRole("main", { name: "Card" }).locator("article"),
  ).toContainText("acme/gadgets");
  expect(errors).toEqual([]);
});

test("pause and resume from the top bar", async ({ page }) => {
  const { frame, errors } = await open(page, {
    payload: "desk",
    link: L("17"),
    theme: "dark",
    width: 1440,
  });
  const acts = () =>
    page.evaluate(() =>
      (
        window as unknown as { __actions: { method?: string }[] }
      ).__actions.filter((a) => a.method === "desk.pause"),
    );
  await frame.getByRole("button", { name: "Pause" }).click();
  await expect
    .poll(acts)
    .toEqual([{ method: "desk.pause", params: { paused: true } }]);
  // the status button says paused; it is no warning
  await expect(
    frame.getByRole("button", { name: /^Desk status: Paused, since \d/ }),
  ).toBeVisible();
  await expect(frame.getByRole("region", { name: "Warnings" })).toHaveCount(0);
  // decisions still work while paused
  await expect(frame.getByRole("button", { name: /^Approve/ })).toBeEnabled();
  await frame.getByRole("button", { name: "Resume" }).click();
  await expect.poll(acts).toHaveLength(2);
  await expect(frame.getByText(/^Paused since/)).toHaveCount(0);
  expect(errors).toEqual([]);
});

function hexToRgb(hex: string) {
  const n = parseInt(hex.slice(1), 16);
  return `rgb(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255})`;
}

/** Visible words on the page: the text audit's measure (the live-data scene at 1440). */
async function visibleWords(page: Page) {
  const text = await pageFrame(page).evaluate(() => document.body.innerText);
  return text.split(/\s+/).filter((w) => /[A-Za-z0-9]/.test(w)).length;
}

for (const link of [null, "6807"] as const) {
  test(`word count: busy scene at 1440, link ${link ?? "none"}`, async ({
    page,
  }) => {
    const { frame } = await open(page, {
      payload: "busy",
      link,
      theme: "dark",
      width: 1440,
      height: 844,
    });
    await expect(frame.getByText("Loading the full card…")).toHaveCount(0);
    const n = await visibleWords(page);
    console.log(`WORDS busy link=${link ?? "none"}: ${n}`);
  });
}

for (const width of [1440, 375])
  test(`warnings at ${width}: one banner line each, worst first, no dismiss, no bell`, async ({ page }) => {
    const { frame, errors } = await open(page, { payload: "warnings", link: null, theme: "dark", width });
    const banner = frame.getByRole("region", { name: "Warnings" });
    const lines = banner.getByRole("listitem");
    await expect(lines).toHaveCount(3);
    await expect(lines.nth(0)).toContainText("Orchestrator stopped");
    await expect(lines.nth(0).getByRole("button", { name: "Retry" })).toBeVisible();
    await expect(lines.nth(1)).toContainText("GitHub read failed for grace/gizmo");
    await expect(lines.nth(2)).toContainText("GitHub quota used up");
    // paused is the status, cards left out a quiet line under Done: neither is a warning
    await expect(banner).not.toContainText("Paused");
    await expect(banner).not.toContainText("left out");
    await expect(banner.getByRole("button", { name: /^Dismiss/ })).toHaveCount(0);
    await expect(frame.getByRole("button", { name: /notices?/i })).toHaveCount(0);
    // the toolbar keeps its buttons, in view
    const tools = frame.getByRole("toolbar", { name: "Desk controls" });
    for (const b of await tools.getByRole("button").all()) await expect(b).toBeInViewport();
    if (process.env.SCREENSHOTS) {
      mkdirSync(SHOTS, { recursive: true });
      await page.screenshot({ path: `${SHOTS}/warnings-dark-${width}.png` });
    }
    expect(errors).toEqual([]);
  });

test("375: a row's author and note share one truncated line inside the row", async ({ page }) => {
  const { frame, errors } = await open(page, { payload: "desk", link: null, theme: "dark", width: 375 });
  const list = frame.getByRole("navigation", { name: "Cards" });
  const row = list.locator(`button[data-key="${K("17")}"]`);
  await expect(row.locator("[data-author]")).toHaveText("grace");
  await expect(list.locator(`button[data-key="${K("m40")}"] [data-author]`)).toHaveCount(0);
  // a long note: the second line stays one line, cut at the row's edge
  for (const b of await list.locator("button[data-key]").all()) {
    const author = b.locator("[data-author]");
    if (!(await author.count())) continue;
    const line = author.locator("xpath=..");
    const [lb, rb] = [(await line.boundingBox())!, (await b.boundingBox())!];
    expect(lb.x + lb.width).toBeLessThanOrEqual(rb.x + rb.width + 0.5);
    expect(lb.height).toBeLessThan(20);
  }
  const f = pageFrame(page);
  expect(await f.evaluate(() => document.scrollingElement!.scrollWidth <= innerWidth)).toBe(true);
  expect(errors).toEqual([]);
});
