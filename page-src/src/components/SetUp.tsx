// A desk with no instructions: its orchestrator starts, then sets the desk up with the maintainer in its session. What the
// desk waits for is said here, and only here (setup() in places.py has the same for the terminal).
import clsx from "clsx";
import { Check, Circle, CircleDot, LoaderCircle, Sparkles, SquareArrowOutUpRight, X } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { deskTitle, draftsText, MANAGE, pauseOf } from "../model";
import type { SetupStep } from "../types";
import { useCopy } from "../useCopy";
import type { Desk } from "../useDesk";
import { COLUMN } from "./PageHead";
import { RemoveDesk } from "./RemoveDesk";
import { DeskIcon } from "./Tabs";
import { Button, Chip, CopyMark, FIELD, Msg, type Tone } from "./ui";

/** Seconds a start takes at most as a rule (SLOW in places.py). */
const SLOW = 30;
const LINE = "m-0 text-note text-text-secondary";
const sentence = (s: string) => `${s.charAt(0).toUpperCase()}${s.slice(1).replace(/\.$/, "")}.`;

/** The seconds since then, counting. */
function useSeconds(since?: string | null) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!since) return;
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [since]);
  return since ? Math.max(0, Math.floor((now - Date.parse(since)) / 1000)) : null;
}

/** No project is registered, so there is nowhere to start a session. */
function ChooseProject({ d, folders }: { d: Desk; folders: string[] }) {
  const [path, setPath] = useState("");
  const busy = d.s.busy.project;
  const inert = d.ro || !d.s.connected || !!busy;
  const send = () => {
    if (path.trim() && !inert) void d.addProject(path.trim());
  };
  const said = d.s.msgs.project || d.s.payload?.ctx?.msgs?.project;
  return (
    <>
      <p className={LINE}>Choose one; aoe adds it to its projects{pauseOf(d.s, d.s.desk).paused ? "." : ", and the orchestrator starts."}</p>
      {folders.length > 0 && (
        <ul aria-label="Folders with sessions" className="m-0 list-none space-y-1 p-0">
          {folders.map((p) => (
            <li key={p} className="flex items-center gap-2">
              <span title={p} className="min-w-0 flex-1 truncate font-mono text-xs text-text-primary">
                {p}
              </span>
              <Button small aria-label={`Use ${p}`} disabled={inert} pending={busy?.action === p ? "sending" : false} onClick={() => void d.addProject(p)} className="tap:h-11">
                Use
              </Button>
            </li>
          ))}
        </ul>
      )}
      {/* no form: the page's sandbox lets none be sent */}
      <div className="flex items-center gap-2">
        <input
          type="text"
          aria-label="Folder of a project"
          placeholder="/home/you/project"
          autoCapitalize="off"
          autoCorrect="off"
          spellCheck={false}
          value={path}
          onChange={(e) => setPath(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && !e.nativeEvent.isComposing && send()}
          className={clsx(FIELD, "min-h-0! min-w-0 flex-1 py-1! font-mono tap:h-11")}
        />
        <Button small main disabled={inert || !path.trim()} onClick={send} className="tap:h-11">
          Use this folder
        </Button>
      </div>
      {said && (
        <div role="alert">
          <Msg>{said}</Msg>
        </div>
      )}
    </>
  );
}

/** A desk's icon on the pages that set it up. */
export const Tile = ({ icon }: { icon?: string }) => (
  <span className="grid size-9 flex-none place-items-center rounded-lg bg-surface-800 text-text-primary">
    <DeskIcon name={icon} size={18} />
  </span>
);

/** And its state there. */
export const State = ({ tone, children }: { tone: Tone; children: ReactNode }) => (
  <Chip tone={tone} className="mr-0! h-6! flex-none px-2.5! font-sans! text-xs!">
    {children}
  </Chip>
);

const clock = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;

const MARKS = {
  done: <Check size={16} className="text-status-running" />,
  runs: <LoaderCircle size={16} className="animate-spin text-accent-500 motion-reduce:animate-none" />,
  yours: <CircleDot size={16} className="text-status-warning" />,
  failed: <X size={16} className="text-status-error-text" />,
  later: <Circle size={16} className="text-surface-600" />,
};

function Step({ is, time, children }: { is: keyof typeof MARKS; time?: number | null; children: ReactNode }) {
  const now = is !== "done" && is !== "later";
  return (
    <li aria-current={now ? "step" : undefined} className={clsx("flex items-center gap-2.5", now ? "font-medium text-text-primary" : "text-text-secondary")}>
      <span aria-hidden className="flex-none">
        {MARKS[is]}
      </span>
      {children}
      {time != null && <span className="font-mono text-xs font-normal text-text-secondary tabular-nums">{clock(time)}</span>}
    </li>
  );
}

const CHIPS: Record<SetupStep["state"], [string, Tone, string]> = {
  starting: ["Starting…", "none", "border-surface-700"],
  ready: ["Needs you", "warn", "border-status-warning/45"],
  failed: ["Didn't start", "err", "border-status-error/45"],
  paused: ["Paused", "none", "border-surface-700"],
};

function CopyLog({ log }: { log: string }) {
  const [done, copy] = useCopy(log);
  return (
    <Button onClick={copy}>
      <CopyMark done={done} />
      {done === "no" ? "Not copied" : "Copy log"}
    </Button>
  );
}

/** Give it the desk as its key: what is typed and asked in it is about that one. */
export function SetUp({ d, className }: { d: Desk; className?: string }) {
  const p = d.s.payload!;
  const { desk, msgs, busy } = d.s;
  const session = p.orch?.session;
  // an older worker sends no step
  const step: SetupStep = p.ctx?.step || (session ? { state: "ready", session } : { state: "starting" });
  const { state } = step;
  const failed = state === "failed";
  const s = useSeconds(state === "starting" ? step.since : null);
  const slow = s !== null && s >= SLOW;
  const [word, tone, border] = CHIPS[state];
  const pause = pauseOf(d.s, desk);
  const [asks, setAsks] = useState(false);
  const remove = useRef<HTMLButtonElement>(null);
  if (asks && !failed) setAsks(false); // the next failure doesn't ask by itself

  // a button that goes with its state leaves the focus on the card, not nowhere
  const card = useRef<HTMLElement>(null);
  const main = useRef<HTMLButtonElement>(null);
  const inside = useRef(false);
  useLayoutEffect(() => {
    if (inside.current && !card.current!.contains(document.activeElement)) (main.current || card.current!).focus();
  });

  const inert = d.ro || !d.s.connected;
  const open = { onClick: () => d.openSession(step.session!) };
  const resume = { pending: pause.busy && ("sending" as const), disabled: inert, onClick: () => void d.setPaused(false), children: "Resume" };
  const resumes = state === "paused" || !!step.paused;
  const go =
    state === "ready"
      ? { ...open, main: true, children: "Answer questions" }
      : resumes
        ? { main: true, ...resume }
        : step.project
          ? null
          : (failed || slow) && step.session
            ? { ...open, main: failed, children: <><SquareArrowOutUpRight size={14} aria-hidden />Open its Session</> }
            : failed && !step.again
              ? { main: true, pending: busy.retry && ("sending" as const), disabled: inert, onClick: () => void d.retryOrch(), children: "Retry" }
              : { pending: "sending" as const, children: failed ? "Trying again…" : "Starting…" };
  // the split pane shows that session: there is nothing to open
  const shown = !!step.session && d.s.pane.session === step.session && !!go && "onClick" in go && go.onClick === open.onClick;
  const under =
    state === "ready"
      ? "Opens the orchestrator's Session here."
      : state === "starting"
        ? slow ? "Taking longer than usual." : "Usually under 30 seconds."
        : state === "paused" || (step.project && pause.paused)
          ? "The desk is paused: its orchestrator starts when you resume it."
          : step.paused
            ? "The desk is paused: it tries once more when you resume it."
            : step.again && "The desk tries once more by itself soon.";
  const reason = sentence(step.reason || "no reason given");
  const said = failed
    ? `The orchestrator didn't start: ${reason} ${under || ""}`
    : state === "ready" ? "The orchestrator is ready for your answers." : state === "starting" && !slow ? "Starting the orchestrator." : under;
  const log = failed && step.log?.join("\n");
  const refused = [step.session && msgs[`open:${step.session}`], pause.refused, failed && (msgs.retry || p.ctx?.msgs?.retry), failed && (msgs[MANAGE] || p.ctx?.msgs?.[MANAGE])];
  return (
    <section
      ref={card}
      tabIndex={-1}
      aria-label="Set up the desk"
      data-setup={state}
      onFocus={() => (inside.current = true)}
      onBlur={(e) => (inside.current = e.currentTarget.contains(e.relatedTarget))}
      className={clsx("grid grid-cols-[minmax(0,1fr)] gap-5 rounded-xl border bg-surface-900 p-5 text-note text-text-secondary outline-none phone:bg-surface-850 phone:p-4", border, className)}
    >
      <p role="status" className="sr-only">
        {said}
      </p>
      <header className="flex items-center gap-3">
        <Tile icon={p.desk?.icon} />
        <h2 className="m-0 min-w-0 flex-1 truncate text-title font-semibold text-text-primary">{deskTitle(p)}</h2>
        <State tone={tone}>{word}</State>
      </header>
      {!failed && <p className="m-0">The orchestrator asks a few questions in its Session and writes the desk's instructions with you. No work starts until you agree to them.</p>}
      <ol className="m-0 grid list-none gap-2.5 p-0">
        <Step is="done">Desk added</Step>
        <Step is={({ ready: "done", failed: "failed", paused: "later", starting: "runs" } as const)[state]} time={state === "ready" ? step.took : s}>
          {{ ready: "Orchestrator started", failed: "The orchestrator didn't start", paused: "Start the orchestrator", starting: "Starting the orchestrator" }[state]}
        </Step>
        <Step is={state === "ready" ? "yours" : "later"}>Answer a few questions</Step>
        <Step is="later">Agree to the desk's instructions</Step>
      </ol>
      {failed && (
        <div className="grid gap-1.5 wrap-anywhere select-text">
          <p className="m-0 font-medium text-status-error-text">{reason}</p>
          {step.project ? <ChooseProject d={d} folders={step.folders || []} /> : step.hint && <p className="m-0 text-text-primary">{sentence(step.hint)}</p>}
        </div>
      )}
      {log && (
        <div className="grid gap-1.5">
          <span className="text-xs">Last lines of the desk's log</span>
          <pre className="m-0 rounded-lg border border-surface-700 bg-surface-950 px-3 py-2.5 font-mono text-xs leading-5 wrap-anywhere whitespace-pre-wrap select-text">{log}</pre>
        </div>
      )}
      <div className="grid gap-2">
        <div className="flex flex-wrap gap-2 empty:hidden phone:grid phone:grid-cols-2">
          {go && !shown && <Button ref={main} {...go} className="phone:col-span-2" />}
          {pause.paused && !resumes && <Button {...resume} className="phone:col-span-2" />}
          {log && <CopyLog log={log} />}
          {failed && (
            <Button ref={remove} disabled={inert} aria-expanded={asks} onClick={() => setAsks(true)} className={clsx("ml-auto phone:ml-0", !log && "phone:col-span-2")}>
              Remove desk…
            </Button>
          )}
        </div>
        {under && !shown && <span className={clsx("text-xs phone:text-center", slow && "text-status-warning")}>{under}</span>}
        {refused.map((m) => m && <Msg key={m} className="wrap-anywhere">{m}</Msg>)}
      </div>
      {failed && asks && (
        <RemoveDesk
          {...{ d, id: desk, title: deskTitle(p), where: "under Manage desks" }}
          holds={p.ctx?.holds}
          cancel={() => {
            setAsks(false);
            remove.current?.focus();
          }}
          className="grid gap-3"
        />
      )}
      {step.note && <p className="m-0 text-xs wrap-anywhere">{step.note}</p>}
    </section>
  );
}

/** The setup is the whole page of a desk with no cards. */
export function SetUpPage({ d }: { d: Desk }) {
  const drafts = d.s.desks?.drafts || 0;
  return (
    <main aria-label="Desk setup" className="scroll-box scroll-end min-h-0 min-w-0 flex-1">
      <div className={clsx(COLUMN, "grid gap-4")}>
        <SetUp d={d} />
        <div className="flex flex-wrap gap-2">
          <Button onClick={() => d.dispatch({ type: "page", page: "about" })}>Desk settings</Button>
          {/* with more desks All leads there */}
          {d.s.desks?.total === 1 && (
            <Button aria-label={drafts ? draftsText(drafts) : undefined} disabled={d.ro} onClick={() => d.openDesk(MANAGE)}>
              Manage desks
              {drafts > 0 && <><Sparkles size={14} aria-hidden />{drafts}</>}
            </Button>
          )}
        </div>
      </div>
    </main>
  );
}
