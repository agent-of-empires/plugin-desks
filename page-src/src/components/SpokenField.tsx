// A text field that can be spoken into: the microphone in its corner, and while it listens a strip kept free, where aoe
// draws the row of its own message boxes (Cancel, the waveform, the time, Stop, and the arrow that sends).
import clsx from "clsx";
import { Mic } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, type ComponentProps, type ReactNode, type Ref } from "react";
import { boxOf, cancelSpeech, edited, focusField, leaveSpeech, placeSpeech, replaced, startSpeech, useSpeech } from "../speech";
import { attaches, senderOf, senders, speakIn, type Attach } from "../sheet";
import { useUnsent } from "../useUnsent";
import { AttachLine, Clip, DropBox, Tiles } from "./Attach";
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
  /** the box takes files: a paper clip under it */
  attach?: Attach;
  /** the paper clip in the box instead, which has one line */
  inline?: boolean;
  /** what stands along the box's lower edge, inside its frame: a hint at the left, and at the right, after the microphone, buttons */
  foot?: { hint: ReactNode; end: ReactNode };
};

export function SpokenField({ field, put, onSend, hints, spoken = true, boxRef, wrap, attach, inline, foot, className, onKeyDown, placeholder, ...rest }: Props) {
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
      className={clsx(
        "inline-flex size-8 cursor-pointer items-center justify-center rounded-full text-text-secondary hover:bg-surface-700/50 hover:text-text-primary focus-visible:outline-2 focus-visible:outline-accent-500 disabled:cursor-default disabled:opacity-45 tap:size-11",
        foot ? "flex-none" : "absolute right-1.5 bottom-1.5 tap:right-1 tap:bottom-1",
      )}
    >
      <Mic className="size-[18px] tap:size-[22px]" strokeWidth={1.75} aria-hidden />
    </button>
  );
  const box = (
    <div
      ref={root}
      data-recording={busy || undefined}
      className={clsx("relative scroll-mb-3", attach ? "min-h-0 min-w-0" : wrap)}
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
        className={clsx(FIELD, className, offered && !row && !foot && "pr-11 tap:pr-13", foot && "border-transparent! bg-transparent! outline-none!", attach && inline && !row && "pl-10 tap:pl-12", row && "min-h-26! resize-none! pb-11! tap:min-h-30! tap:pb-14!", busy && "text-transparent! caret-transparent!")}
      />
      {attach && inline && !row && <Clip attach={attach} disabled={rest.disabled} className="absolute bottom-1.5 left-1 tap:bottom-1 tap:left-0.5" />}
      {run && <Spoken {...run} />}
      {row && <Row />}
      {!foot && mic}
    </div>
  );
  if (!attach) return box;
  if (foot)
    return (
      <DropBox attach={attach} className={clsx("border border-brand-500 bg-surface-850 ring-3 ring-brand-500/20", wrap)}>
        {box}
        <Tiles attach={attach} className="px-2 pt-1" />
        <AttachLine attach={attach} className="px-3 pt-1" />
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1 px-1.5 pb-1.5">
          <Clip attach={attach} disabled={rest.disabled} />
          <span className="min-w-0 flex-[1_1_9rem] text-xs text-text-secondary">{foot.hint}</span>
          <span className="ml-auto flex items-center gap-2">
            {mic}
            {foot.end}
          </span>
        </div>
      </DropBox>
    );
  if (inline)
    return (
      <DropBox attach={attach} className={wrap}>
        {box}
        <Tiles attach={attach} className="mt-1 pl-1" />
        <AttachLine attach={attach} className="mt-1.5" />
      </DropBox>
    );
  return (
    // on its side a phone has no room under the text: there the files are beside it
    <DropBox attach={attach} className={clsx(wrap, sheet && "grid grid-rows-[minmax(0,1fr)_auto] landscape:grid-cols-[auto_minmax(0,1fr)] landscape:grid-rows-1 landscape:gap-2")}>
      {box}
      <div className={clsx("flex min-w-0 items-center gap-2 pt-1 tap:pt-1.5", sheet && "landscape:order-first landscape:items-start landscape:pt-0")}>
        <Clip attach={attach} disabled={rest.disabled} />
        <Tiles attach={attach} small={sheet} className={clsx(sheet && "landscape:flex-nowrap")} />
      </div>
      {!sheet && <AttachLine attach={attach} className="pt-1.5" />}
    </DropBox>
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
