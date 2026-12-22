// The desk's Settings view: notifications and its orchestrator agent and model, in place
// of the cards. The rest of the status menu stays on the menu.
import clsx from "clsx";
import { ChevronLeft } from "lucide-react";
import { useState } from "react";
import { deskTitle } from "../model";
import type { Payload } from "../types";
import type { Desk } from "../useDesk";
import { useUnsent } from "../useUnsent";
import { Button, FIELD, Msg } from "./ui";

const SECTION = "grid grid-cols-[minmax(0,1fr)] gap-2";
const LIST = "m-0 list-none divide-y divide-surface-700 rounded-lg border border-surface-700 p-0";
// A Settings row: the name and its short line on the left, the control on the right; under the text on a phone.
const ROW =
  "grid grid-cols-1 gap-x-4 gap-y-2 px-3 py-3 min-[720px]:grid-cols-[minmax(0,1fr)_auto] min-[720px]:items-center";
const DESC = "m-0 mt-0.5 text-xs leading-normal text-text-secondary";

function Toggle({ checked, disabled, describedBy, onChange }: { checked: boolean; disabled: boolean; describedBy?: string; onChange: (v: boolean) => void }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-labelledby="settings-notify-label"
      aria-describedby={describedBy}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={clsx(
        "relative inline-flex h-[26px] w-[44px] shrink-0 cursor-pointer items-center rounded-full transition-colors duration-200",
        "before:absolute before:inset-x-0 before:-inset-y-[9px] before:content-['']",
        "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent-500",
        "disabled:cursor-not-allowed disabled:opacity-50",
        checked ? "bg-brand-600" : "bg-surface-600",
      )}
    >
      <span
        className={clsx(
          "inline-block h-[22px] w-[22px] rounded-full bg-white shadow-(--float-shadow) transition-transform duration-200",
          checked ? "translate-x-[20px]" : "translate-x-[2px]",
        )}
      />
    </button>
  );
}

/** Whether each new card on the desk sends a notification. */
export function Notify({ d, p }: { d: Desk; p: Payload }) {
  const sent = d.s.busy.notify;
  const on = sent ? sent.state === "true" : !!p.ctx?.notify;
  const msg = d.s.msgs.notify || p.ctx?.msgs?.notify;
  const note = p.ctx?.noPhone
    ? "This aoe shows them on the dashboard only. Update aoe to get them on your phone."
    : on
      ? "On the phone, turn on push notifications in aoe\u2019s settings first."
      : "Send a notification when a new card needs you.";
  return (
    <section data-notify aria-label="Notifications" className={SECTION}>
      <h3 className="m-0 text-note font-semibold text-text-primary">Notifications</h3>
      <div className={LIST}>
        <div className={ROW}>
          <div className="min-w-0">
            <span id="settings-notify-label" className="text-note text-text-primary">
              Notify my phone about new cards
            </span>
            <p id="notify-about" className={clsx(DESC, on && p.ctx?.noPhone && "text-status-warning")}>
              {note}
            </p>
          </div>
          <div className="min-w-0 min-[720px]:justify-self-end">
            <Toggle
              checked={on}
              disabled={d.ro || !d.s.connected || !!sent}
              describedBy="notify-about"
              onChange={(v) => void d.setNotify(v)}
            />
          </div>
        </div>
      </div>
      {msg && <Msg>{msg}</Msg>}
    </section>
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
  return (
    // Ctrl/Cmd+Enter in here is not for the open card's button
    <section
      data-orch-session
      aria-label="Orchestrator session"
      className={SECTION}
      onKeyDown={(e) => e.key === "Enter" && e.stopPropagation()}
    >
      <h3 className="m-0 text-note font-semibold text-text-primary">Orchestrator session</h3>
      <p className="m-0 text-xs leading-normal text-text-secondary">
        {now === null ? "No orchestrator session is running. " : `Now: ${now}. `}
        Blank uses the global setting ({info.global.agent || "claude (default)"}
        {info.global.model ? ` / ${info.global.model}` : ""}); with a desk agent, a blank model uses that agent&apos;s default.
        {now !== null && target !== now && ` Switches to ${target} at its next idle moment.`}
      </p>
      <div className={LIST}>
        <div className={ROW}>
          <div className="min-w-0">
            <label htmlFor="orch-agent" className="text-note text-text-primary">
              Agent
            </label>
            <p className={DESC}>Blank uses the global agent.</p>
          </div>
          <div className="min-w-0 min-[720px]:w-64">
            <input
              id="orch-agent"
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
              className={`${FIELD} h-8 min-h-0! px-3 py-0 text-text-primary tap:h-11`}
            />
          </div>
        </div>
        {form.conflictAgent !== null && (
          <div data-orch-conflict className="flex flex-col gap-1 px-3 py-2 text-xs text-status-warning" role="alert">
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
        <div className={ROW}>
          <div className="min-w-0">
            <label htmlFor="orch-model" className="text-note text-text-primary">
              Model
            </label>
            <p className={DESC}>Blank uses the global model, or the agent&apos;s default when this desk sets an agent.</p>
          </div>
          <div className="min-w-0 min-[720px]:w-64">
            <input
              id="orch-model"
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
              className={`${FIELD} h-8 min-h-0! px-3 py-0 text-text-primary tap:h-11`}
            />
          </div>
        </div>
        {form.conflictModel !== null && (
          <div data-orch-conflict className="flex flex-col gap-1 px-3 py-2 text-xs text-status-warning" role="alert">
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
          <div data-confirm-orch className={ROW}>
            <div className="min-w-0">
              <p className="m-0 text-note text-text-primary">Change the orchestrator session?</p>
              <p className={DESC}>It restarts at its next idle moment. Running sessions are untouched.</p>
            </div>
            <div className="flex gap-2 min-[720px]:justify-self-end">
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
              <Button small onClick={() => setConfirm(false)}>
                Cancel
              </Button>
            </div>
          </div>
        ) : (
          <div className={ROW}>
            <div className="min-w-0">
              <p className="m-0 text-note text-text-primary">Orchestrator session changes</p>
              <p className={DESC}>It restarts at its next idle moment. Running sessions are untouched.</p>
            </div>
            <div className="min-w-0 min-[720px]:justify-self-end">
              <Button small disabled={off || !dirty || conflict} onClick={() => setConfirm(true)}>
                Save orchestrator session
              </Button>
            </div>
          </div>
        )}
      </div>
      {msg && <Msg>{msg}</Msg>}
    </section>
  );
}

export function SettingsView({ d, p, className }: { d: Desk; p: Payload; className?: string }) {
  const { s } = d;
  const notify = p.ctx?.notify !== undefined;
  const orch = !!p.ctx?.orchSession && !p.ctx.setup;
  return (
    <main
      aria-label="Settings"
      className={clsx(
        "card-shadow flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden rounded-xl border border-surface-700 bg-surface-900",
        className,
      )}
    >
      <div className="flex flex-none items-center gap-2 border-b border-surface-700 px-4 py-2 max-sm:px-3">
        <Button small aria-label="Back to the cards" onClick={() => d.dispatch({ type: "page", page: "desk" })}>
          <ChevronLeft size={15} aria-hidden />
          Cards
        </Button>
        <div className="min-w-0 flex-1">
          <h2 className="m-0 text-note font-semibold text-text-primary">Desk settings</h2>
          <p className="m-0 truncate text-xs text-text-secondary">{deskTitle(p)}</p>
        </div>
      </div>
      <div className="scroll-box min-h-0 flex-1 overflow-auto p-3 max-sm:p-2">
        <div className="mx-auto flex w-full max-w-2xl flex-col gap-6 px-2 py-3 max-sm:px-1">
          {notify && <Notify d={d} p={p} />}
          {orch && <OrchSession d={d} p={p} />}
          {!notify && !orch && <p className="m-0 text-note text-text-secondary">This desk has no settings to change.</p>}
          {s.msgs.settings && <Msg>{s.msgs.settings}</Msg>}
        </div>
      </div>
    </main>
  );
}
