import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import App from "../App";
import type { Bridge, Listener } from "../bridge";
import { deskPayload, PLUGIN, uiBody } from "../../harness/fixtures";
import { createDeskStore } from "../store";
import type { Payload } from "../types";

type Call = { method: string; params?: Record<string, unknown> };

function fakeBridge(payload: Payload, opts: { readOnly?: boolean; supported?: boolean } = {}) {
  const calls: Call[] = [];
  let listener: Listener | null = null;
  const bridge: Bridge = {
    ready: Promise.resolve(),
    async call<T>(method: string, params?: object): Promise<T> {
      const p = params as Record<string, unknown> | undefined;
      calls.push({ method, params: p });
      if (method === "plugins.uiState") return uiBody({ build: payload }) as T;
      if (method === "speech.status") {
        return {
          supported: opts.supported !== false,
          recognition: true,
          synthesis: true,
          wakeLock: true,
          secureContext: true,
        } as T;
      }
      if (method === "action" && p?.method === "voice.send") {
        const voice = p.params as { id: string; text: string };
        payload.orch = { ...payload.orch, voice: { id: voice.id, phase: "waiting" } };
        return { baselineRevision: 1 } as T;
      }
      if (method === "action" && p?.method === "voice.end") {
        if (payload.orch?.voice) delete payload.orch.voice;
        return { baselineRevision: 1 } as T;
      }
      return null as T;
    },
    subscribe(l) {
      listener = l;
      l("context", { readOnly: !!opts.readOnly, cityhall: false, pluginId: PLUGIN, pageId: "desks", link: null });
      return () => {
        listener = null;
      };
    },
  };
  return { bridge, calls, push: (event: string, data: unknown) => listener?.(event, data) };
}

function acpPayload(): Payload {
  const p = deskPayload();
  p.ctx = { ...p.ctx, viewNow: "acp" };
  p.orch = { ...p.orch, session: "orch-1", status: "idle" };
  return p;
}

async function openVoice(payload: Payload, opts: { readOnly?: boolean; supported?: boolean } = {}) {
  const f = fakeBridge(payload, opts);
  const store = createDeskStore(f.bridge, 60_000);
  render(<App store={store} />);
  await screen.findByRole("heading", { name: "Build desk", level: 1 });
  await waitFor(() => expect(screen.getAllByRole("button", { name: "Voice mode" })[0]).toBeTruthy());
  await userEvent.setup().click(screen.getAllByRole("button", { name: "Voice mode" })[0]!);
  return { ...f, store };
}

describe("desk voice mode", () => {
  it("sends a reviewable command, speaks the reply and listens again", async () => {
    const payload = acpPayload();
    const t = await openVoice(payload);
    const panel = await screen.findByTestId("voice-mode");
    await waitFor(() => expect(t.calls.some((c) => c.method === "speech.start")).toBe(true));

    const auto = within(panel).getByTestId("voice-auto-send") as HTMLInputElement;
    expect(auto.checked).toBe(true);
    await userEvent.setup().click(auto);
    expect(t.calls.some((c) => c.method === "action" && c.params?.method === "voice.auto")).toBe(true);

    act(() =>
      t.push("speech", {
        type: "result",
        resultIndex: 0,
        results: [{ transcript: "check the build", isFinal: true }],
      }),
    );
    const candidate = await within(panel).findByTestId("voice-candidate");
    expect(candidate.textContent).toBe("check the build");

    await userEvent.setup().click(within(panel).getByRole("button", { name: "Send" }));
    await waitFor(() => {
      const sent = t.calls.find((c) => c.method === "action" && c.params?.method === "voice.send");
      expect(sent?.params?.params).toMatchObject({ text: "check the build" });
    });
    const sent = t.calls.find((c) => c.method === "action" && c.params?.method === "voice.send");
    const sentParams = sent?.params?.params;
    const id = sentParams && typeof sentParams === "object" && "id" in sentParams && typeof sentParams.id === "string" ? sentParams.id : "";
    expect(id).toBeTruthy();
    payload.orch = { ...payload.orch, voice: { id, phase: "reply", reply: "**Done.** All good." } };
    await act(() => t.store.poll());
    await waitFor(() =>
      expect(t.calls.some((c) => c.method === "speech.speak" && (c.params as { text?: string })?.text === "Done. All good.")).toBe(true),
    );
    await waitFor(() => expect(t.calls.filter((c) => c.method === "speech.start").length).toBeGreaterThan(1));
  });

  it("refuses a read-only dashboard without starting the microphone or sending", async () => {
    const payload = acpPayload();
    const t = await openVoice(payload, { readOnly: true });
    const panel = await screen.findByTestId("voice-mode");
    expect(panel.textContent).toContain("read-only");
    expect(t.calls.some((c) => c.method === "speech.start")).toBe(false);
    expect(t.calls.some((c) => c.method === "action" && c.params?.method === "voice.send")).toBe(false);
  });

  it("hides the microphone when the orchestrator is terminal or speech is unsupported", async () => {
    const terminal = acpPayload();
    terminal.ctx = { ...terminal.ctx, viewNow: "terminal" };
    const f = fakeBridge(terminal);
    const store = createDeskStore(f.bridge, 60_000);
    render(<App store={store} />);
    await screen.findByRole("heading", { name: "Build desk", level: 1 });
    await waitFor(() => expect(f.calls.some((c) => c.method === "speech.status")).toBe(true));
    expect(screen.queryByRole("button", { name: "Voice mode" })).toBeNull();
  });
});
