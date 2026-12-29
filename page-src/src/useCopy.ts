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

/** "$ 5" and "$ 5k" are prices. */
const PRICE = /\$ \d[\d.,]*[km]?\b/iy;

/** Where the command from `i` on ends: at the end of its line, or of a later one that a quote or a `\` takes it to. A
 *  comment holds neither. -1: a quote stays open. */
function commandEnd(t: string, i: number) {
  for (let gap = true; i < t.length && t[i] !== "\n"; i++) {
    const c = t[i];
    if (c === "#" && gap) return lineEnd(t, i);
    gap = " \t;&|()".includes(c);
    if (c === "\\") i++;
    else if (c === "'" || c === '"') {
      i++;
      while (i < t.length && t[i] !== c) i += c === '"' && t[i] === "\\" ? 2 : 1;
    }
    if (i >= t.length) return -1;
  }
  return i;
}

const lineEnd = (t: string, i: number) => (t.indexOf("\n", i) + 1 || t.length + 1) - 1;

/** Without the line breaks at its end, which would run a command where it is pasted. */
function trimmed(text: string) {
  let end = text.length;
  for (let i = end - 1; i >= 0 && " \t\n".includes(text[i]); i--) if (text[i] === "\n") end = i;
  return text.slice(0, end);
}

/** What of a block goes to the clipboard: what it shows, without the line breaks at its end, and without the signs of a
 *  prompt when it holds only commands. Read once from front to back: an expression for it could freeze the page. */
export function toCopy(text: string) {
  const t = trimmed(text);
  let out = "";
  for (let i = 0; i < t.length; ) {
    PRICE.lastIndex = i;
    const command = t.startsWith("$ ", i) && !PRICE.test(t);
    const from = command ? i + 2 : i;
    const end = command ? commandEnd(t, from) : lineEnd(t, i);
    // a line of something else, a quote that stays open, or a prompt alone
    if (command ? end <= from : t.slice(i, end).trim()) return t;
    out += t.slice(from, end + 1);
    i = end + 1;
  }
  return out;
}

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
