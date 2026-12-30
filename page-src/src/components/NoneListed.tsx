// One line over the page while aoe lists none of the desks' sessions (desk_core/listing.py): the desks start, forget and send
// nothing until it does. It is the same for every desk, and goes by itself. Once a look the maintainer asked for has found none,
// they can start new orchestrators.
import { TriangleAlert } from "lucide-react";
import { isReadOnly } from "../store";
import type { Desk } from "../useDesk";
import { Button } from "./ui";

export function NoneListed({ d }: { d: Desk }) {
  const { s } = d;
  const { none, said } = s.desks?.noneListed || {};
  const busy = s.busy.look?.action;
  // there while it says nothing too: a screen reader tells what comes into it
  return (
    <div role="status" className="flex-none">
      {s.desks?.noneListed && (
        <div data-none-listed className="mx-2 mt-0 mb-2 flex flex-wrap items-center gap-x-3 gap-y-1.5 rounded-lg border border-surface-700 px-3 py-1.5 text-note text-text-primary">
          <span className="flex min-w-0 flex-[1_1_16rem] items-start gap-2">
            <TriangleAlert size={14} aria-hidden className="mt-[3px] flex-none text-status-warning" />
            aoe shows none of your sessions right now, so Desks started no new orchestrators. Your cards are safe.
          </span>
          {said && <span className="min-w-0 flex-[1_1_16rem] text-text-secondary">{said}</span>}
          {!isReadOnly(s) && (
            <span className="flex flex-wrap gap-2">
              <Button small pending={busy === "look" ? "sending" : !!busy && "quiet"} disabled={!s.connected} onClick={() => void d.lookAgain()}>
                Look again
              </Button>
              {none && (
                <Button small pending={busy === "start" ? "sending" : !!busy && "quiet"} disabled={!s.connected} onClick={() => void d.startNew()}>
                  Start new ones
                </Button>
              )}
            </span>
          )}
        </div>
      )}
    </div>
  );
}
