// End to end on a real aoe: a link in a card opens in a new tab on the first click, and the desk stays open.
import { expect, test } from "@playwright/test";
import { deskCall, openDesk, shot, toCards } from "./rig";

test("a row says what its item waits for, over its note", async ({ page }) => {
  const put = (title: string, more: Record<string, unknown>) =>
    deskCall("build.item.put", { title, repo: "acme/widgets", about: "A row's status line.", ...more });
  const since = new Date(Date.now() - 30 * 3600_000).toISOString().replace(/\.\d+Z$/, "Z");
  expect(put("Cache the plugin index", { stage: "building", note: "Plan ready", waits: { for: "dana's review", on: "people", since } }).ok).toBe(true);
  expect(put("Branch in the sidebar", { stage: "building", note: "Plan ready" }).ok).toBe(true);
  expect(put("Faster picker", { stage: "building" }).ok).toBe(true);
  const { frame, errors } = await openDesk(page);
  const list = await toCards(frame);
  await expect(list).toContainText("Waits for dana's review · 30h");
  await expect(list).toContainText("Plan ready");
  await shot(page, "status-rows");
  expect(errors).toEqual([]);
});

test("a link in a card opens in a new tab", async ({ page, context }) => {
  await context.route("https://example.com/**", (r) => r.fulfill({ contentType: "text/html", body: "<h1>The fix</h1>" }));
  const body = "Read [the fix](https://example.com/fix), or [github.com/acme/widgets](https://example.com/other).";
  const put = deskCall("build.card.put", { title: "Links", repo: "acme/widgets", about: "A card with links.", body });
  expect(put.ok).toBe(true);
  const { frame, errors } = await openDesk(page, put.key as string);
  const link = frame.getByRole("link", { name: "the fix" });
  for (const how of [() => link.click(), () => link.click({ button: "middle" }), () => link.press("Enter")]) {
    const tab = context.waitForEvent("page");
    await how();
    const opened = await tab;
    await expect(opened).toHaveURL("https://example.com/fix");
    expect(await opened.evaluate(() => window.opener)).toBeNull();
    await opened.close();
  }
  await expect(frame.getByText("github.com/acme/widgets (example.com)")).toBeVisible();
  await shot(page, "links");
  expect(errors).toEqual([]);
});
