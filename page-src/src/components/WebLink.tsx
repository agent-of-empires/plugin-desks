// A link to the web. Where aoe allows it, the browser opens it. An older aoe lets the frame open no window, and the frame
// must not navigate itself (the dashboard would remove it), so there every way to follow a link asks the dashboard to
// open it. Safari blocks that tab, and the dashboard shows a toast to click instead.
import { useContext, useState, type MouseEvent, type ReactNode } from "react";
import { LinksCtx } from "../links";

export function WebLink({ url, className, children, ...rest }: { url: string; className?: string; children: ReactNode; "data-pr-link"?: boolean }) {
  const open = useContext(LinksCtx);
  const [failed, setFailed] = useState(false);
  const follow = (e: MouseEvent) => {
    if (e.button > 1) return; // the right button's menu
    e.stopPropagation();
    if (typeof open !== "function") return;
    e.preventDefault();
    setFailed(false);
    void open(url).then((ok) => setFailed(!ok));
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
