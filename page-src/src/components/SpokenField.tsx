// A text field that can be spoken into: the microphone in its corner, and while it listens a strip kept free, where aoe
// draws the row of its own message boxes (Cancel, the waveform, the time, Stop, and the arrow that sends).
import clsx from "clsx";
import { Mic } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, type ComponentProps, type FocusEvent, type KeyboardEvent, type Ref } from "react";
import { boxOf, cancelSpeech, edited, focusField, leaveSpeech, placeSpeech, replaced, startSpeech, useSpeech } from "../speech";
import { attaches, senderOf, senders, speakIn, type Attach } from "../sheet";
import { useAny } from "../useAttached";
import { useUnsent } from "../useUnsent";
import { AttachButton, AttachLine, DropBox, IN_BOX, Tiles } from "./Attach";
import { FIELD, FIELD_FRAME, FIELD_TEXT } from "./ui";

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
  /** the box takes files: they and the button for them are in it */
  attach?: Attach;
  /** a box of one line, with the buttons at its ends until it has files; its hint stays on that line, or the first
   *  letter would make the box lower and move the card */
  inline?: boolean;
};

export function SpokenField({ field, put, onSend, hints, spoken = true, boxRef, wrap, attach, inline, className, onKeyDown, placeholder, ...rest }: Props) {
  const speech = useSpeech(field);
  const any = useAny(attach);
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
    if (attach) attaches.set(area(), attach);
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
  const sheet = field === "sheet";
  // one line has the buttons at its ends; with files the text has the width, and the buttons a row of their own
  const line = inline && !any;
  const frame = !!attach;
  const around = {
    ref: root,
    "data-recording": busy || undefined,
    onFocus: () => {
      inside.current = true;
    },
    onBlur: (e: FocusEvent<HTMLDivElement>) => {
      if (e.relatedTarget && !e.currentTarget.contains(e.relatedTarget)) inside.current = false;
    },
    onKeyDown: (e: KeyboardEvent) => {
      if (!busy || e.key !== "Escape") return;
      e.stopPropagation();
      cancelSpeech(field);
    },
  };
  const text = (
    <>
      <textarea
        ref={boxRef}
        {...rest}
        aria-readonly={busy || undefined}
        placeholder={busy ? "Listening…" : placeholder}
        onChange={(e) => put(edited(field, e.target.value))}
        onFocus={(e) => toEnd(e.currentTarget)}
        // Escape is the recording's while there is one
        onKeyDown={(e) => (busy && e.key === "Escape" ? undefined : onKeyDown?.(e))}
        className={clsx(frame ? `${FIELD_TEXT} bg-transparent outline-none` : FIELD, className, line && !row && "pl-1.5", inline && "placeholder-shown:overflow-hidden placeholder-shown:text-ellipsis placeholder-shown:whitespace-nowrap", !frame && offered && !row && "pr-11 tap:pr-13", row && "min-h-26! resize-none! pb-11! tap:min-h-30! tap:pb-14!", busy && "text-transparent! caret-transparent!")}
      />
      {run && <Spoken {...run} framed={frame} />}
      {row && <Row />}
    </>
  );
  const mic = offered && !row && (
    // a press leaves the focus, and so a phone's keyboard, where it was
    <button
      type="button"
      data-mic
      aria-label="Dictate"
      title="Dictate"
      disabled={taken || rest.disabled}
      onMouseDown={(e) => e.preventDefault()}
      onClick={press}
      className={clsx(IN_BOX, frame ? AT[line ? "line" : sheet ? "sheet" : "tall"].mic : "absolute right-1.5 bottom-1.5 tap:right-1 tap:bottom-1")}
    >
      <Mic className="size-[18px] tap:size-[22px]" strokeWidth={1.75} aria-hidden />
    </button>
  );
  if (!attach)
    return (
      <div {...around} className={clsx("relative scroll-mb-3", wrap)}>
        {text}
        {mic}
      </div>
    );
  const at = AT[line ? "line" : sheet ? "sheet" : "tall"];
  return (
    <DropBox attach={attach} className={wrap}>
      <div
        {...around}
        // beside the buttons is still the box: a press there goes to the text, and never shuts a phone's keyboard
        onMouseDown={(e) => {
          const on = e.target as Element; // which can be in a picture that is open over the page
          if (!e.currentTarget.contains(on) || on.closest("textarea, button, li")) return;
          e.preventDefault();
          if (sheet || !matchMedia("(pointer: coarse)").matches) area().focus({ preventScroll: true });
        }}
        className={clsx("grid min-w-0 scroll-mb-3 cursor-text has-[textarea:focus-visible]:outline-2 has-[textarea:focus-visible]:outline-accent-500", FIELD_FRAME, at.box)}
      >
        <div className={clsx("relative min-h-0 min-w-0", at.text)}>{text}</div>
        <Tiles attach={attach} small={sheet} className={clsx("mx-3 mt-1 mb-1", at.files)} />
        {!row && <AttachButton attach={attach} disabled={rest.disabled} className={at.add} />}
        {mic}
      </div>
      {!sheet && <AttachLine attach={attach} className="mt-1.5" />}
    </DropBox>
  );
}

/** Where the parts of a box that takes files are. The button that attaches is always at the lower left, the microphone at
 *  the lower right, and the files over them. A phone on its side has height for one row only. */
const AT = {
  line: {
    box: "grid-cols-[auto_minmax(0,1fr)_auto] items-end",
    text: "col-start-2",
    files: "",
    add: "col-start-1 row-start-1 m-0.5 tap:m-px",
    mic: "col-start-3 row-start-1 m-0.5 tap:m-px",
  },
  tall: {
    box: "grid-cols-[auto_minmax(0,1fr)_auto]",
    text: "col-span-3",
    files: "col-span-3",
    add: "col-start-1 row-start-3 m-0.5 tap:m-px",
    mic: "col-start-3 row-start-3 m-0.5 tap:m-px",
  },
  sheet: {
    box: "h-full grid-cols-[auto_minmax(0,1fr)_auto] grid-rows-[minmax(0,1fr)_auto_auto] landscape:grid-cols-[auto_auto_minmax(0,1fr)_auto] landscape:grid-rows-1 landscape:items-end",
    text: "col-span-3 landscape:col-span-1 landscape:col-start-3 landscape:h-full",
    files: "col-span-3 landscape:col-span-1 landscape:col-start-2 landscape:row-start-1 landscape:flex-nowrap",
    add: "col-start-1 row-start-3 m-px landscape:row-start-1",
    mic: "col-start-3 row-start-3 m-px landscape:col-start-4 landscape:row-start-1",
  },
};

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
function Spoken({ before, draft, after, settled, text, framed }: { before: string; draft: string; after: string; settled: number; text: string; framed: boolean }) {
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
      // over the text of a box with a border of its own it leaves that free
      className={clsx("pointer-events-none absolute bottom-11 overflow-hidden px-3 pt-2 text-sm wrap-break-word whitespace-pre-wrap text-text-primary tap:bottom-14 tap:text-base", framed ? "inset-x-0 top-0" : "inset-x-px top-px")}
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
