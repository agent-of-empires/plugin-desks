// Helpers for the end-to-end specs: the rig's state files (scripts/e2e) and the real dashboard.
import { expect, type Frame, type FrameLocator, type Page } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { existsSync, readFileSync, writeFileSync } from "node:fs";

export const RIG = process.env.E2E_RIG || `${process.env.TMPDIR || "/tmp"}/bdesk-e2e`;
export const STATE = `${RIG}/state`;
export const PLUGIN = "agent-of-empires.desks";
export const REPO = "acme/widgets";
export const ART = "../e2e-artifacts";

export type DeskId = "build" | "review";
const STORE = (desk: DeskId) => `${RIG}/home/.agent-of-empires/plugin-data/${PLUGIN}/${desk}/desk.json`;

/** The desk's definition.json, as the worker wrote it. */
export const definition = (desk: DeskId) => JSON.parse(readFileSync(STORE(desk).replace(/desk\.json$/, "definition.json"), "utf8"));

export type Write = { t: number; at: string; method: string; path: string; body: Record<string, unknown> | null };
export type Item = {
  key: string;
  title?: string;
  about?: string;
  num?: number;
  issue?: number;
  stage?: string;
  state?: string;
  result?: string;
  session?: string | null;
  branch?: string;
  pr?: number;
  card?: { n: number; body?: string; buttons?: { label: string }[]; questions?: { header: string }[] } | null;
  answer?: Record<string, unknown> | null;
  feed?: { by: "you" | "orch"; text: string; card?: number; ask?: boolean; answered?: number }[];
  history?: { n: number; closed: string; session?: string; answer?: { button?: string; text?: string }; reports?: { text: string }[] }[];
};

/** Every GitHub write the fake gh recorded, oldest first. */
export function writes(): Write[] {
  const f = `${STATE}/gh-writes.jsonl`;
  if (!existsSync(f)) return [];
  return readFileSync(f, "utf8").split("\n").filter(Boolean).map((l) => JSON.parse(l));
}

/** A shell line in the rig's environment, as the orchestrator runs aoe from its shell. */
export function rigSh(line: string): string {
  return execFileSync("sh", ["-c", `eval "$(sh ../scripts/e2e/rig.sh env)"; ${line}`], { encoding: "utf8" });
}

/** The host's sessions, as `aoe list --json` in the rig's environment reports them. */
export function hostSessions(): { id: string; title: string; state?: string }[] {
  return JSON.parse(rigSh("aoe list --json"));
}

/** Every GitHub write to one PR or issue number. */
export const writesFor = (n: number | string) =>
  writes().filter((w) => new RegExp(`/(pulls|issues)/${n}(/|$)`).test(w.path));

/** The reviews posted on a PR. */
export const reviewsOf = (n: number) => writesFor(n).filter((w) => w.method === "POST" && w.path.endsWith(`/pulls/${n}/reviews`));

export type Orch = { session?: string | null; status?: string; gen?: number; fails?: number };

export function store(desk: DeskId = "build"): {
  items: Record<string, Item>;
  sessions: Record<string, { key?: string; role?: string }>;
  trashed?: Record<string, unknown>;
  orch: Orch;
  paused?: string | null;
  listLayout?: { listWidth?: number };
  instructions?: string | null;
} {
  return JSON.parse(readFileSync(STORE(desk), "utf8"));
}

/** A desk command, as the orchestrator runs it: `aoe plugin call` in the rig's environment. */
export function deskCall(name: string, params: Record<string, unknown> = {}): { ok: boolean; [k: string]: unknown } {
  return JSON.parse(execFileSync("sh", ["-c", `eval "$(sh ../scripts/e2e/rig.sh env)"; aoe plugin call ${PLUGIN} ${name} --params "$1"`, "sh",
    JSON.stringify(params)], { encoding: "utf8" }));
}

/** The fake Review orchestrator (scripts/e2e/fake_review.py): hold reads no events, so an answer
 *  stays Undo-able; trust_prompt shows Claude's folder-trust dialog until cleared. */
export function reviewAgent(control: { hold?: boolean; trust_prompt?: boolean }) {
  writeFileSync(`${STATE}/review-control.json`, JSON.stringify(control));
}

/** A line typed to the orchestrator in its own session (aoe send), as the maintainer asks for new work. */
export function tellOrchestrator(text: string, desk: DeskId = "build") {
  const sid = store(desk).orch.session;
  expect(sid, "the orchestrator has a session").toBeTruthy();
  rigSh(`aoe send ${sid} '${text.replace(/'/g, "'\\''")}'`);
}

/** The desk's state names this card as the one the maintainer means (undefined: none). */
export async function viewing(key: string | undefined, desk: DeskId = "build") {
  await expect.poll(() => deskCall(`${desk}.state`).viewing, { timeout: 15_000 }).toBe(key);
}

export function item(key: string, desk: DeskId = "build"): Item | undefined {
  try {
    return store(desk).items[key];
  } catch {
    return undefined; // the worker has not written its store yet
  }
}

/** A session's aoe artifact folder: its brief, its result files and the answers it is sent. */
export const artifacts = (sid: string) => `${RIG}/home/.config/agent-of-empires/artifacts/${sid}`;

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

/** Open the Desks page on a desk (optionally on an item of it), signed in. */
export async function openDesk(page: Page, link?: string, desk: "build" | "review" = "build"): Promise<{ frame: FrameLocator; errors: string[] }> {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  const origin = await signIn(page);
  await page.goto(`${origin}/plugins/${PLUGIN}/desks?link=${desk}${link ? `.${link}` : ""}`);
  const frame = page.frameLocator('iframe[title="Desks"]');
  // the list or the card: on a phone a deep link shows the card alone
  await expect(frame.getByRole("heading", { name: desk === "build" ? "Build desk" : "Review desk", level: 1 })).toBeAttached({ timeout: 30_000 });
  await expect(frame.locator('nav[aria-label="Cards"], main').filter({ visible: true }).first()).toBeVisible({ timeout: 30_000 });
  return { frame, errors };
}

/** The desks' tabs, which aoe draws in its own header. */
export const deskTabs = (frame: FrameLocator) => frame.owner().page().getByRole("tablist", { name: "Desks" });

/** A desk's cards, by its tab: with nothing left to answer the page is on All. Beside a session the list is a line. */
export async function toCards(frame: FrameLocator, desk: "build" | "review" = "build") {
  const tab = deskTabs(frame).getByRole("tab", { name: desk === "build" ? /^Build desk/ : /^Review desk/ });
  await tab.click();
  await expect(tab).toHaveAttribute("aria-selected", "true");
  const line = frame.locator("[data-list-line]");
  if (await line.count()) await line.getByRole("button", { name: "All cards" }).click();
  return frame.getByRole("navigation", { name: "Cards" });
}

/** Wait for an item to match, reading the worker's store. */
export async function until(key: string, pred: (it: Item) => boolean, what: string, timeout = 120_000, desk: DeskId = "build") {
  await expect.poll(() => {
    const it = item(key, desk);
    return !!it && pred(it);
  }, { message: `${key}: ${what}`, timeout, intervals: [500, 1000, 2000] }).toBe(true);
  return item(key, desk)!;
}

/** The Review desk's item for a PR (or an issue) number. */
export function reviewItem(n: number): Item | undefined {
  try {
    return Object.values(store("review").items).find((it) => it.pr === n || it.issue === n || it.num === n);
  } catch {
    return undefined;
  }
}

/** The desk page's own frame, for code that runs inside it. */
export async function deskFrame(page: Page): Promise<Frame> {
  const own = (f: Frame) => f.url().includes(`/api/plugins/${PLUGIN}/pages/`);
  await expect.poll(() => page.frames().some(own)).toBe(true);
  return page.frames().find(own)!;
}

/** Writes a reply to the open card: in its box, which its button opens, or on a phone in the text sheet. */
export async function writeReply(frame: FrameLocator, text: string) {
  const box = frame.locator("textarea[data-reply]");
  if (!(await box.count())) await frame.locator("[data-write]").click();
  const sheet = frame.locator("[data-sheet]").getByRole("dialog");
  await expect(sheet.or(box)).toBeVisible();
  if (!(await sheet.count())) return box.fill(text);
  await sheet.getByRole("textbox").fill(text);
  await sheet.getByRole("button", { name: "Done" }).click();
  await expect(box).toHaveValue(text);
}

/**
 * Click a button of the open card and time, inside the page, how long until the pressed button
 * shows that it is pending: it spins (aria-busy), or the next state replaced it. A button that
 * only greys out does not count: the maintainer cannot tell which press is on its way.
 * Milliseconds. Waits first for a card that just changed to arm its buttons.
 */
export async function clickAndTimePending(page: Page, name: string, opts: { double?: boolean; taps?: number } = {}) {
  const f = await deskFrame(page);
  return f.evaluate(
    async ({ name, n }) => {
      const find = () =>
        [...document.querySelectorAll("[data-actions] button")].find(
          (b) => (b.getAttribute("aria-label") || b.textContent || "").trim() === name,
        ) as HTMLButtonElement | undefined;
      const pending = (b: HTMLButtonElement) => !b.isConnected || b.getAttribute("aria-busy") === "true";
      const until = Date.now() + 5000;
      let btn = find();
      while ((!btn || pending(btn) || btn.disabled) && Date.now() < until) {
        await new Promise((r) => setTimeout(r, 50));
        btn = find();
      }
      if (!btn) throw new Error(`no button ${name}`);
      if (pending(btn) || btn.disabled) throw new Error(`${name} is pending or off before the click`);
      const b = btn;
      const t0 = performance.now();
      const done = new Promise<number>((resolve) => {
        const mo = new MutationObserver(() => {
          if (pending(b)) {
            mo.disconnect();
            resolve(performance.now() - t0);
          }
        });
        mo.observe(document.body, { subtree: true, childList: true, attributes: true });
        setTimeout(() => resolve(Infinity), 3000);
      });
      for (let i = 0; i < n; i++) b.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true }));
      return done;
    },
    { name, n: opts.taps || (opts.double ? 2 : 1) },
  );
}

/** A page action sent straight to the dashboard API from the signed-in page, the way the page's
 *  bridge does, past the page's own guard against a second click. */
export async function postAction(page: Page, method: string, params: Record<string, unknown>) {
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

/** Save plugin settings as the dashboard's settings page does (PATCH /api/settings, after a
 *  fresh passphrase); aoe then sends the worker plugin.settings.changed. "" clears a value. */
export async function setSettings(page: Page, values: Record<string, unknown>) {
  const passphrase = readFileSync(`${RIG}/passphrase`, "utf8").trim();
  const r = await page.evaluate(
    async ({ plugin, values, passphrase }) => {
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
