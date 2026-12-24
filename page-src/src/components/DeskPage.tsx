// A desk's own page, opened from its status, in the place of a card and drawn as one: its state on top, what can be set
// in the middle, what the orchestrator can be told to do in the bar at the foot. What concerns one desk is here; which
// desks there are is under Manage desks.
import clsx from "clsx";
import { ArrowLeft, ChevronRight, TriangleAlert } from "lucide-react";
import { useState, type ReactNode } from "react";
import { age, deskRow, deskStatus, deskTitle, MANAGE, manyDesks, orchToOpen, pauseOf, when } from "../model";
import { typed } from "../newDesk";
import type { Payload } from "../types";
import type { Desk } from "../useDesk";
import { warningsOf } from "../warnings";
import { EditDesk } from "./Designs";
import { Every } from "./Every";
import { useRename } from "./Rename";
import { StatusDot } from "./Status";
import { Button, FIELD, Msg } from "./ui";
import { useUnsent } from "../useUnsent";

const LABEL = "text-note text-text-primary phone:text-title";
const MORE = "text-xs text-text-secondary phone:text-note";
const FOCUS = "focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-500";
const LINE = "border-surface-700/70";

/** The chevron's tip, not its box, ends at the rows' edge. */
const Go = ({ open }: { open?: boolean }) => (
  <ChevronRight size={16} aria-hidden className={clsx("-mr-[5.33px] flex-none text-text-dim transition-transform", open && "rotate-90")} />
);

function Row({ label, more, value, end, open, disabled, onClick }: {
  label: string;
  more?: ReactNode;
  value?: string;
  /** the row's control, where the row itself opens nothing */
  end?: ReactNode;
  open?: boolean;
  disabled?: boolean;
  onClick?: () => void;
}) {
  const row = "flex min-h-14 w-full items-center gap-4 py-2 text-left phone:min-h-15";
  const words = (
    <span className="min-w-0 flex-1">
      <span className={clsx("block", LABEL)}>{label}</span>
      {more && <span className={clsx("block", MORE)}>{more}</span>}
    </span>
  );
  if (!onClick)
    return (
      <div className={row}>
        {words}
        {end}
      </div>
    );
  return (
    <button
      type="button"
      disabled={disabled}
      aria-expanded={open}
      onClick={onClick}
      className={clsx(row, FOCUS, "cursor-pointer hover:text-text-bright disabled:cursor-default disabled:opacity-45")}
    >
      {words}
      {value && <span className={clsx("max-w-[60%] truncate", MORE)}>{value}</span>}
      <Go open={open} />
    </button>
  );
}

/** Whether each new card on the desk sends a notification. */
function Notifications({ d, p }: { d: Desk; p: Payload }) {
  const sent = d.s.busy.notify;
  const on = sent ? sent.state === "true" : !!p.ctx?.notify;
  const msg = d.s.msgs.notify || p.ctx?.msgs?.notify;
  const only = on && p.ctx?.noPhone;
  return (
    <div data-notify>
      <Row
        label="Notifications"
        more={only ? <span className="text-status-warning">This aoe shows them on the dashboard only. Update aoe to get them on your phone.</span> : on ? "New cards, on your phone, once push notifications are on in aoe's settings" : "New cards, on your phone"}
        end={
          <button
            type="button"
            role="switch"
            aria-checked={on}
            aria-label="Notifications about new cards, on your phone"
            disabled={d.ro || !d.s.connected || !!sent}
            onClick={() => void d.setNotify(!on)}
            className={clsx(
              "relative h-[22px] w-9 flex-none cursor-pointer rounded-full transition-colors after:absolute after:-inset-3 disabled:cursor-default disabled:opacity-60 phone:h-[26px] phone:w-11",
              "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent-500",
              on ? "bg-brand-500" : "bg-surface-600",
            )}
          >
            <span className={clsx("absolute top-[3px] size-4 rounded-full bg-white phone:size-5", on ? "right-[3px]" : "left-[3px]")} />
          </button>
        }
      />
      {msg && <Msg className="pb-2">{msg}</Msg>}
    </div>
  );
}

function TurnOff({ d, p }: { d: Desk; p: Payload }) {
  const [confirm, setConfirm] = useState(false);
  const msg = d.s.msgs.power || p.ctx?.msgs?.power;
  return (
    <div className={clsx("mt-8 border-t", LINE)}>
      {confirm ? (
        <div data-confirm className="grid gap-3 py-3">
          <p className={clsx("m-0", LABEL)}>
            Turn the {deskTitle(p)} off? The orchestrator gets no messages and can start no sessions. Its session and the desk&apos;s data
            stay, and this page turns it on again.
          </p>
          <div className="flex gap-2">
            <Button
              onClick={() => {
                setConfirm(false);
                void d.setOn(false);
              }}
            >
              Turn off
            </Button>
            <Button onClick={() => setConfirm(false)}>Cancel</Button>
          </div>
        </div>
      ) : (
        <Row
          label="This desk is on"
          more="Cards and session stay when off"
          end={
            <Button pending={d.s.busy.power ? "sending" : false} disabled={d.ro || !d.s.connected} onClick={() => setConfirm(true)}>
              Turn off
            </Button>
          }
        />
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

const ORCH_FIELD = `${FIELD} h-8 min-h-0! px-3 py-0 text-text-primary tap:h-11`;

/** This desk's orchestrator agent and model; blank uses the global setting. A change reaches the running session at its
 *  next idle moment, and a change saved elsewhere must be resolved before the next save. */
function Orchestrator({ d, p }: { d: Desk; p: Payload }) {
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
    setConfirm(false);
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
  const now = info.now ? `${info.now.agent}${info.now.model ? ` / ${info.now.model}` : ""}` : null;
  const targetInfo = info.target ?? info.now ?? { agent: "", model: "" };
  const target = `${targetInfo.agent}${targetInfo.model ? ` / ${targetInfo.model}` : ""}`;
  const resolve = (fld: "agent" | "model", useSaved: boolean) => {
    setConfirm(false);
    setForm((f) =>
      fld === "agent"
        ? { ...f, agent: useSaved ? savedAgent : f.agent, touchedAgent: !useSaved, conflictAgent: null }
        : { ...f, model: useSaved ? savedModel : f.model, touchedModel: !useSaved, conflictModel: null },
    );
  };
  const edit = (fld: "agent" | "model", value: string) => {
    setConfirm(false);
    setForm((f) =>
      fld === "agent"
        ? { ...f, agent: value, touchedAgent: value.trim() !== savedAgent, conflictAgent: f.conflictAgent === null || value.trim() === savedAgent ? null : savedAgent }
        : { ...f, model: value, touchedModel: value.trim() !== savedModel, conflictModel: f.conflictModel === null || value.trim() === savedModel ? null : savedModel },
    );
  };
  return (
    // Ctrl/Cmd+Enter in here is not for the open card's button
    <div data-orch-session onKeyDown={(e) => e.key === "Enter" && e.stopPropagation()}>
      <Row
        label="Agent"
        more={`Blank uses the global agent (${info.global.agent || "claude (default)"}). ${
          now === null ? "No orchestrator session is running." : `Now: ${now}.`
        }`}
        end={
          <input
            id="orch-agent"
            aria-label="Orchestrator agent"
            value={form.agent}
            placeholder={info.global.agent || "claude (default)"}
            disabled={off}
            onChange={(e) => edit("agent", e.target.value)}
            className={`${ORCH_FIELD} w-full phone:w-full min-[720px]:w-64`}
          />
        }
      />
      {form.conflictAgent !== null && (
        <div data-orch-conflict="agent" role="alert" className="flex flex-wrap items-center gap-2 border-t border-surface-700/70 py-2 text-xs text-status-warning">
          <span className="min-w-0 flex-1">The saved agent changed elsewhere to {form.conflictAgent || "blank"}. Resolve it before saving.</span>
          <Button small onClick={() => resolve("agent", true)}>Use saved agent</Button>
          <Button small onClick={() => resolve("agent", false)}>Keep mine</Button>
        </div>
      )}
      <Row
        label="Model"
        more="Blank uses the global model, or the agent's default when this desk sets an agent."
        end={
          <input
            id="orch-model"
            aria-label="Orchestrator model"
            value={form.model}
            placeholder={form.agent.trim() ? "Agent default" : info.global.model || "Agent default"}
            disabled={off}
            onChange={(e) => edit("model", e.target.value)}
            className={`${ORCH_FIELD} w-full phone:w-full min-[720px]:w-64`}
          />
        }
      />
      {form.conflictModel !== null && (
        <div data-orch-conflict="model" role="alert" className="flex flex-wrap items-center gap-2 border-t border-surface-700/70 py-2 text-xs text-status-warning">
          <span className="min-w-0 flex-1">The saved model changed elsewhere to {form.conflictModel || "blank"}. Resolve it before saving.</span>
          <Button small onClick={() => resolve("model", true)}>Use saved model</Button>
          <Button small onClick={() => resolve("model", false)}>Keep mine</Button>
        </div>
      )}
      <Row
        label={confirm ? "Change the orchestrator session?" : "Orchestrator session changes"}
        more={
          now !== null && target !== now
            ? `Switches to ${target} at its next idle moment. Running sessions are untouched.`
            : "It restarts at its next idle moment. Running sessions are untouched."
        }
        end={
          confirm ? (
            <span className="flex gap-2">
              <Button
                small
                main
                disabled={off || conflict}
                onClick={() => {
                  setConfirm(false);
                  void d.setOrchSettings(changes, { agent: savedAgent, model: savedModel });
                }}
              >
                Change the session
              </Button>
              <Button small onClick={() => setConfirm(false)}>Cancel</Button>
            </span>
          ) : (
            <Button small disabled={off || !dirty || conflict} onClick={() => setConfirm(true)}>
              Save orchestrator session
            </Button>
          )
        }
      />
      {msg && <Msg className="pb-2">{msg}</Msg>}
    </div>
  );
}

/** Why it stopped, with what to do about it: the banner over the cards has the same, and makes way for this. */
function Stopped({ p }: { p: Payload }) {
  const f = p.orch?.failure;
  const end = (text: string) => `${text.replace(/\.$/, "")}.`;
  return (
    <p data-reason className={clsx("m-0 max-w-prose pt-2 select-text wrap-anywhere", MORE)}>
      <span className="text-status-error-text">{f?.code ? `${f.code}: ` : ""}{end(f?.reason || p.orch?.reason || "Two sessions failed the same way")}</span>{" "}
      {f?.hint ? end(`${f.hint[0].toUpperCase()}${f.hint.slice(1).replace(/\.$/, "")}, then retry`) : "Nothing starts until you retry."}
    </p>
  );
}

export function DeskPage({ d }: { d: Desk }) {
  const p = d.s.payload!;
  const { desk } = d.s;
  const o = p.orch;
  const st = deskStatus(p);
  const title = deskTitle(p);
  const stopped = o?.status === "blocked";
  const inert = d.ro || !d.s.connected;
  const { paused, busy, refused } = pauseOf(d.s, desk);
  const orch = orchToOpen(d.s, desk);
  const rename = useRename(d, desk, title);
  const [change, setChange] = useState(!!typed(d, `edit:${desk}`));
  const low = warningsOf(d).filter((w) => w.badge);
  const noted = d.s.msgs[MANAGE] || p.ctx?.msgs?.[MANAGE];
  const said = [refused, d.s.msgs.retry || p.ctx?.msgs?.retry, orch && d.s.msgs[`open:${orch}`], deskRow(d.s)?.own ? "" : noted].filter(Boolean);
  const facts = [
    ...(o?.genStarted ? [["Session", `${o.gen}, started ${age(o.genStarted)} ago`], ["Messages from the desk", `${o.turns || 0}`]] : []),
    ...(o?.at ? [["Last command", when(o.at)]] : []),
  ];
  const session = facts.length > 0 && (
    <dl className="m-0 space-y-1.5 @min-[46rem]:space-y-3">
      {facts.map(([k, v]) => (
        <div key={k} className="flex justify-between gap-4 @min-[46rem]:block">
          <dt className={MORE}>{k}</dt>
          <dd className="m-0 text-note text-text-primary select-text">{v}</dd>
        </div>
      ))}
    </dl>
  );
  return (
    <main
      aria-label="This desk"
      className="card-shadow @container flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden rounded-xl border border-surface-700 bg-surface-900 phone:rounded-none phone:border-0 phone:shadow-none"
    >
      <div className="scroll-box min-h-0 flex-1">
      <div className="flex min-h-full flex-col">
      <header className="flex-none border-b border-surface-700 px-5 py-3 phone:px-4 phone:pt-4">
        <h2 className="m-0 text-title font-semibold phone:text-lg">This desk</h2>
        <p data-state className={clsx("m-0 flex items-center gap-2 pt-0.5", MORE)}>
          <span className="flex w-3 flex-none">
            <StatusDot tone={st.tone} />
          </span>
          <span className="text-text-primary">{st.label}</span>
          {!stopped && st.sub}
        </p>
        {stopped && <Stopped p={p} />}
        {low.map((w) => (
          <div key={w.key} data-warning={w.key.split(":")[0]} className={clsx("flex items-start gap-2 pt-1.5", MORE)}>
            <TriangleAlert size={12} aria-hidden className="mt-1 flex-none text-status-warning" />
            <p className="m-0 max-w-prose">
              <span className="block text-text-primary">{w.text}</span>
              {w.detail}
            </p>
          </div>
        ))}
      </header>
      <div className="flex flex-1">
        <div className="min-w-0 flex-1 px-5 pt-1 pb-6 phone:px-4">
          <div className="max-w-2xl">
            {session && <div className={clsx("border-b pt-3 pb-4 @min-[46rem]:hidden", LINE)}>{session}</div>}
            <div className="divide-y divide-surface-700/70">
              {rename.box || <Row label="Name" value={title} disabled={inert} onClick={rename.start} />}
              {p.ctx?.notify !== undefined && <Notifications d={d} p={p} />}
              {p.ctx?.notify && p.ctx.every !== undefined && (
                <Row label="When they come" more="Together, on the clock, or right away" end={<Every key={desk} d={d} desk={desk} value={p.ctx.every} all={p.ctx.everyAll} />} />
              )}
              {p.ctx?.orchSession && !p.ctx.setup && <Orchestrator d={d} p={p} />}
              <Row label="Instructions" onClick={() => d.dispatch({ type: "page", page: "instructions" })} />
              {deskRow(d.s)?.own && (
                <div>
                  <Row label="Change this desk" more="A designer drafts it, you approve" open={change} disabled={inert} onClick={() => setChange(!change)} />
                  {change && <EditDesk d={d} id={desk} title={title} close={() => setChange(false)} />}
                  {noted && <Msg className="pb-2">{noted}</Msg>}
                </div>
              )}
              {/* with more desks All leads there */}
              {!manyDesks(d.s) && <Row label="Manage desks" more="Add one, remove one or bring one back" disabled={d.ro} onClick={() => d.openDesk(MANAGE)} />}
            </div>
            <TurnOff d={d} p={p} />
          </div>
        </div>
        {session && (
          <aside aria-label="Session" className="hidden w-72 flex-none border-l border-surface-700 px-5 py-4 @min-[46rem]:block">
            {session}
          </aside>
        )}
      </div>
      </div>
      </div>
      {said.map((m) => (
        <Msg key={m} className="flex-none border-t border-surface-700 px-5 py-2 phone:px-4">
          {m}
        </Msg>
      ))}
      <footer className="flex flex-none items-center justify-end gap-2 border-t border-surface-700 px-5 py-2 phone:px-4 phone:py-1.5 phone:pb-[calc(0.375rem+var(--safe-bottom))]">
        <Button small aria-label="Back to the cards" onClick={() => d.dispatch({ type: "page", page: "desk" })} className="mr-auto hidden! phone:inline-flex!">
          <ArrowLeft size={15} aria-hidden />
          Cards
        </Button>
        {stopped ? (
          <Button small main pending={d.s.busy.retry ? "sending" : false} disabled={inert} onClick={() => void d.retryOrch()}>
            Retry
          </Button>
        ) : (
          <>
            <Button
              small
              pending={busy ? "sending" : false}
              disabled={inert}
              title={paused ? "Resume catches up with what happened meanwhile" : "No orchestrator turns and no new sessions; your answers wait"}
              onClick={() => void d.setPaused(!paused)}
            >
              {paused ? "Resume" : "Pause"}
            </Button>
            {orch && (
              <Button small onClick={() => d.openSession(orch)}>
                Open orchestrator
              </Button>
            )}
          </>
        )}
      </footer>
    </main>
  );
}
