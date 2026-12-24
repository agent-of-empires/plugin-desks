// End to end on a real aoe: a picture and a log chosen for a question go through the dashboard's own bridge in slices, outlive
// a reload before they are sent, and arrive in the orchestrator's folder and in the session's.
import { existsSync, readFileSync, statSync } from "node:fs";
import { expect, test } from "@playwright/test";
import { artifacts, deskCall, item, openDesk, rigSh, shot, until } from "./rig";

test("a question with a picture and a log, sent after a reload", async ({ page }) => {
  const key = deskCall("build.item.put", { title: "The button overlaps the title", repo: "acme/widgets", about: "A bug on a phone." }).key as string;
  const sid = /ID:\s+(\S+)/.exec(rigSh('aoe add "$HOME/../projects/widgets" -t Overlap --tool claude'))![1];
  expect(deskCall("build.session.attach", { key, session: sid, role: "job" }).ok).toBe(true);
  expect(deskCall("build.card.put", { key, body: "Which button?", buttons: ["This one"] }).ok).toBe(true);
  let { frame } = await openDesk(page, key);
  const box = frame.locator("[data-ask-about]");
  await frame.getByRole("button", { name: "Ask about this card" }).click();
  await box.getByRole("textbox").fill("It is the orange one.");
  // noise does not shrink: more than one slice
  const noise = await page.evaluate(() => {
    const c = Object.assign(document.createElement("canvas"), { width: 700, height: 700 });
    const x = c.getContext("2d")!;
    const d = x.createImageData(700, 700);
    for (let i = 0; i < d.data.length; i++) d.data[i] = i % 4 === 3 ? 255 : Math.random() * 256;
    x.putImageData(d, 0, 0);
    return c.toDataURL().split(",")[1];
  });
  await box.locator('input[type="file"]').setInputFiles([
    { name: "shot.png", mimeType: "image/png", buffer: Buffer.from(noise, "base64") },
    { name: "build.log", mimeType: "text/plain", buffer: Buffer.from("step 3 failed\n") },
  ]);
  await expect(box.locator("[data-tile=ready]")).toHaveCount(2);
  await shot(page, "attach-ready");
  await page.waitForTimeout(1500); // the draft is saved a little after the last change
  // a script on this machine, or an agent, gets nothing of it
  for (const q of [{ drafts: true }, { upload: "a".repeat(32), name: "x", size: 1, at: 0, b: "eA==" }]) expect(deskCall("desks.attach", q)).toEqual({ locked: true });
  await page.goto("about:blank");
  const again = await openDesk(page, key);
  frame = again.frame;
  await frame.getByRole("button", { name: "Ask about this card" }).click();
  await expect(box.getByRole("textbox")).toHaveValue("It is the orange one.");
  await expect(box.getByRole("button", { name: "View shot.png" })).toBeVisible();
  await box.getByRole("button", { name: "Send" }).click();
  await until(key, (it) => !!it.feed?.some((e) => e.ask), "the question is on the feed", 20_000);
  const files = (item(key) as unknown as { files: { id: string; name: string; type: string; size: number }[] }).files;
  expect(files.map((f) => [f.name, f.type])).toEqual([["shot.png", "image/png"], ["build.log", "text/plain"]]);
  expect(files[0].size).toBeGreaterThan(1024 * 1024);
  const [own] = (deskCall("build.state", { key }).item as { files: { path: string }[] }).files;
  expect(statSync(own.path).mode & 0o777).toBe(0o600);
  const inSession = `${artifacts(sid)}/files/${files[0].id}.png`;
  await expect.poll(() => existsSync(inSession)).toBe(true);
  expect(readFileSync(inSession).equals(readFileSync(own.path))).toBe(true);
  await frame.getByRole("button", { name: "View shot.png" }).click();
  await expect(frame.getByRole("dialog", { name: "shot.png" }).locator("[data-media-big]")).toBeVisible();
  await shot(page, "attach-sent");
  expect(again.errors).toEqual([]);
});
