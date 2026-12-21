// The desk page's microphone button and voice panel. Speech and wake lock run in
// the dashboard through the `speech` page bridge; the worker sends and reads turns.

import { Mic } from "lucide-react";
import { useEffect, useState } from "react";
import { Button } from "../components/ui";
import type { Desk } from "../useDesk";
import type { VoiceStatus } from "../types";
import { VoiceMode } from "./VoiceMode";

export function VoiceControl({ d, bare }: { d: Desk; bare?: boolean }) {
  const [status, setStatus] = useState<VoiceStatus | null>(null);
  const [openFor, setOpenFor] = useState<string | null>(null);
  const p = d.s.payload;
  const desk = d.s.desk;

  useEffect(() => {
    let live = true;
    void d.voice.status().then((next) => {
      if (live) setStatus(next);
    });
    return () => {
      live = false;
    };
  }, [d.voice]);

  useEffect(() => () => void d.voice.end(desk), [d.voice, desk]);

  const isAcp = p?.ctx?.viewNow === "acp";
  const canShow = !!status?.supported && isAcp && !p?.ctx?.setup;
  const panelKey = `${desk}:${p?.ctx?.viewNow ?? ""}`;
  const open = openFor === panelKey && canShow;

  if (!canShow || !p) return null;

  const disabledReason = d.ro
    ? d.s.ctx.cityhall
      ? "City Hall mode cannot send a command."
      : "This dashboard is read-only, so it cannot send a command."
    : !d.s.connected
      ? "This page is not connected."
      : p.ctx?.paused
        ? "This desk is paused, so voice cannot send."
        : p.orch?.status === "blocked"
          ? "The orchestrator is stopped. Retry it before using voice."
          : !p.orch?.session
            ? "The orchestrator session is not running."
            : null;

  const close = () => setOpenFor(null);

  return (
    <>
      <Button small aria-label="Voice mode" title="Voice mode" onClick={() => setOpenFor(panelKey)} className={bare ? "w-8 px-0! tap:w-11" : undefined}>
        <Mic size={14} aria-hidden />
        {!bare && <span className="hidden @min-[7rem]:inline">Voice</span>}
      </Button>
      {open && (
        <div
          data-voice-panel
          className="float-control fixed right-3 bottom-[calc(4.5rem+var(--safe-bottom))] left-3 z-40 overflow-hidden rounded-xl border border-surface-700 bg-surface-850 shadow-lg phone:bottom-[calc(3.75rem+var(--safe-bottom))] md:right-4 md:bottom-4 md:left-auto md:w-[24rem]"
        >
          <VoiceMode
            api={d.voice}
            voice={p.orch?.voice}
            disabledReason={disabledReason}
            autoSendDefault={p.ctx?.voiceAutoSend !== false}
            onAutoSend={(on) => void d.voice.setAuto(desk, on)}
            send={(id, text) => d.voice.send(desk, id, text)}
            onEnd={(id) => void d.voice.end(desk, id)}
            onClose={close}
          />
        </div>
      )}
    </>
  );
}
