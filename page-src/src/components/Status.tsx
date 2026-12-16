// The open desk's status, with its menu.
import clsx from "clsx";
import {
  ChevronDown, FileText, LoaderCircle, Pause, Play, Power, RotateCcw, Settings2, Sparkles, SquareArrowOutUpRight, type LucideIcon,
} from "lucide-react";
import { useCallback, useRef, useState, type ComponentProps } from "react";
import { age, deskStatus, deskTitle, draftsText, manyDesks, MANAGE, when } from "../model";
import type { Payload } from "../types";
import type { Desk } from "../useDesk";
import { warningsOf } from "../warnings";
import { Button, Msg, Popover } from "./ui";
import { WarningBadge } from "./Warnings";

const DOT: Record<string, string> = {
  ok: "bg-status-running",
  warn: "bg-status-warning",
  err: "bg-status-error-text",
  none: "bg-status-idle",
};

const ITEM =
  "flex min-h-8 w-full cursor-pointer items-center gap-2.5 rounded-lg px-2 text-left text-[13px] text-text-primary hover:bg-surface-800 focus-visible:outline-2 focus-visible:outline-accent-500 disabled:cursor-default disabled:opacity-45 disabled:hover:bg-transparent tap:min-h-11";

function Item({ icon: Icon, busy, children, ...rest }: ComponentProps<"button"> & { icon: LucideIcon; busy?: boolean }) {
  return (
    <button type="button" aria-busy={busy || undefined} {...rest} className={ITEM}>
      {busy ? (
        <LoaderCircle size={14} className="flex-none animate-spin motion-reduce:animate-none" aria-hidden />
      ) : (
        <Icon size={14} aria-hidden className="flex-none text-text-secondary" />
      )}
      {children}
    </button>
  );
}

/** How many sessions a desk of the maintainer's own may have at once. */
function Cap({ d, cap }: { d: Desk; cap: number }) {
  const [typed, setTyped] = useState("");
  const n = Number(typed || cap);
  const ok = Number.isInteger(n) && n >= 1 && n <= 100;
  const msg = d.s.msgs.cap || d.s.payload?.ctx?.msgs?.cap;
  return (
    <div data-cap className="flex flex-col gap-2 px-2 pb-2">
      <label className="flex items-center gap-2">
        <span className="flex-1 text-text-secondary">Sessions at a time; each counts until it is purged</span>
        <input
          type="number"
          min={1}
          max={100}
          value={typed || cap}
          disabled={d.ro || !d.s.connected}
          onChange={(e) => setTyped(e.target.value)}
          className="h-7 w-16 rounded-lg border border-surface-700 bg-surface-850 px-2 text-text-primary focus-visible:outline-2 focus-visible:outline-accent-500 tap:h-11"
        />
        <Button small disabled={d.ro || !d.s.connected || !ok || n === cap} onClick={() => void d.setCap(n).then(() => setTyped(""))}>
          Save
        </Button>
      </label>
      {msg && <Msg>{msg}</Msg>}
    </div>
  );
}

/** What the open desk is doing now, at the top of its cards (`bare`: its dot alone, beside the hidden list). A click
 *  opens its menu: the details, Retry when it stopped, and what can be done with the desk; Fresh orchestrator and
 *  Turn off ask first. */
export function Status({ d, p, bare }: { d: Desk; p: Payload; bare?: boolean }) {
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
  const off = d.ro || !d.s.connected;
  const pauseMsg = d.s.msgs.pause || p.ctx?.msgs?.pause;
  const orchMsg = o?.session && d.s.msgs[`open:${o.session}`];
  const close = useCallback(() => {
    setOpen(false);
    setConfirm(null);
  }, []);
  const go = (then: () => void) => () => {
    close();
    then();
  };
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
        onClick={() => (open ? close() : setOpen(true))}
        className="inline-flex h-8 min-w-0 cursor-pointer items-center gap-2 rounded-lg px-2 text-[13px] hover:bg-surface-900 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-500 tap:h-11 tap:min-w-11"
      >
        {st.tone === "busy" ? (
          <LoaderCircle size={12} className="flex-none animate-spin text-accent-500 motion-reduce:animate-none" aria-hidden />
        ) : (
          <span aria-hidden className={clsx("size-2 flex-none rounded-full", DOT[st.tone])} />
        )}
        {!bare && <span className="flex-none font-medium text-text-primary">{st.label}</span>}
        {!bare && st.sub && <span className="min-w-0 truncate text-xs text-text-secondary">{st.sub}</span>}
        {!bare && <ChevronDown size={13} aria-hidden className="flex-none text-text-muted" />}
      </button>
      <Popover anchor={statusRef} open={open} onClose={close} label="Desk status" id="orch-gen" align="start" className="w-[21rem] p-1.5">
        <div className="scroll-box flex min-h-0 flex-col">
          <div className="flex flex-col gap-1.5 px-2 pt-1 pb-2">
            <p className="m-0 font-medium">
              {deskTitle(p)}: {st.label}
              {st.sub ? `${st.sub.startsWith("since") ? " " : ", "}${st.sub}` : ""}
            </p>
            {stopped && (
              <div className="flex items-start gap-2">
                <p className="m-0 flex-1 text-status-error-text">
                  Stopped: {o?.failure?.reason || o?.reason || "two sessions failed the same way"}. Nothing starts until you retry.
                </p>
                <Button small pending={d.s.busy.retry ? "sending" : false} disabled={off} onClick={d.retryOrch}>
                  Retry
                </Button>
              </div>
            )}
            {paused && <p className="m-0 text-text-secondary">No orchestrator turns or new sessions. Your answers wait for it.</p>}
            <p className="m-0 text-xs text-text-secondary select-text">{gen}</p>
            {fresh && (
              <p className="m-0 text-text-secondary" role="status">
                {fresh.state === "handover"
                  ? "Handing over: the orchestrator finishes its step and saves its memory, then a new session takes over."
                  : "Starting a fresh orchestrator with the full brief."}
              </p>
            )}
            {[pauseMsg, freshMsg, offMsg, orchMsg].filter(Boolean).map((m) => (
              <Msg key={m}>{m}</Msg>
            ))}
          </div>
          {p.ctx?.cap !== undefined && <Cap d={d} cap={p.ctx.cap} />}
          {confirm ? (
            <div data-confirm className="flex flex-col gap-2 border-t border-surface-700 px-2 pt-2 pb-1">
              <p className="m-0">
                {confirm === "fresh"
                  ? "Start a fresh orchestrator? This one finishes its step and saves its memory; then it is archived and a new session starts with the full brief."
                  : `Turn the ${deskTitle(p)} off? The orchestrator gets no messages and can start no sessions. Its session and the desk's data stay, and this page turns it on again.`}
              </p>
              <div className="flex gap-2">
                <Button
                  small
                  main={confirm === "fresh"}
                  onClick={() => {
                    setConfirm(null);
                    void (confirm === "fresh" ? d.freshOrch() : d.setOn(false));
                  }}
                >
                  {confirm === "fresh" ? "Start fresh" : "Turn off"}
                </Button>
                <Button small onClick={() => setConfirm(null)}>
                  Cancel
                </Button>
              </div>
            </div>
          ) : (
            <div role="toolbar" aria-label="Desk controls" aria-orientation="vertical" className="border-t border-surface-700 pt-1">
              {o?.session && d.s.pane.session !== o.session && (
                <Item icon={SquareArrowOutUpRight} onClick={() => d.openSession(o.session!)}>
                  Open orchestrator
                </Item>
              )}
              <Item icon={paused ? Play : Pause} busy={!!d.s.busy.pause} disabled={off || !!d.s.busy.pause} onClick={() => d.setPaused(!paused)}
                title={paused ? "Resume catches up with what happened meanwhile" : "No orchestrator turns and no new sessions; your answers wait"}>
                {paused ? "Resume" : "Pause"}
              </Item>
              <Item icon={FileText} onClick={go(() => d.dispatch({ type: "page", page: "instructions" }))}>
                Instructions
              </Item>
              {!fresh && (
                <Item
                  icon={RotateCcw}
                  busy={!!d.s.busy.fresh}
                  disabled={off || !o?.session || !!paused || !!d.s.busy.fresh}
                  title={paused ? "Resume the desk first" : !o?.session ? "No orchestrator session now" : "A new session with the full brief, when this one's context is full"}
                  onClick={() => setConfirm("fresh")}
                >
                  Fresh orchestrator
                </Item>
              )}
              <hr className="my-1 border-0 border-t border-surface-700" />
              <Item icon={Power} busy={!!d.s.busy.power} disabled={off || !!d.s.busy.power} onClick={() => setConfirm("off")}>
                Turn off
              </Item>
              <Item icon={Settings2} disabled={d.ro} onClick={go(() => d.openDesk(MANAGE))}>
                Manage desks
              </Item>
            </div>
          )}
        </div>
      </Popover>
    </>
  );
}

/** The status and the warnings that pass by themselves. */
export function DeskHead({ d, bare }: { d: Desk; bare?: boolean }) {
  const p = d.s.payload;
  if (!p) return null;
  // with one desk there is no tab to say that a draft waits
  const drafts = (!manyDesks(d.s) && d.s.desks?.drafts) || 0;
  return (
    <>
      <Status key={d.s.desk} d={d} p={p} bare={bare} />
      <WarningBadge warnings={warningsOf(d).filter((w) => w.badge)} short={bare} />
      {drafts > 0 && (
        <Button small aria-label={draftsText(drafts)} title={draftsText(drafts)} disabled={d.ro} onClick={() => d.openDesk(MANAGE)}>
          <Sparkles size={14} aria-hidden />
          {drafts}
        </Button>
      )}
    </>
  );
}
