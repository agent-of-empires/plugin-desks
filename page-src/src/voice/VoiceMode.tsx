// Voice mode for a desk's orchestrator: a hands-free loop over the dashboard's
// capability-gated speech bridge. Speech is sent once the speaker pauses, and only
// the filtered prose of the finished turn is spoken.

import { Check, Mic, Volume2, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { DeskVoiceApi, OrchVoice, VoiceSendResult } from "../types";
import { bridgeRecognition, type SpeechRecognitionLike } from "./speechHost";
import { initialVoiceState, voiceTransition, type VoiceAction, type VoiceEvent } from "./voiceLoop";

const QUIET_MS = 1500;
const SEND_FAILED = "Could not send the command. Check the desk and try again.";

function recognitionErrorCopy(error: string): string {
  switch (error) {
    case "not-allowed":
    case "service-not-allowed":
      return "Microphone access is blocked. Allow it in the browser settings and try again.";
    case "audio-capture":
      return "No microphone is available.";
    case "network":
      return "Speech recognition lost its network connection.";
    default:
      return error.includes(" ") ? error : `Speech recognition failed (${error}).`;
  }
}

function speechLanguage(): string {
  return navigator.language || document.documentElement.lang || "en-US";
}

function joinWords(...parts: string[]): string {
  return parts
    .map((part) => part.trim())
    .filter(Boolean)
    .join(" ");
}

interface Props {
  api: DeskVoiceApi;
  voice: OrchVoice | null | undefined;
  /** Why voice cannot start (read-only, paused, offline), or null when it can. */
  disabledReason?: string | null;
  autoSendDefault?: boolean;
  onAutoSend?: (on: boolean) => void;
  /** False while the page is covered or hidden. */
  active?: boolean;
  send: (id: string, text: string) => Promise<VoiceSendResult>;
  onEnd?: (id?: string) => void;
  onClose: () => void;
}

const PHASE_COPY = {
  listening: "Listening. Speak, and it sends when you pause.",
  listeningManual: "Listening. Say what you need.",
  confirming: "Send this command?",
  waiting: "Waiting for the orchestrator to finish the turn.",
  speaking: "Reading the answer.",
} as const;

function newCommandId(): string {
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

export function VoiceMode({
  api,
  voice,
  disabledReason,
  autoSendDefault = true,
  onAutoSend,
  active = true,
  send,
  onEnd,
  onClose,
}: Props) {
  const [state, setState] = useState(initialVoiceState);
  const [autoSendOverride, setAutoSendOverride] = useState<boolean | null>(null);
  const autoSend = autoSendOverride ?? autoSendDefault;
  const autoSendRef = useRef(autoSend);
  const activeRef = useRef(active);
  const voiceRef = useRef(voice);
  const stateRef = useRef(state);
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const wantListeningRef = useRef(false);
  const speakingRef = useRef(false);
  const quietTimerRef = useRef<number | null>(null);
  const settledTextRef = useRef("");
  const sessionTextRef = useRef("");
  const chunksRef = useRef<string[]>([]);
  const chunkIndexRef = useRef(0);
  const deferredSpeechRef = useRef<string[] | null>(null);
  const sentIdRef = useRef("");
  const applyRef = useRef<(event: VoiceEvent) => void>(() => {});
  const runActionRef = useRef<(action: VoiceAction) => void>(() => {});
  const suspendRef = useRef<() => void>(() => {});
  const resumeRef = useRef<() => void>(() => {});
  const endRef = useRef<((id?: string) => void) | undefined>(undefined);

  const canPlayAudio = () => activeRef.current && document.visibilityState !== "hidden";

  const resetTranscript = () => {
    settledTextRef.current = "";
    sessionTextRef.current = "";
  };

  const disarmQuietTimer = () => {
    if (quietTimerRef.current !== null) {
      window.clearTimeout(quietTimerRef.current);
      quietTimerRef.current = null;
    }
  };

  const armQuietTimer = () => {
    disarmQuietTimer();
    if (!autoSendRef.current) return;
    quietTimerRef.current = window.setTimeout(() => {
      quietTimerRef.current = null;
      applyRef.current({ kind: "settle" });
    }, QUIET_MS);
  };

  const apply = (event: VoiceEvent) => {
    const { state: next, actions } = voiceTransition(stateRef.current, event, { autoSend: autoSendRef.current });
    stateRef.current = next;
    setState(next);
    for (const action of actions) runActionRef.current(action);
  };

  const stopSpeaking = () => {
    speakingRef.current = false;
    deferredSpeechRef.current = null;
    void api.cancel();
  };

  const speak = (chunks: string[]) => {
    chunksRef.current = chunks;
    chunkIndexRef.current = 0;
    if (!canPlayAudio()) {
      deferredSpeechRef.current = chunks;
      return;
    }
    deferredSpeechRef.current = null;
    speakingRef.current = true;
    const language = speechLanguage();
    const speakAt = async (index: number): Promise<void> => {
      if (!speakingRef.current) return;
      chunkIndexRef.current = index;
      const chunk = chunks[index];
      if (chunk === undefined) {
        speakingRef.current = false;
        applyRef.current({ kind: "speech-finished" });
        return;
      }
      try {
        await api.speak(chunk, language, 1.05);
      } catch {
        // A failed chunk must not strand the loop before its last chunk.
      }
      if (speakingRef.current) await speakAt(index + 1);
    };
    void speakAt(0);
  };

  const listen = () => {
    if (!canPlayAudio()) return;
    wantListeningRef.current = true;
    let recognition = recognitionRef.current;
    if (!recognition) {
      recognition = bridgeRecognition(api);
      recognition.lang = speechLanguage();
      recognition.onresult = (event) => {
        if (stateRef.current.phase !== "listening") return;
        let settledText = "";
        let provisionalText = "";
        for (let i = 0; i < event.results.length; i += 1) {
          const result = event.results[i];
          if (!result) continue;
          if (result.isFinal) settledText += result[0].transcript;
          else provisionalText += result[0].transcript;
        }
        sessionTextRef.current = settledText;
        const command = joinWords(settledTextRef.current, settledText);
        const shown = joinWords(command, provisionalText);
        if (!shown) return;
        const pendingSuffix = provisionalText.trim().length > 0;
        const result = event.results[event.results.length - 1];
        const settled = !pendingSuffix && Boolean(result?.isFinal) && command.length > 0;
        applyRef.current({ kind: "heard", text: settled ? command : shown, final: settled });
        if (settled) armQuietTimer();
        else disarmQuietTimer();
      };
      recognition.onerror = (event) => {
        if (event.error === "no-speech" || event.error === "aborted") return;
        applyRef.current({ kind: "error", message: recognitionErrorCopy(event.error) });
      };
      recognition.onend = () => {
        if (sessionTextRef.current && stateRef.current.phase === "listening") {
          settledTextRef.current = `${settledTextRef.current} ${sessionTextRef.current}`.trim();
          sessionTextRef.current = "";
        }
        if (!wantListeningRef.current) return;
        const { heard, candidate } = stateRef.current;
        if (heard && heard !== candidate) applyRef.current({ kind: "unfinished" });
        if (wantListeningRef.current && stateRef.current.phase === "listening") {
          try {
            recognition?.start();
          } catch {
            // The engine can be mid-restart; the next end retries.
          }
        }
      };
      recognitionRef.current = recognition;
    }
    try {
      recognition.start();
    } catch {
      // Already listening.
    }
  };

  const followVoice = (id: string) => {
    const v = voiceRef.current;
    if (!id || !v || v.id !== id || stateRef.current.phase !== "waiting") return;
    if (v.phase === "error") {
      applyRef.current({ kind: "error", message: v.error || SEND_FAILED });
      return;
    }
    if (v.phase === "reply") applyRef.current({ kind: "turn-ended", reply: v.reply ?? "" });
  };

  const runAction = (action: VoiceAction) => {
    switch (action.kind) {
      case "start-listening":
        listen();
        return;
      case "stop-listening":
        wantListeningRef.current = false;
        recognitionRef.current?.stop();
        return;
      case "send": {
        resetTranscript();
        const id = newCommandId();
        sentIdRef.current = id;
        void send(id, action.text).then(
          (res) => {
            if (!res.ok) {
              applyRef.current({ kind: "error", message: res.error ?? SEND_FAILED });
              return;
            }
            followVoice(id);
          },
          () => applyRef.current({ kind: "error", message: SEND_FAILED }),
        );
        return;
      }
      case "speak":
        speak(action.chunks);
        return;
      case "stop-speaking":
        stopSpeaking();
        return;
    }
  };

  /** Stop the microphone and the voice without losing the turn in progress. */
  const suspendAudio = () => {
    wantListeningRef.current = false;
    disarmQuietTimer();
    // The host clears handlers before aborting, so no `end` event folds the settled half of an
    // interrupted recognition session; keep it here so resuming does not drop the first half.
    if (stateRef.current.phase === "listening" && sessionTextRef.current) {
      settledTextRef.current = `${settledTextRef.current} ${sessionTextRef.current}`.trim();
      sessionTextRef.current = "";
    }
    recognitionRef.current?.abort();
    if (speakingRef.current) {
      deferredSpeechRef.current = chunksRef.current.slice(chunkIndexRef.current);
      speakingRef.current = false;
      void api.cancel();
    }
  };

  const resumeAudio = () => {
    if (!canPlayAudio()) return;
    if (stateRef.current.phase === "listening") {
      if (!wantListeningRef.current) runActionRef.current({ kind: "start-listening" });
      if (stateRef.current.candidate) {
        if (!autoSendRef.current) applyRef.current({ kind: "settle" });
        else if (stateRef.current.heard === stateRef.current.candidate) armQuietTimer();
      }
      return;
    }
    const chunks = deferredSpeechRef.current;
    if (stateRef.current.phase === "speaking" && chunks && chunks.length > 0) {
      deferredSpeechRef.current = null;
      speak(chunks);
    }
  };

  useEffect(() => {
    applyRef.current = apply;
    runActionRef.current = runAction;
    suspendRef.current = suspendAudio;
    resumeRef.current = resumeAudio;
    autoSendRef.current = autoSend;
    activeRef.current = active;
    voiceRef.current = voice;
    endRef.current = onEnd;
  });

  const holdLock = active && state.phase !== "ended";
  useEffect(() => {
    if (!holdLock) return;
    void api.wakeLock(true);
    return () => {
      void api.wakeLock(false);
    };
  }, [holdLock, api]);

  /* eslint-disable react-you-might-not-need-an-effect/no-event-handler -- the loop reacts to props and to the worker's pushed voice/reply state */
  useEffect(() => {
    if (disabledReason) {
      applyRef.current({ kind: "error", message: disabledReason });
      return;
    }
    if (stateRef.current.phase === "listening") runActionRef.current({ kind: "start-listening" });
  }, [disabledReason]);

  useEffect(() => {
    if (!active) suspendRef.current();
    else resumeRef.current();
  }, [active, disabledReason]);

  useEffect(() => {
    const onVisibility = () => {
      if (document.visibilityState === "hidden") suspendRef.current();
      else resumeRef.current();
    };
    document.addEventListener("visibilitychange", onVisibility);
    return () => document.removeEventListener("visibilitychange", onVisibility);
  }, []);

  useEffect(() => {
    if (autoSend || stateRef.current.phase !== "listening" || !stateRef.current.candidate) return;
    disarmQuietTimer();
    applyRef.current({ kind: "settle" });
  }, [autoSend]);

  useEffect(() => {
    if (state.phase !== "waiting") return;
    followVoice(sentIdRef.current);
  }, [state.phase, voice]);
  /* eslint-enable react-you-might-not-need-an-effect/no-event-handler */

  useEffect(
    () => () => {
      wantListeningRef.current = false;
      if (quietTimerRef.current !== null) window.clearTimeout(quietTimerRef.current);
      const recognition = recognitionRef.current;
      recognition?.abort();
      recognition?.dispose();
      speakingRef.current = false;
      void api.cancel();
      void api.wakeLock(false);
      endRef.current?.(sentIdRef.current || undefined);
    },
    [api],
  );

  const end = () => {
    disarmQuietTimer();
    applyRef.current({ kind: "end" });
    onEnd?.(sentIdRef.current || undefined);
  };
  const close = () => {
    wantListeningRef.current = false;
    disarmQuietTimer();
    recognitionRef.current?.abort();
    stopSpeaking();
    onEnd?.(sentIdRef.current || undefined);
    onClose();
  };
  const toggleAuto = () => {
    const next = !autoSend;
    setAutoSendOverride(next);
    onAutoSend?.(next);
  };

  return (
    <div data-testid="voice-mode" role="region" aria-label="Voice mode" className="p-3">
      <div className="flex items-center gap-2">
        <Mic className={`h-4 w-4 ${state.phase === "listening" ? "text-accent-500" : "text-text-muted"}`} aria-hidden />
        <span className="text-sm font-medium text-text-primary">Voice mode</span>
        <button
          type="button"
          onClick={close}
          aria-label="Close voice mode"
          title="Close voice mode"
          className="ml-auto inline-flex h-8 w-8 items-center justify-center rounded-lg text-text-secondary hover:bg-surface-800 hover:text-text-primary"
        >
          <X className="h-4 w-4" aria-hidden />
        </button>
      </div>

      <div className="mt-2 text-xs text-text-secondary" aria-live="polite">
        {state.phase === "ended"
          ? (state.error ?? "Voice mode ended.")
          : state.phase === "confirming"
            ? PHASE_COPY.confirming
            : state.phase === "waiting"
              ? PHASE_COPY.waiting
              : state.phase === "speaking"
                ? PHASE_COPY.speaking
                : autoSend
                  ? PHASE_COPY.listening
                  : PHASE_COPY.listeningManual}
      </div>

      {(state.phase === "listening" || state.phase === "confirming") && (
        <label className="mt-2 flex w-fit items-center gap-2 text-xs text-text-secondary">
          <input
            type="checkbox"
            checked={autoSend}
            onChange={toggleAuto}
            data-testid="voice-auto-send"
            className="h-3.5 w-3.5 accent-brand-500"
          />
          Send when I pause
        </label>
      )}

      {state.phase === "listening" && state.heard && (
        <div className="mt-1 text-sm text-text-secondary" data-testid="voice-heard">
          {state.heard}
        </div>
      )}

      {state.phase === "confirming" && state.candidate && (
        <div data-testid="voice-candidate" className="mt-2 rounded-lg border border-surface-700 bg-surface-900 px-3 py-2 text-sm text-text-primary">
          {state.candidate}
        </div>
      )}

      {state.phase === "speaking" && (
        <div className="mt-2 flex justify-end">
          <button
            type="button"
            onClick={end}
            className="inline-flex h-8 items-center gap-1.5 rounded-lg px-2 text-xs text-text-secondary hover:bg-surface-800 hover:text-text-primary"
          >
            <Volume2 className="h-3.5 w-3.5" aria-hidden />
            Stop
          </button>
        </div>
      )}

      <div className="mt-3 flex items-center justify-end gap-2">
        {(state.phase === "listening" || state.phase === "waiting") && (
          <button
            type="button"
            onClick={end}
            className="inline-flex h-9 items-center rounded-lg border border-surface-700 px-3 text-xs text-text-secondary hover:bg-surface-800 hover:text-text-primary"
          >
            End
          </button>
        )}
        {state.phase === "confirming" && (
          <>
            <button
              type="button"
              onClick={() => {
                resetTranscript();
                applyRef.current({ kind: "discard" });
              }}
              className="inline-flex h-9 items-center rounded-lg border border-surface-700 px-3 text-xs text-text-secondary hover:bg-surface-800 hover:text-text-primary"
            >
              Say again
            </button>
            <button
              type="button"
              onClick={() => applyRef.current({ kind: "confirm" })}
              className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-brand-500 px-3 text-xs font-medium text-text-on-brand hover:bg-brand-600"
            >
              <Check className="h-3.5 w-3.5" aria-hidden />
              Send
            </button>
          </>
        )}
        {state.phase === "ended" && (
          <button
            type="button"
            onClick={close}
            className="inline-flex h-9 items-center rounded-lg border border-surface-700 px-3 text-xs text-text-secondary hover:bg-surface-800 hover:text-text-primary"
          >
            Close
          </button>
        )}
      </div>
    </div>
  );
}
