// A desk's page while the desk is off: one line, and where to turn it on.
import clsx from "clsx";
import type { Desk } from "../useDesk";

export function DeskOff({ d, className }: { d: Desk; className?: string }) {
  const off = d.s.off;
  const title = off?.title || "desk";
  const setting = off?.setting ? ` (${off.setting})` : "";
  return (
    <main
      aria-label="Desk off"
      className={clsx(
        "card-shadow grid min-h-0 min-w-0 flex-1 place-items-center rounded-xl border border-surface-700 bg-surface-900 p-6",
        className,
      )}
    >
      <p data-off className="m-0 max-w-md text-center text-[13px] text-text-secondary">
        The {title} is off. Turn it on in the plugin's settings{setting}.
      </p>
    </main>
  );
}
