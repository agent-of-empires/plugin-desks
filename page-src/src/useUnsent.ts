// What is typed or picked in a component of its own, which the desk's state does not have.
import { useEffect } from "react";

const held = new Set<object>();

/** Keeps the page from loading its new version while `on`. */
export function useUnsent(on: boolean) {
  useEffect(() => {
    if (!on) return;
    const mine = {};
    held.add(mine);
    return () => void held.delete(mine);
  }, [on]);
}

/** Whether something is held, or a text field has the focus. */
export const writing = () => held.size > 0 || !!document.activeElement?.matches('textarea, input:not([type="checkbox"], [type="radio"], [type="file"])');
