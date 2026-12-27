// End to end on a real aoe with no project registered: the desk says so, takes a folder on its page, and its orchestrator starts.
import { expect, test } from "@playwright/test";
import { hostSessions, openDesk, RIG, rigSh, shot, store } from "./rig";

test("no project: a folder that is not there is refused, a chosen one is registered with aoe and the desk is set up", async ({ page }) => {
  test.skip(!!process.env.E2E_REUSE, "the rig that is up has its project");
  const projects = () => JSON.parse(rigSh("aoe project list --json"));
  const { frame } = await openDesk(page);
  const card = frame.locator('[data-setup="failed"]');
  await expect(card).toContainText("The desk has no project to start sessions in.");
  const choose = async (path: string) => {
    await card.getByRole("textbox", { name: "Folder of a project" }).fill(path);
    await card.getByRole("button", { name: "Use this folder" }).click();
  };
  await choose(`${RIG}/projects/nosuch`);
  await expect(card).toContainText(`There is no folder ${RIG}/projects/nosuch on the machine aoe runs on.`);
  expect([projects(), hostSessions()]).toEqual([[], []]);
  await shot(page, "project-0-none");
  await choose(`${RIG}/projects/widgets`);
  await expect.poll(projects).toEqual([{ name: "widgets", path: expect.stringMatching(/\/projects\/widgets$/), scope: "global" }]);
  await expect.poll(() => hostSessions().map((s) => s.title), { timeout: 60_000 }).toContain("Build orchestrator");
  await expect.poll(() => !!store().instructions, { timeout: 120_000 }).toBe(true); // the fake orchestrator set the desk up
  await expect(card).toHaveCount(0);
});
