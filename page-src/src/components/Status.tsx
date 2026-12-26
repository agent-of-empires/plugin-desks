// The open desk's status, which leads to its own page (DeskPage.tsx), and the button that asks its orchestrator.
import clsx from "clsx";
import { ChevronRight, LoaderCircle, MessageSquare, Sparkles } from "lucide-react";
import { useCallback, useRef, useState } from "react";
import { besideOrch, deskStatus, draftsText, manyDesks, MANAGE } from "../model";
import type { Payload } from "../types";
import { useAsk } from "../useAsk";
import type { Desk } from "../useDesk";
import { warningsOf } from "../warnings";
import { usePhone } from "../usePhone";
import { AskBox } from "./AskDesk";
import { OrchButton } from "./OrchButton";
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

/** What the open desk is doing now, at the top of its cards (`bare`: its dot alone, beside the hidden list). A click
 *  opens the desk's own page, and one more goes back to the card. */
function Status({ d, p, bare }: { d: Desk; p: Payload; bare?: boolean }) {
  const st = deskStatus(p);
  const open = d.s.page === "about";
  return (
    <button
      type="button"
      aria-expanded={open}
      aria-label={`Desk status: ${st.label}${st.sub ? `, ${st.sub}` : ""}. Details`}
      data-status={st.tone}
      onClick={() => d.dispatch({ type: "page", page: open ? "desk" : "about" })}
      className={clsx(
        "inline-flex h-8 min-w-0 cursor-pointer items-center gap-2 rounded-lg px-2 text-note focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-500 tap:h-11 tap:min-w-11",
        open ? "bg-surface-800" : "hover:bg-surface-900",
      )}
    >
      <StatusDot tone={st.tone} />
      {/* in a narrow list the words give way to the buttons beside them, whose own stay whole */}
      {!bare && <span className="hidden min-w-0 truncate font-medium text-text-primary @min-[16.5rem]:inline">{besideOrch(st.label)}</span>}
      {!bare && st.sub && <span className="hidden min-w-0 shrink-[99] truncate text-xs text-text-secondary @min-[25rem]:inline phone:@min-[23rem]:inline">{st.sub}</span>}
      {!bare && <ChevronRight size={13} aria-hidden className="hidden flex-none text-text-muted @min-[18rem]:block" />}
    </button>
  );
}

/** The desk's orchestrator, asked in a box under the button or the phone's sheet. An icon alone beside the hidden list
 *  (`bare`), and in a narrow list unless the buttons have a line of their own (`whole`). */
function AskOrch({ d, bare, whole }: { d: Desk; bare?: boolean; whole?: boolean }) {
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
        {!bare && <span className={whole ? undefined : "hidden @min-[21rem]:inline"}>Ask</span>}
      </Button>
      <Popover anchor={at} open={open && !phone} onClose={close} label={label} align="start" className="w-[21rem] p-2.5">
        <AskBox d={d} desk={d.s.desk} close={back} />
      </Popover>
    </>
  );
}

/** The status, the warnings that pass by themselves, and the orchestrator. Its row is in a container (`@container`), whose
 *  width says what it has room for. */
export function DeskHead({ d, bare }: { d: Desk; bare?: boolean }) {
  const p = d.s.payload;
  if (!p) return null;
  // with one desk there is no All to say that a draft waits
  const drafts = (!manyDesks(d.s) && d.s.desks?.drafts) || 0;
  const badges = warningsOf(d).filter((w) => w.badge);
  // beside a badge the row is too short for the buttons
  const under = !bare && (badges.length > 0 || drafts > 0);
  const orch = (
    <>
      <AskOrch key={`ask:${d.s.desk}`} d={d} bare={bare} whole={under} />
      <OrchButton d={d} desk={d.s.desk} bare={bare} />
    </>
  );
  return (
    <>
      <Status d={d} p={p} bare={bare} />
      <WarningBadge warnings={badges} short={bare} onClick={() => d.dispatch({ type: "page", page: "about" })} />
      {drafts > 0 && (
        <Button small aria-label={draftsText(drafts)} title={draftsText(drafts)} disabled={d.ro} onClick={() => d.openDesk(MANAGE)}>
          <Sparkles size={14} aria-hidden />
          {drafts}
        </Button>
      )}
      {bare ? orch : <span data-under={under || undefined} className={clsx("flex flex-none items-center gap-1 empty:hidden", under && "@max-[30rem]:order-last @max-[30rem]:w-full @max-[30rem]:px-1 @max-[30rem]:pb-1")}>{orch}</span>}
    </>
  );
}
