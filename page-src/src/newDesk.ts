// The form for a desk of the maintainer's own, kept with the page's drafts under "new:".
import { tooMany } from "./model";
import type { Desk } from "./useDesk";

/** Characters of a desk's name (definition.py). */
export const NAME_MAX = 40;

export const typed = (d: Desk, key: string) => d.s.drafts[key] || "";
export const type = (d: Desk, key: string, text: string) => d.dispatch({ type: "draft", key, text });

/** "acme/widgets, https://github.com/acme/docs" as ["acme/widgets", "acme/docs"]; null: one is no repository. */
export function reposIn(text: string): string[] | null {
  const all = text
    .split(/[\s,]+/)
    .filter(Boolean)
    .map((r) => r.replace(/^https:\/\/github\.com\//, "").replace(/(\.git)?\/?$/, ""));
  return all.every((r) => /^[\w.-]{1,39}\/[\w.-]{1,100}$/.test(r)) ? [...new Set(all)] : null;
}

/** The form as typed, or null while it can't be sent. */
export function formOf(d: Desk) {
  const name = typed(d, "new:name").trim();
  const purpose = typed(d, "new:purpose").trim();
  const repos = reposIn(typed(d, "new:repos"));
  const icon = typed(d, "new:icon");
  return name && purpose && repos && !tooMany(name, NAME_MAX) && !tooMany(purpose) ? { name, purpose, repos, ...(icon ? { icon } : {}) } : null;
}
export const clearForm = (d: Desk) => ["name", "purpose", "repos", "icon"].forEach((k) => type(d, `new:${k}`, ""));
