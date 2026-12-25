// A structured session's pending approval on its item's card: shown as buttons, sending one action
// through the worker; a destructive allow button asks for a confirm first.
import { expect, test } from "@playwright/test";
import { FULL, payloadFor } from "../harness/fixtures";
import { actions, loaded, open, SHOTS } from "./harness";

const approval = (over: Record<string, unknown>) => ({
  session: "sess-1",
  nonce: "n1",
  tool: "Bash",
  target: "ls",
  destructive: false,
  choice: false,
  at: "2026-12-25T21:00:00Z",
  buttons: [{ label: "Allow", decision: "allow" }, { label: "Deny", decision: "deny" }],
  ...over,
});

const withApprovals = (a: unknown) => {
  const full = structuredClone(FULL);
  (full.w3 as never as Record<string, unknown>).approvals = [a];
  return full;
};

test("an approval on the card sends one action when Allow is clicked", async ({ page }) => {
  const full = withApprovals(approval({ target: "rm -rf /tmp/build" }));
  const { frame, errors } = await open(page, { link: "w3", width: 1440, height: 900, data: { payload: payloadFor("desk"), full } });
  const main = await loaded(frame);
  const view = main.locator("[data-approvals]");
  await expect(view).toContainText("Bash: rm -rf /tmp/build");
  if (process.env.SCREENSHOTS) await page.screenshot({ path: `${SHOTS}/approvals-card.png` });
  await view.getByRole("button", { name: "Allow", exact: true }).click();
  await expect.poll(() => actions(page, "approval")).toEqual([{ key: "w3", session: "sess-1", nonce: "n1", decision: "allow" }]);
  expect(errors).toEqual([]);
});

test("a destructive Allow Always button does not send until confirmed", async ({ page }) => {
  const full = withApprovals(approval({ target: "rm -rf /important", destructive: true, buttons: [{ label: "Allow", decision: "allow" }, { label: "Allow Always", decision: "always", kind: "allow_always" }, { label: "Deny", decision: "deny" }] }));
  const { frame, errors } = await open(page, { link: "w3", width: 1440, height: 900, data: { payload: payloadFor("desk"), full } });
  const main = await loaded(frame);
  const view = main.locator("[data-approvals]");
  await expect(view).toContainText("Bash: rm -rf /important · destructive");
  if (process.env.SCREENSHOTS) await page.screenshot({ path: `${SHOTS}/approvals-destructive.png` });
  await view.getByRole("button", { name: "Allow Always", exact: true }).click();
  await expect(view.getByRole("button", { name: "Confirm", exact: true })).toBeVisible();
  expect(await actions(page, "approval")).toEqual([]);
  await view.getByRole("button", { name: "Cancel", exact: true }).click();
  await expect(view.getByRole("button", { name: "Confirm", exact: true })).toHaveCount(0);
  await view.getByRole("button", { name: "Allow", exact: true }).click();
  await expect(view.getByRole("button", { name: "Confirm", exact: true })).toBeVisible();
  expect(await actions(page, "approval")).toEqual([]);
  await view.getByRole("button", { name: "Confirm", exact: true }).click();
  await expect.poll(() => actions(page, "approval")).toEqual([{ key: "w3", session: "sess-1", nonce: "n1", decision: "allow" }]);
  expect(errors).toEqual([]);
});
