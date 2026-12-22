// The Review orchestrator's terminal session, end to end: a prompt in its terminal, the session
// removed in aoe, a create aoe refuses (one retry, then stopped until the setting changes), and
// a plugin restart (the same orchestrator, no second one, commands answered at once). Runs last:
// it restarts the orchestrators, and the model setting it changes is every desk's.
import { expect, test, type FrameLocator } from "@playwright/test";
import { deskCall, hostSessions, openDesk, PLUGIN, reviewAgent, rigSh, setSettings, shot, store } from "./rig";

test.describe.configure({ mode: "serial" });

const orch = () => store("review").orch;
/** The Review orchestrators aoe lists, not in its trash. */
const orchSessions = () => hostSessions().filter((s) => s.state !== "trashed" && /^Review orchestrator( \d+)?$/.test(s.title));
const idle = (frame: FrameLocator) => frame.getByRole("button", { name: /^Desk status: Idle/ });

/** The Review orchestrator's folder, away or back. */
const folder = (away: boolean) => {
  const at = `"$HOME/.agent-of-empires/plugin-data/${PLUGIN}/review/Review desk"`;
  rigSh(away ? `mv ${at} "$HOME/away"` : `[ ! -d "$HOME/away" ] || { rm -rf ${at}; mv "$HOME/away" ${at}; }`);
};

/** The banner's "Orchestrator stopped" line, once it shows. */
async function stopped(frame: FrameLocator, timeout: number) {
  const line = frame.getByRole("region", { name: "Warnings" }).getByRole("listitem").filter({ hasText: "Orchestrator stopped" });
  await expect(line).toBeVisible({ timeout });
  return line;
}

test.afterAll(async ({ browser }) => {
  reviewAgent({});
  folder(false);
  const page = await browser.newPage();
  await openDesk(page, undefined, "review");
  await setSettings(page, { orchestrator_model: "" });
  await page.close();
});

test("a prompt in its terminal: the status says to open its session, and clears once answered", async ({ page }) => {
  test.setTimeout(120_000);
  const { frame } = await openDesk(page, undefined, "review");
  await expect(idle(frame)).toBeVisible({ timeout: 60_000 });
  reviewAgent({ trust_prompt: true });
  await expect(frame.getByRole("button", { name: /^Desk status: Orchestrator waits, open its session/ })).toBeVisible({ timeout: 30_000 });
  await shot(page, "review-orchestrator-waits");
  reviewAgent({});
  await expect(idle(frame)).toBeVisible({ timeout: 30_000 });
});

test("removed in aoe: the desk starts another, with no failure", async ({ page }) => {
  test.setTimeout(120_000);
  const { frame } = await openDesk(page, undefined, "review");
  const sid = orch().session!;
  const gen = orch().gen!;
  rigSh(`aoe remove ${sid} </dev/null`);
  await expect.poll(() => orch().session, { timeout: 60_000 }).not.toBe(sid);
  await expect.poll(() => orch().session, { timeout: 60_000 }).toBeTruthy();
  expect(orch().gen).toBe(gen + 1);
  expect(orch().fails ?? 0).toBe(0);
  expect(orchSessions().map((s) => s.id)).not.toContain(sid);
  await expect(idle(frame)).toBeVisible({ timeout: 60_000 });
});

test("a folder that is gone, which aoe add refuses: the reason, one retry, then stopped until a setting changes", async ({ page }) => {
  test.setTimeout(300_000);
  const { frame } = await openDesk(page, undefined, "review");
  await expect(idle(frame)).toBeVisible({ timeout: 60_000 });
  const before = orchSessions().length;
  const replaced = orch().session!;
  // the running session is replaced at its next quiet moment, and aoe refuses the new one
  folder(true);
  await setSettings(page, { orchestrator_model: "opus" });
  const banner = await stopped(frame, 180_000);
  await expect(banner).toContainText("Orchestrator stopped: create_failed");
  await expect(frame.getByRole("button", { name: /^Desk status: Stopped/ })).toBeVisible();
  await shot(page, "review-orchestrator-blocked");
  expect(orch().session ?? null).toBeNull();
  // the rig ticks every few seconds: nothing more is tried while stopped
  await page.waitForTimeout(20_000);
  expect(orch().fails).toBe(2);
  // the folder is back and the setting cleared: the block lifts and a session in it starts
  folder(false);
  await setSettings(page, { orchestrator_model: "" });
  await expect(banner).toHaveCount(0, { timeout: 30_000 });
  await expect(idle(frame)).toBeVisible({ timeout: 90_000 });
  // the new orchestrator hears of the replaced session in a purge event, and removes it
  await expect.poll(() => orchSessions().map((s) => s.id), { timeout: 60_000 }).not.toContain(replaced);
  expect(orchSessions().map((s) => s.id)).toContain(orch().session);
  expect(orchSessions()).toHaveLength(before);
  await shot(page, "review-orchestrator-recovered");
});

test("a plugin restart: commands answer at once, and the same orchestrator carries on, no second one", async ({ page }) => {
  test.setTimeout(180_000);
  const sid = orch().session;
  const listed = orchSessions().map((s) => s.id).sort();
  rigSh(`aoe plugin disable ${PLUGIN} </dev/null >/dev/null && aoe plugin enable ${PLUGIN} </dev/null >/dev/null`);
  const t0 = Date.now();
  let answered = -1;
  while (Date.now() - t0 < 30_000 && answered < 0) {
    try {
      if (deskCall("review.state").ok) answered = Date.now() - t0;
    } catch {
      /* the worker is not serving commands yet */
    }
    if (answered < 0) await page.waitForTimeout(500);
  }
  expect(answered, "review.state answered after the restart").toBeGreaterThanOrEqual(0);
  expect(answered).toBeLessThan(15_000);
  const { frame } = await openDesk(page, undefined, "review");
  await expect(idle(frame)).toBeVisible({ timeout: 90_000 });
  expect(orch().session).toBe(sid);
  expect(orchSessions().map((s) => s.id).sort()).toEqual(listed);
});
