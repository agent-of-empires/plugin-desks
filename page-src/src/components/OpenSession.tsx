// A button that opens an aoe session and its panes: in aoe's split view beside the page where the host has one
// (the session's own side panels, such as diff, terminal, agent, GitHub and Linear, come with it), else in a
// browser tab on a desktop (newTab, so the desk stays), or in place of the page on a phone. Its failure is said
// right beside it (the place the click was made), not in a banner or the card's message line. Gone while the
// split pane shows that session: there is nothing to open.
import clsx from "clsx";
import { PanelsTopLeft } from "lucide-react";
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
  main,
  newTab,
}: {
  d: Desk;
  id: string;
  children: ReactNode;
  /** the button's accessible name, when its text is short */
  label?: string;
  className?: string;
  buttonClass?: string;
  /** the view's primary action */
  main?: boolean;
  /** open a browser tab when split view is not available, so the desk and its split pane stay */
  newTab?: boolean;
}) {
  const err = d.s.msgs[`open:${id}`];
  if (d.s.pane.session === id) return null;
  const title = d.s.pane.splitView === true ? "Open the session and its panes in split view" : newTab ? "Open the session in a new tab" : "Open the session and its panes";
  return (
    <span data-keep-sheet className={clsx("inline-flex min-w-0 flex-wrap items-center gap-2", className)}>
      {err && (
        <span role="alert" className="min-w-0 text-xs text-status-error-text">
          {err}
        </span>
      )}
      <Button small main={main} className={buttonClass} aria-label={label} title={title} onClick={() => d.openSession(id, newTab)}>
        <PanelsTopLeft size={13} aria-hidden />
        {children}
      </Button>
    </span>
  );
}
