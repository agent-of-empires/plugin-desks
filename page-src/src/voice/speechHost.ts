import type { DeskVoiceApi } from "../types";

export interface SpeechRecognitionResultLike {
  isFinal: boolean;
  0: { transcript: string };
}

export interface SpeechRecognitionEventLike {
  resultIndex: number;
  results: ArrayLike<SpeechRecognitionResultLike>;
}

export interface SpeechErrorLike {
  error: string;
}

export interface SpeechRecognitionLike {
  continuous: boolean;
  interimResults: boolean;
  lang: string;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  onerror: ((event: SpeechErrorLike) => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
  dispose(): void;
}

function errorText(e: unknown): string {
  const b = e as { message?: string; code?: string } | undefined;
  return (b && (b.message || b.code)) || String(e);
}

/** A SpeechRecognition-shaped adapter over the dashboard's capability-gated speech bridge. */
export function bridgeRecognition(api: DeskVoiceApi): SpeechRecognitionLike {
  const off = api.onSpeech((event) => {
    if (event.type === "result") {
      const results = event.results.map((r) => ({ isFinal: r.isFinal, 0: { transcript: r.transcript } }));
      recognition.onresult?.({ resultIndex: event.resultIndex, results });
    } else if (event.type === "error") {
      recognition.onerror?.({ error: event.error });
    } else {
      recognition.onend?.();
    }
  });
  const recognition: SpeechRecognitionLike = {
    continuous: true,
    interimResults: true,
    lang: navigator.language || document.documentElement.lang || "en-US",
    onresult: null,
    onerror: null,
    onend: null,
    start() {
      void api.start(this.lang).catch((e) => this.onerror?.({ error: errorText(e) }));
    },
    stop() {
      void api.stop();
    },
    abort() {
      void api.abort();
    },
    dispose() {
      off();
    },
  };
  return recognition;
}
