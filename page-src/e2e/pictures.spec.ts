// End to end on a real aoe: a card's pictures come sharp through the dashboard's own state in two windows at once,
// open full size, and closing the viewer leaves the desk as it was (aoe closes a page whose frame loads twice).
import { writeFileSync } from "node:fs";
import { expect, test } from "@playwright/test";
import { artifacts, deskCall, openDesk, rigSh, shot } from "./rig";

test("a card's pictures, in two windows and full size", async ({ page, context }) => {
  const key = deskCall("build.item.put", { title: "A picture of the desk", repo: "acme/widgets", about: "Two screenshots." }).key as string;
  const sid = /ID:\s+(\S+)/.exec(rigSh('aoe add "$HOME/../projects/widgets" -t Pictures --tool claude'))![1];
  expect(deskCall("build.session.attach", { key, session: sid, role: "job" }).ok).toBe(true);
  await openDesk(page);
  writeFileSync(`${artifacts(sid)}/desk.png`, await page.screenshot());
  writeFileSync(`${artifacts(sid)}/notes.png`, "not a picture");
  const media = [{ file: "desk.png", caption: "The desk" }, { file: "notes.png" }];
  const put = deskCall("build.card.put", { key, session: sid, body: "Right?", buttons: ["Yes"], media });
  expect(put).toMatchObject({ ok: true, warnings: [expect.stringContaining("notes.png: can't be shown")] });

  const other = await context.newPage();
  for (const p of [page, other]) {
    const { frame, errors } = await openDesk(p, key);
    const pic = frame.locator("[data-media-item] img");
    await expect(pic).toHaveAttribute("data-sharp", "");
    expect(await pic.evaluate((e: HTMLImageElement) => e.naturalWidth)).toBe(p.viewportSize()!.width);
    await pic.click();
    const viewer = frame.getByRole("dialog", { name: "The desk" });
    await expect(viewer.locator("[data-media-big]")).toHaveAttribute("data-sharp", "");
    if (p === page) await shot(p, "pictures-viewer");
    await p.keyboard.press("Escape");
    await expect(viewer).toHaveCount(0);
    await expect(frame.locator("[data-actions]").getByRole("button", { name: "Yes" })).toBeVisible();
    expect(errors).toEqual([]);
  }
});
