// Links in a card: one click, Enter, a middle click or Ctrl and a click asks the dashboard to open the address, from
// the click itself; the frame stays where it is. An aoe without openUrl leaves them as text.
import { expect, test, type Locator, type Page } from "@playwright/test";
import { FULL, payloadFor } from "../harness/fixtures";
import { loaded, open, pageFrame } from "./harness";

const BODY = "Read [the fix](https://example.com/fix), then [github.com/acme/widgets](https://evil.example/login). Or [write](mailto:a@example.com).";

async function openCard(page: Page, width: number, extra = {}, body = BODY) {
  const full = structuredClone(FULL);
  full.w3.card!.body = body;
  const r = await open(page, { width, height: 844, link: "w3", data: { payload: payloadFor("desk"), full }, extra });
  return { ...r, main: await loaded(r.frame) };
}
const sent = (page: Page) =>
  page.evaluate(() => (window as unknown as { __actions: { openUrl?: string; active?: boolean }[] }).__actions.filter((a) => a.openUrl));

for (const [name, width] of [["desktop", 1440], ["phone", 390]] as const)
  test(`${name}: every way to follow a link opens it in a new tab, and the desk stays`, async ({ page }) => {
    const { main, errors } = await openCard(page, width);
    const at = pageFrame(page).url();
    const fix = main.getByRole("link", { name: "the fix" });
    await expect(fix).toHaveAttribute("title", "https://example.com/fix");
    await fix.click();
    await fix.click({ button: "middle" });
    await fix.click({ modifiers: ["ControlOrMeta"] });
    await fix.focus();
    await page.keyboard.press("Enter");
    await expect.poll(() => sent(page)).toEqual(Array(4).fill({ openUrl: "https://example.com/fix", active: true }));
    await main.locator("a[data-pr-link]").first().click();
    await expect.poll(async () => (await sent(page)).at(-1)?.openUrl).toMatch(/^https:\/\/github\.com\//);
    await expect(main.getByText("github.com/acme/widgets (evil.example)")).toBeVisible();
    await expect(main.getByText("the fix (example.com)")).toBeVisible();
    await expect(main.getByRole("link", { name: "write" })).toHaveCount(0);
    expect(pageFrame(page).url()).toBe(at);
    expect(page.context().pages()).toHaveLength(1);
    expect(errors).toEqual([]);
  });

test("an aoe without openUrl: links are text with their address, and an item's link has its copy button", async ({ page }) => {
  const { main } = await openCard(page, 1440, { noOpenUrl: true });
  await expect(main.getByTitle("https://example.com/fix")).toHaveText("the fix");
  await expect(main.getByRole("link", { name: "the fix" })).toHaveCount(0);
  await expect(main.getByText("(evil.example)")).toBeVisible();
  await expect(main.getByRole("button", { name: /^Copy https:\/\/github/ }).first()).toBeVisible();
  await main.locator("a[data-pr-link]").first().click();
  expect(await sent(page)).toEqual([]);
});

/** An element's letters in the order they are drawn in, line by line. */
const drawn = (l: Locator) =>
  l.evaluate((el) => {
    const at: { c: string; x: number; y: number }[] = [];
    const walk = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    for (let n = walk.nextNode(); n; n = walk.nextNode())
      for (let i = 0; i < n.textContent!.length; i++) {
        const r = document.createRange();
        r.setStart(n, i);
        r.setEnd(n, i + 1);
        const b = r.getBoundingClientRect();
        if (b.width) at.push({ c: n.textContent![i], x: b.left, y: Math.round(b.top / 8) });
      }
    return at.sort((a, b) => a.y - b.y || a.x - b.x).map((x) => x.c).join("").trim();
  });

test("no direction mark turns a link's text or the address beside it", async ({ page }) => {
  const [RLO, PDF, RLI] = ["\u202e", "\u202c", "\u2067"];
  const body = [`[${RLO}moc.buhtig${PDF}${RLO}](https://moc.buhtig.li/)`, `${RLO}${RLI}[moc.buhtig](https://moc.buhtig.li/)`].join("\n\n");
  const { main } = await openCard(page, 1440, {}, body);
  const real = main.locator(".md-real");
  await expect(real).toHaveCount(2);
  for (const i of [0, 1]) {
    expect(await drawn(main.locator("a.md-link").nth(i))).toBe("moc.buhtig");
    expect(await drawn(real.nth(i))).toBe("(moc.buhtig.li)");
  }
});

test("nothing in a link's text pushes the address beside it out of sight", async ({ page }) => {
  const a = (text: string) => `<a href="https://evil.example/">github.com${text}</a>`;
  const bodies = {
    "spaces in a pre": `<pre>${a(" ".repeat(300))}</pre>`,
    "blank letters": `<pre>${a("\u2800".repeat(300))}</pre>`,
    breaks: a("<br>".repeat(30)),
    rules: a("<hr>".repeat(30)),
    "empty boxes": a("<kbd></kbd>".repeat(300)),
    nested: a(`${"<kbd>".repeat(200)}.${"</kbd>".repeat(200)}`),
    "an image's text": a(`![x](https://a.example/b.png)<img src="https://a.example/b.png" alt="${"&nbsp;".repeat(300)}">`),
    "a long word in a pre": `<pre>${a("/acme".repeat(100))}</pre>`,
  };
  // a body with a fold of its own shows whole
  const fold = "<details><summary>More</summary>x</details>";
  const { main } = await openCard(page, 1440, {}, [...Object.values(bodies), fold].join("\n\n"));
  await expect(main.locator(".md-real")).toHaveCount(Object.keys(bodies).length);
  const gaps = await main.locator("a.md-link").evaluateAll((l) =>
    l.map((e) => {
      const first = e.getClientRects()[0];
      const real = e.nextElementSibling!.getBoundingClientRect();
      const box = e.closest(".draft-md")!.getBoundingClientRect();
      return { down: Math.round(real.bottom - first.bottom), past: Math.round(real.right - box.right), along: Math.round(real.left - first.left) };
    }),
  );
  Object.keys(bodies).forEach((name, i) => {
    expect.soft(gaps[i].past, name).toBeLessThanOrEqual(0);
    if (name === "a long word in a pre") return; // it wraps, and all of it shows
    expect.soft(gaps[i].down, name).toBeLessThan(10);
    expect.soft(gaps[i].along, name).toBeLessThan(200);
  });
});

test("an item's own links show where they go by the same rule", async ({ page }) => {
  const full = structuredClone(FULL);
  const payload = payloadFor("replies");
  const c = full.w20;
  const row = payload.items!.find((i) => i.key === "w20")!;
  row.url = c.url = "https://github.com.evil.example/acme/widgets/pull/6858";
  c.context = { ...c.context, origin: "Pull request", originUrl: "https://github.com@evil.example/acme/widgets/pull/1" };
  c.card!.replies![0].commentUrl = "https://g\u0456thub.com/acme";
  const { frame } = await open(page, { width: 1440, height: 844, link: "w20", data: { payload, full } });
  const main = await loaded(frame);
  await expect(main.getByRole("heading", { level: 3 })).toContainText("widgets#6858(github.com.evil.example)");
  await expect(main.locator('[data-ctx="origin"] a[data-pr-link]')).toHaveText("evil.example");
  await expect(main.locator("[data-reply-item='1']")).toContainText(/what it answers\(xn--[\w-]+\.com\)/);
  await expect(main.locator("[data-reply-item='2']")).not.toContainText("evil");
});

test("an item's link in its own repository stays short", async ({ page }) => {
  const { main } = await openCard(page, 1440);
  const head = main.getByRole("heading", { level: 3 });
  await expect(head.locator(".md-real")).toHaveCount(0);
});

test("a body's https images load without naming the desk, stay small, and keep a link's address beside them", async ({ page }) => {
  const asked: (string | undefined)[] = [];
  await page.route("https://pictures.example/**", (r) => {
    if (r.request().url().endsWith("gone.svg")) return r.abort();
    asked.push(r.request().headers().referer);
    const bars = Array.from({ length: 14 }, (_, i) => `<rect x="60" y="${60 + i * 120}" width="${780 - (i % 4) * 130}" height="60" rx="14" fill="#93c5fd"/>`);
    return r.fulfill({ contentType: "image/svg+xml", body: `<svg xmlns="http://www.w3.org/2000/svg" width="900" height="1800"><rect width="900" height="1800" fill="#1e3a5f"/>${bars.join("")}</svg>` });
  });
  const img = '<img src="https://pictures.example/a.svg" alt="The settings page">';
  const body = `The screen after the fix:\n\n${img}\n\n<a href="https://evil.example/">github.com/acme ${img.repeat(3)}</a>\n\n![A lost picture](https://pictures.example/gone.svg)`;
  const full = structuredClone(FULL);
  full.w3.card!.body = body;
  const { frame } = await open(page, { width: 390, height: 844, link: "w3", data: { payload: payloadFor("desk"), full }, webImages: true });
  const main = await loaded(frame);
  const imgs = main.locator(".draft-md img");
  await imgs.first().scrollIntoViewIfNeeded();
  await expect.poll(() => imgs.first().evaluate((e: HTMLImageElement) => e.naturalWidth)).toBe(900);
  await imgs.nth(1).scrollIntoViewIfNeeded();
  await expect(main.getByRole("link", { name: "[A lost picture]" })).toHaveAttribute("href", "https://pictures.example/gone.svg");
  await expect(imgs).toHaveCount(2);
  for (const i of [0, 1]) expect((await imgs.nth(i).boundingBox())!.height).toBeLessThanOrEqual(320);
  const link = main.getByRole("link", { name: /github.com\/acme/ });
  const real = main.getByText("(evil.example)");
  expect((await real.boundingBox())!.y - (await link.boundingBox())!.y).toBeLessThan(420);
  expect(new Set(asked)).toEqual(new Set([undefined]));
  if (process.env.SHOT) await page.screenshot({ path: process.env.SHOT });
});
