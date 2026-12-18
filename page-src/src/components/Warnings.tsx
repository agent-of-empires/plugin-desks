// The warnings. Those that need the maintainer are one banner across the top of the page: one
// line each, worst first. Those that pass by themselves are one small badge beside the desk's status that
// opens to their text. Nothing to dismiss: a warning goes when what it says is no longer true.
import clsx from "clsx";
import { CircleAlert, TriangleAlert } from "lucide-react";
import { useRef, useState, type ReactNode } from "react";
import type { Warning } from "../warnings";
import { Button, Popover } from "./ui";

export function WarningBanner({ warnings, footer }: { warnings: Warning[]; footer?: ReactNode }) {
  if (!warnings.length) return null;
  const alert = warnings.some((w) => w.alert);
  return (
    <section
      aria-label="Warnings"
      data-warnings={alert ? "alert" : "warn"}
      className={clsx(
        "mx-2 mb-2 flex-none rounded-lg border px-3 py-1.5 text-[13px]",
        alert ? "border-status-error/40 bg-status-error/10" : "border-status-warning/40 bg-status-warning/10",
      )}
    >
      <ul className="m-0 list-none space-y-1 p-0">
        {warnings.map((w) => {
          const Icon = w.alert ? CircleAlert : TriangleAlert;
          return (
            <li key={w.key} data-warning={w.key.split(":")[0]} className="flex items-center gap-2">
              <Icon
                size={14}
                aria-hidden
                className={clsx("flex-none", w.alert ? "text-status-error-text" : "text-status-warning")}
              />
              <p role={w.alert ? "alert" : undefined} className="m-0 min-w-0 flex-1 [overflow-wrap:anywhere]">
                <span className="font-medium text-text-primary">{w.text}</span>
                {w.detail && <span className="text-text-secondary"> · {w.detail}</span>}
              </p>
              {w.action && (
                <Button
                  small
                  className="flex-none"
                  pending={w.action.pending ? "sending" : false}
                  disabled={w.action.disabled}
                  onClick={w.action.onClick}
                >
                  {w.action.label}
                </Button>
              )}
            </li>
          );
        })}
      </ul>
      {footer && <div className="mt-1">{footer}</div>}
    </section>
  );
}

export function WarningBadge({ warnings, short }: { warnings: Warning[]; short?: boolean }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLButtonElement>(null);
  if (!warnings.length) return null;
  const words = [...new Set(warnings.map((w) => w.badge))].join(" · ");
  return (
    <>
      <button
        ref={ref}
        type="button"
        data-warning-badge
        aria-expanded={open}
        aria-haspopup="dialog"
        aria-controls="warning-details"
        aria-label={`${words}. Details`}
        onClick={() => setOpen(!open)}
        className="inline-flex h-7 min-w-0 cursor-pointer items-center gap-1.5 rounded-lg px-2 text-xs text-text-secondary hover:bg-surface-800 focus-visible:outline-2 focus-visible:outline-accent-500 tap:h-11 tap:min-w-11 tap:justify-center"
      >
        <TriangleAlert size={12} aria-hidden className="flex-none text-status-warning" />
        {!short && <span className="truncate">{words}</span>}
      </button>
      <Popover
        anchor={ref}
        open={open}
        onClose={() => setOpen(false)}
        label="Warning details"
        id="warning-details"
        align="start"
        className="w-[22rem] p-3"
      >
        <div className="scroll-box min-h-0 space-y-2">
          {warnings.map((w) => (
            <div key={w.key} data-warning={w.key.split(":")[0]}>
              <p className="m-0 font-medium">{w.text}</p>
              {w.detail && <p className="m-0 text-text-secondary">{w.detail}</p>}
            </div>
          ))}
        </div>
      </Popover>
    </>
  );
}
