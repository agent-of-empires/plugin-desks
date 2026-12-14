// Fresh orchestrator, in the desk status details: a confirm step, then the page shows the
// handover and the start; a refusal says why. At desktop and phone widths.
import { expect, test } from "@playwright/test";
import { deskPayload, FULL } from "../harness/fixtures";
import { actions, open } from "./harness";

const SIZES = [
  { name: "desktop", width: 1440, height: 900 },
  { name: "phone", width: 390, height: 844 },
];

for (const size of SIZES) {
  test(`${size.name}: Fresh orchestrator asks first, then the status says it is handing over`, async ({ page }) => {
    const { frame } = await open(page, { width: size.width, height: size.height });
    await frame.getByRole("button", { name: /Desk status: Idle/ }).click();
    const dlg = frame.getByRole("dialog", { name: "Desk status" });
    await dlg.getByRole("button", { name: "Fresh orchestrator" }).click();
    await expect(dlg).toContainText("Start a fresh orchestrator?");
    await dlg.getByRole("button", { name: "Cancel" }).click();
    expect(await actions(page, "orch.fresh")).toEqual([]);
    await dlg.getByRole("button", { name: "Fresh orchestrator" }).click();
    await dlg.getByRole("button", { name: "Start fresh" }).click();
    await expect.poll(() => actions(page, "orch.fresh")).toEqual([{}]);
    await expect(dlg.getByRole("status")).toContainText("Handing over: the orchestrator finishes its step");
    await expect(frame.getByRole("button", { name: /Desk status: Handing over, to a fresh orchestrator/ })).toBeVisible();
    await expect(dlg.getByRole("button", { name: "Fresh orchestrator" })).toHaveCount(0);
    const box = await dlg.boundingBox();
    expect(box!.x + box!.width).toBeLessThanOrEqual(size.width);
  });
}

test("a starting fresh orchestrator shows as Starting", async ({ page }) => {
  const p = deskPayload();
  p.orch = { status: "starting", session: null, gen: 2, fresh: { state: "starting", at: "2026-12-10T14:00:00Z" } };
  const { frame } = await open(page, { data: { payload: p, full: FULL } });
  await frame.getByRole("button", { name: /Desk status: Starting, a fresh orchestrator/ }).click();
  await expect(frame.getByRole("dialog", { name: "Desk status" }).getByRole("status")).toContainText(
    "Starting a fresh orchestrator with the full brief.",
  );
});

test("a refusal says why, and a paused desk offers no Fresh orchestrator", async ({ page }) => {
  const { frame } = await open(page, { extra: { freshRefused: "A fresh orchestrator is on its way already." } });
  await frame.getByRole("button", { name: /Desk status/ }).click();
  const dlg = frame.getByRole("dialog", { name: "Desk status" });
  await dlg.getByRole("button", { name: "Fresh orchestrator" }).click();
  await dlg.getByRole("button", { name: "Start fresh" }).click();
  await expect(dlg).toContainText("A fresh orchestrator is on its way already.");
  const paused = await open(page, { payload: "paused" });
  await paused.frame.getByRole("button", { name: /Desk status: Paused/ }).click();
  await expect(paused.frame.getByRole("dialog", { name: "Desk status" }).getByRole("button", { name: "Fresh orchestrator" })).toBeDisabled();
});

test("read-only: Fresh orchestrator is disabled", async ({ page }) => {
  const { frame } = await open(page, { readOnly: true });
  await frame.getByRole("button", { name: /Desk status/ }).click();
  await expect(frame.getByRole("dialog", { name: "Desk status" }).getByRole("button", { name: "Fresh orchestrator" })).toBeDisabled();
});
