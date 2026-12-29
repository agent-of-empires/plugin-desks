import { useRef, useState } from "react";

/** Copy text: over plain http there is no Clipboard API, and an aoe before 1.31 doesn't allow it in the page's
 *  frame, so a selected off-screen textarea and execCommand go first. */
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
  at?.focus({ preventScroll: true }); // the textarea had taken it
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

/** A command after its prompt, over all its lines: a quote or a `\` takes it to the next, but not in a comment. "$ 5" and
 *  "$ 5k" are prices. */
const COMMAND = /^\$ (?!\d[\d.,]*[km]?\b)(#.*|(?:[ \t]#.*|[^'"\\\n]|\\[^]|'[^']*'|"(?:[^"\\]|\\[^])*")+)$/gim;

/** What of a block goes to the clipboard: what it shows, without the line breaks at its end, which would run a command
 *  where it is pasted, and without the signs of a prompt when it holds only commands. */
export const toCopy = (text: string) => {
  const t = text.replace(/(?:\n[ \t]*)+$/, "");
  return t.replace(COMMAND, "").trim() ? t : t.replace(COMMAND, "$1");
};

export type Copied = "" | "ok" | "no";

/** How the last copy went, for a moment, and the copying itself. */
export function useCopy(text: string): [Copied, () => Promise<boolean>] {
  const [done, setDone] = useState<Copied>("");
  const timer = useRef(0);
  const copy = async () => {
    const ok = await copyText(text);
    setDone(ok ? "ok" : "no");
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setDone(""), 1500);
    return ok;
  };
  return [done, copy];
}
