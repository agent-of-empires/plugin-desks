import { expect, test } from "@playwright/test";
import { deskPayload, FULL } from "../harness/fixtures";
import { open } from "./harness";

type SpeechCall = { method?: string; action?: string; id?: string; text?: string; autoSend?: boolean };

test("the voice panel sends a spoken command and speaks the orchestrator's reply", async ({ page }) => {
  const payload = deskPayload();
  payload.ctx = { ...payload.ctx, viewNow: "acp", voiceAutoSend: false };
  payload.orch = { ...payload.orch, session: "orch-1", status: "idle" };
  const { frame, errors } = await open(page, {
    data: { payload, full: structuredClone(FULL) },
    extra: { speech: { supported: true } },
  });
  const mic = frame.getByRole("button", { name: "Voice mode" });
  await expect(mic).toBeVisible();
  await mic.click();
  const panel = frame.getByTestId("voice-mode");
  await expect(panel).toBeVisible();
  await expect.poll(() => page.evaluate(() => (window as unknown as { __speech: SpeechCall[] }).__speech.some((x) => x.method === "speech.start"))).toBe(true);

  await page.evaluate(() =>
    (window as unknown as { __speechEvent: (d: unknown) => void }).__speechEvent({
      type: "result",
      resultIndex: 0,
      results: [{ transcript: "check the build", isFinal: true }],
    }),
  );
  await expect(frame.getByTestId("voice-candidate")).toHaveText("check the build");
  await frame.getByRole("button", { name: "Send" }).click();
  await expect
    .poll(() => page.evaluate(() => (window as unknown as { __speech: SpeechCall[] }).__speech.find((x) => x.action === "voice.send")?.text))
    .toBe("check the build");
  const id = await page.evaluate(() => (window as unknown as { __speech: SpeechCall[] }).__speech.find((x) => x.action === "voice.send")?.id ?? "");
  await page.evaluate(
    ({ id }) => (window as unknown as { __voiceReply: (id: string, reply: string) => void }).__voiceReply(id, "**Done.** All good."),
    { id },
  );
  await expect
    .poll(() =>
      page.evaluate(() => (window as unknown as { __speech: SpeechCall[] }).__speech.filter((x) => x.method === "speech.speak").map((x) => x.text)),
    )
    .toContain("Done. All good.");
  expect(errors).toEqual([]);
});
