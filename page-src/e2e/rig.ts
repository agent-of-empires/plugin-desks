// Helpers for the end-to-end specs: the rig's state files (scripts/e2e) and the real dashboard.
import { expect, type Frame, type FrameLocator, type Page } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { existsSync, readFileSync, writeFileSync } from "node:fs";

export const RIG = process.env.E2E_RIG || `${process.env.TMPDIR || "/tmp"}/rdesk-e2e`;
export const STATE = `${RIG}/state`;
export const PLUGIN = "dev.njbrake.review-desk";
export const REPO = "acme/widgets";
export const K = (s: string | number) => `${REPO}#${s}`;
/** The deep link for a card key: `/` and `#` written as `~`. */
export const L = (s: string | number) => `acme~widgets~${s}`;
export const ART = "../e2e-artifacts";

const STORE = `${RIG}/home/.agent-of-empires/plugin-data/${PLUGIN}/desk.json`;

export type Write = { t: number; at: string; method: string; path: string; body: Record<string, unknown> | null };
type Card = { key: string; state?: string; result?: string; body?: string; updatedAt?: string; head7?: string; qa?: unknown; back?: { kind?: string } };

/** Every GitHub write the fake gh recorded, oldest first. */
export function writes(): Write[] {
  const f = `${STATE}/gh-writes.jsonl`;
  if (!existsSync(f)) return [];
  return readFileSync(f, "utf8").split("\n").filter(Boolean).map((l) => JSON.parse(l));
}

/** Every GitHub read the fake gh answered: 200, or 304 for an ETag that still matches. */
export function reads(): { t: number; path: string; status: number }[] {
  const f = `${STATE}/gh-reads.jsonl`;
  if (!existsSync(f)) return [];
  return readFileSync(f, "utf8").split("\n").filter(Boolean).map((l) => JSON.parse(l));
}

/** Writes to one PR or issue number. */
export const writesFor = (n: number | string) =>
  writes().filter((w) => new RegExp(`/(pulls|issues)/${n}(/|$)`).test(w.path) || w.path.endsWith(`/pulls/${n}/merge`));

/** gh latency and armed failures, read by every fake gh call. */
export function gh(control: { latency_ms?: { read?: number; write?: number }; slow_match?: string; fail?: { method?: string; match: string; message?: string; times?: number }[] }) {
  writeFileSync(`${STATE}/gh-control.json`, JSON.stringify(control));
}

/** The fake orchestrator (scripts/e2e/fake_claude.py): delay_ms slows each message; trust_prompt
 *  shows Claude's folder-trust dialog until cleared; exit_on_message quits at the next message. */
export function agent(control: { delay_ms?: number; trust_prompt?: boolean; exit_on_message?: boolean; hold_decisions?: boolean }) {
  writeFileSync(`${STATE}/agent-control.json`, JSON.stringify(control));
}

/** The host's sessions, as `aoe list --json` in the rig's environment reports them. */
export function hostSessions(): { id: string; title: string; state: string }[] {
  const out = execFileSync("sh", ["-c", 'eval "$(sh ../scripts/e2e/rig.sh env)"; aoe list --json'], { encoding: "utf8" });
  return JSON.parse(out);
}

/** A shell line in the rig's environment, as the orchestrator runs aoe from its shell. */
export function rigSh(line: string): string {
  return execFileSync("sh", ["-c", `eval "$(sh ../scripts/e2e/rig.sh env)"; ${line}`], { encoding: "utf8" });
}

/** A desk command, as the orchestrator runs it: `aoe plugin call` in the rig's environment. */
export function deskCall(name: string, params: Record<string, unknown>): { ok: boolean; [k: string]: unknown } {
  const out = execFileSync("sh", ["-c", `eval "$(sh ../scripts/e2e/rig.sh env)"; aoe plugin call ${PLUGIN} ${name} --params "$1"`, "sh",
    JSON.stringify(params)], { encoding: "utf8" });
  return JSON.parse(out);
}

export const orchSessions = () => hostSessions().filter((s) => s.state !== "trashed" && /^Orchestrator( \d+)?$/.test(s.title));

type Orch = { session?: string | null; old?: string[]; status?: string; blocked?: unknown; fails?: number; gen?: number };

export function store(): {
  cards: Record<string, Card>;
  paused?: string | null;
  instructions?: string | null;
  orch: Orch;
  status?: { lastPass?: string | null };
} {
  return JSON.parse(readFileSync(STORE, "utf8"));
}

export const card = (key: string) => store().cards[key];

export function dashboardUrl() {
  return readFileSync(`${RIG}/url`, "utf8").trim();
}

/** Sign in through the dashboard's passphrase login, as a person does: only such a login
 *  makes a click's origin "dashboard". */
export async function signIn(page: Page) {
  const origin = new URL(dashboardUrl()).origin;
  if ((await page.context().cookies(origin)).length) return origin;
  await page.goto(`${origin}/login`);
  const box = page.locator('input[type="password"]');
  await box.fill(readFileSync(`${RIG}/passphrase`, "utf8").trim());
  // the dashboard stays on /login after signing in; the login call's answer is the signal
  const ok = page.waitForResponse((r) => r.url().endsWith("/api/login") && r.request().method() === "POST");
  await box.press("Enter");
  expect((await ok).status()).toBe(200);
  return origin;
}

/** Open the desk page (optionally on a card), signed in. */
export async function openDesk(page: Page, link?: string): Promise<{ frame: FrameLocator; errors: string[] }> {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  const origin = await signIn(page);
  await page.goto(`${origin}/plugins/${PLUGIN}/desk${link ? `?link=${link}` : ""}`);
  const frame = page.frameLocator('iframe[title="Review desk"]');
  await expect(frame.getByRole("heading", { name: "Review desk" })).toBeVisible({ timeout: 20_000 });
  // every list section open, saved for the rig's desk (as a click on each would): these scenes
  // follow a card's row from section to section, into sections that may not exist yet; the
  // default folds have their own scene in the harness
  const all = { need: false, wait: false, done: false };
  expect((await postAction(page, { folded: all }, "folds.set")).status).toBeLessThan(300);
  await expect(frame.locator('nav h2 button[aria-expanded="false"]')).toHaveCount(0, { timeout: 10_000 });
  return { frame, errors };
}

/** The desk page's own frame, for code that runs inside it. */
export async function deskFrame(page: Page): Promise<Frame> {
  await expect.poll(() => page.frames().some((f) => f.url().includes(`/api/plugins/${PLUGIN}/pages/`))).toBe(true);
  return page.frames().find((f) => f.url().includes(`/api/plugins/${PLUGIN}/pages/`))!;
}

/**
 * Click a button and time, inside the page, how long until the pressed button shows that it
 * is pending: it spins (aria-busy), or the next state replaced it. A button that only greys
 * out does not count: the maintainer cannot tell which press is on its way. Milliseconds.
 */
export async function clickAndTimePending(page: Page, name: string | RegExp, opts: { double?: boolean; taps?: number } = {}) {
  const f = await deskFrame(page);
  const src = typeof name === "string" ? { s: name } : { r: name.source, fl: name.flags };
  return f.evaluate(
    async ({ src, double, taps }) => {
      const match = (t: string) => ("s" in src ? t.trim() === src.s : new RegExp(src.r!, src.fl).test(t.trim()));
      // not the header row's hidden measuring copies; a button the row had no room for is under More
      const find = () =>
        [...document.querySelectorAll("button")].find(
          (b) => !b.closest("[data-measure], [inert]") && match(b.getAttribute("aria-label") || b.textContent || ""),
        );
      let btn = find();
      if (!btn) {
        const more = [...document.querySelectorAll("[data-actions] button")].find((b) => b.textContent?.trim() === "More");
        (more as HTMLButtonElement | undefined)?.click();
        await new Promise((r) => setTimeout(r, 50));
        btn = find();
      }
      if (!btn) throw new Error(`no button ${JSON.stringify(src)}`);
      const pending = () => !btn.isConnected || btn.getAttribute("aria-busy") === "true";
      if (pending() || btn.disabled) throw new Error("the button is pending or off before the click");
      const t0 = performance.now();
      let t1 = -1;
      const done = new Promise<number>((resolve) => {
        const check = () => {
          if (t1 < 0 && pending()) {
            t1 = performance.now() - t0;
            mo.disconnect();
            resolve(t1);
          }
        };
        const mo = new MutationObserver(check);
        mo.observe(document.body, { subtree: true, childList: true, attributes: true });
        setTimeout(() => resolve(t1 < 0 ? Infinity : t1), 3000);
      });
      const n = taps || (double ? 2 : 1);
      for (let i = 0; i < n; i++) btn.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true }));
      return done;
    },
    { src, double: !!opts.double, taps: opts.taps ?? 0 },
  );
}

/** Send a decide action straight to the dashboard API from the signed-in page, the way the
 *  page's bridge does, bypassing the page's own guard against a second click. */
/** The card's note box: on a desktop it opens under the header's buttons with Add a note. */
export async function noteBox(frame: FrameLocator, n: number | string) {
  const box = frame.getByRole("textbox", { name: `Note to the reviewer on #${n}` });
  if (!(await box.count())) await frame.getByRole("button", { name: "Add a note" }).click();
  return box;
}

export async function postAction(page: Page, params: Record<string, unknown>, method = "decide") {
  return page.evaluate(
    async ({ plugin, params, method }) => {
      const r = await fetch(`/api/plugins/${plugin}/action`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ method, params }),
      });
      return { status: r.status, body: await r.text() };
    },
    { plugin: PLUGIN, params, method },
  );
}

/** Save plugin settings as the dashboard's settings page does (PATCH /api/settings); aoe then
 *  sends the worker plugin.settings.changed. An empty string clears a value. */
export async function setSettings(page: Page, values: Record<string, unknown>) {
  const passphrase = readFileSync(`${RIG}/passphrase`, "utf8").trim();
  const r = await page.evaluate(
    async ({ plugin, values, passphrase }) => {
      // a settings write needs a fresh passphrase (elevation), as on the settings page
      const e = await fetch("/api/login/elevate", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ passphrase }),
      });
      if (!e.ok) return { status: e.status, body: await e.text() };
      const r = await fetch("/api/settings", {
        method: "PATCH",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ [`plugin:${plugin}`]: values }),
      });
      return { status: r.status, body: await r.text() };
    },
    { plugin: PLUGIN, values, passphrase },
  );
  expect(r.status, r.body).toBeLessThan(300);
}

export async function shot(page: Page, name: string) {
  await page.screenshot({ path: `${ART}/screenshots/${name}.png` });
}
