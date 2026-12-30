// A desk's own page, opened from its status, in the place of a card and drawn as one: its state on top, what can be set
// in the middle, what the orchestrator can be told to do in the bar at the foot. What concerns one desk is here; which
// desks there are is under Manage desks.
import clsx from "clsx";
import { ArrowLeft, TriangleAlert } from "lucide-react";
import { useState } from "react";
import { age, dayClock, deskRow, deskStatus, deskTitle, MANAGE, manyDesks, orchSaid, pauseOf, when } from "../model";
import { typed } from "../newDesk";
import type { Listed, Payload } from "../types";
import { useChoices } from "../useChoices";
import type { Desk } from "../useDesk";
import { warningsOf } from "../warnings";
import { Choose, type Option } from "./Choose";
import { EditDesk } from "./Designs";
import { Every } from "./Every";
import { OrchButton } from "./OrchButton";
import { useRename } from "./Rename";
import { LABEL, MORE, Row } from "./Row";
import { StatusDot } from "./Status";
import { Button, Msg } from "./ui";
import { useUnsent } from "../useUnsent";

const LINE = "border-surface-700/70";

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
  /** the saved values the fields' words were typed against: a save names them, so an outdated one is refused */
  baseAgent: string;
  baseModel: string;
};

const listOf = <T,>(x: Listed<T>, option: (x: T) => Option) => (Array.isArray(x) ? x.map(option) : []);

/** This desk's orchestrator agent and model, "" for the default. A change reaches the running session at its
 *  next idle moment. A field you did not edit follows a change saved elsewhere; a save the worker finds outdated is
 *  refused, and its reason shows under the fields. */
function Orchestrator({ d, p }: { d: Desk; p: Payload }) {
  const info = p.ctx!.orchSession!;
  const sent = d.s.busy.orch;
  const savedAgent = info.own.agent ?? "";
  const savedModel = info.own.model ?? "";
  const [form, setForm] = useState<OrchDraft>(() => ({
    agent: savedAgent, model: savedModel, savedAgent, savedModel, baseAgent: savedAgent, baseModel: savedModel,
  }));
  const [confirm, setConfirm] = useState(false);
  const [open, setOpen] = useState<"agent" | "model" | null>(null);
  const glob = info.global.agent || "claude";
  const lists = useChoices(d, form.agent || glob, open === "model");

  if (form.savedAgent !== savedAgent || form.savedModel !== savedModel) {
    setConfirm(false);
    setForm((f) => {
      // A field you did not edit follows the change saved elsewhere. One you edited keeps its words and the values they
      // were typed against, so the worker refuses a save the maintainer was not shown.
      const step = (words: string, base: string, saved: string) =>
        words === base || words === saved ? { words: saved, base: saved } : { words, base };
      const a = step(f.agent, f.baseAgent, savedAgent);
      // the model goes with the agent: one picked here never gets the model saved for another
      const m = a.words === savedAgent ? step(f.model, f.baseModel, savedModel) : { words: f.model, base: f.baseModel };
      return { agent: a.words, model: m.words, savedAgent, savedModel, baseAgent: a.base, baseModel: m.base };
    });
  }

  const msg = d.s.msgs.orch || p.ctx?.msgs?.orch;
  const off = d.ro || !d.s.connected || !!sent;
  const changes: { agent?: string; model?: string } = {};
  if (form.agent !== savedAgent) changes.agent = form.agent;
  if (form.model !== savedModel) changes.model = form.model;
  const dirty = "agent" in changes || "model" in changes;
  useUnsent(dirty || confirm);
  const now = info.now ? `${info.now.agent}${info.now.model ? ` / ${info.now.model}` : ""}` : null;
  const targetInfo = info.target ?? info.now ?? { agent: "", model: "" };
  const target = `${targetInfo.agent}${targetInfo.model ? ` / ${targetInfo.model}` : ""}`;
  // what the form would switch to, by the same inheritance the worker uses: the default model is the agent's own as soon as
  // the desk sets an agent
  const plainAgent = form.agent || glob;
  const shared = form.agent ? "" : info.global.model;
  const plainModel = form.model || shared;
  const want = `${plainAgent}${plainModel ? ` / ${plainModel}` : ""}`;
  const switchTo = (to: string) =>
    now === null
      ? `The next session starts with ${to}. Running sessions are untouched.`
      : to !== now
        ? `Switches to ${to} at its next idle moment. Running sessions are untouched.`
        : "No change: the running session already uses this.";
  // choosing the saved value again clears the baseline it was chosen against
  const model = (value: string) => (f: OrchDraft) => ({ ...f, model: value, baseModel: value === savedModel ? savedModel : f.baseModel });
  const pick = (fld: "agent" | "model", value: string) => {
    if (value === form[fld]) return;
    setConfirm(false);
    if (fld === "model") return setForm(model(value));
    // another agent has other models: its default, or the saved one with the saved agent
    setForm((f) => model(value === savedAgent ? savedModel : "")({ ...f, agent: value, baseAgent: value === savedAgent ? savedAgent : f.baseAgent }));
  };
  const agents = listOf(lists.agents, (a): Option => ({ value: a.id, name: a.id, mark: a.custom ? "Custom" : a.deprecated ? "Deprecated" : undefined }));
  const marked = (x: string) => ({ mark: lists.gone[x]?.mark, bad: lists.gone[x]?.mark === "Not installed" });
  for (const x of new Set([form.agent, savedAgent])) if (x && lists.gone[x]) agents.unshift({ value: x, name: x, ...marked(x) });
  const models = listOf(lists.models, (m): Option => ({ value: m.id, name: m.name }));
  const cant = lists.gone[plainAgent]?.why;
  const unlisted = form.model && models.length > 0 && !models.some((m) => m.value === form.model);
  const shows = (fld: "agent" | "model") => ({ open: open === fld, setOpen: (on: boolean) => setOpen(on ? fld : null), disabled: off, pick: (v: string) => pick(fld, v), again: lists.again });
  return (
    // Ctrl/Cmd+Enter in here is not for the open card's button
    <div data-orch-session onKeyDown={(e) => e.key === "Enter" && e.stopPropagation()}>
      <Choose
        {...shows("agent")}
        label="Agent"
        plural="agents"
        more={
          <>
            {now === null ? "No orchestrator session is running." : `Now: ${now}.`}
            {cant && <span className="block text-status-warning">{cant}</span>}
          </>
        }
        value={form.agent}
        blank={{ value: "", name: `Default: ${glob}`, ...marked(glob) }}
        saved={savedAgent}
        listed={lists.agents}
        options={agents}
        none="No agents installed"
        free="The agent's name in aoe"
      />
      <Choose
        {...shows("model")}
        label="Model"
        plural="models"
        more={unlisted && <span className="text-status-warning">{`${form.model} is not in aoe's list for ${plainAgent}. Choose another model if the orchestrator doesn't start.`}</span>}
        value={form.model}
        blank={{ value: "", name: `Default: ${shared ? (models.find((m) => m.value === shared)?.name ?? shared) : "the agent's own"}` }}
        saved={form.agent === savedAgent ? savedModel : ""}
        listed={lists.models}
        options={models}
        none={`aoe has no list of models for ${plainAgent}.`}
        later={
          lists.models === "unasked"
            ? `aoe could not ask ${plainAgent} for its models. Open this list again in a few minutes.`
            : `aoe has no models for ${plainAgent} yet: it learns them when ${plainAgent} first runs in the structured view.`
        }
        free={`The model's name as ${plainAgent} takes it`}
      />
      <Row
        label={confirm ? "Change the orchestrator session?" : "Orchestrator session changes"}
        more={switchTo(confirm ? want : target)}
        end={
          confirm ? (
            <span className="flex gap-2">
              <Button
                small
                main
                disabled={off}
                onClick={() => {
                  setConfirm(false);
                  void d.setOrchSettings(changes, { agent: form.baseAgent, model: form.baseModel }).then((own) => {
                    // A save the worker refused leaves words typed against values the desk no longer has. It says why
                    // under the fields; the next save names the values it has now, to look over and save again.
                    if (own) setForm((f) => ({ ...f, baseAgent: own.agent ?? "", baseModel: own.model ?? "" }));
                  });
                }}
              >
                Change the session
              </Button>
              <Button small onClick={() => setConfirm(false)}>Cancel</Button>
            </span>
          ) : (
            <Button small disabled={off || !dirty} onClick={() => setConfirm(true)}>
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
      <span className="text-status-error-text">{f?.code && !p.ctx?.step ? `${f.code}: ` : ""}{end(f?.reason || p.orch?.reason || "Two sessions failed the same way")}</span>{" "}
      {f?.hint ? end(`${f.hint[0].toUpperCase()}${f.hint.slice(1).replace(/(, then retry)?\.?$/i, "")}, then retry`) : "Nothing starts until you retry."}
    </p>
  );
}

const sameDays = (a: number[], b: number[]) => a.length === b.length && a.every((x, i) => x === b[i]);

/** The desk's working-hours editor. A field you did not edit follows a schedule saved elsewhere; one you edited
 *  keeps its words. Edits are held as unsent so a reload does not drop them. */
function WorkingHours({ d, p, inert }: { d: Desk; p: Payload; inert: boolean }) {
  const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
  const sched = p.ctx!.schedule!;
  const savedDays = sched.days ?? [0, 1, 2, 3, 4];
  const savedStart = sched.start ?? "09:00";
  const savedEnd = sched.end ?? "17:00";
  const [form, setForm] = useState(() => ({
    days: savedDays, start: savedStart, end: savedEnd, savedDays, savedStart, savedEnd,
  }));
  if (form.savedStart !== savedStart || form.savedEnd !== savedEnd || !sameDays(form.savedDays, savedDays)) {
    setForm((f) => ({
      days: sameDays(f.days, f.savedDays) ? savedDays : f.days,
      start: f.start === f.savedStart ? savedStart : f.start,
      end: f.end === f.savedEnd ? savedEnd : f.end,
      savedDays, savedStart, savedEnd,
    }));
  }
  const dirty = !sameDays(form.days, form.savedDays) || form.start !== form.savedStart || form.end !== form.savedEnd;
  useUnsent(dirty);
  const toggle = (i: number) =>
    setForm((f) => ({
      ...f,
      days: f.days.includes(i) ? f.days.filter((x) => x !== i) : [...f.days, i].sort((a, b) => a - b),
    }));
  return (
    <div className="pb-3 pt-1">
      <div className="flex flex-wrap gap-2 text-sm">
        {DAYS.map((name, i) => (
          <label key={i} className="flex items-center gap-1">
            <input type="checkbox" checked={form.days.includes(i)} disabled={inert} onChange={() => toggle(i)} />
            {name}
          </label>
        ))}
      </div>
      <div className="flex flex-wrap items-center gap-2 pt-2">
        <input type="time" aria-label="Start time" value={form.start} disabled={inert} onChange={(e) => setForm((f) => ({ ...f, start: e.target.value }))} className="rounded border border-surface-700 bg-surface-900 px-2 py-1 text-sm" />
        <span className="text-sm">to</span>
        <input type="time" aria-label="End time" value={form.end} disabled={inert} onChange={(e) => setForm((f) => ({ ...f, end: e.target.value }))} className="rounded border border-surface-700 bg-surface-900 px-2 py-1 text-sm" />
        <Button small disabled={inert} onClick={() => void d.setSchedule({ enabled: true, days: form.days, start: form.start, end: form.end })}>
          Save
        </Button>
      </div>
      {(d.s.msgs.schedule || p.ctx?.msgs?.schedule) && <Msg className="pt-2">{d.s.msgs.schedule || p.ctx?.msgs?.schedule}</Msg>}
    </div>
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
  const rename = useRename(d, desk, title);
  const [change, setChange] = useState(!!typed(d, `edit:${desk}`));
  // the last schedule this page saw, so turning working hours off and on again keeps it
  const schedKey = JSON.stringify(p.ctx?.schedule ?? null);
  const [lastSched, setLastSched] = useState(() => ({ key: schedKey, sched: p.ctx?.schedule ?? null }));
  if (p.ctx?.schedule && lastSched.key !== schedKey) setLastSched({ key: schedKey, sched: p.ctx.schedule });
  const schedMsg = d.s.msgs.schedule || p.ctx?.msgs?.schedule;
  const low = warningsOf(d).filter((w) => w.badge);
  const noted = d.s.msgs[MANAGE] || p.ctx?.msgs?.[MANAGE];
  const said = [refused, d.s.msgs.retry || p.ctx?.msgs?.retry, orchSaid(d.s, desk).said, deskRow(d.s)?.own ? "" : noted].filter(Boolean);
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
        {!stopped && p.ctx?.scheduleHoldUntil && !p.ctx?.paused && (
          <p data-schedule-running className={clsx("m-0 pt-0.5", MORE)}>
            Running until {dayClock(p.ctx.scheduleHoldUntil)}
          </p>
        )}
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
              <Row
                label="Working hours"
                more={p.ctx?.schedule ? `${(p.ctx.schedule.days || []).map((dd: number) => ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][dd] ?? dd).join(", ")} ${p.ctx.schedule.start}-${p.ctx.schedule.end}` : "off"}
                end={
                  <Button
                    small
                    disabled={inert}
                    onClick={() => {
                      const keep = lastSched.sched ?? { days: [0, 1, 2, 3, 4], start: "09:00", end: "17:00" };
                      void d.setSchedule(p.ctx?.schedule ? { enabled: false } : { enabled: true, ...keep });
                    }}
                  >
                    {p.ctx?.schedule ? "Turn off" : "Turn on"}
                  </Button>
                }
              />
              {!p.ctx?.schedule && schedMsg && <Msg className="pb-2">{schedMsg}</Msg>}
              {p.ctx?.schedule && <WorkingHours d={d} p={p} inert={inert} />}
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
            {paused && p.ctx?.schedulePausedUntil && (
              <Button small disabled={inert} title="Keep the desk paused past its next working window" onClick={() => void d.setPaused(true)}>
                Pause
              </Button>
            )}
            <Button
              small
              pending={busy ? "sending" : false}
              disabled={inert}
              title={paused ? "Resume catches up with what happened meanwhile" : "No orchestrator turns and no new sessions; your answers wait"}
              onClick={() => void d.setPaused(!paused)}
            >
              {paused ? "Resume" : "Pause"}
            </Button>
            <OrchButton d={d} desk={desk} any />
          </>
        )}
      </footer>
    </main>
  );
}
