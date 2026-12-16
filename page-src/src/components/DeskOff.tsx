// A desk's page while the desk is off, with Turn on, or held back, with why.
import clsx from "clsx";
import { MANAGE } from "../model";
import type { Desk } from "../useDesk";
import { Button, Msg } from "./ui";

export function DeskOff({ d, className }: { d: Desk; className?: string }) {
  const off = d.s.off;
  const title = off?.title || "desk";
  const msg = d.s.msgs.power || off?.msg;
  return (
    <main
      aria-label="Desk off"
      className={clsx(
        "card-shadow grid min-h-0 min-w-0 flex-1 place-items-center overflow-auto rounded-xl border border-surface-700 bg-surface-900 p-6",
        className,
      )}
    >
      <div data-off className="flex max-w-md min-w-0 flex-col items-center gap-3 text-center text-[13px] text-text-secondary">
        {off?.why ? (
          <p className="m-0 max-w-full wrap-anywhere select-text">
            The {title} has not started. {off.why}
          </p>
        ) : (
          <p className="m-0">The {title} is off. Its data is kept.</p>
        )}
        {off?.turnOn && (
          <Button pending={d.s.busy.power ? "sending" : false} disabled={d.ro || !d.s.connected} onClick={() => void d.setOn(true)}>
            Turn on
          </Button>
        )}
        {d.s.desks?.total === 1 && (
          <Button small disabled={d.ro} onClick={() => d.openDesk(MANAGE)}>
            Manage desks
          </Button>
        )}
        {msg && <Msg className="wrap-anywhere">{msg}</Msg>}
      </div>
    </main>
  );
}
