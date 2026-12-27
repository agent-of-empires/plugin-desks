// The head of a page over the desks, and the column it starts: at the left, 720px wide, 24px from the frame's edge.
import clsx from "clsx";
import type { ReactNode } from "react";

/** The column. With the page's own 8px and border, its padding makes the 24. */
export const COLUMN = "max-w-[750px] px-[15px] py-6 max-sm:px-3 max-sm:py-4";

export function PageHead({ title, first, back, children }: {
  title: string;
  /** on the first pages of a new install */
  first?: boolean;
  /** where the page was opened from */
  back?: { label: string; onClick: () => void; disabled?: boolean };
  /** what the page is for, in a sentence or two */
  children?: ReactNode;
}) {
  return (
    <header className={clsx("grid justify-items-start", first ? "gap-2 pb-2 text-note text-text-secondary" : "gap-1")}>
      {back && (
        <button
          type="button"
          disabled={back.disabled}
          onClick={back.onClick}
          className="max-w-full cursor-pointer truncate rounded-sm text-note text-text-secondary underline-offset-2 hover:text-text-primary hover:underline focus-visible:outline-2 focus-visible:outline-accent-500 disabled:cursor-default disabled:opacity-45 tap:min-h-11"
        >
          {back.label}
        </button>
      )}
      <h2 className={clsx("m-0 font-semibold text-text-primary", first ? "text-2xl leading-tight" : "text-xl")}>{title}</h2>
      {children && <p className="m-0 max-w-prose">{children}</p>}
    </header>
  );
}
