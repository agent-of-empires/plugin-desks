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

/** Whether each new card on the desk sends a notification. */
export function Notify({ d, p }: { d: Desk; p: Payload }) {
  const sent = d.s.busy.notify;
  const on = sent ? sent.state === "true" : !!p.ctx?.notify;
  const msg = d.s.msgs.notify || p.ctx?.msgs?.notify;
  return (
    <section data-notify aria-labelledby="settings-notify" className="rounded-lg border border-surface-700 bg-surface-950/40 p-3">
      <h3 id="settings-notify" className="m-0 pb-2 text-note font-semibold text-text-primary">
        Notifications
      </h3>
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
        <p id="notify-about" className={clsx("m-0 pt-1 text-xs", p.ctx?.noPhone ? "text-status-warning" : "text-text-secondary")}>
          {p.ctx?.noPhone
            ? "This aoe shows them on the dashboard only. Update aoe to get them on your phone."
            : "On the phone, turn on push notifications in aoe\u2019s settings first."}
        </p>
      )}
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
    <section data-orch-session aria-labelledby="settings-orch-session" className="rounded-lg border border-surface-700 bg-surface-950/40 p-3" onKeyDown={(e) => e.key === "Enter" && e.stopPropagation()}>
      <h3 id="settings-orch-session" className="m-0 pb-1 text-note font-semibold text-text-primary">
        Orchestrator session
      </h3>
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
        <div data-confirm-orch className="flex flex-col gap-2 pt-2">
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
        <div className="pt-2">
          <Button small disabled={off || !dirty || conflict} onClick={() => setConfirm(true)}>
            Save orchestrator session
          </Button>
        </div>
      )}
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
        <div className="mx-auto flex w-full max-w-2xl flex-col gap-3">
          {notify && <Notify d={d} p={p} />}
          {orch && <OrchSession d={d} p={p} />}
          {!notify && !orch && <p className="m-0 text-note text-text-secondary">This desk has no settings to change.</p>}
          {s.msgs.settings && <Msg>{s.msgs.settings}</Msg>}
        </div>
      </div>
    </main>
  );
}
