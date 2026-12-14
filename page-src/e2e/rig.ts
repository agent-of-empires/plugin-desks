// Helpers for the end-to-end specs: the rig's state files (scripts/e2e) and the real dashboard.
import { expect, type FrameLocator, type Page } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";

export const RIG = process.env.E2E_RIG || `${process.env.TMPDIR || "/tmp"}/bdesk-e2e`;
export const STATE = `${RIG}/state`;
export const PLUGIN = "dev.njbrake.desks";
export const REPO = "acme/widgets";
export const ART = "../e2e-artifacts";

const STORE = `${RIG}/home/.agent-of-empires/plugin-data/${PLUGIN}/build/desk.json`;

export type Write = { t: number; at: string; method: string; path: string; body: Record<string, unknown> | null };
export type Item = {
  key: string;
  stage?: string;
  state?: string;
  result?: string;
  session?: string | null;
  branch?: string;
  pr?: number;
  card?: { n: number; body?: string; buttons?: { label: string }[]; questions?: { header: string }[] } | null;
  answer?: Record<string, unknown> | null;
  feed?: { by: "you" | "orch"; text: string; card?: number }[];
  history?: { n: number; closed: string; answer?: { button?: string; text?: string }; reports?: { text: string }[] }[];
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
export function hostSessions(): { id: string; title: string }[] {
  return JSON.parse(rigSh("aoe list --json"));
}

export function store(): {
  items: Record<string, Item>;
  sessions: Record<string, { key?: string; role?: string }>;
  orch: { session?: string | null };
  listLayout?: { listWidth?: number; listCollapsed?: boolean };
  instructions?: string | null;
} {
  return JSON.parse(readFileSync(STORE, "utf8"));
}

/** A line typed to the orchestrator in its own session (aoe send), as the maintainer asks for new work. */
export function tellOrchestrator(text: string) {
  const sid = store().orch.session;
  expect(sid, "the orchestrator has a session").toBeTruthy();
  rigSh(`aoe send ${sid} '${text.replace(/'/g, "'\\''")}'`);
}

export function item(key: string): Item | undefined {
  try {
    return store().items[key];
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

/** Open a desk's own page (optionally on an item), signed in. */
export async function openDesk(page: Page, link?: string, desk: "build" | "review" = "build"): Promise<{ frame: FrameLocator; errors: string[] }> {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  const origin = await signIn(page);
  await page.goto(`${origin}/plugins/${PLUGIN}/${desk}${link ? `?link=${link}` : ""}`);
  const frame = page.frameLocator(`iframe[title="${desk === "build" ? "Build desk" : "Review desk"}"]`);
  await expect(frame.locator('nav[aria-label="Cards"], main').first()).toBeVisible({ timeout: 30_000 });
  return { frame, errors };
}

/** Wait for an item to match, reading the worker's store. */
export async function until(key: string, pred: (it: Item) => boolean, what: string, timeout = 120_000) {
  await expect.poll(() => {
    const it = item(key);
    return !!it && pred(it);
  }, { message: `${key}: ${what}`, timeout, intervals: [500, 1000, 2000] }).toBe(true);
  return item(key)!;
}

export async function shot(page: Page, name: string) {
  await page.screenshot({ path: `${ART}/screenshots/${name}.png` });
}
