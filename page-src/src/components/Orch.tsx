// The orchestrator's part of the page: the top bar.
import clsx from "clsx";
import { FileText, Info, LoaderCircle, Pause, Play } from "lucide-react";
import { useRef, useState, type ReactNode } from "react";
import { age, deskStatus, deskTitle, modeOf, readingLine, when } from "../model";
import type { Desk } from "../useDesk";
import { DeskSwitcher } from "./Desks";
import { OpenSession } from "./OpenSession";
import { Button, Msg, Popover } from "./ui";

const DOT: Record<string, string> = {
  ok: "bg-status-running",
  warn: "bg-status-warning",
  err: "bg-status-error-text",
  none: "bg-status-idle",
};

/** Long status words, short on a phone. */
const SHORT: Record<string, string> = {
  "Orchestrator thinking": "Thinking",
  "Orchestrator unavailable": "Unavailable",
  "Orchestrator waits": "Waits",
  "GitHub quota used up": "Quota used up",
  "GitHub quota low": "Quota low",
  "Reading GitHub": "Reading",
};

/** The top bar, with no visible title (aoe titles the page above it; the heading is for
 *  screen readers). At the left, what the desk is doing now (its details, Retry when it
 *  stopped, behind a click) and how many cards need you; at the right one toolbar: Pause,
 *  Instructions and Open orchestrator. The warnings that need you are the banner under it. */
export function TopBar({ d, footer }: { d: Desk; footer?: ReactNode }) {
  const [open, setOpen] = useState(false);
  const statusRef = useRef<HTMLButtonElement>(null);
  // the desk's own part (status, Needs you, its toolbar) only while a desk is shown
  const shown = modeOf(d.s) === "desk";
  const p = shown ? d.s.payload : null;
  const o = p?.orch;
  const paused = p?.ctx?.paused || null;
  const st = deskStatus(p);
  const last = p?.status?.lastPass;
  const reading = p?.status?.reading;
  const gen = [
    reading ? readingLine(reading) : "",
    o?.gen
      ? `Session ${o.gen}, started ${age(o.genStarted)} ago, ${o.turns || 0} message${o.turns === 1 ? "" : "s"} from the desk`
      : "No orchestrator session yet",
    o?.at ? `Last command ${when(o.at)}` : "",
    last ? `GitHub read ${when(last)}` : "No GitHub read yet",
    "Nothing posts without your click.",
  ]
    .filter(Boolean)
    .join(". ");
  const { g } = d;
  const parked = g.done.length;
  const stopped = o?.status === "blocked";
  // a phone has room for icons only: each keeps its name for touch and screen readers
  const phoneBtn = "max-sm:w-11 max-sm:px-0";
  const need = g.need.length;
  return (
    <section aria-label="Orchestrator" className="flex flex-none flex-wrap items-center gap-x-2 gap-y-1 px-3 pt-2 pb-2 max-sm:gap-x-1.5">
      <h1 className="sr-only">{!shown ? "Desks" : p ? deskTitle(p) : "Desk"}</h1>
      <DeskSwitcher
        d={d}
        className="max-sm:-mx-1 max-sm:basis-full sm:mr-1 sm:border-r sm:border-surface-700 sm:pr-2"
      />
      {!p && shown && <span className="h-7 text-[13px] leading-7 text-text-secondary">Connecting…</span>}
      {p && (
        <button
          ref={statusRef}
          type="button"
          title={gen}
          aria-expanded={open}
          aria-haspopup="dialog"
          aria-controls="orch-gen"
          aria-label={`Desk status: ${st.label}${st.sub ? `, ${st.sub}` : ""}. Details`}
          data-status={st.tone}
          onClick={() => setOpen(!open)}
          className="relative inline-flex h-7 min-w-0 cursor-pointer items-center gap-2 rounded-lg px-1.5 text-xs hover:bg-surface-800 focus-visible:outline-2 focus-visible:outline-accent-500 tap:h-11"
        >
          {st.tone === "busy" ? (
            <LoaderCircle size={12} className="flex-none animate-spin text-accent-500 motion-reduce:animate-none" aria-hidden />
          ) : (
            <span aria-hidden className={clsx("size-2 flex-none rounded-full", DOT[st.tone])} />
          )}
          <span className="truncate font-medium text-text-primary">
            <span className="max-sm:hidden">{st.label}</span>
            <span className="hidden max-sm:inline">{SHORT[st.label] || st.label}</span>
          </span>
          {st.sub && <span className="truncate text-text-secondary max-[420px]:hidden">{st.sub}</span>}
          <Info size={12} aria-hidden className="flex-none text-text-muted" />
        </button>
      )}
      {p && (
        <button
          type="button"
          disabled={!need}
          onClick={() => d.dispatch({ type: "select", key: g.need[0].key, view: true })}
          title={`${need} need you, ${g.wait.length} in progress, ${parked} done`}
          aria-label={need ? `${need} need you: open the first` : "Nothing needs you"}
          className={clsx(
            "inline-flex h-7 flex-none items-center gap-1.5 rounded-lg px-2 text-xs max-sm:hidden tap:h-11",
            need
              ? "cursor-pointer border border-status-warning/45 bg-status-warning/10 text-status-warning hover:bg-status-warning/15 focus-visible:outline-2 focus-visible:outline-accent-500"
              : "text-text-secondary",
          )}
        >
          {need ? (
            <>
              <b className="font-mono font-semibold tabular-nums">{need}</b> need you
            </>
          ) : (
            "Nothing needs you"
          )}
        </button>
      )}
      {p && (
        <div role="toolbar" aria-label="Desk controls" className="ml-auto flex flex-none items-center gap-1.5">
          <Button
            small
            aria-pressed={!!paused}
            disabled={d.ro || !d.s.connected}
            pending={d.s.busy.pause ? "sending" : false}
            className={clsx(phoneBtn, paused && "border-status-warning/60")}
            onClick={() => d.setPaused(!paused)}
            title={
              paused
                ? `Paused at ${when(paused)}: the orchestrator gets no turns and no session starts. Resume catches up.`
                : "Pause: no orchestrator turns and no new sessions; your clicks on cards still work"
            }
            aria-label={paused ? "Resume" : "Pause"}
          >
            {paused ? <Play size={13} aria-hidden /> : <Pause size={13} aria-hidden />}
            <span className="max-sm:hidden">{paused ? "Resume" : "Pause"}</span>
          </Button>
          <Button
            small
            aria-pressed={d.s.page === "instructions"}
            className={clsx(phoneBtn, d.s.page === "instructions" && "border-accent-500/60 bg-surface-700")}
            onClick={() => d.dispatch({ type: "page", page: d.s.page === "instructions" ? "desk" : "instructions" })}
            title={d.s.page === "instructions" ? "Back to the cards" : "Edit the desk instructions"}
            aria-label="Instructions"
          >
            <FileText size={13} aria-hidden />
            <span className="max-sm:hidden">Instructions</span>
          </Button>
          {o?.session && (
            <OpenSession d={d} id={o.session} label="Open orchestrator" buttonClass={phoneBtn}>
              <span className="max-sm:hidden">Open orchestrator</span>
            </OpenSession>
          )}
        </div>
      )}
      {p && (
        <Popover anchor={statusRef} open={open} onClose={() => setOpen(false)} label="Desk status" id="orch-gen" align="start" className="w-[24rem] gap-2 p-3">
          <p className="m-0 font-medium">
            {st.label}
            {st.sub ? ` ${st.sub}` : ""}
          </p>
          {stopped && (
            <div className="flex items-start gap-2">
              <p className="m-0 flex-1 text-status-error-text">
                Stopped: {o?.failure?.reason || o?.reason || "two sessions failed the same way"}. Nothing starts until you retry.
              </p>
              <Button small pending={d.s.busy.retry ? "sending" : false} disabled={d.ro || !d.s.connected} onClick={d.retryOrch}>
                Retry
              </Button>
            </div>
          )}
          {paused && <p className="m-0 text-text-secondary">No orchestrator turns or new sessions. Your clicks on cards still work.</p>}
          <p className="m-0 text-xs text-text-secondary select-text">{gen}</p>
          {footer}
        </Popover>
      )}
      {d.s.msgs.orch && <Msg className="basis-full">{d.s.msgs.orch}</Msg>}
      {(d.s.msgs.pause || p?.ctx?.msgs?.pause) && (
        <Msg className="basis-full">{d.s.msgs.pause || p?.ctx?.msgs?.pause}</Msg>
      )}
    </section>
  );
}
