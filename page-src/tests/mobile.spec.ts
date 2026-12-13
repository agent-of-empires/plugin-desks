// The desk as an iOS PWA shows it: iPhone emulation (touch, mobile viewport, the device's
// scale and user agent) in Chromium, since Playwright's WebKit build needs Ubuntu 24.04
// libraries this arm64 box does not have. Each frame is the phone's viewport minus the
// dashboard's floating phone header (76px, aoe web App.tsx --phone-header-h).
import { readFileSync, mkdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { devices, expect, test, type Locator, type Page } from "@playwright/test";
import {
  FULL,
  FULL2,
  L,
  payloadFor,
  type PayloadName,
} from "../harness/fixtures";
import { keyOfLink } from "../src/model";
import type { Card, Payload } from "../src/types";

const here = (p: string) => fileURLToPath(new URL(p, import.meta.url));
const THEMES = JSON.parse(
  readFileSync(here("../harness/aoe-themes.json"), "utf8"),
);
const HOST = readFileSync(here("../harness/host.html"), "utf8");
const SHOTS = here("../../screenshots/mobile");
const PAGE_CSP =
  "sandbox allow-scripts allow-downloads; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:";
const HEADER = 76;

const PHONES = [
  {
    name: "se-375x667",
    width: 375,
    height: 667,
    device: "iPhone SE (3rd gen)",
  },
  { name: "390x844", width: 390, height: 844, device: "iPhone 15" },
  { name: "430x932", width: 430, height: 932, device: "iPhone 15 Pro Max" },
  {
    name: "landscape-844x390",
    width: 844,
    height: 390,
    device: "iPhone 15 landscape",
  },
] as const;

const emulate = (device: string) => {
  const d = devices[device] || devices["iPhone 15"];
  // keep Chromium: the device entries name WebKit as their browser
  const { defaultBrowserType: _browser, viewport: _viewport, ...rest } = d;
  void _browser;
  void _viewport;
  return rest;
};

const SCENES: {
  name: string;
  payload: PayloadName | "busy";
  link: string | null;
}[] = [
  { name: "home", payload: "desk", link: null },
  { name: "review", payload: "desk", link: L("17") },
  { name: "issue", payload: "desk", link: L("i52") },
  { name: "merge", payload: "desk", link: L("m40") },
  { name: "stale", payload: "desk", link: L("s33") },
  { name: "fork-ci", payload: "desk", link: L("ci") },
  { name: "two-repos", payload: "multi", link: "acme~gadgets~i52" },
  { name: "busy-pr", payload: "busy", link: L("6807") },
  { name: "instructions", payload: "desk", link: "instructions" },
  { name: "paused", payload: "paused", link: L("17") },
];

function busyHarness() {
  const payload = JSON.parse(
    readFileSync(here("../harness/fixtures-busy.json"), "utf8"),
  ) as Payload;
  const full: Record<string, Card> = Object.fromEntries(
    (payload.cards || []).map((c) => [c.key, c]),
  );
  if (payload.focus) full[payload.focus.key] = payload.focus;
  payload.focus = null;
  return { payload, full };
}

const INSTRUCTIONS = {
  text: "Repositories: watch acme/widgets.\n".repeat(40),
  default: "d",
  custom: true,
  max: 32768,
};

async function open(
  page: Page,
  o: {
    payload: PayloadName | "busy";
    link: string | null;
    theme: "dark" | "light";
  },
) {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  await page.route("http://desk.test/host.html", (r) =>
    r.fulfill({ contentType: "text/html", body: HOST }),
  );
  await page.route("http://desk.test/desk.html", (r) =>
    r.fulfill({
      contentType: "text/html",
      headers: { "content-security-policy": PAGE_CSP },
      body: readFileSync(here("../../page/desk.html"), "utf8"),
    }),
  );
  const data =
    o.payload === "busy"
      ? busyHarness()
      : {
          payload: payloadFor(o.payload),
          full: o.payload === "multi" ? FULL2 : FULL,
        };
  const h = {
    ...data,
    instructions: INSTRUCTIONS,
    theme: THEMES[o.theme],
    ctx: { pluginId: "dev.njbrake.review-desk", link: o.link, readOnly: false },
  };
  await page.addInitScript(
    (x) => ((window as unknown as { __HARNESS: unknown }).__HARNESS = x),
    h,
  );
  await page.goto("/host.html");
  const frame = page.frameLocator("#page");
  await expect(
    frame.getByRole("heading", { name: "Review desk" }),
  ).toBeVisible();
  return { frame, errors, full: data.full };
}

const pageFrame = (page: Page) =>
  page.frames().find((f) => f.url().includes("desk.html"))!;

/** Tap targets under 44px and inputs under 16px text, among what is shown. */
async function audit(page: Page) {
  return pageFrame(page).evaluate(() => {
    const small: string[] = [];
    const tiny: string[] = [];
    const shown = (e: Element) => {
      const r = e.getBoundingClientRect();
      if (!r.width || !r.height) return false;
      for (let x: Element | null = e; x; x = x.parentElement) {
        const cs = getComputedStyle(x);
        if (cs.display === "none" || cs.visibility === "hidden") return false;
        if (
          x.tagName === "DETAILS" &&
          !(x as HTMLDetailsElement).open &&
          x !== e &&
          !e.closest("summary")
        )
          return false;
      }
      return true;
    };
    const name = (e: Element) =>
      (e.getAttribute("aria-label") || e.textContent || e.tagName)
        .trim()
        .slice(0, 40);
    const targets = document.querySelectorAll(
      'button, [role="tab"], [role="radio"], summary, textarea, input:not([type="checkbox"]):not([type="radio"]):not([type="file"]), label:has(> input[type="checkbox"]), [tabindex="0"]',
    );
    for (const e of targets) {
      if (!shown(e)) continue;
      const r = e.getBoundingClientRect();
      if (Math.round(r.height) < 44 || Math.round(r.width) < 44)
        small.push(`${name(e)} ${Math.round(r.width)}x${Math.round(r.height)}`);
    }
    for (const e of document.querySelectorAll(
      "textarea, input:not([type=checkbox]):not([type=radio]):not([type=file])",
    )) {
      if (!shown(e)) continue;
      const fs = parseFloat(getComputedStyle(e).fontSize);
      if (fs < 16) tiny.push(`${name(e)} ${fs}px`);
    }
    return { small, tiny };
  });
}

/** Pairs of text lines in the card detail drawn over each other. Each line box is clipped by
 * its scroll and overflow ancestors first, so text a clamp or a scroll box hides is not counted. */
async function overlaps(page: Page) {
  return pageFrame(page).evaluate(() => {
    const root = document.querySelector('main[aria-label="Card"]');
    if (!root) return [];
    type Box = {
      l: number;
      t: number;
      r: number;
      b: number;
      who: string;
      node: Node;
    };
    const boxes: Box[] = [];
    const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    for (let n = walk.nextNode(); n; n = walk.nextNode()) {
      const text = (n.textContent || "").trim();
      if (!text) continue;
      const el = n.parentElement!;
      if (el.closest(".sr-only, [hidden], details:not([open]) > :not(summary)"))
        continue;
      const cs = getComputedStyle(el);
      if (cs.visibility === "hidden" || cs.opacity === "0") continue;
      const range = document.createRange();
      range.selectNodeContents(n);
      for (const rr of range.getClientRects()) {
        let r = { l: rr.left, t: rr.top, r: rr.right, b: rr.bottom };
        for (let x: Element | null = el; x && r; x = x.parentElement) {
          const o = getComputedStyle(x);
          if (o.display === "none") r = null!;
          else if (o.overflowX !== "visible" || o.overflowY !== "visible") {
            const c = x.getBoundingClientRect();
            r = {
              l: Math.max(r.l, c.left),
              t: Math.max(r.t, c.top),
              r: Math.min(r.r, c.right),
              b: Math.min(r.b, c.bottom),
            };
          }
          if (r && (r.r - r.l < 1 || r.b - r.t < 1)) r = null!;
        }
        if (r) boxes.push({ ...r, who: text.slice(0, 30), node: n });
      }
    }
    // range rects are each line's glyph box (ascent to descent), not its line box, so
    // lines next to each other never touch and any shared pixel is drawn twice
    const hits: string[] = [];
    for (let i = 0; i < boxes.length; i++)
      for (let j = i + 1; j < boxes.length; j++) {
        const a = boxes[i],
          b = boxes[j];
        if (a.node === b.node) continue;
        const w = Math.min(a.r, b.r) - Math.max(a.l, b.l);
        const h = Math.min(a.b, b.b) - Math.max(a.t, b.t);
        if (w > 1 && h > 1) hits.push(`"${a.who}" over "${b.who}"`);
      }
    return hits;
  });
}

/** Action buttons cut off: each one must lie whole inside the viewport. */
async function clippedActions(page: Page) {
  return pageFrame(page).evaluate(() =>
    [
      ...document.querySelectorAll(
        'main[aria-label="Card"] [data-actions] button',
      ),
    ]
      .filter((b) => (b as HTMLElement).offsetParent)
      .map((b) => ({
        n: (b.textContent || "").trim(),
        r: b.getBoundingClientRect(),
      }))
      .filter(
        ({ r }) =>
          r.left < 0 ||
          r.right > innerWidth + 0.5 ||
          r.top < 0 ||
          r.bottom > innerHeight + 0.5,
      )
      .map(({ n, r }) => `${n} ${Math.round(r.left)}..${Math.round(r.right)}`),
  );
}

async function noPageScroll(page: Page) {
  const m = await pageFrame(page).evaluate(() => ({
    h: document.scrollingElement!.scrollHeight,
    ih: innerHeight,
    w: document.scrollingElement!.scrollWidth,
    iw: innerWidth,
  }));
  expect(m.h, "page scroll height").toBeLessThanOrEqual(m.ih);
  expect(m.w, "page scroll width").toBeLessThanOrEqual(m.iw);
}

// dark only, on the smallest phone and a common one: the desk matrix covers light
for (const phone of [PHONES[0], PHONES[1]]) {
  test.describe(phone.name, () => {
    test.use({
      ...emulate(phone.device),
      viewport: { width: phone.width, height: phone.height - HEADER },
    });
    for (const scene of SCENES) {
      for (const theme of ["dark"] as const) {
        test(`${scene.name} ${theme}: one screen, 44px targets, 16px inputs`, async ({
          page,
        }) => {
          const { frame, errors } = await open(page, {
            payload: scene.payload,
            link: scene.link,
            theme,
          });
          if (scene.link && scene.link !== "instructions") {
            const main = frame.getByRole("main", { name: "Card" });
            await expect(main.locator("article")).toBeVisible();
            await expect(main.getByText("Loading the full card…")).toHaveCount(
              0,
            );
            const bar = main.locator("[data-actions]");
            await expect(bar.getByRole("button").first()).toBeInViewport();
            expect(
              await overlaps(page),
              "text drawn over text in the card",
            ).toEqual([]);
            expect(await clippedActions(page), "actions cut off").toEqual([]);
          }
          if (scene.link === "instructions") {
            await expect(
              frame.getByRole("article", { name: "Desk instructions" }),
            ).toBeVisible();
            await expect(
              frame.getByRole("button", {
                name: "Change with the orchestrator",
              }),
            ).toBeInViewport();
          }
          await noPageScroll(page);
          const a = await audit(page);
          expect(a.small, "tap targets under 44px").toEqual([]);
          expect(a.tiny, "inputs under 16px").toEqual([]);
          if (process.env.SCREENSHOTS) {
            mkdirSync(SHOTS, { recursive: true });
            await page.screenshot({
              path: `${SHOTS}/${scene.name}-${theme}-${phone.name}.png`,
            });
          }
          expect(errors).toEqual([]);
        });
      }
    }
  });
}

// The home pane is the way in on a phone: its card rows deep-link straight into the card's
// phone view, with a back button to the list; ?link=instructions opens the instructions.
for (const phone of PHONES.slice(0, 2)) {
  test.describe(`deep links ${phone.name}`, () => {
    test.use({
      ...emulate(phone.device),
      viewport: { width: phone.width, height: phone.height - HEADER },
    });
    test("a card link opens its phone view; back goes to the list", async ({
      page,
    }) => {
      const link = L("i52");
      const { frame, errors, full } = await open(page, {
        payload: "desk",
        link,
        theme: "dark",
      });
      const main = frame.getByRole("main", { name: "Card" });
      await expect(main.locator("article")).toContainText(
        String(full[keyOfLink(link)].title),
      );
      await expect(
        frame.getByRole("navigation", { name: "Cards" }),
      ).toBeHidden();
      const back = main.getByRole("button", { name: "Back to the cards" });
      await expect(back).toBeInViewport();
      const b = (await back.boundingBox())!;
      expect(b.height).toBeGreaterThanOrEqual(44);
      await back.click();
      await expect(
        frame.getByRole("navigation", { name: "Cards" }),
      ).toBeVisible();
      await expect(main).toBeHidden();
      expect(errors).toEqual([]);
    });
    test("a link from before keys named the repo still opens the card", async ({
      page,
    }) => {
      const { frame } = await open(page, {
        payload: "desk",
        link: "m40",
        theme: "light",
      });
      await expect(
        frame.getByRole("main", { name: "Card" }).locator("article"),
      ).toHaveAttribute("aria-label", "Merge #40");
    });
    test("?link=instructions opens the instructions", async ({ page }) => {
      const { frame } = await open(page, {
        payload: "desk",
        link: "instructions",
        theme: "dark",
      });
      await expect(
        frame.getByRole("article", { name: "Desk instructions" }),
      ).toBeVisible();
      await expect(
        frame.getByRole("button", { name: "Change with the orchestrator" }),
      ).toBeInViewport();
    });
  });
}

/** Click the button and report, in the same task, which card's note sheet field has focus. */
const focusedInClick = (button: Locator) =>
  button.evaluate((b) => {
    (b as HTMLElement).click();
    const a = document.activeElement;
    return a instanceof HTMLTextAreaElement ? (a.dataset.noteSheetField || "").replace(/^.*(#\w+)$/, "$1") : null;
  });

// The desk is a sandboxed frame: an on-screen keyboard resizes aoe's window, which the frame
// cannot see. So a phone types its note in a sheet pinned to the top of the frame, its buttons
// above the text and nothing in the bottom half, where a keyboard of any height would cover it.
for (const phone of [PHONES[0], PHONES[1]])
  test.describe(`note sheet ${phone.name}`, () => {
    test.use({
      ...emulate(phone.device),
      viewport: { width: phone.width, height: phone.height - HEADER },
    });
    test("Add a note opens it at the top, focused; Done and Cancel keep the text", async ({ page }) => {
      const { frame, errors } = await open(page, { payload: "desk", link: L("17"), theme: "dark" });
      const H = phone.height - HEADER;
      const main = frame.getByRole("main", { name: "Card" });
      await expect(main.getByText("Loading the full card…")).toHaveCount(0);
      // focused inside the click itself (iOS raises its keyboard only then), not after a render
      expect(await focusedInClick(main.getByRole("button", { name: "Add a note" }))).toBe("#17");
      const sheet = frame.getByRole("dialog", { name: "Note to the reviewer · #17" });
      const note = sheet.getByRole("textbox", { name: "Note to the reviewer on #17" });
      await expect(note).toBeFocused();
      const sb = (await sheet.boundingBox())!;
      expect(sb.y).toBeLessThanOrEqual(1); // pinned to the top
      const nb = (await note.boundingBox())!;
      expect(nb.y + nb.height, "the field ends in the top half").toBeLessThanOrEqual(H / 2);
      expect(nb.height).toBeGreaterThanOrEqual(150); // six lines at least
      for (const name of ["Cancel", "Send back", "Done"]) {
        const bb = (await sheet.getByRole("button", { name, exact: true }).boundingBox())!;
        expect(bb.y + bb.height, `${name} above the text`).toBeLessThanOrEqual(nb.y);
      }
      // many lines scroll inside the field; the sheet does not grow
      for (let i = 1; i <= 12; i++) await note.pressSequentially(`line ${i}\n`);
      expect((await note.boundingBox())!.height).toBeCloseTo(nb.height, 0);
      expect((await sheet.boundingBox())!.height).toBeCloseTo(sb.height, 0);
      if (process.env.SCREENSHOTS) {
        mkdirSync(SHOTS, { recursive: true });
        await page.screenshot({ path: `${SHOTS}/note-sheet-${phone.width}.png` });
      }
      await note.fill("Check the retry path.");
      await sheet.getByRole("button", { name: "Done" }).click();
      await expect(sheet).toHaveCount(0);
      await expect(main.locator("[data-note-text]")).toHaveText("Check the retry path.");
      // the keyboard goes with the sheet: its (still mounted) field lets go of the focus
      expect(await frame.locator("textarea[data-note-sheet-field]").evaluate((t) => t === document.activeElement)).toBe(false);
      // Edit note: the same text; Cancel keeps what was typed
      expect(await focusedInClick(main.getByRole("button", { name: "Edit note" }))).toBe("#17");
      await expect(note).toHaveValue("Check the retry path.");
      await note.press("End");
      await note.pressSequentially(" And the timeout.");
      await sheet.getByRole("button", { name: "Cancel" }).click();
      await expect(main.locator("[data-note-text]")).toHaveText("Check the retry path. And the timeout.");
      // Escape and the backdrop close it too, keeping the text
      await main.getByRole("button", { name: "Edit note" }).click();
      await note.press("Escape");
      await expect(sheet).toHaveCount(0);
      await main.getByRole("button", { name: "Edit note" }).click();
      await frame.locator("[data-note-sheet] > div[aria-hidden]").click({ position: { x: 10, y: H - 10 } });
      await expect(sheet).toHaveCount(0);
      await expect(main.locator("[data-note-text]")).toHaveText("Check the retry path. And the timeout.");
      await expect(main.getByRole("textbox")).toHaveCount(0); // no inline note on a phone
      expect(errors).toEqual([]);
    });

    test("Send back with no note opens the sheet; its Send back sends the note", async ({ page }) => {
      const { frame, errors } = await open(page, { payload: "desk", link: L("17"), theme: "light" });
      const main = frame.getByRole("main", { name: "Card" });
      await expect(main.getByText("Loading the full card…")).toHaveCount(0);
      const bar = main.locator("[data-actions]");
      await bar.getByRole("button", { name: "More" }).click();
      expect(
        await focusedInClick(frame.getByRole("dialog", { name: "More actions" }).getByRole("button", { name: "Send back with note" })),
      ).toBe("#17");
      const sheet = frame.getByRole("dialog", { name: "Note to the reviewer · #17" });
      const note = sheet.getByRole("textbox");
      // the More sheet closing does not take the focus back to More
      await expect(frame.getByRole("dialog", { name: "More actions" })).toHaveCount(0);
      await expect(note).toBeFocused();
      const send = sheet.getByRole("button", { name: "Send back", exact: true });
      await expect(send).toBeDisabled();
      await note.fill("Why the new flag?");
      await send.click();
      await expect(sheet).toHaveCount(0);
      const acts = () =>
        page.evaluate(() => (window as unknown as { __actions: { method?: string; params?: Record<string, unknown> }[] }).__actions
          .filter((a) => a.method === "decide"));
      await expect.poll(acts).toEqual([
        expect.objectContaining({ params: expect.objectContaining({ action: "send_back", reason: "Why the new flag?" }) }),
      ]);
      expect(errors).toEqual([]);
    });
  });

// On a phone the bar holds the first action and More; More opens a sheet with the rest.
for (const phone of [PHONES[0], PHONES[1], PHONES[3]]) {
  test.describe(`more sheet ${phone.name}`, () => {
    test.use({
      ...emulate(phone.device),
      viewport: { width: phone.width, height: phone.height - HEADER },
    });
    for (const theme of ["dark", "light"] as const)
      test(`the rest of the actions, whole and 44px (${theme})`, async ({
        page,
      }) => {
        const { frame, errors } = await open(page, {
          payload: "busy",
          link: L("6807"),
          theme,
        });
        const main = frame.getByRole("main", { name: "Card" });
        await expect(main.getByText("Loading the full card…")).toHaveCount(0);
        const bar = main.locator("[data-actions]");
        await expect(bar.getByRole("button")).toHaveText([/^Approve/, /More/]);
        await bar.getByRole("button", { name: "More" }).click();
        const sheet = frame.getByRole("dialog", { name: "More actions" });
        await expect(
          sheet.getByRole("button", { name: "Set aside" }),
        ).toBeInViewport({ ratio: 1 });
        for (const b of await sheet.getByRole("button").all()) {
          const r = (await b.boundingBox())!;
          expect(r.height).toBeGreaterThanOrEqual(44);
          expect(r.x).toBeGreaterThanOrEqual(0);
          expect(r.x + r.width).toBeLessThanOrEqual(phone.width);
        }
        const a = await audit(page);
        expect(a.small, "tap targets under 44px").toEqual([]);
        if (process.env.SCREENSHOTS)
          await page.screenshot({
            path: `${SHOTS}/more-sheet-${theme}-${phone.name}.png`,
          });
        await sheet.getByRole("button", { name: "Cancel" }).click();
        await expect(sheet).toBeHidden();
        await expect(bar.getByRole("button", { name: "More" })).toBeFocused();
        expect(errors).toEqual([]);
      });
  });
}

// The status button carries the generation and last read in its tooltip and, on touch, behind a tap.
test.describe("status button 375x667", () => {
  test.use({
    ...emulate("iPhone SE (3rd gen)"),
    viewport: { width: 375, height: 667 - HEADER },
  });
  test("a tap shows the generation and the last GitHub read", async ({
    page,
  }) => {
    const { frame } = await open(page, {
      payload: "desk",
      link: null,
      theme: "dark",
    });
    const bar = frame.getByRole("region", { name: "Orchestrator" });
    await expect(bar.getByText(/Six need you/)).toHaveCount(0);
    const chip = bar.getByRole("button", { name: /^Desk status: .*Details$/ });
    expect((await chip.boundingBox())!.height).toBeGreaterThanOrEqual(44);
    await chip.tap();
    await expect(
      frame
        .getByRole("dialog", { name: "Desk status" })
        .getByText(/Session \d+, started .*GitHub read/),
    ).toBeVisible();
    await noPageScroll(page);
  });
});
