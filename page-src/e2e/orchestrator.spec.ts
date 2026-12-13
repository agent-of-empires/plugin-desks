// The orchestrator's terminal session, end to end: a prompt in its terminal, a session removed
// in aoe, a create aoe refuses (one retry, then stopped until the setting changes), and a
// restart while gh is slow (commands answer before the first GitHub read ends, and no second
// orchestrator starts). Runs last: it leaves the rig's orchestrator restarted.
import { expect, test, type FrameLocator } from "@playwright/test";
import { agent, deskCall, gh, openDesk, orchSessions, PLUGIN, rigSh, setSettings, shot, store } from "./rig";

test.describe.configure({ mode: "serial" });

/** The banner's "Orchestrator stopped" line, once it shows. */
async function stopped(frame: FrameLocator, timeout: number) {
  const line = frame.getByRole("region", { name: "Warnings" }).getByRole("listitem").filter({ hasText: "Orchestrator stopped" });
  await expect(line).toBeVisible({ timeout });
  return line;
}

const idle = (frame: FrameLocator) => frame.getByRole("button", { name: /^Desk status: Idle/ });

test.afterAll(async ({ browser }) => {
  agent({});
  gh({});
  const page = await browser.newPage();
  await openDesk(page);
  await setSettings(page, { orchestrator_dir: "" });
  await page.close();
});

test("a prompt in its terminal: the status says to open its session, and clears once answered", async ({ page }) => {
  test.setTimeout(120_000);
  const { frame } = await openDesk(page);
  await expect(idle(frame)).toBeVisible({ timeout: 60_000 });
  agent({ trust_prompt: true });
  await expect(frame.getByRole("button", { name: /^Desk status: Orchestrator waits, open its session/ })).toBeVisible({ timeout: 30_000 });
  await shot(page, "desktop-orchestrator-waits");
  agent({});
  await expect(idle(frame)).toBeVisible({ timeout: 30_000 });
});

test("removed in aoe: the desk starts another, with no failure", async ({ page }) => {
  test.setTimeout(120_000);
  const { frame } = await openDesk(page);
  const sid = store().orch.session!;
  const gen = store().orch.gen!;
  rigSh(`aoe remove ${sid} </dev/null`);
  await expect.poll(() => store().orch.session, { timeout: 60_000 }).not.toBe(sid);
  await expect.poll(() => store().orch.session, { timeout: 60_000 }).toBeTruthy();
  expect(store().orch.gen).toBe(gen + 1);
  expect(store().orch.fails ?? 0).toBe(0);
  expect(orchSessions().map((s) => s.id)).not.toContain(sid);
  await expect(idle(frame)).toBeVisible({ timeout: 60_000 });
});

test("a folder aoe add refuses: the reason, one retry, then stopped until the setting changes", async ({ page }) => {
  test.setTimeout(300_000);
  const { frame } = await openDesk(page);
  await expect(idle(frame)).toBeVisible({ timeout: 60_000 });
  const before = orchSessions().length;
  // the running session is replaced at its next quiet moment, and aoe refuses the new one
  await setSettings(page, { orchestrator_dir: "/nonexistent/review-desk-e2e" });
  const banner = await stopped(frame, 180_000);
  await expect(banner).toContainText("Orchestrator stopped: create_failed");
  await expect(frame.getByRole("button", { name: /^Desk status: Stopped/ })).toBeVisible();
  await shot(page, "desktop-orchestrator-blocked");
  expect(store().orch.session ?? null).toBeNull();
  // the rig ticks every few seconds: nothing more is tried while stopped
  await page.waitForTimeout(20_000);
  expect(store().orch.fails).toBe(2);
  // cleared: the block lifts and a session in the desk's folder starts
  await setSettings(page, { orchestrator_dir: "" });
  await expect(banner).toHaveCount(0, { timeout: 30_000 });
  await expect(idle(frame)).toBeVisible({ timeout: 90_000 });
  expect(orchSessions().length - before, "the replaced session went for removal, one new one started").toBe(1);
  await shot(page, "desktop-orchestrator-recovered");
});

test("a restart while gh is slow: commands answer before the first read ends, one orchestrator", async ({ page }) => {
  test.setTimeout(180_000);
  const sid = store().orch.session;
  gh({ latency_ms: { read: 4000 } });
  rigSh(`aoe plugin disable ${PLUGIN} </dev/null >/dev/null && aoe plugin enable ${PLUGIN} </dev/null >/dev/null`);
  // the slow first read takes well over 30 s: some answer comes while it runs, and soon
  const t0 = Date.now();
  let during = -1;
  while (Date.now() - t0 < 30_000 && during < 0) {
    try {
      const out = deskCall("desk.state", {});
      if (out.ok && (out.github as { reading: boolean }).reading) during = Date.now() - t0;
    } catch {
      /* the worker is not serving commands yet */
    }
    await page.waitForTimeout(500);
  }
  expect(during, "desk.state answered while the first read was still going").toBeGreaterThanOrEqual(0);
  expect(during).toBeLessThan(15_000);
  gh({});
  const { frame } = await openDesk(page);
  await expect(idle(frame)).toBeVisible({ timeout: 90_000 });
  expect(store().orch.session).toBe(sid);
});
