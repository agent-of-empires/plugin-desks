// A link to the web. The frame may open no window and must not navigate itself (the dashboard would remove it),
// so every way to follow a link asks the dashboard to open it, from the click itself: else the browser blocks the tab.
import { useContext, useState, type MouseEvent, type ReactNode } from "react";
import { LinksCtx } from "../links";

export function WebLink({ url, className, children, ...rest }: { url: string; className?: string; children: ReactNode; "data-pr-link"?: boolean }) {
  const open = useContext(LinksCtx);
  const [failed, setFailed] = useState(false);
  const follow = (e: MouseEvent) => {
    if (e.button > 1) return; // the right button's menu
    e.preventDefault();
    e.stopPropagation();
    setFailed(false);
    void open?.(url).then((ok) => setFailed(!ok));
  };
  return (
    <>
      <a
        {...rest}
        href={url}
        target="_blank"
        rel="noopener noreferrer"
        draggable={false}
        title={url}
        // a middle click is an auxclick, and Enter, Ctrl and Cmd click are clicks
        onClick={open ? follow : undefined}
        onAuxClick={open ? follow : undefined}
        className={className}
      >
        {children}
      </a>
      {failed && (
        <span role="status" className="ml-1 text-xs text-text-secondary">
          (aoe did not open it)
        </span>
      )}
    </>
  );
}
