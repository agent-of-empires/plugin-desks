import { useRef, useState } from "react";

/** Copy text: the frame's permissions policy usually blocks the Clipboard API, so a
 *  selected off-screen textarea and execCommand go first. */
async function copyText(text: string) {
  const at = document.activeElement as HTMLElement | null;
  const t = document.createElement("textarea");
  t.value = text;
  t.setAttribute("readonly", "");
  t.style.cssText = "position:fixed;left:-9999px;top:0;opacity:0";
  document.body.appendChild(t);
  t.select();
  let ok: boolean;
  try {
    ok = document.execCommand("copy");
  } catch {
    ok = false;
  }
  t.remove();
  at?.focus(); // the textarea had taken it
  if (!ok && navigator.clipboard) {
    try {
      await navigator.clipboard.writeText(text);
      ok = true;
    } catch {
      ok = false;
    }
  }
  return ok;
}

export type Copied = "" | "ok" | "no";

/** How the last copy went, for a moment, and the copying itself. */
export function useCopy(text: string): [Copied, () => Promise<void>] {
  const [done, setDone] = useState<Copied>("");
  const timer = useRef(0);
  const copy = async () => {
    setDone((await copyText(text)) ? "ok" : "no");
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setDone(""), 1500);
  };
  return [done, copy];
}
