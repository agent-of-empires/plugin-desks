// The head of a page over the desks, and the column it starts: at the left, 720px wide, 48px from aoe's sidebar.
import type { ReactNode } from "react";

/** The column. With the page's own 8px and border, its padding makes the 48. */
export const COLUMN = "max-w-[798px] px-[39px] py-8 max-lg:px-6 max-sm:px-3 max-sm:py-4";

export function PageHead({ title, back, children }: {
  title: string;
  /** where the page was opened from */
  back?: { label: string; onClick: () => void; disabled?: boolean };
  /** what the page is for, in a sentence or two */
  children?: ReactNode;
}) {
  return (
    <header className="grid justify-items-start gap-1">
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
      <h2 className="m-0 text-xl font-semibold text-text-primary">{title}</h2>
      {children && <p className="m-0 max-w-prose">{children}</p>}
    </header>
  );
}
