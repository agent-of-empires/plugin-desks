// The open desk's status, with its menu.
import clsx from "clsx";
import { ChevronDown, FileText, LoaderCircle, type LucideIcon, MessageSquare, Pause, PencilLine, Play, Power, Settings2, Sparkles, SquareArrowOutUpRight } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type ComponentProps } from "react";
import { age, deskStatus, deskTitle, draftsText, HOME, manyDesks, MANAGE, pauseOf, when } from "../model";
import type { Payload } from "../types";
import { useAsk } from "../useAsk";
import type { Desk } from "../useDesk";
import { warningsOf } from "../warnings";
import { usePhone } from "../usePhone";
import { useUnsent } from "../useUnsent";
import { AskBox } from "./AskDesk";
import { useRename } from "./Rename";
import { Button, FIELD, Msg, Popover } from "./ui";
import { WarningBadge } from "./Warnings";

const DOT: Record<string, string> = {
  ok: "bg-status-running",
  warn: "bg-status-warning",
  err: "bg-status-error-text",
  none: "bg-status-idle",
};

const ITEM =
  "flex min-h-8 w-full cursor-pointer items-center gap-2.5 rounded-lg px-2 text-left text-note text-text-primary hover:bg-surface-800 focus-visible:outline-2 focus-visible:outline-accent-500 disabled:cursor-default disabled:opacity-45 disabled:hover:bg-transparent tap:min-h-11";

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

/** Whether each new card on the desk sends a notification. */
function Notify({ d, p }: { d: Desk; p: Payload }) {
  const sent = d.s.busy.notify;
  const on = sent ? sent.state === "true" : !!p.ctx?.notify;
  const msg = d.s.msgs.notify || p.ctx?.msgs?.notify;
  return (
    <div data-notify className="border-t border-surface-700 px-2 py-1">
      <label className="flex min-h-8 cursor-pointer items-center gap-2.5 tap:min-h-11">
        <input
          type="checkbox"
          checked={on}
          aria-describedby="notify-about"
          disabled={d.ro || !d.s.connected || !!sent}
          onChange={(e) => void d.setNotify(e.target.checked)}
          className="size-4 flex-none accent-brand-500 tap:size-5"
        />
        <span className="flex-1 text-text-primary">Notify my phone about new cards</span>
      </label>
      {on && (
        <p id="notify-about" className={clsx("m-0 pb-1 text-xs", p.ctx?.noPhone ? "text-status-warning" : "text-text-secondary")}>
          {p.ctx?.noPhone
            ? "This aoe shows them on the dashboard only. Update aoe to get them on your phone."
            : "On the phone, turn on push notifications in aoe\u2019s settings first."}
        </p>
      )}
      {msg && <Msg>{msg}</Msg>}
    </div>
  );
}

type OrchDraft = {
  agent: string;
  model: string;
  savedAgent: string;
  savedModel: string;
  touchedAgent: boolean;
  touchedModel: boolean;
  conflictAgent: string | null;
  conflictModel: string | null;
};

/** This desk's orchestrator agent and model; blank uses the global setting. */
function OrchSession({ d, p }: { d: Desk; p: Payload }) {
  const info = p.ctx!.orchSession!;
  const sent = d.s.busy.orch;
  const savedAgent = info.own.agent ?? "";
  const savedModel = info.own.model ?? "";
  const [form, setForm] = useState<OrchDraft>(() => ({
    agent: savedAgent,
    model: savedModel,
    savedAgent,
    savedModel,
    touchedAgent: false,
    touchedModel: false,
    conflictAgent: null,
    conflictModel: null,
  }));
  const [confirm, setConfirm] = useState(false);

  if (form.savedAgent !== savedAgent || form.savedModel !== savedModel) {
    setForm((f) => {
      const next = { ...f, savedAgent, savedModel };
      if (savedAgent !== f.savedAgent) {
        if (!f.touchedAgent || f.agent.trim() === savedAgent) {
          next.agent = savedAgent;
          next.touchedAgent = false;
          next.conflictAgent = null;
        } else {
          next.conflictAgent = savedAgent;
        }
      }
      if (savedModel !== f.savedModel) {
        if (!f.touchedModel || f.model.trim() === savedModel) {
          next.model = savedModel;
          next.touchedModel = false;
          next.conflictModel = null;
        } else {
          next.conflictModel = savedModel;
        }
      }
      return next;
    });
  }

  const msg = d.s.msgs.orch || p.ctx?.msgs?.orch;
  const off = d.ro || !d.s.connected || !!sent;
  const conflict = form.conflictAgent !== null || form.conflictModel !== null;
  const changes: { agent?: string; model?: string } = {};
  if (form.agent.trim() !== savedAgent) changes.agent = form.agent.trim();
  if (form.model.trim() !== savedModel) changes.model = form.model.trim();
  const dirty = "agent" in changes || "model" in changes;
  useUnsent(dirty || confirm || conflict);
  const now = `${info.now.agent}${info.now.model ? ` / ${info.now.model}` : ""}`;
  const targetInfo = info.target ?? info.now;
  const target = `${targetInfo.agent}${targetInfo.model ? ` / ${targetInfo.model}` : ""}`;
  const resolve = (fld: "agent" | "model", useSaved: boolean) => {
    setConfirm(false);
    setForm((f) =>
      fld === "agent"
        ? { ...f, agent: useSaved ? savedAgent : f.agent, touchedAgent: !useSaved, conflictAgent: null }
        : { ...f, model: useSaved ? savedModel : f.model, touchedModel: !useSaved, conflictModel: null },
    );
  };
  return (
    // Ctrl/Cmd+Enter in here is not for the open card's button
    <div data-orch-session className="border-t border-surface-700 px-2 py-1" onKeyDown={(e) => e.key === "Enter" && e.stopPropagation()}>
      <p className="m-0 py-1 text-text-primary">Orchestrator session</p>
      <p className="m-0 pb-1 text-xs text-text-secondary">
        Now: {now}. Blank uses the global setting ({info.global.agent || "claude (default)"}
        {info.global.model ? ` / ${info.global.model}` : ""}); with a desk agent, a blank model uses that agent&apos;s default.
      </p>
      {target !== now && <p className="m-0 pb-1 text-xs text-text-secondary">Switches to {target} at its next idle moment.</p>}
      <label className="flex min-h-8 items-center gap-2.5">
        <span className="w-12 flex-none text-text-secondary">Agent</span>
        <input
          aria-label="Orchestrator agent"
          value={form.agent}
          placeholder={info.global.agent || "claude (default)"}
          disabled={off}
          onChange={(e) => {
            setConfirm(false);
            const value = e.target.value;
            setForm((f) => ({
              ...f,
              agent: value,
              touchedAgent: value.trim() !== savedAgent,
              conflictAgent: f.conflictAgent === null ? null : value.trim() === savedAgent ? null : savedAgent,
            }));
          }}
          className={`${FIELD} h-7 min-h-0 flex-1 px-2 py-0 text-text-primary tap:h-11`}
        />
      </label>
      {form.conflictAgent !== null && (
        <div data-orch-conflict className="flex flex-col gap-1 py-1 text-xs text-status-warning" role="alert">
          <span>The saved agent changed elsewhere to {form.conflictAgent || "blank"}. Resolve it before saving.</span>
          <span className="flex gap-2">
            <Button small onClick={() => resolve("agent", true)}>
              Use saved agent
            </Button>
            <Button small onClick={() => resolve("agent", false)}>
              Keep mine
            </Button>
          </span>
        </div>
      )}
      <label className="flex min-h-8 items-center gap-2.5">
        <span className="w-12 flex-none text-text-secondary">Model</span>
        <input
          aria-label="Orchestrator model"
          value={form.model}
          placeholder={form.agent.trim() ? "Agent default" : info.global.model || "Agent default"}
          disabled={off}
          onChange={(e) => {
            setConfirm(false);
            const value = e.target.value;
            setForm((f) => ({
              ...f,
              model: value,
              touchedModel: value.trim() !== savedModel,
              conflictModel: f.conflictModel === null ? null : value.trim() === savedModel ? null : savedModel,
            }));
          }}
          className={`${FIELD} h-7 min-h-0 flex-1 px-2 py-0 text-text-primary tap:h-11`}
        />
      </label>
      {form.conflictModel !== null && (
        <div data-orch-conflict className="flex flex-col gap-1 py-1 text-xs text-status-warning" role="alert">
          <span>The saved model changed elsewhere to {form.conflictModel || "blank"}. Resolve it before saving.</span>
          <span className="flex gap-2">
            <Button small onClick={() => resolve("model", true)}>
              Use saved model
            </Button>
            <Button small onClick={() => resolve("model", false)}>
              Keep mine
            </Button>
          </span>
        </div>
      )}
      {confirm ? (
        <div data-confirm-orch className="flex flex-col gap-2 pt-1 pb-1">
          <p className="m-0">Change the orchestrator session? It restarts at its next idle moment. Running sessions are untouched.</p>
          <div className="flex gap-2">
            <Button
              small
              disabled={off || conflict}
              onClick={() => {
                setConfirm(false);
                void d.setOrchSettings(changes, { agent: savedAgent, model: savedModel });
              }}
            >
              Change the session
            </Button>
            <Button small onClick={() => setConfirm(false)}>
              Cancel
            </Button>
          </div>
        </div>
      ) : (
        <div className="pt-1">
          <Button small disabled={off || !dirty || conflict} onClick={() => setConfirm(true)}>
            Save orchestrator session
          </Button>
        </div>
      )}
      {msg && <Msg>{msg}</Msg>}
    </div>
  );
}

/** What the open desk is doing now, at the top of its cards (`bare`: its dot alone, beside the hidden list). A click
 *  opens its menu: the details, Retry when it stopped, and what can be done with the desk; Turn off asks first. */
export function Status({ d, p, bare }: { d: Desk; p: Payload; bare?: boolean }) {
  const [open, setOpen] = useState(false);
  const [confirm, setConfirm] = useState(false);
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
  const offMsg = d.s.msgs.power || p.ctx?.msgs?.power;
  const off = d.ro || !d.s.connected;
  const { busy: pausing, refused: pauseMsg } = pauseOf(d.s, d.s.desk);
  const stop = useRef(() => {});
  const close = useCallback(() => {
    setOpen(false);
    setConfirm(false);
    stop.current();
  }, []);
  const rename = useRename(d, d.s.desk, deskTitle(p), close);
  useEffect(() => void (stop.current = rename.stop));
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
        className="inline-flex h-8 min-w-0 cursor-pointer items-center gap-2 rounded-lg px-2 text-note hover:bg-surface-900 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-500 tap:h-11 tap:min-w-11"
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
            {[pauseMsg, offMsg].filter(Boolean).map((m) => (
              <Msg key={m}>{m}</Msg>
            ))}
          </div>
          {p.ctx?.notify !== undefined && <Notify d={d} p={p} />}
          {p.ctx?.orchSession && !p.ctx.setup && <OrchSession d={d} p={p} />}
          {confirm ? (
            <div data-confirm className="flex flex-col gap-2 border-t border-surface-700 px-2 pt-2 pb-1">
              <p className="m-0">
                Turn the {deskTitle(p)} off? The orchestrator gets no messages and can start no sessions. Its session and the desk&apos;s data
                stay, and this page turns it on again.
              </p>
              <div className="flex gap-2">
                <Button
                  small
                  onClick={() => {
                    setConfirm(false);
                    void d.setOn(false);
                  }}
                >
                  Turn off
                </Button>
                <Button small onClick={() => setConfirm(false)}>
                  Cancel
                </Button>
              </div>
            </div>
          ) : (
            <div role="toolbar" aria-label="Desk controls" aria-orientation="vertical" className="border-t border-surface-700 pt-1">
              <Item icon={paused ? Play : Pause} busy={pausing} disabled={off || pausing} onClick={() => void d.setPaused(!paused)}
                title={paused ? "Resume catches up with what happened meanwhile" : "No orchestrator turns and no new sessions; your answers wait"}>
                {paused ? "Resume" : "Pause"}
              </Item>
              <Item icon={FileText} onClick={go(() => d.dispatch({ type: "page", page: "instructions" }))}>
                Instructions
              </Item>
              {rename.box || (
                <Item icon={PencilLine} disabled={off} onClick={rename.start}>
                  Rename
                </Item>
              )}
              <hr className="my-1 border-0 border-t border-surface-700" />
              <Item icon={Power} busy={!!d.s.busy.power} disabled={off || !!d.s.busy.power} onClick={() => setConfirm(true)}>
                Turn off
              </Item>
              {/* with more desks All leads there */}
              {!manyDesks(d.s) && (
                <Item icon={Settings2} disabled={d.ro} onClick={go(() => d.openDesk(MANAGE))}>
                  Manage desks
                </Item>
              )}
            </div>
          )}
        </div>
      </Popover>
    </>
  );
}

/** The desk's orchestrator, asked in a box under the button or the phone's sheet; or its session, where nothing can be
 *  asked. An icon alone beside the hidden list (`bare`), and where the rest of the row leaves no room. */
function AskOrch({ d, p, bare }: { d: Desk; p: Payload; bare?: boolean }) {
  const [open, setOpen] = useState(false);
  const phone = usePhone();
  const at = useRef<HTMLButtonElement>(null);
  const { act, asks, name } = useAsk(d, d.s.desk, "card", () => setOpen(!open));
  const close = useCallback(() => setOpen(false), []);
  const back = () => {
    close();
    at.current?.focus();
  };
  // the box that sets the desk up has the way to the session
  if (!act || (p.ctx?.setup && (phone || d.sel.key === HOME))) return null;
  const failed = !asks && p.orch?.session && d.s.msgs[`open:${p.orch.session}`];
  const label = asks ? `Ask the ${name}` : "Open orchestrator";
  const boxed = asks && !phone;
  const Icon = asks ? MessageSquare : SquareArrowOutUpRight;
  const button = (
    <Button
      small
      ref={at}
      data-ask-orch
      aria-label={label}
      title={label}
      aria-haspopup={boxed ? "dialog" : undefined}
      aria-expanded={boxed ? open : undefined}
      onClick={() => {
        if (!asks) setOpen(true);
        act();
      }}
      className={clsx(bare && "w-8 px-0! tap:w-11")}
    >
      <Icon size={14} aria-hidden />
      {!bare && <span className={asks ? "hidden @min-[3.75rem]:inline" : "hidden @min-[7rem]:inline"}>{asks ? "Ask" : "Orchestrator"}</span>}
    </Button>
  );
  return (
    <>
      {bare ? button : <span className="@container flex min-w-9 flex-1 tap:min-w-11">{button}</span>}
      <Popover anchor={at} open={open && (boxed || !!failed)} onClose={close} label={label} align="start" className="w-[21rem] p-2.5">
        {boxed ? <AskBox d={d} desk={d.s.desk} close={back} /> : <Msg>{failed}</Msg>}
      </Popover>
    </>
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
      <Status key={d.s.desk} d={d} p={p} bare={bare} />
      <WarningBadge warnings={warningsOf(d).filter((w) => w.badge)} short={bare} />
      {drafts > 0 && (
        <Button small aria-label={draftsText(drafts)} title={draftsText(drafts)} disabled={d.ro} onClick={() => d.openDesk(MANAGE)}>
          <Sparkles size={14} aria-hidden />
          {drafts}
        </Button>
      )}
      <AskOrch key={`ask:${d.s.desk}`} d={d} p={p} bare={bare} />
    </>
  );
}
