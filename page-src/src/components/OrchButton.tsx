// The one-press way to a desk's orchestrator session, beside Ask: over the desk's cards and on each desk's line on All.
// Never in a card, whose own button opens the session that did its work (WorkSession in Cards.tsx).
import clsx from "clsx";
import { RotateCw, SquareArrowOutUpRight } from "lucide-react";
import { inAll, orchSaid, orchWay } from "../model";
import type { Desk } from "../useDesk";
import { Button } from "./ui";

/** A terminal window with its prompt. Lucide's SquareTerminal draws the prompt too small to read at this size. */
export const OrchIcon = () => (
  <svg data-orch-icon width={16} height={16} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" aria-hidden className="flex-none">
    <rect x="2" y="3" width="20" height="18" rx="2.5" />
    <path d="m6.5 8.5 3.5 3.5-3.5 3.5M12.5 15.5h5" />
  </svg>
);

/** `any`: with Retry or Set up in its place, on All and on the desk's own page; over the desk's cards its banner and its
 *  box have those. `bare`: the icon alone, beside the hidden list. */
export function OrchButton({ d, desk, any, bare, className }: { d: Desk; desk: string; any?: boolean; bare?: boolean; className?: string }) {
  const w = orchWay(d.s, desk);
  if (!w || (!any && w.way !== "open")) return null;
  if (w.way === "retry")
    return d.ro ? null : (
      <Button small data-open-orch={desk} aria-label={`Retry the ${w.name}`} pending={w.busy ? "sending" : false} disabled={!d.s.connected} onClick={() => void d.retryOrch(desk)} className={className}>
        {!w.busy && <RotateCw size={13} aria-hidden />}
        Retry
      </Button>
    );
  const { session } = w;
  const label = w.way === "setup" ? `Set up with the ${w.name}` : `Open the ${w.name}`;
  return (
    <Button
      small
      data-open-orch={desk}
      aria-label={label}
      title={session ? label : `The ${w.name} is starting`}
      disabled={!session}
      onClick={() => session && d.openSession(session)}
      className={clsx(bare && "w-8 px-0! tap:w-11", className)}
    >
      {w.way === "setup" ? <SquareArrowOutUpRight size={13} aria-hidden /> : <OrchIcon />}
      {!bare && (w.way === "setup" ? "Set up" : "Orchestrator")}
    </Button>
  );
}

/** Why the last press of it did nothing. */
export function OrchSaid({ d, desk, className }: { d: Desk; desk: string; className?: string }) {
  const { name, said } = orchSaid(d.s, desk);
  if (!said) return null;
  // over another desk's card it says whose it is
  return (
    <p role="alert" className={clsx("m-0 text-xs text-status-error-text", className)}>
      {inAll(d.s) && desk !== d.s.desk ? `${name}: ` : ""}
      {said}
    </p>
  );
}
