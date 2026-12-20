// The maintainer's own words. The page has only the start of a long text (folded in state.py): Show all asks the worker
// for the rest, once.
import clsx from "clsx";
import { useSyncExternalStore, type ComponentProps } from "react";
import type { PicRef } from "../types";
import type { Desk } from "../useDesk";
import { ShowAll } from "./ui";

/** `children`: the text as it came, with what stands before it. */
export function Words({ d, more, what, className, children, ...rest }: ComponentProps<"p"> & { d: Desk; more?: PicRef; what: string }) {
  const { pictures } = d;
  useSyncExternalStore(pictures.subscribe, pictures.version);
  const key = `words:${more?.id}`;
  const open = !!more && !!d.s.open[key];
  const { text, failed } = (open && pictures.get(more)) || {};
  const lead = Array.isArray(children) ? children.slice(0, -1) : null;
  const press = () => {
    if (more && text === undefined) pictures.read(more);
    if (!open || !failed) d.dispatch({ type: "toggle", key, open: !open });
  };
  return (
    <>
      <p {...rest} className={clsx("m-0 whitespace-pre-wrap [overflow-wrap:anywhere]", more && text === undefined && "fade-last", className)}>
        {text === undefined ? children : [lead, text]}
      </p>
      {more && d.ro && <span className="mt-1 block text-xs text-text-secondary">The rest shows where you are signed in to change things.</span>}
      {more && !d.ro && (
        <span className="mt-2 flex items-center gap-2 text-xs text-text-secondary">
          <ShowAll all={open && !failed} what={what} onClick={press} />
          {open && text === undefined && <span role="status">{failed ? "Couldn't load the rest. Try again." : "Loading…"}</span>}
        </span>
      )}
    </>
  );
}
