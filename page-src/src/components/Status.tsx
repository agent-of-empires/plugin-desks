// The open desk's status, which leads to its own page (DeskPage.tsx), and the button that asks its orchestrator.
import clsx from "clsx";
import { ChevronRight, LoaderCircle, MessageSquare, Sparkles } from "lucide-react";
import { useCallback, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { deskStatus, draftsText, manyDesks, MANAGE } from "../model";
import type { Payload } from "../types";
import { useAsk } from "../useAsk";
import type { Desk } from "../useDesk";
import { warningsOf } from "../warnings";
import { usePhone } from "../usePhone";
import { AskBox } from "./AskDesk";
import { Button, Popover } from "./ui";
import { WarningBadge } from "./Warnings";

const DOT: Record<string, string> = {
  ok: "bg-status-running",
  warn: "bg-status-warning",
  err: "bg-status-error-text",
  none: "bg-status-idle",
};

export const StatusDot = ({ tone }: { tone: string }) =>
  tone === "busy" ? (
    <LoaderCircle size={12} className="flex-none animate-spin text-accent-500 motion-reduce:animate-none" aria-hidden />
  ) : (
    <span aria-hidden className={clsx("size-2 flex-none rounded-full", DOT[tone])} />
  );

/** What the row goes without where it has no room for all, in this order: the word on Ask; the status' time or reason, whose
 *  it is, and its arrow; the words of the warnings; the end of the status. The buttons' titles have it all. */
const SPARES = ["ask", "more", "who", "arrow", "warnings", "end"];

/** The label without whose it is: "Thinking". */
const shortOf = (label: string) => label.replace(/^(Orchestrator|GitHub) (.)/, (_, _who, c: string) => c.toUpperCase());

/** What the open desk is doing now, at the top of its cards (`bare`: its dot alone, beside the hidden list). A click
 *  opens the desk's own page, and one more goes back to the card. */
function Status({ d, p, bare }: { d: Desk; p: Payload; bare?: boolean }) {
  const st = deskStatus(p);
  const open = d.s.page === "about";
  const words = `${st.label}${st.sub ? `, ${st.sub}` : ""}`;
  const short = shortOf(st.label);
  return (
    <button
      type="button"
      aria-expanded={open}
      aria-label={`Desk status: ${words}. Details`}
      title={words}
      data-status={st.tone}
      onClick={() => d.dispatch({ type: "page", page: open ? "desk" : "about" })}
      className={clsx(
        "inline-flex h-8 min-w-9 flex-none cursor-pointer group-data-[spared~=end]/head:shrink items-center gap-2 rounded-lg px-2 text-note focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-500 tap:h-11 tap:min-w-11",
        open ? "bg-surface-800" : "hover:bg-surface-900",
      )}
    >
      <StatusDot tone={st.tone} />
      {!bare && (
        <span className="min-w-0 truncate font-medium text-text-primary">
          <span className={clsx(short !== st.label && "group-data-[spared~=who]/head:hidden")}>{st.label}</span>
          {short !== st.label && <span className="hidden group-data-[spared~=who]/head:inline">{short}</span>}
        </span>
      )}
      {!bare && st.sub && <span className="flex-none text-xs whitespace-nowrap text-text-secondary group-data-[spared~=more]/head:hidden">{st.sub}</span>}
      {!bare && <ChevronRight size={13} aria-hidden className="flex-none text-text-muted group-data-[spared~=arrow]/head:hidden" />}
    </button>
  );
}

/** The desk's orchestrator, asked in a box under the button or the phone's sheet. An icon alone beside the hidden list
 *  (`bare`), and where the rest of the row leaves no room. */
function AskOrch({ d, bare }: { d: Desk; bare?: boolean }) {
  const [open, setOpen] = useState(false);
  const phone = usePhone();
  const at = useRef<HTMLButtonElement>(null);
  const { act, name } = useAsk(d, d.s.desk, "card", () => setOpen(!open));
  const close = useCallback(() => setOpen(false), []);
  const back = () => {
    close();
    at.current?.focus();
  };
  if (!act) return null;
  const label = `Ask the ${name}`;
  return (
    <>
      <Button
        small
        ref={at}
        data-ask-orch
        aria-label={label}
        title={label}
        aria-haspopup={phone ? undefined : "dialog"}
        aria-expanded={phone ? undefined : open}
        onClick={act}
        className={clsx(bare && "w-8 px-0! tap:w-11")}
      >
        <MessageSquare size={14} aria-hidden />
        {!bare && <span className="group-data-[spared~=ask]/head:hidden">Ask</span>}
      </Button>
      <Popover anchor={at} open={open && !phone} onClose={close} label={label} align="start" className="scroll-box w-[34rem] p-2.5">
        <AskBox d={d} desk={d.s.desk} close={back} />
      </Popover>
    </>
  );
}

/** The row they are in, with what else is at its end (`children`). It goes without what does not fit, whatever is in it:
 *  measured, as the words and their size differ. */
export function HeadRow({ d, className, children }: { d: Desk; className?: string; children?: ReactNode }) {
  const row = useRef<HTMLDivElement>(null);
  // at every drawing: any of it may have changed
  useLayoutEffect(() => {
    const el = row.current!;
    const fit = () => {
      for (let n = 0; n <= SPARES.length; n++) {
        el.dataset.spared = SPARES.slice(0, n).join(" ");
        if (el.scrollWidth <= el.clientWidth) return;
      }
    };
    fit();
    if (typeof ResizeObserver === "undefined") return;
    const o = new ResizeObserver(fit);
    o.observe(el);
    return () => o.disconnect();
  });
  return (
    <div ref={row} data-head className={clsx("group/head flex items-center", className)}>
      <DeskHead d={d} />
      {children}
    </div>
  );
}

/** The status, the warnings that pass by themselves, and the orchestrator. */
export function DeskHead({ d, bare }: { d: Desk; bare?: boolean }) {
  const p = d.s.payload;
  if (!p) return null;
  // with one desk there is no All to say that a draft waits
  const drafts = (!manyDesks(d.s) && d.s.desks?.drafts) || 0;
  return (
    <>
      <Status d={d} p={p} bare={bare} />
      <WarningBadge warnings={warningsOf(d).filter((w) => w.badge)} short={bare} onClick={() => d.dispatch({ type: "page", page: "about" })} />
      {drafts > 0 && (
        <Button small aria-label={draftsText(drafts)} title={draftsText(drafts)} disabled={d.ro} onClick={() => d.openDesk(MANAGE)}>
          <Sparkles size={14} aria-hidden />
          {drafts}
        </Button>
      )}
      <AskOrch key={`ask:${d.s.desk}`} d={d} bare={bare} />
    </>
  );
}
