// Dictation on a real aoe: a tone for the microphone and a stand-in Speech server on this machine.
// The spoken words go into a card's reply, come back with Undo, and reach the orchestrator.
import { createServer, type Server } from "node:http";
import { readFileSync } from "node:fs";
import type { AddressInfo } from "node:net";
import { expect, test, type Page } from "@playwright/test";
import { openDesk, RIG, shot, signIn, store, tellOrchestrator, until } from "./rig";

const DRAFT = "after the resize fix";
const FINAL = "After the resize fix lands.";
let server: Server;
let address = "";
const sounds: number[] = [];
let answer = DRAFT;

test.beforeAll(async () => {
  server = createServer((req, res) => {
    let size = 0;
    req.on("data", (c: Buffer) => (size += c.length));
    req.on("end", () => {
      if (req.url === "/v1/audio/transcriptions") sounds.push(size);
      res.setHeader("content-type", "application/json");
      res.end(JSON.stringify(req.url === "/v1/models" ? { data: [{ id: "stand-in-asr" }] } : { text: answer }));
    });
  });
  await new Promise<void>((done) => server.listen(0, "127.0.0.1", done));
  address = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
});
test.afterAll(() => new Promise<void>((done) => void server.close(() => done())));

/** A steady tone in place of the microphone, for as long as it is held open. */
const tone = () => {
  if (!navigator.mediaDevices) return;
  navigator.mediaDevices.getUserMedia = async () => {
    const context = new AudioContext();
    const sound = context.createOscillator();
    const out = context.createMediaStreamDestination();
    sound.connect(out);
    sound.start();
    (window as unknown as { __mic: MediaStream }).__mic = out.stream;
    return out.stream;
  };
};
const micOpen = (page: Page) =>
  page.evaluate(() => !!(window as unknown as { __mic?: MediaStream }).__mic?.getTracks().some((t) => t.readyState === "live"));

/** Connects the Speech server as aoe's own form does, after a fresh passphrase. */
const connect = (page: Page) =>
  page.evaluate(
    async ([address, passphrase]) => {
      const send = (url: string, method: string, body: unknown) =>
        fetch(url, { method, headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
      const e = await send("/api/login/elevate", "POST", { passphrase });
      if (!e.ok) return `elevate ${e.status}`;
      const r = await send("/api/speech", "PUT", { provider: "own", address });
      return `${r.status} ${await r.text()}`;
    },
    [address, readFileSync(`${RIG}/passphrase`, "utf8").trim()],
  );

test("spoken into a card's reply, taken back with its words, then sent to the orchestrator", async ({ page, isMobile }) => {
  const name = isMobile ? "dictate-phone" : "dictate";
  const title = `Speak to a ${isMobile ? "phone" : "desktop"}`;
  answer = DRAFT;
  await page.addInitScript(tone);
  await signIn(page);
  expect(await connect(page)).toMatch(/^200 /);
  tellOrchestrator(`New work: ${title}`);
  const found = () => Object.values(store().items).find((it) => it.title === title);
  await expect.poll(() => found()?.card?.n, { timeout: 60_000 }).toBe(1);
  const { key } = found()!;

  const { frame, errors } = await openDesk(page, key);
  const ask = frame.getByRole("region", { name: "Your answer" });
  const reply = ask.getByRole("textbox", { name: /^Reply on / });
  const mic = frame.getByRole("button", { name: "Dictate a reply" });
  // on a phone the microphone opens the text sheet, which records
  const at = isMobile ? frame.locator("[data-sheet]").getByRole("dialog") : ask;
  await (isMobile ? mic.tap() : mic.click());
  await expect(at.getByRole("textbox")).toHaveValue(DRAFT, { timeout: 20_000 });
  expect(await micOpen(page)).toBe(true);
  const row = page.getByTestId("plugin-page-dictation"); // aoe draws it over the page
  await expect(row.getByText("0:02")).toBeVisible(); // aoe takes a blink of sound for a slip
  await shot(page, `${name}-1-listening`);
  answer = FINAL;
  await row.getByRole("button", { name: "Stop dictating" }).click();
  await expect(at.getByRole("textbox")).toHaveValue(FINAL);
  expect(await micOpen(page)).toBe(false);
  if (isMobile) await at.getByRole("button", { name: "Done" }).tap();
  await expect(reply).toHaveValue(FINAL);
  expect(sounds.at(-1)).toBeGreaterThan(10_000); // the sound itself went to the Speech server
  await shot(page, `${name}-2-reply`);

  const notNow = frame.locator("[data-actions]").getByRole("button", { name: "Not now", exact: true });
  await notNow.click();
  const undo = frame.locator("[data-undo]");
  await expect(undo).toBeVisible();
  await page.waitForTimeout(500); // so soon after it shows, a press would be the second one of a double click
  await undo.click();
  await expect(reply).toHaveValue(FINAL);
  await notNow.click();
  const parked = await until(key, (it) => it.stage === "parked" && !it.card, "parked");
  expect(parked.history?.[0]).toMatchObject({ closed: "answered", answer: { button: "Not now", text: FINAL } });
  expect(parked.history?.[0].reports?.[0].text).toContain(FINAL);
  expect(errors).toEqual([]);
});
