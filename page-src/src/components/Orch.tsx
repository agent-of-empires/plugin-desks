// The orchestrator's part of the page: the top bar.
import clsx from "clsx";
import { Ellipsis, FileText, Info, LoaderCircle, Pause, Play, RotateCcw, Settings2 } from "lucide-react";
import { useRef, useState, type ReactNode } from "react";
import { age, ALL, deskRow, deskStatus, deskTitle, when } from "../model";
import type { Payload } from "../types";
import type { Desk } from "../useDesk";
import { useNarrow } from "../usePhone";
import type { Warning } from "../warnings";
import { OpenSession } from "./OpenSession";
import { DeskTabs } from "./Tabs";
import { Button, Msg, Popover } from "./ui";
import { WarningBadge } from "./Warnings";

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
};

/** The top bar: the desks as tabs (the heading is for screen readers), then the open desk's own part. */
export function TopBar({ d, notices, footer }: { d: Desk; notices: Warning[]; footer?: ReactNode }) {
  const { s } = d;
  const all = s.desk === ALL;
  // a desk that is off, and the page on all of them, have no status or toolbar
  const p = s.off || all ? null : s.payload;
  const narrow = useNarrow();
  const pauseMsg = s.msgs.pause || p?.ctx?.msgs?.pause;
  return (
    <section aria-label="Orchestrator" className="flex flex-none flex-wrap items-center gap-x-2 gap-y-1 px-3 pt-2 pb-2 max-sm:gap-x-1.5 max-sm:px-2">
      <h1 className="sr-only">{all ? "Desks" : p ? deskTitle(p) : s.off?.title || deskRow(s)?.title || "Desk"}</h1>
      <DeskTabs d={d} manage={!narrow || !p} />
      {p ? (
        <Controls key={s.desk} d={d} p={p} notices={notices} footer={footer} narrow={narrow} />
      ) : (
        !all && !s.off && <span className="h-7 text-[13px] leading-7 text-text-secondary">Connecting…</span>
      )}
      {s.msgs.orch && <Msg className="basis-full">{s.msgs.orch}</Msg>}
      {pauseMsg && <Msg className="basis-full">{pauseMsg}</Msg>}
    </section>
  );
}

const MENU = "w-full justify-start!";
const TOOL = "tap:min-w-11";

/** The open desk's part of the bar: what it is doing now (its details, Retry when it stopped, behind a click), a
 *  badge for the warnings that pass by themselves, and one toolbar: Pause, Instructions and Open orchestrator. The
 *  warnings that need you are the banner under it. In a narrow frame the toolbar and Manage desks are in the status's
 *  panel, so that the tabs have the room; a status that is fine is then its dot alone.
 *  The details hold Fresh orchestrator and Turn off, each with a confirm step. */
function Controls({ d, p, notices, footer, narrow }: { d: Desk; p: Payload; notices: Warning[]; footer?: ReactNode; narrow: boolean }) {
  const [open, setOpen] = useState(false);
  const [confirm, setConfirm] = useState<"fresh" | "off" | null>(null);
  const statusRef = useRef<HTMLButtonElement>(null);
  const o = p.orch;
  const paused = p.ctx?.paused || null;
  const st = deskStatus(p);
  const gen = [
    o?.gen
      ? `Session ${o.gen}, started ${age(o.genStarted)} ago, ${o.turns || 0} message${o.turns === 1 ? "" : "s"} from the desk`
      : "No orchestrator session yet",
    o?.at ? `Last command ${when(o.at)}` : "",
  ]
    .filter(Boolean)
    .join(". ");
  const stopped = o?.status === "blocked";
  const fresh = o?.fresh;
  const freshMsg = d.s.msgs.fresh || p.ctx?.msgs?.fresh;
  const offMsg = d.s.msgs.power || p.ctx?.msgs?.power;
  const ins = d.s.page === "instructions";
  const fine = st.tone === "ok" || st.tone === "busy";
  const bare = narrow && fine && (d.s.desks?.total || 0) > 2;
  const close = () => {
    setOpen(false);
    setConfirm(null);
  };
  // in the panel of a narrow frame each is a row with its name, else an icon with its name once there is room
  const cls = narrow ? MENU : TOOL;
  const label = (text: string) => <span className={narrow ? undefined : "max-lg:hidden"}>{text}</span>;
  const tools = (
    <>
      <Button
        small
        aria-pressed={!!paused}
        disabled={d.ro || !d.s.connected}
        pending={d.s.busy.pause ? "sending" : false}
        className={clsx(cls, paused && "border-status-warning/60")}
        onClick={() => d.setPaused(!paused)}
        title={
          paused
            ? `Paused at ${when(paused)}: the orchestrator gets no turns and no session starts. Resume catches up.`
            : "Pause: no orchestrator turns and no new sessions; your answers wait"
        }
        aria-label={paused ? "Resume" : "Pause"}
      >
        {paused ? <Play size={13} aria-hidden /> : <Pause size={13} aria-hidden />}
        {label(paused ? "Resume" : "Pause")}
      </Button>
      <Button
        small
        aria-pressed={ins}
        className={clsx(cls, ins && "border-accent-500/60 bg-surface-700")}
        onClick={() => {
          close();
          d.dispatch({ type: "page", page: ins ? "desk" : "instructions" });
        }}
        title={ins ? "Back to the cards" : "Edit the desk instructions"}
        aria-label="Instructions"
      >
        <FileText size={13} aria-hidden />
        {label("Instructions")}
      </Button>
      {o?.session && (
        <OpenSession d={d} id={o.session} label="Open orchestrator" className={narrow ? "flex!" : undefined} buttonClass={cls}>
          {label("Open orchestrator")}
        </OpenSession>
      )}
    </>
  );
  return (
    <>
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
          className={clsx(
            "relative inline-flex h-7 max-w-72 min-w-0 flex-none cursor-pointer items-center gap-2 rounded-lg px-1.5 text-xs hover:bg-surface-800 focus-visible:outline-2 focus-visible:outline-accent-500 tap:h-11 tap:min-w-11 tap:justify-center",
            narrow && "border border-surface-700 px-2",
          )}
        >
          {st.tone === "busy" ? (
            <LoaderCircle size={12} className="flex-none animate-spin text-accent-500 motion-reduce:animate-none" aria-hidden />
          ) : (
            <span aria-hidden className={clsx("size-2 flex-none rounded-full", DOT[st.tone])} />
          )}
          {!bare && (
            <span className="truncate font-medium text-text-primary max-sm:max-w-24">{narrow ? SHORT[st.label] || st.label : st.label}</span>
          )}
          {st.sub && <span className="truncate text-text-secondary max-lg:hidden">{st.sub}</span>}
          {narrow ? (
            <Ellipsis size={14} aria-hidden className="flex-none text-text-secondary" />
          ) : (
            <Info size={12} aria-hidden className="flex-none text-text-muted" />
          )}
        </button>
      <WarningBadge warnings={notices} />
      {!narrow && (
        <div role="toolbar" aria-label="Desk controls" className="flex flex-none items-center gap-1.5">
          {tools}
        </div>
      )}
        <Popover
          anchor={statusRef}
          open={open}
          onClose={close}
          label="Desk status"
          id="orch-gen"
          align="start"
          className="w-[24rem] gap-2 p-3"
        >
          {narrow && (
            <div role="toolbar" aria-label="Desk controls" className="grid grid-cols-2 gap-2 border-b border-surface-700 pb-2">
              {tools}
              <Button
                small
                disabled={d.ro}
                className={MENU}
                onClick={() => {
                  close();
                  d.openDesk(ALL);
                }}
              >
                <Settings2 size={13} aria-hidden />
                Manage desks
              </Button>
            </div>
          )}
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
          {paused && <p className="m-0 text-text-secondary">No orchestrator turns or new sessions. Your answers wait for it.</p>}
          <p className="m-0 text-xs text-text-secondary select-text">{gen}</p>
          <div data-fresh className="flex flex-col gap-2 border-t border-surface-700 pt-2">
            {fresh ? (
              <p className="m-0 text-text-secondary" role="status">
                {fresh.state === "handover"
                  ? "Handing over: the orchestrator finishes its step and saves its memory, then a new session takes over."
                  : "Starting a fresh orchestrator with the full brief."}
              </p>
            ) : confirm === "fresh" ? (
              <>
                <p className="m-0">
                  Start a fresh orchestrator? This one finishes its step and saves its memory; then it is archived and a new
                  session starts with the full brief.
                </p>
                <div className="flex gap-2">
                  <Button
                    small
                    main
                    onClick={() => {
                      setConfirm(null);
                      void d.freshOrch();
                    }}
                  >
                    Start fresh
                  </Button>
                  <Button small onClick={() => setConfirm(null)}>
                    Cancel
                  </Button>
                </div>
              </>
            ) : (
              <div className="flex items-start gap-2">
                <p className="m-0 flex-1 text-text-secondary">A new session with the full brief, when this one's context is full.</p>
                <Button
                  small
                  disabled={d.ro || !d.s.connected || !o?.session || !!paused}
                  pending={d.s.busy.fresh ? "sending" : false}
                  title={paused ? "Resume the desk first" : !o?.session ? "No orchestrator session now" : undefined}
                  onClick={() => setConfirm("fresh")}
                >
                  <RotateCcw size={13} aria-hidden />
                  Fresh orchestrator
                </Button>
              </div>
            )}
            {freshMsg && <Msg>{freshMsg}</Msg>}
          </div>
          <div data-power className="flex flex-col gap-2 border-t border-surface-700 pt-2">
            {confirm === "off" ? (
              <>
                <p className="m-0">
                  Turn the {deskTitle(p)} off? The orchestrator gets no messages and can start no sessions. Its session and the
                  desk's data stay, and this page turns it on again.
                </p>
                <div className="flex gap-2">
                  <Button
                    small
                    onClick={() => {
                      setConfirm(null);
                      void d.setOn(false);
                    }}
                  >
                    Turn off
                  </Button>
                  <Button small onClick={() => setConfirm(null)}>
                    Cancel
                  </Button>
                </div>
              </>
            ) : (
              <div className="flex items-center gap-2">
                <p className="m-0 flex-1 text-text-secondary">Not using this desk?</p>
                <Button
                  small
                  disabled={d.ro || !d.s.connected}
                  pending={d.s.busy.power ? "sending" : false}
                  onClick={() => setConfirm("off")}
                >
                  Turn off
                </Button>
              </div>
            )}
            {offMsg && <Msg>{offMsg}</Msg>}
          </div>
          {footer}
        </Popover>
    </>
  );
}
