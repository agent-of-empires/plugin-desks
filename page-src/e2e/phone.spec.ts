// End to end on a real aoe, iPhone emulation: tap Approve, tap it again and again.
import { expect, test } from "@playwright/test";
import { card, clickAndTimePending, gh, K, L, openDesk, shot, writesFor } from "./rig";

// The desk is a frame in aoe's dashboard: the keyboard resizes aoe's window, which the frame
// cannot see, so the note is typed in a sheet at the top of the frame, clear of any keyboard.
test("phone: the note opens in a sheet at the top, focused; Done and Cancel keep the text", async ({ page }, info) => {
  gh({});
  const n = info.project.name === "iphone-webkit" ? 22 : 27;
  const { frame, errors } = await openDesk(page, L(n));
  await expect(frame.getByText("Loading the full card…")).toHaveCount(0);
  const main = frame.getByRole("main", { name: "Card" });
  // the field has focus inside the click itself (iOS raises its keyboard only then), with no
  // wait for a render or an effect
  const focused = await main.getByRole("button", { name: "Add a note" }).evaluate((b) => {
    (b as HTMLElement).click();
    const a = document.activeElement;
    return a instanceof HTMLTextAreaElement ? a.getAttribute("aria-label") : null;
  });
  expect(focused).toBe(`Note to the reviewer on #${n}`);
  const sheet = frame.getByRole("dialog", { name: `Note to the reviewer · #${n}` });
  const note = sheet.getByRole("textbox", { name: `Note to the reviewer on #${n}` });
  await expect(note).toBeFocused();
  // aoe's dashboard draws its own header (and its notification banner) above the frame
  const f = (await page.locator('iframe[title="Review desk"]').boundingBox())!;
  const sb = (await sheet.boundingBox())!;
  expect(sb.y - f.y, "pinned to the frame's top").toBeLessThanOrEqual(1);
  const nb = (await note.boundingBox())!;
  expect(sb.y + sb.height - f.y, "the whole sheet in the frame's top half").toBeLessThanOrEqual(f.height / 2);
  console.log(`timing: note sheet: frame at ${Math.round(f.y)} of ${page.viewportSize()!.height}px; field ends at ${Math.round(nb.y + nb.height)}px`);
  await shot(page, `${info.project.name}-note-sheet`);
  await note.fill("Check the retry path.");
  await sheet.getByRole("button", { name: "Done" }).tap();
  await expect(sheet).toHaveCount(0);
  await expect(main.locator("[data-note-text]")).toHaveText("Check the retry path.");
  await main.getByRole("button", { name: "Edit note" }).tap();
  await expect(note).toBeFocused();
  await expect(note).toHaveValue("Check the retry path.");
  await note.press("End");
  await note.pressSequentially(" Kept.");
  await sheet.getByRole("button", { name: "Cancel" }).tap();
  await expect(sheet).toHaveCount(0);
  await expect(main.locator("[data-note-text]")).toHaveText("Check the retry path. Kept.");
  // nothing went to the desk: the note is a draft until a decision takes it
  expect(writesFor(n)).toEqual([]);
  // clear it again, so the next test posts the plain approval
  await main.getByRole("button", { name: "Edit note" }).tap();
  await note.fill("");
  await sheet.getByRole("button", { name: "Done" }).tap();
  await expect(main.locator("[data-note-text]")).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("phone: tap approve, repeated taps post one review with the shown text", async ({ page }, info) => {
  gh({});
  const n = info.project.name === "iphone-webkit" ? 22 : 27;
  const { frame, errors } = await openDesk(page, L(n));
  await expect(frame.getByText("Loading the full card…")).toHaveCount(0);
  const shown = card(K(n)).body!;
  await shot(page, `${info.project.name}-card`);
  const approve = frame.getByRole("button", { name: /^(Approve|Comment)$/ }).first();
  await expect(approve).toBeVisible();
  const label = (await approve.getAttribute("aria-label")) || "";
  // a real tap first, then two more synthetic taps at once: one post
  await approve.tap();
  const ms = await clickAndTimePending(page, label, { taps: 2 }).catch(() => 0);
  expect(ms).toBeLessThan(100);
  // the decided card, or the desk home listing it under Recently decided when nothing else needs you
  await expect(frame.getByText(new RegExp(`^Done$|(^|· )Decided|(^|· )Posted an? \\w+ at a00${n}`)).filter({ visible: true }).first()).toBeVisible({ timeout: 45_000 });
  await shot(page, `${info.project.name}-decided`);
  const posted = writesFor(n).filter((w) => w.path.endsWith(`/pulls/${n}/reviews`));
  expect(posted).toHaveLength(1);
  expect(posted[0].body!.body).toBe(shown);
  expect(errors).toEqual([]);
});
