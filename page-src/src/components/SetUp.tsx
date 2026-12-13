// A desk with no instructions: the orchestrator sets it up with the maintainer in its session.
import clsx from "clsx";
import type { Desk } from "../useDesk";
import { OpenSession } from "./OpenSession";
import { Button } from "./ui";

export function SetUp({ d, className }: { d: Desk; className?: string }) {
  const orch = d.s.payload?.orch?.session;
  return (
    <section
      aria-label="Set up the desk"
      data-setup
      className={clsx(
        "space-y-2.5 rounded-lg border border-accent-500/40 bg-surface-850 px-3 py-3",
        className,
      )}
    >
      <h3 className="m-0 text-[13px] font-semibold text-text-primary">
        Set up your desk
      </h3>
      <p className="m-0 text-[13px] text-text-secondary">
        The orchestrator asks a few questions in its session and writes the
        desk's instructions with you. Nothing starts until you agree to them.
      </p>
      {orch ? (
        <OpenSession
          d={d}
          id={orch}
          main
          label="Set up with the orchestrator"
          buttonClass="tap:h-11"
        >
          Set up with the orchestrator
        </OpenSession>
      ) : (
        <div className="flex flex-wrap items-center gap-2">
          <Button small main disabled className="tap:h-11">
            Set up with the orchestrator
          </Button>
          <span className="text-xs text-text-muted">
            The orchestrator is starting; this opens it once it runs.
          </span>
        </div>
      )}
    </section>
  );
}
