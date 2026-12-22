// A text field that can be spoken into: the microphone in its corner, and while it listens a strip kept free, where aoe
// draws the row of its own message boxes (Cancel, the waveform, the time, Stop, and the arrow that sends).
import clsx from "clsx";
import { Mic } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, type ComponentProps, type Ref } from "react";
import { boxOf, cancelSpeech, edited, focusField, leaveSpeech, placeSpeech, replaced, startSpeech, useSpeech } from "../speech";
import { senderOf, senders, speakIn } from "../sheet";
import { useUnsent } from "../useUnsent";
import { FIELD } from "./ui";

type Props = Omit<ComponentProps<"textarea">, "ref" | "onChange"> & {
  /** names the field among those that can be spoken into */
  field: string;
  /** takes its new text, typed or spoken */
  put: (text: string) => void;
  /** sends the field's text alone; without it the field is part of a longer form, and aoe's row has no arrow */
  onSend?: () => void;
  /** words the speech server should expect */
  hints?: string[];
  /** false: no microphone here */
  spoken?: boolean;
  boxRef?: Ref<HTMLTextAreaElement>;
  wrap?: string;
};

export function SpokenField({ field, put, onSend, hints, spoken = true, boxRef, wrap, className, onKeyDown, placeholder, ...rest }: Props) {
  const speech = useSpeech(field);
  const { busy, run, row, state, taken } = speech;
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
  const sender = useRef(onSend);
  useLayoutEffect(() => {
    sender.current = onSend;
    if (onSend) senders.set(area(), sender);
    else senders.delete(area());
  });
  useUnsent(row);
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
  // the strip makes the field taller, which can put Stop below the edge
  useLayoutEffect(() => {
    if (row) root.current!.scrollIntoView?.({ block: "nearest" });
  }, [row]);
  const press = () => {
    const el = area();
    const coarse = matchMedia("(pointer: coarse)").matches;
    // on a touch screen the text sheet opens and records, as a tap on the field opens it for typing
    if (field !== "sheet" && coarse) return speakIn(el, hints);
    toEnd(el);
    if (!coarse) focusField(el);
    startSpeech(field, boxOf(el, put), hints, senderOf(el));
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
        className={clsx(FIELD, className, offered && !row && "pr-11 tap:pr-13", row && "min-h-26! resize-none! pb-11! tap:min-h-30! tap:pb-14!", busy && "text-transparent! caret-transparent!")}
      />
      {run && <Spoken {...run} />}
      {row && <Row />}
      {offered && !row && (
        // a press leaves the focus, and so a phone's keyboard, where it was
        <button
          type="button"
          data-mic
          aria-label="Dictate"
          title="Dictate"
          disabled={taken || rest.disabled}
          onMouseDown={(e) => e.preventDefault()}
          onClick={press}
          className="absolute right-1.5 bottom-1.5 inline-flex size-8 cursor-pointer items-center justify-center rounded-full text-text-secondary hover:bg-surface-700/50 hover:text-text-primary focus-visible:outline-2 focus-visible:outline-accent-500 disabled:cursor-default disabled:opacity-45 tap:right-1 tap:bottom-1 tap:size-11"
        >
          <Mic className="size-[18px] tap:size-[22px]" strokeWidth={1.75} aria-hidden />
        </button>
      )}
    </div>
  );
}

/** The room for aoe's row. While something lies over it, or it is scrolled away, aoe draws the row under the page. */
function Row() {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let frame = 0;
    let told = "";
    const look = () => {
      frame = requestAnimationFrame(look);
      const { x, y, width, height } = ref.current!.getBoundingClientRect();
      const seen = [x + 1, x + width - 1].every((at) => document.elementFromPoint(at, y + height / 2) === ref.current);
      const strip = seen ? { x, y, width, height } : null;
      const now = JSON.stringify(strip);
      if (now !== told) placeSpeech(strip);
      told = now;
    };
    look();
    return () => cancelAnimationFrame(frame);
  }, []);
  return <div ref={ref} data-row className="absolute inset-x-1.5 bottom-1.5 h-8 tap:inset-x-1 tap:bottom-1 tap:h-11" />;
}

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

/** Why aoe did not start a recording for the field. */
export function SpokenProblem({ field }: { field: string }) {
  const { refused } = useSpeech(field);
  return refused ? (
    <p role="alert" className="m-0 text-xs text-status-error-text">
      {refused}
    </p>
  ) : null;
}
