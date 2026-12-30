// A desk's page while the desk is off, with Turn on, or held back, with why.
import clsx from "clsx";
import { useState } from "react";
import { deskRow, MANAGE } from "../model";
import { typed } from "../newDesk";
import type { Desk } from "../useDesk";
import { EditDesk } from "./Designs";
import { Button, Msg } from "./ui";

/** The whole page while another Desks program has the desks. */
export function Elsewhere({ children }: { children: string }) {
  return (
    <main className="grid h-full place-items-center overflow-auto bg-page p-6">
      <h1 className="sr-only">Desks</h1>
      <p data-elsewhere className="m-0 max-w-md text-center text-note text-text-secondary select-text">
        {children}
      </p>
    </main>
  );
}

export function DeskOff({ d, className }: { d: Desk; className?: string }) {
  const off = d.s.off;
  const title = off?.title || "desk";
  const msg = d.s.msgs.power || d.s.msgs[MANAGE] || off?.msg;
  const { desk } = d.s;
  const [change, setChange] = useState(!!typed(d, `edit:${desk}`));
  return (
    <main
      aria-label="Desk off"
      className={clsx(
        "card-shadow grid min-h-0 min-w-0 flex-1 place-items-center overflow-auto rounded-xl border border-surface-700 bg-surface-900 p-6",
        className,
      )}
    >
      <div data-off className="flex max-w-md min-w-0 flex-col items-center gap-3 text-center text-note text-text-secondary">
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
        {deskRow(d.s)?.own && !off?.why && !change && (
          <Button small disabled={d.ro || !d.s.connected} onClick={() => setChange(true)}>
            Change this desk
          </Button>
        )}
        {change && (
          <div className="w-full text-left">
            <EditDesk d={d} id={desk} title={title} close={() => setChange(false)} />
          </div>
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
