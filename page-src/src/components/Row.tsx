// A line of a settings page: what it is, how it is set, and its control or what it opens.
import clsx from "clsx";
import { ChevronRight } from "lucide-react";
import type { ReactNode, Ref } from "react";

export const LABEL = "text-note text-text-primary phone:text-title";
export const MORE = "text-xs text-text-secondary phone:text-note";
const FOCUS = "focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-500";

/** The chevron's tip, not its box, ends at the rows' edge. */
const Go = ({ open }: { open?: boolean }) => (
  <ChevronRight size={16} aria-hidden className={clsx("-mr-[5.33px] flex-none text-text-dim transition-transform", open && "rotate-90")} />
);

export function Row({ ref, label, more, value, end, open, controls, disabled, onClick }: {
  ref?: Ref<HTMLButtonElement>;
  label: string;
  more?: ReactNode;
  value?: string;
  /** the row's control, where the row itself opens nothing */
  end?: ReactNode;
  open?: boolean;
  /** the id of what it opens */
  controls?: string;
  disabled?: boolean;
  onClick?: () => void;
}) {
  const row = "flex min-h-14 w-full items-center gap-4 py-2 text-left phone:min-h-15";
  const words = (
    <span className="min-w-0 flex-1">
      <span className={clsx("block", LABEL)}>{label}</span>
      {more && <span className={clsx("block", MORE)}>{more}</span>}
    </span>
  );
  if (!onClick)
    return (
      <div className={row}>
        {words}
        {end}
      </div>
    );
  return (
    <button
      ref={ref}
      type="button"
      disabled={disabled}
      aria-expanded={open}
      aria-controls={open ? controls : undefined}
      onClick={onClick}
      className={clsx(row, FOCUS, "cursor-pointer hover:text-text-bright disabled:cursor-default disabled:opacity-45")}
    >
      {words}
      {value && <span className={clsx("max-w-[60%] truncate", MORE)}>{value}</span>}
      <Go open={open} />
    </button>
  );
}
