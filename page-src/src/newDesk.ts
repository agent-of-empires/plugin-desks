// The form for a desk of the maintainer's own, kept with the page's drafts under "new:".
import { tooMany } from "./model";
import type { Desk } from "./useDesk";

/** Characters of a desk's name (definition.py). */
export const NAME_MAX = 40;

export const typed = (d: Desk, key: string) => d.s.drafts[key] || "";
/** `desk`: the one it is a draft of, which may not be the one shown by now. */
export const type = (d: Desk, key: string, text: string, desk?: string) => d.dispatch({ type: "draft", key, text, desk });

/** The form as typed, or null while it can't be sent. */
export function formOf(d: Desk) {
  const name = typed(d, "new:name").trim();
  const purpose = typed(d, "new:purpose").trim();
  const icon = typed(d, "new:icon");
  return name && purpose && !tooMany(name, NAME_MAX) && !tooMany(purpose) ? { name, purpose, ...(icon ? { icon } : {}) } : null;
}
/** The agent and model chosen for what is added; nothing for the default. */
export const runsOn = (d: Desk) => Object.fromEntries(["agent", "model"].flatMap((k) => (typed(d, `new:${k}`) ? [[k, typed(d, `new:${k}`)]] : [])));
const clear = (d: Desk, keys: string[]) => keys.forEach((k) => type(d, `new:${k}`, ""));
export const clearForm = (d: Desk) => clear(d, ["name", "purpose", "icon"]);
export const clearRunsOn = (d: Desk) => clear(d, ["agent", "model"]);
