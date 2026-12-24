// A link to the web: the browser opens it in a new tab.
import type { ReactNode } from "react";

export function WebLink({ url, className, children, ...rest }: { url: string; className?: string; children: ReactNode; "data-pr-link"?: boolean }) {
  // the row or card around it takes no click of a link
  const stop = (e: { stopPropagation(): void }) => e.stopPropagation();
  return (
    <a {...rest} href={url} target="_blank" rel="noopener noreferrer" draggable={false} title={url} onClick={stop} onAuxClick={stop} className={className}>
      {children}
    </a>
  );
}
