// The Review desk in the framed page, on the payloads its worker sends for made-up cards
// (harness/review-desk.json): a review with its inline comments and stale reviews, a rewrite
// through the reviewer, fork CI ticks, an admin merge, skips, and the phone layout.
import { expect, test } from "@playwright/test";
import { REVIEW_FULL, RM, RP } from "../harness/fixtures";
import { actions, card, loaded, open, opened, pageFrame } from "./harness";

const R = "acme/widgets";
const PHONE = { width: 390, height: 844 };
const review = { pageId: "review", desks: { on: ["review"] } };
const decided = async (page: import("@playwright/test").Page) => (await actions(page, "decide", "review")).at(-1);

test("a review card: the draft, its inline comments, the stack and Approve with the stale review ticked", async ({ page }) => {
  const { frame, errors } = await open(page, review);
  const main = await loaded(frame);
  await expect(main.getByRole("heading", { level: 3 })).toContainText(REVIEW_FULL[RP].title!);
  await expect(main.getByRole("link", { name: "widgets#17" })).toHaveAttribute("href", `https://github.com/${R}/pull/17`);
  await expect(main.locator("[data-body]")).toContainText("One change");
  await expect(main.getByRole("region", { name: "Inline comments" })).toContainText("src/cli.rs:42");
  await expect(main.locator('[data-related-row="Stacked on"]')).toContainText("#16");
  await expect(main.getByRole("checkbox", { name: /Dismiss bob's stale review/ })).toBeChecked();
  await main.locator("[data-actions]").getByRole("button", { name: "Approve and dismiss bob's review" }).click();
  await expect.poll(() => decided(page)).toMatchObject({ key: RP, action: "approve", ticks: ["bob"] });
  expect(errors).toEqual([]);
});

test("a deep link with the key's / and # as ~ opens its card", async ({ page }) => {
  const { frame } = await open(page, { ...review, link: "acme~widgets~m19" });
  const main = await loaded(frame);
  await expect(main.getByRole("heading", { level: 3 })).toContainText(REVIEW_FULL[RM].title!);
  await expect.poll(() => actions(page, "focus", "review")).toContainEqual({ key: RM });
});

test("a change request rewrites as an approval through the reviewer, no note needed", async ({ page }) => {
  const { frame } = await open(page, { ...review, link: "acme~widgets~18" });
  const main = await loaded(frame);
  await expect(main.getByRole("button", { name: "Approve", exact: true })).toHaveCount(0);
  await main.getByRole("button", { name: "Rewrite as approval" }).click();
  await expect.poll(() => decided(page)).toMatchObject({ key: `${R}#18`, action: "send_back", variant: "approve" });
});

test("fork CI: what each PR touches, the ticked ones counted, none ticked nothing to click", async ({ page }) => {
  const { frame } = await open(page, { ...review, link: "acme~widgets~ci" });
  const main = await loaded(frame);
  await expect(main.getByRole("link", { name: "CI", exact: true })).toHaveAttribute("href", `https://github.com/${R}/actions`);
  await expect(main.getByText(/touches \.github\/workflows/)).toBeVisible();
  await main.getByRole("checkbox", { name: /#21 Fix a typo/ }).uncheck();
  await expect(main.getByRole("button", { name: "Tick a pull request first" })).toBeDisabled();
  await main.getByRole("checkbox", { name: /#22 Touch the workflow/ }).check();
  await main.getByRole("button", { name: "Approve CI runs for 1 PR" }).click();
  await expect.poll(() => decided(page)).toMatchObject({ key: `${R}#ci`, action: "ci_approve", ticks: ["22"] });
});

test("an admin merge: its reason and what it bypasses, and only with the switch on", async ({ page }) => {
  const { frame } = await open(page, { ...review, link: "acme~widgets~m19" });
  const main = await loaded(frame);
  await expect(main.getByRole("region", { name: "What it bypasses" })).toContainText("required check e2e");
  await expect(main.getByRole("button", { name: "Admin merge" })).toBeDisabled();
  await main.getByRole("switch").check();
  await main.getByRole("button", { name: "Admin merge" }).click();
  await expect.poll(() => decided(page)).toMatchObject({ key: RM, action: "merge_admin", switches: { merge_admin: true } });
});

test("In progress holds a review at work with no card yet; Done the items not looked at, with Bring back", async ({ page }) => {
  const { frame } = await open(page, review);
  const nav = frame.getByRole("navigation", { name: "Cards" });
  await nav.locator('[data-key="run:sess-29"]').click();
  await expect(card(frame).getByText(/No card yet/).first()).toBeVisible();
  await card(frame).getByRole("button", { name: "Open session" }).first().click();
  await expect.poll(() => opened(page)).toContain("sess-29");
  await nav.getByRole("button", { name: /^Done/ }).click();
  await nav.locator(`[data-key="skip:${R}:issue:31"]`).click();
  await expect(card(frame).getByRole("heading", { level: 3 })).toContainText("Issue not looked at");
  await card(frame).getByRole("button", { name: "Bring back" }).click();
  await expect.poll(() => decided(page)).toMatchObject({ key: `skip:${R}:issue:31`, action: "bring_back" });
});

test("phone: every review card fits with no sideways scroll, its main button in view", async ({ page }) => {
  const { frame } = await open(page, { ...PHONE, ...review });
  for (const k of [RP, `${R}#18`, RM, `${R}#ci`, `${R}#i23`, `${R}#s24`]) {
    await frame.locator(`nav [data-key="${k}"]`).click();
    const main = await loaded(frame);
    const w = await pageFrame(page).evaluate(() => document.scrollingElement!.scrollWidth);
    expect(w, k).toBeLessThanOrEqual(PHONE.width);
    await expect(main.locator("[data-actions] [data-primary]").first(), k).toBeInViewport();
    await main.getByRole("button", { name: "Back to the cards" }).click();
  }
});

// ---- every review card on every size: one screen, the recommended button filled and in view ----

const SIZES = [
  { name: "1440x844", width: 1440, height: 844, theme: "dark" as const },
  { name: "390x844", width: 390, height: 844, theme: "dark" as const },
  { name: "1280x744", width: 1280, height: 744, theme: "light" as const },
];
const link = (key: string) => key.replace(/[/#]/g, "~");

/** Each card's recommended button and its tone: the draft's verdict, the merge, the reply. */
const PRIMARY: { key: string; button: string | null; tone: string | null }[] = [
  { key: RP, button: "Approve and dismiss bob's review", tone: "go" },
  { key: `${R}#18`, button: "Request changes", tone: "stop" },
  { key: RM, button: "Merge", tone: "go" },
  { key: `${R}#ci`, button: "Approve CI runs for 1 PR", tone: "go" },
  { key: `${R}#i23`, button: "Post reply", tone: "say" },
  { key: `${R}#s24`, button: "Post nudge", tone: "say" },
  { key: `${R}#27`, button: "Bring back", tone: "go" },
  { key: `${R}#25`, button: null, tone: null },
  { key: `${R}#26`, button: null, tone: null },
];

for (const x of PRIMARY) {
  for (const size of SIZES) {
    test(`${x.key} ${size.theme} ${size.name}: one screen, ${x.button ?? "no button"} filled and in view`, async ({ page }) => {
      const { frame, errors } = await open(page, { ...review, link: link(x.key), width: size.width, height: size.height, theme: size.theme });
      const main = await loaded(frame);
      await expect(main.getByRole("heading", { level: 3 })).toContainText(REVIEW_FULL[x.key].title!);
      const prim = main.locator('[data-actions] [data-primary="true"]');
      if (!x.button) await expect(prim).toHaveCount(0);
      else {
        await expect(prim.first()).toHaveAccessibleName(x.button);
        await expect(prim.first()).toHaveAttribute("data-tone", x.tone!);
        await expect(prim.first()).toBeInViewport();
        if (size.width < 720) {
          // the phone bar: the recommended button first
          await expect(main.locator("[data-actions]").last().getByRole("button").first()).toHaveAccessibleName(x.button);
        }
      }
      const f = pageFrame(page);
      expect(await f.evaluate(() => document.scrollingElement!.scrollWidth), "no sideways scroll").toBeLessThanOrEqual(size.width);
      expect(await f.evaluate(() => document.scrollingElement!.scrollHeight), "one screen").toBeLessThanOrEqual(size.height + 1);
      expect(errors).toEqual([]);
    });
  }
}

/** Buttons whose label does not fit: text wider than the box, a line outside it, or under 44px tall. */
async function overflowing(page: import("@playwright/test").Page, sel: string) {
  return pageFrame(page).$$eval(sel, (bs) =>
    bs
      .filter((b) => (b as HTMLElement).offsetParent !== null)
      .flatMap((b) => {
        const r = b.getBoundingClientRect();
        const range = document.createRange();
        range.selectNodeContents(b);
        const t = range.getBoundingClientRect();
        const name = b.getAttribute("aria-label") || b.textContent || "";
        const bad: string[] = [];
        if (b.scrollWidth > b.clientWidth + 1) bad.push(`text ${b.scrollWidth}px in a ${b.clientWidth}px box`);
        if (t.left < r.left - 0.5 || t.right > r.right + 0.5 || t.top < r.top - 0.5 || t.bottom > r.bottom + 0.5) bad.push("label outside the box");
        if (r.height < 44 - 0.5) bad.push(`${r.height}px tall`);
        return bad.map((x) => `${name.trim()}: ${x}`);
      }),
  );
}

for (const x of PRIMARY.filter((p) => p.button && p.key !== `${R}#27`)) {
  test(`375: no bottom-bar or More button label overflows, ${x.key}`, async ({ page }) => {
    const { frame, errors } = await open(page, { ...review, link: link(x.key), width: 375, height: 844 });
    await loaded(frame);
    const bar = 'main :has(> button[aria-haspopup="dialog"]) button';
    expect(await pageFrame(page).locator(bar).count()).toBeGreaterThanOrEqual(2);
    expect(await overflowing(page, bar)).toEqual([]);
    await frame.getByRole("button", { name: "More" }).click();
    await expect(frame.getByRole("dialog", { name: "More actions" })).toBeVisible();
    expect(await overflowing(page, '[role="dialog"] button')).toEqual([]);
    expect(errors).toEqual([]);
  });
}
