// A button that opens an aoe session, with its failure said right beside it (the place the
// click was made), not in a banner or the card's message line. Gone while the split pane shows
// that session: there is nothing to open.
import clsx from "clsx";
import { SquareArrowOutUpRight } from "lucide-react";
import type { ReactNode } from "react";
import type { Desk } from "../useDesk";
import { Button } from "./ui";

export function OpenSession({
  d,
  id,
  children,
  label,
  className,
  buttonClass,
  icon = 13,
  main,
  errorElsewhere,
  newTab,
}: {
  d: Desk;
  id: string;
  children: ReactNode;
  /** the button's accessible name, when its text is short */
  label?: string;
  className?: string;
  buttonClass?: string;
  icon?: number;
  /** the view's primary action */
  main?: boolean;
  /** the caller says a failure itself, where there is room (the phone's card bar) */
  errorElsewhere?: boolean;
  /** open a browser tab, so the desk and its split pane stay */
  newTab?: boolean;
}) {
  const err = errorElsewhere ? undefined : d.s.msgs[`open:${id}`];
  if (d.s.pane.session === id) return null;
  return (
    <span data-keep-sheet className={clsx("inline-flex min-w-0 items-center gap-2", className)}>
      {err && (
        <span role="alert" title={err} className="min-w-0 truncate text-xs text-status-error-text max-sm:max-w-40">
          {err}
        </span>
      )}
      <Button small main={main} className={buttonClass} aria-label={label} onClick={() => d.openSession(id, newTab)}>
        <SquareArrowOutUpRight size={icon} aria-hidden />
        {children}
      </Button>
    </span>
  );
}
