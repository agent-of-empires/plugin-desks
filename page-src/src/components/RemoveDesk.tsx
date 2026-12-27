// The question before a desk is removed, under what asked it: Manage desks, or the card of a start that failed.
import { MANAGE } from "../model";
import type { Desk } from "../useDesk";
import { Button } from "./ui";

const some = (n: number, one: string) => `${n} ${one}${n === 1 ? "" : "s"}`;

/** What becomes of what the desk holds. */
function left([cards, sessions]: [number, number]) {
  return [
    cards ? `Its ${some(cards, "open card")} ${cards === 1 ? "waits" : "wait"} with it.` : "",
    sessions
      ? `Its ${some(sessions, "work session")} ${sessions === 1 ? "keeps" : "keep"} running with no desk to follow ${sessions === 1 ? "it" : "them"}: stop ${sessions === 1 ? "it" : "them"} in aoe if you don't want that.`
      : "",
  ].join(" ");
}

export function RemoveDesk({ d, id, title, where, holds = [0, 0], cancel, className }: {
  d: Desk;
  id: string;
  title: string;
  /** where it can be brought back */
  where: string;
  /** its open cards, its work sessions */
  holds?: [number, number];
  /** gives the focus back to what asked */
  cancel: () => void;
  className?: string;
}) {
  return (
    <div data-confirm className={className}>
      <p className="m-0 max-w-prose">
        Remove the {title}? Its orchestrator session is archived. Its cards, instructions and history are kept, and you can bring it back {where}. {left(holds)}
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
