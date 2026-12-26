import clsx from "clsx";
import { Check, ChevronDown, ChevronRight, ChevronUp, Copy, LoaderCircle } from "lucide-react";
import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type ComponentProps,
  type CSSProperties,
  type ReactNode,
  type RefObject,
} from "react";
import { goesTo, webUrl } from "../links";
import { dueText, overLine, tooMany, when } from "../model";
import type { DoneRows } from "../types";
import { WebLink } from "./WebLink";

// Surfaces after aoe's web/src/lib/surfaces.ts: 8px controls, 12px cards, 32px desktop buttons
// and 44px phone tap targets.
type Intent = "go" | "stop" | "say";

/** Filled primary buttons by intent; each fill takes the theme's text colour for it, so the
 *  label meets WCAG AA on any theme aoe pushes. */
const FILL: Record<Intent, string> = {
  go: "border-brand-500 bg-brand-500 text-text-on-brand enabled:hover:border-brand-600 enabled:hover:bg-brand-600",
  stop: "border-status-error bg-status-error text-text-on-status-error enabled:hover:brightness-110",
  say: "border-accent-500 bg-accent-500 text-text-on-accent enabled:hover:brightness-110",
};

/** What a desk finished today: a count, which opens to the last ones, each with its result. */
export function DoneToday({ done, open, className }: { done: DoneRows; open: (key: string) => void; className?: string }) {
  const [shown, setShown] = useState(false);
  const rows = done.rows || [];
  const more = done.n - rows.length;
  const line = "cursor-pointer rounded-md text-left hover:text-text-primary focus-visible:outline-2 focus-visible:outline-accent-500 tap:min-h-11";
  return (
    <div data-done className={clsx("text-xs text-text-secondary", className)}>
      <button type="button" aria-expanded={shown} onClick={() => setShown(!shown)} className={clsx(line, "inline-flex items-center gap-1")}>
        {shown ? <ChevronDown size={13} aria-hidden /> : <ChevronRight size={13} aria-hidden />}
        {`${done.n} done today`}
      </button>
      {shown && (
        <ul aria-label="Done today" className="m-0 list-none p-0">
          {rows.map((x) => (
            <li key={x.key}>
              <button type="button" title={x.title} onClick={() => open(x.key)} className={clsx(line, "flex w-full min-w-0 items-start gap-1.5 py-1")}>
                <Check size={13} aria-hidden className="mt-0.5 flex-none text-status-running" />
                <span className="min-w-0">
                  <span className="line-clamp-2 text-text-primary">{x.title}</span>
                  {x.result && <span className="line-clamp-2">{x.result}</span>}
                </span>
              </button>
            </li>
          ))}
          {more > 0 && <li className="py-1 pl-5">{`+${more} more on the desk`}</li>}
        </ul>
      )}
    </div>
  );
}

/** One of a few, side by side, as radios: Tab and the arrow keys work as anywhere. */
export function Switch({ name, label, options, disabled }: {
  name: string;
  /** its accessible name; none: the group around it has one */
  label?: string;
  options: { label: string; on: boolean; pick: () => void }[];
  disabled?: boolean;
}) {
  return (
    <span role={label && "radiogroup"} aria-label={label} className="inline-flex justify-self-start rounded-lg border border-surface-700 p-0.5 whitespace-nowrap">
      {options.map((o) => (
        <label
          key={o.label}
          className="cursor-pointer rounded-md px-2 py-0.5 hover:text-text-primary has-checked:bg-surface-700 has-checked:font-medium has-checked:text-text-primary has-focus-visible:outline-2 has-focus-visible:outline-accent-500 has-disabled:cursor-default tap:py-2.5 phone:inline-flex phone:min-h-11 phone:items-center"
        >
          <input type="radio" name={name} className="sr-only" checked={o.on} disabled={disabled} onChange={o.pick} />
          {o.label}
        </label>
      ))}
    </span>
  );
}

export function Button({
  main,
  tone = "go",
  small,
  pending,
  className,
  children,
  onClick,
  ...rest
}: ComponentProps<"button"> & {
  main?: boolean;
  /** the primary's intent, which picks its fill */
  tone?: Intent;
  small?: boolean;
  /** Waiting for what the button acts on (the card's full draft): it keeps its look but does
   *  nothing, and the main button shows a small spinner. No grey flash while a card opens.
   *  "sending": this is the button that was pressed, and its action is on its way: it spins,
   *  whichever button it is. "quiet": inert with no spinner. */
  pending?: boolean | "quiet" | "sending";
}) {
  return (
    <button
      type="button"
      {...rest}
      aria-disabled={pending ? true : rest["aria-disabled"] || undefined}
      aria-busy={pending ? true : undefined}
      onClick={pending ? (e) => e.preventDefault() : onClick}
      className={clsx(
        pending && "cursor-progress",
        "inline-flex shrink-0 cursor-pointer items-center justify-center gap-1.5 rounded-lg border font-medium whitespace-nowrap transition-colors",
        "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent-500",
        "disabled:cursor-default disabled:opacity-45",
        small
          ? "h-7 px-2.5 text-xs tap:h-11 tap:px-3.5"
          : "h-8 px-3 text-note tap:h-11 tap:px-4",
        main
          ? FILL[tone]
          : "border-surface-700 bg-surface-800 text-text-primary enabled:hover:border-surface-600 enabled:hover:bg-surface-700",
        className,
      )}
    >
      {((pending === true && main) || pending === "sending") && (
        <LoaderCircle size={12} className="animate-spin motion-reduce:animate-none" aria-hidden />
      )}
      {children}
    </button>
  );
}

/** The button under a text that was cut. `what`: the text's name. */
export function ShowAll({ all, onClick, what, className }: { all: boolean; onClick: () => void; what: string; className?: string }) {
  const label = all ? "Show less" : "Show all";
  const Icon = all ? ChevronUp : ChevronDown;
  return (
    <Button small data-show-all aria-expanded={all} aria-label={`${label} of ${what}`} onClick={onClick} className={className}>
      {label}
      <Icon size={14} aria-hidden />
    </Button>
  );
}

/** A text of which three lines show while `on`, the last one faded, with Show all under it and `beside` next to that.
 *  Whether lines are hidden is measured: the same text fits on a wide card and not on a phone. */
export function CutText({ on = true, what, beside, className, children, ...rest }: ComponentProps<"p"> & { on?: boolean; what: string; beside?: ReactNode }) {
  const ref = useRef<HTMLParagraphElement>(null);
  const [all, setAll] = useState(false);
  const [over, setOver] = useState(false);
  const clamped = on && !all;
  useLayoutEffect(() => {
    const e = ref.current;
    if (!e || !clamped) return;
    const measure = () => setOver(e.scrollHeight > e.clientHeight + 1);
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(measure);
    ro.observe(e);
    return () => ro.disconnect();
  }, [clamped, children]);
  const cut = on && over;
  return (
    <>
      <p
        ref={ref}
        {...rest}
        className={clsx("m-0 whitespace-pre-wrap [overflow-wrap:anywhere]", clamped && "line-clamp-3", clamped && cut && "fade-last", className)}
      >
        {children}
      </p>
      {(cut || beside) && (
        <span className="mt-2 flex gap-2">
          {cut && <ShowAll all={all} onClick={() => setAll(!all)} what={what} />}
          {beside}
        </span>
      )}
    </>
  );
}

/** Under a field whose text is too long to send. */
export function TooLong({ text, max, className }: { text: string; max?: number; className?: string }) {
  const over = tooMany(text, max);
  if (!over) return null;
  return (
    <p role="alert" data-too-long className={clsx("m-0 text-xs text-status-error-text", className)}>
      {overLine(over, max)}
    </p>
  );
}

/** The text of a field, for one whose frame holds more than the text. It grows with its text and then scrolls, so it has no
 *  handle to drag; only a browser that can't grow it shows one. `--rows`: its lines while it is empty (SpokenField.tsx). */
export const FIELD_TEXT = "block field-sizing-content max-h-[40vh] min-h-[max(4rem,calc(var(--rows,2)*1lh+1rem))] w-full resize-y supports-[field-sizing:content]:resize-none px-3 py-2 text-sm text-text-primary placeholder:text-text-dim tap:text-base";
export const FIELD_FRAME = "rounded-lg border border-surface-700 bg-surface-850";
/** A box to write in. */
export const FIELD = `${FIELD_TEXT} ${FIELD_FRAME} focus-visible:outline-2 focus-visible:outline-accent-500`;

export type Tone = "ok" | "warn" | "err" | "none";

const TONE: Record<Tone, string> = {
  ok: "border-status-running/45 bg-status-running/10 text-status-running",
  warn: "border-status-warning/45 bg-status-warning/10 text-status-warning",
  err: "border-status-error/45 bg-status-error/10 text-status-error-text",
  none: "border-surface-600 text-text-secondary",
};

export function Chip({
  tone = "none",
  children,
  className,
}: {
  tone?: Tone;
  children: ReactNode;
  className?: string;
}) {
  return (
    <span
      data-chip
      className={clsx(
        "mr-2 inline-flex h-[18px] items-center rounded-full border px-2 align-[1px] font-mono text-2xs leading-none font-medium whitespace-nowrap",
        TONE[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}

/** Copy text: the frame's permissions policy usually blocks the Clipboard API, so a
 *  selected off-screen textarea and execCommand go first. */
async function copyText(text: string) {
  const t = document.createElement("textarea");
  t.value = text;
  t.setAttribute("readonly", "");
  t.style.cssText = "position:fixed;left:-9999px;top:0;opacity:0";
  document.body.appendChild(t);
  t.select();
  let ok: boolean;
  try {
    ok = document.execCommand("copy");
  } catch {
    ok = false;
  }
  t.remove();
  if (!ok && navigator.clipboard) {
    try {
      await navigator.clipboard.writeText(text);
      ok = true;
    } catch {
      ok = false;
    }
  }
  return ok;
}

/** A copy button for a URL, with the full URL as its tooltip. */
export function CopyLink({ url, className }: { url: string; className?: string }) {
  const [done, setDone] = useState<"" | "ok" | "no">("");
  const copy = async () => {
    setDone((await copyText(url)) ? "ok" : "no");
    window.setTimeout(() => setDone(""), 1500);
  };
  return (
    <button
      type="button"
      onClick={copy}
      title={done === "no" ? "Copy failed: select the link and press ⌘C" : `Copy ${url}`}
      aria-label={`Copy ${url}`}
      data-copy={url}
      className={clsx(
        "relative grid size-6 flex-none cursor-pointer place-items-center rounded-md text-text-muted hover:bg-surface-800 hover:text-text-primary focus-visible:outline-2 focus-visible:outline-accent-500 tap:size-11",
        className,
      )}
    >
      {done === "ok" ? <Check size={13} aria-hidden /> : <Copy size={13} aria-hidden />}
      <span className="sr-only" aria-live="polite">
        {done === "ok" ? "Copied" : done === "no" ? "Copy failed" : ""}
      </span>
    </button>
  );
}

const KIND: Record<string, string> = { pull: "PR", issues: "Issue", discussions: "Discussion" };

/** An item's link, opened in a new tab, with a copy button beside it: the full address is the tooltip and what gets
 *  copied. With no label it is named by where it goes, "PR acme/widgets#17", or "PR #17" in the item's own `repo`.
 *  A `label` says what it is for, and where it goes shows beside it. */
export function ShortLink({
  url,
  repo,
  className,
  label,
}: {
  url?: string;
  repo?: string;
  className?: string;
  label?: string;
}) {
  const to = webUrl(url);
  if (to?.protocol !== "https:") return null;
  const goes = goesTo("", to);
  const n = /^(.+)(#\d+)$/.exec(goes);
  const text = label || (n ? `${KIND[to.pathname.split("/")[3]]} ${n[1] === repo ? "" : n[1]}${n[2]}` : goes);
  return (
    <span className={clsx("inline-flex max-w-full flex-wrap items-center gap-x-0.5 align-middle", className)}>
      <WebLink
        url={to.href}
        data-pr-link
        className="rounded-sm font-mono text-xs [overflow-wrap:anywhere] text-text-secondary underline-offset-2 select-text hover:text-text-primary hover:underline focus-visible:outline-2 focus-visible:outline-accent-500"
      >
        {text}
      </WebLink>
      {label && <span className="md-real mx-1 text-xs font-normal">({goes})</span>}
      <CopyLink url={to.href} />
    </span>
  );
}

/** A folded block: one line (label and chips) that opens to its content. Starts closed;
 *  the open state is kept per card in the desk state. */
export function Fold({
  open,
  held,
  onToggle,
  label,
  chips,
  children,
}: {
  open: boolean;
  /** it can't be folded away now */
  held?: boolean;
  onToggle: (open: boolean) => void;
  label: ReactNode;
  chips?: ReactNode;
  children: ReactNode;
}) {
  return (
    <details
      open={open}
      onToggle={(e) => {
        const o = (e.currentTarget as HTMLDetailsElement).open;
        if (o !== open) onToggle(o);
      }}
      className="border-t border-surface-700 first:border-t-0"
    >
      <summary onClick={held ? (e) => e.preventDefault() : undefined} className="flex min-h-9 cursor-pointer list-none items-center gap-1.5 text-note font-medium text-text-secondary hover:text-text-primary focus-visible:outline-2 focus-visible:outline-accent-500 tap:min-h-11 [&::-webkit-details-marker]:hidden">
        <ChevronRight size={14} aria-hidden className={clsx("flex-none transition-transform", open && "rotate-90")} />
        {label}
        {chips && <span className="ml-1 inline-flex items-center gap-1">{chips}</span>}
      </summary>
      <div className="pb-3 pl-5 text-sm max-sm:pl-0">{children}</div>
    </details>
  );
}

export function Note({
  children,
  className,
  title,
}: {
  children: ReactNode;
  className?: string;
  title?: string;
}) {
  return (
    <p className={clsx("m-0 text-note text-text-secondary", className)} title={title}>
      {children}
    </p>
  );
}

/** A button label: in full on a desktop, as a small caption under the icon on a phone. */
export function Label({ full, short }: { full: string; short?: string }) {
  return (
    <>
      <span className="phone:hidden">{full}</span>
      <span className="hidden text-[10px] leading-none font-normal phone:block">{short || full}</span>
    </>
  );
}

export function Msg({
  children,
  className,
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <p
      className={clsx(
        "m-0 text-note font-medium whitespace-pre-wrap text-status-error-text",
        className,
      )}
    >
      {children}
    </p>
  );
}

/** When something promised is due, or how late it is. */
export const DueChip = ({ at, late }: { at: string; late?: boolean }) => (
  <span
    data-due={late ? "late" : "open"}
    title={when(at)}
    className={clsx(
      "inline-flex h-[18px] flex-none items-center rounded-full border px-1.5 font-mono text-2xs leading-none",
      late ? "border-status-error-text/50 text-status-error-text" : "border-surface-600 text-text-secondary",
    )}
  >
    {dueText(at, late)}
  </span>
);

/** A panel that opens under the control that owns it (the desk's status and warnings), as
 *  aoe's dropdowns do: Escape or a click outside closes it and focus goes back to the control.
 *  Over the control instead when that is in the lower half of the frame.
 *  Fixed to the frame, so a pane's overflow never clips it; under 640px it spans the width. */
export function Popover({
  anchor,
  open,
  onClose,
  label,
  id,
  align = "end",
  top,
  menu,
  className,
  children,
}: {
  anchor: RefObject<HTMLElement | null>;
  open: boolean;
  onClose: () => void;
  label: string;
  id?: string;
  align?: "start" | "end";
  /** at the top of the frame, for a button that can be anywhere on it */
  top?: boolean;
  /** a list of choices (Menu.tsx): as wide as they are, also on a phone */
  menu?: boolean;
  className?: string;
  children: ReactNode;
}) {
  const panel = useRef<HTMLDivElement>(null);
  const [pos, setPos] = useState<CSSProperties | null>(null);
  useLayoutEffect(() => {
    if (!open || !anchor.current) return;
    const place = () => {
      const r = anchor.current!.getBoundingClientRect();
      const narrow = !menu && innerWidth < 640;
      const y = top ? { top: 8 } : r.top > innerHeight / 2 ? { bottom: innerHeight - r.top + 6 } : { top: r.bottom + 6 };
      setPos(
        narrow
          ? { ...y, left: 8, right: 8 }
          : align === "end"
            ? { ...y, right: Math.max(8, innerWidth - r.right) }
            : { ...y, left: Math.max(8, Math.min(r.left, innerWidth - (panel.current?.offsetWidth || 0) - 8)) },
      );
    };
    place();
    addEventListener("resize", place);
    return () => removeEventListener("resize", place);
  }, [open, anchor, align, top, menu]);
  useEffect(() => {
    if (!open) return;
    const back = anchor.current;
    const box = panel.current;
    const inside = () =>
      [...(box?.querySelectorAll<HTMLElement>('button:not(:disabled), a[href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex]:not([tabindex="-1"])') || [])];
    // the panel takes the focus unless one of its fields already has it (AskBox autofocus)
    if (box && !box.contains(document.activeElement)) (inside()[0] || box).focus({ preventScroll: true });
    // a field of the panel can have its sheet open over it (TextSheet.tsx)
    const inSheet = (e: Event) => !!(e.target as Element).closest?.("[data-sheet]");
    const key = (e: KeyboardEvent) => {
      if (inSheet(e)) return;
      // Escape first ends a recording in one of its fields
      if (e.key === "Escape" && !(e.target as Element).closest?.("[data-recording]")) {
        e.stopPropagation();
        onClose();
        back?.focus();
        return;
      }
      if (e.key === "Tab") {
        // only trap Tab while focus is inside the panel; leave the image viewer and field sheets alone
        if (!box?.contains(document.activeElement)) return;
        const all = inside();
        if (!all.length) {
          e.preventDefault();
          box?.focus();
          return;
        }
        const i = all.indexOf(document.activeElement as HTMLElement);
        if (i < 0) {
          e.preventDefault();
          all[e.shiftKey ? all.length - 1 : 0].focus();
          return;
        }
        const next = i + (e.shiftKey ? -1 : 1);
        if (next < 0 || next >= all.length) {
          e.preventDefault();
          all[(next + all.length) % all.length].focus();
        }
      }
    };
    const away = (e: MouseEvent) => {
      const t = e.target as Node;
      if (!panel.current?.contains(t) && !back?.contains(t) && !inSheet(e)) onClose();
    };
    addEventListener("keydown", key, true);
    addEventListener("mousedown", away, true);
    return () => {
      removeEventListener("keydown", key, true);
      removeEventListener("mousedown", away, true);
    };
  }, [open, onClose, anchor]);
  if (!open) return null;
  return (
    <div
      ref={panel}
      id={id}
      role={menu ? "menu" : "dialog"}
      aria-label={label}
      tabIndex={-1}
      // not yet placed: unseen, but a field in it can take the focus
      style={{ ...(pos || { opacity: 0 }), maxHeight: pos ? `calc(100% - ${Number(pos.top ?? pos.bottom) + 8}px - var(--safe-bottom))` : undefined }}
      className={clsx(
        "float-control fixed z-40 flex flex-col overflow-hidden rounded-xl text-note text-text-primary outline-none",
        className,
        "max-sm:w-auto",
      )}
    >
      {children}
    </div>
  );
}
