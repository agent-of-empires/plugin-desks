// A text field that can be spoken into, drawn as aoe's own Compose sheet draws it: the microphone in the field's
// corner, and while it listens a row in the field with Cancel, the waveform, the time and Stop.
import clsx from "clsx";
import { LoaderCircle, Mic, Square, X } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState, type ComponentProps, type Ref } from "react";
import { boxOf, cancelSpeech, edited, focusField, leaveSpeech, replaced, retrySpeech, startSpeech, stopSpeech, useSpeech } from "../speech";
import { speakIn } from "../sheet";
import { useUnsent } from "../useUnsent";
import { Button, FIELD } from "./ui";

type Props = Omit<ComponentProps<"textarea">, "ref" | "onChange"> & {
  /** names the field among those that can be spoken into */
  field: string;
  /** takes its new text, typed or spoken */
  put: (text: string) => void;
  /** words the speech server should expect */
  hints?: string[];
  /** false: no microphone here */
  spoken?: boolean;
  boxRef?: Ref<HTMLTextAreaElement>;
  wrap?: string;
};

export function SpokenField({ field, put, hints, spoken = true, boxRef, wrap, className, onKeyDown, placeholder, ...rest }: Props) {
  const speech = useSpeech(field);
  const { busy, run, state, taken, problem } = speech;
  const { value } = rest;
  const offered = speech.offered && spoken;
  const root = useRef<HTMLDivElement>(null);
  const inside = useRef(false);
  const touched = useRef(false);
  const area = () => root.current!.querySelector("textarea")!;
  /** The cursor of a text box nobody was in yet is before its text. */
  const toEnd = (el: HTMLTextAreaElement) => {
    if (!touched.current) el.setSelectionRange(el.value.length, el.value.length);
    touched.current = true;
  };
  useUnsent(busy || !!problem?.retry);
  useEffect(() => () => leaveSpeech(field), [field]);
  useEffect(() => {
    // eslint-disable-next-line react-you-might-not-need-an-effect/no-event-handler
    if (typeof value === "string") replaced(field, value);
  }, [field, value]);
  // the button that was pressed is gone: the keys stay with the field, not with the card behind it
  useEffect(() => {
    const back = () => {
      if (inside.current && document.activeElement === document.body) focusField(area());
    };
    // from outside the page it takes no focus, but has it again once the page does
    if (document.hasFocus()) return back();
    addEventListener("focus", back, { once: true });
    return () => removeEventListener("focus", back);
  }, [state]);
  // the row makes the field taller, which can put Stop below the edge
  useLayoutEffect(() => {
    if (busy) root.current!.scrollIntoView?.({ block: "nearest" });
  }, [busy]);
  const press = () => {
    const el = area();
    const coarse = matchMedia("(pointer: coarse)").matches;
    // on a touch screen the text sheet opens and records, as a tap on the field opens it for typing
    if (field !== "sheet" && coarse) return speakIn(el, hints);
    toEnd(el);
    if (!coarse) focusField(el);
    startSpeech(field, boxOf(el, put), hints);
  };
  return (
    <div
      ref={root}
      data-recording={busy || undefined}
      className={clsx("relative scroll-mb-3", wrap)}
      onFocus={() => (inside.current = true)}
      onBlur={(e) => {
        if (e.relatedTarget && !e.currentTarget.contains(e.relatedTarget)) inside.current = false;
      }}
      onKeyDown={(e) => {
        if (!busy || e.key !== "Escape") return;
        e.stopPropagation();
        cancelSpeech(field);
      }}
    >
      <textarea
        ref={boxRef}
        {...rest}
        aria-readonly={busy || undefined}
        placeholder={busy ? "Listening…" : placeholder}
        onChange={(e) => put(edited(field, e.target.value))}
        onFocus={(e) => toEnd(e.currentTarget)}
        // Escape is the recording's while there is one
        onKeyDown={(e) => (busy && e.key === "Escape" ? undefined : onKeyDown?.(e))}
        className={clsx(FIELD, className, offered && !busy && "pr-11 tap:pr-13", busy && "min-h-26! resize-none! pb-11! text-transparent! caret-transparent! tap:min-h-30! tap:pb-14!")}
      />
      {run && <Spoken {...run} />}
      {offered && (
        // a press leaves the focus, and so a phone's keyboard, where it was
        <div
          data-mic-row
          onMouseDown={(e) => e.preventDefault()}
          className={clsx("absolute right-1.5 bottom-1.5 flex items-center gap-2 tap:right-1 tap:bottom-1", busy && "left-1.5 tap:left-1")}
        >
          <span role="status" className="sr-only">
            {state === "recording" ? "Listening" : state === "opening" ? "Opening the microphone" : state === "finishing" ? "Finishing the text" : ""}
          </span>
          {!run ? (
            <button type="button" data-mic aria-label="Dictate" title="Dictate" disabled={taken || rest.disabled} onClick={press} className={QUIET}>
              <Mic className="size-[18px] tap:size-[22px]" strokeWidth={1.75} aria-hidden />
            </button>
          ) : (
            <>
              <button type="button" aria-label="Cancel dictation" title="Cancel" onClick={() => cancelSpeech(field)} className={QUIET}>
                <X className="size-4 tap:size-5" aria-hidden />
              </button>
              {run.silent ? (
                <span role="alert" className="min-w-0 flex-1 text-xs leading-tight text-status-warning">
                  No sound yet. Is the right microphone on?
                </span>
              ) : (
                <Waveform levels={run.levels} still={state !== "recording"} />
              )}
              {state === "recording" ? (
                <>
                  <Elapsed />
                  <button type="button" aria-label="Stop dictating" title="Stop" onClick={stopSpeech} className={clsx(ROUND, "bg-status-error/15 text-status-error-text")}>
                    <Square className="size-3 fill-current tap:size-3.5" aria-hidden />
                  </button>
                </>
              ) : (
                <span className={ROUND}>
                  <LoaderCircle className="size-4 motion-safe:animate-spin" aria-hidden />
                </span>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}

const ROUND =
  "inline-flex size-8 shrink-0 cursor-pointer items-center justify-center rounded-full tap:size-11 focus-visible:outline-2 focus-visible:outline-accent-500";
const QUIET = clsx(ROUND, "text-text-secondary hover:bg-surface-700/50 hover:text-text-primary disabled:cursor-default disabled:opacity-45");

/** Lies over the box in the same type and shows its text, which a text box can't shade: words that may still change are
 *  lighter. The box keeps the text and the focus, with its own letters transparent, and
 *  its cursor, which does not follow the words drawn here. */
function Spoken({ before, draft, after, settled, text }: { before: string; draft: string; after: string; settled: number; text: string }) {
  const ref = useRef<HTMLDivElement>(null);
  const last = useRef<HTMLSpanElement>(null);
  useLayoutEffect(() => {
    const { current: el } = ref;
    const { current: word } = last;
    el!.scrollTop = word ? word.offsetTop + word.offsetHeight - el!.clientHeight : el!.scrollHeight;
  }, [text]);
  return (
    <div
      ref={ref}
      aria-hidden
      data-spoken
      className="pointer-events-none absolute inset-px bottom-11 overflow-hidden px-3 pt-2 text-sm wrap-break-word whitespace-pre-wrap text-text-primary tap:bottom-14 tap:text-base"
    >
      {draft ? before : text}
      {[...draft.matchAll(/\S+\s*/g)].map(({ 0: word, index }, i) => (
        <span key={i} ref={index + word.length === draft.length ? last : undefined} className={clsx("transition-colors duration-150 motion-safe:animate-[fade-in_150ms_ease-out]", index >= settled && "text-text-dim")}>
          {word}
        </span>
      ))}
      {draft && after}
    </div>
  );
}

function Elapsed() {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    const started = Date.now();
    const timer = setInterval(() => setSeconds(Math.floor((Date.now() - started) / 1000)), 250);
    return () => clearInterval(timer);
  }, []);
  return (
    <span aria-hidden data-elapsed className="shrink-0 text-xs text-text-secondary tabular-nums">
      {`${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`}
    </span>
  );
}

/** aoe sends a level about every 85 ms; each is one bar. */
const BAR_MS = 85;
const STEP = 5;
const BAR = 2.5;

/** The loudness of the last seconds, newest on the right. Silence is a row of dots. */
function Waveform({ levels, still }: { levels: readonly number[]; still: boolean }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const canvas = ref.current!;
    const paint = canvas.getContext("2d");
    if (!paint) return;
    const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
    let frame = 0;
    let bars = 0;
    let since = 0;
    const draw = (now: number) => {
      frame = requestAnimationFrame(draw);
      if (levels.length !== bars) {
        // without motion it moves on twice a second instead of gliding
        if (calm && levels.length - bars < 500 / BAR_MS) return;
        bars = levels.length;
        since = now;
      }
      const { clientWidth: width, clientHeight: height } = canvas;
      const scale = devicePixelRatio;
      if (canvas.width !== Math.round(width * scale)) canvas.width = Math.round(width * scale);
      if (canvas.height !== Math.round(height * scale)) canvas.height = Math.round(height * scale);
      paint.setTransform(scale, 0, 0, scale, 0, 0);
      paint.clearRect(0, 0, width, height);
      paint.fillStyle = getComputedStyle(canvas).color;
      const glide = calm ? 0 : Math.min(1, (now - since) / BAR_MS) * STEP;
      for (let i = 0; i * STEP < width + STEP; i++) {
        const level = levels[bars - 1 - i] ?? 0;
        const tall = Math.max(BAR, level * height);
        paint.globalAlpha = level ? 1 : 0.4;
        paint.beginPath();
        paint.roundRect(width - i * STEP - glide, (height - tall) / 2, BAR, tall, BAR / 2);
        paint.fill();
      }
    };
    frame = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(frame);
  }, [levels]);
  return (
    <span aria-hidden className={clsx("relative h-7 min-w-0 flex-1 text-text-primary transition-opacity", still && "opacity-40")}>
      {/* out of the flow: its pixel width must not push the row wider */}
      <canvas ref={ref} className="absolute inset-0 size-full" />
    </span>
  );
}

/** What went wrong with the field's recording. */
export function SpokenProblem({ field }: { field: string }) {
  const { problem } = useSpeech(field);
  if (!problem) return null;
  return (
    <p role="alert" className="m-0 flex flex-wrap items-center gap-2 text-xs text-status-error-text">
      {problem.text}
      {problem.retry && (
        <Button small onClick={retrySpeech}>
          Try again
        </Button>
      )}
    </p>
  );
}
