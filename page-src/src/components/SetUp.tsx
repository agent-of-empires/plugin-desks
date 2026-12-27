// A desk with no instructions: its orchestrator starts, then sets the desk up with the maintainer in its session. What the
// desk waits for is said here, and only here (setup() in places.py has the same for the terminal).
import clsx from "clsx";
import { useEffect, useState } from "react";
import type { SetupStep } from "../types";
import type { Desk } from "../useDesk";
import { OpenSession } from "./OpenSession";
import { Button, FIELD, Msg } from "./ui";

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

function Starting({ d, step }: { d: Desk; step: SetupStep }) {
  const s = useSeconds(step.since);
  const slow = s !== null && s >= SLOW;
  return (
    <>
      <p data-start className={LINE}>
        Starting the orchestrator{s !== null && <span className="tabular-nums"> {`${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`}</span>}
      </p>
      <p role="status" className="m-0 text-xs text-text-secondary">
        {slow ? "Taking longer than usual." : "Usually under 30 seconds."}
      </p>
      {slow && step.session ? (
        <OpenSession d={d} id={step.session} className="justify-self-start" buttonClass="tap:h-11">
          Open its session
        </OpenSession>
      ) : (
        <Button small main disabled className="justify-self-start tap:h-11">
          Starting…
        </Button>
      )}
    </>
  );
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
      <p className={LINE}>Choose one; aoe adds it to its projects, and the orchestrator starts.</p>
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

function Failed({ d, step }: { d: Desk; step: SetupStep }) {
  const said = d.s.msgs.retry || d.s.payload?.ctx?.msgs?.retry;
  return (
    <>
      <p role="alert" className="m-0 text-note wrap-anywhere text-status-error-text select-text">
        The orchestrator didn't start: {sentence(step.reason || "no reason given")}
      </p>
      {step.project ? (
        <ChooseProject d={d} folders={step.folders || []} />
      ) : (
        <>
          {step.hint && <p className={clsx(LINE, "wrap-anywhere")}>{sentence(step.hint)}</p>}
          {step.again || step.paused ? (
            <p className="m-0 text-xs text-text-secondary">
              {step.paused ? "The desk is paused: it tries once more when you resume it." : "The desk tries once more by itself soon."}
            </p>
          ) : step.session ? (
            <OpenSession d={d} id={step.session} main className="justify-self-start" buttonClass="tap:h-11">
              Open its session
            </OpenSession>
          ) : (
            <Button small main pending={d.s.busy.retry ? "sending" : false} disabled={d.ro || !d.s.connected} onClick={() => void d.retryOrch()} className="justify-self-start tap:h-11">
              Retry
            </Button>
          )}
          {said && <Msg>{said}</Msg>}
        </>
      )}
    </>
  );
}

export function SetUp({ d, className }: { d: Desk; className?: string }) {
  const session = d.s.payload?.orch?.session;
  // an older worker sends no step
  const step: SetupStep = d.s.payload?.ctx?.step || (session ? { state: "ready", session } : { state: "starting" });
  return (
    <section
      aria-label="Set up the desk"
      data-setup={step.state}
      className={clsx("grid gap-2.5 rounded-lg border bg-surface-850 px-3 py-3", step.state === "failed" ? "border-status-error/45" : step.state === "ready" ? "border-status-warning/45" : "border-surface-700", className)}
    >
      <h2 className="m-0 text-note font-semibold text-text-primary">Set up your desk</h2>
      {step.state !== "failed" && (
        <p className={LINE}>
          The orchestrator asks a few questions in its session and writes the desk's instructions with you. Nothing runs until you agree to them.
        </p>
      )}
      {step.state === "failed" ? (
        <Failed d={d} step={step} />
      ) : step.state === "ready" ? (
        <OpenSession d={d} id={step.session!} main className="justify-self-start" buttonClass="tap:h-11">
          Answer questions
        </OpenSession>
      ) : step.state === "paused" ? (
        <p className={LINE}>The desk is paused: its orchestrator starts when you resume it.</p>
      ) : (
        <Starting key={step.since} d={d} step={step} />
      )}
      {step.note && <p className="m-0 text-xs wrap-anywhere text-text-secondary">{step.note}</p>}
    </section>
  );
}
