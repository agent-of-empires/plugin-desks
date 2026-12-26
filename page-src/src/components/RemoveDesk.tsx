// The question before a desk is removed, under what asked it: Manage desks, or the card of a start that failed.
import { MANAGE } from "../model";
import type { Desk } from "../useDesk";
import { Button } from "./ui";

export function RemoveDesk({ d, id, title, where, left, cancel, className }: {
  d: Desk;
  id: string;
  title: string;
  /** where it can be brought back */
  where: string;
  /** what becomes of the cards and sessions it holds */
  left?: string;
  /** gives the focus back to what asked */
  cancel: () => void;
  className?: string;
}) {
  return (
    <div data-confirm className={className}>
      <p className="m-0 max-w-prose">
        Remove the {title}? Its orchestrator session is archived. Its cards, instructions and history are kept, and you can bring it back {where}. {left}
      </p>
      <div className="flex gap-2">
        <Button small main tone="stop" disabled={d.ro || !d.s.connected || !!d.s.busy[MANAGE]} onClick={() => void d.changeDesks("desk.remove", {}, id)}>
          Remove
        </Button>
        <Button small autoFocus onClick={cancel}>
          Cancel
        </Button>
      </div>
    </div>
  );
}
