// One quiet line over the page before dream mode asks Claude for the first time: what that is, what it costs and where the switch
// is. The worker has the words (dream.py) and says when.
import { Moon } from "lucide-react";
import type { Desk } from "../useDesk";

export function DreamNotice({ d }: { d: Desk }) {
  const said = d.s.desks?.dreams;
  return said ? (
    <p data-dreams className="mx-2 mt-0 mb-2 flex flex-none items-start gap-2 rounded-lg border border-surface-700 px-3 py-1.5 text-note text-text-secondary">
      <Moon size={14} aria-hidden className="mt-[3px] flex-none" />
      <span className="min-w-0">
        <span className="font-medium text-text-primary">{said[0]}</span> {said[1]}
      </span>
    </p>
  ) : null;
}
