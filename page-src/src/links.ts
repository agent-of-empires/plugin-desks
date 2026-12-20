// Links a card may open. A body quotes strangers' text, and a link's text can claim anything: where it goes shows
// beside it.
import { createContext } from "react";

/** Opens a web address in a new tab, through the dashboard (openUrl, aoe's plugin API 45); false when it refused. */
export type OpenUrl = (url: string) => Promise<boolean>;
/** "browser": the dashboard lets a link open by itself. null: this dashboard can't open one, and a link is only text
 *  with its address as the tooltip. */
export const LinksCtx = createContext<OpenUrl | "browser" | null>(null);
/** Whether the dashboard lets the page load https images; elsewhere an image is its text. */
export const ImagesCtx = createContext(false);

/** An absolute web address as it will be opened, else null: mailto, a path and the rest open nothing. */
export function webUrl(href: unknown): URL | null {
  if (typeof href !== "string" || !/^https?:/i.test(href.trim())) return null;
  try {
    const u = new URL(href);
    return u.protocol === "http:" || u.protocol === "https:" ? u : null;
  } catch {
    return null;
  }
}

/** The end of a host says whose it is, so that is what a long one keeps. */
const HOST_MAX = 60;
const PATH_MAX = 160;

/** Where a link goes, to show beside its text. Always, as no reading of a text finds every way to name another
 *  place; but for a github.com link whose whole text is its own address. Elsewhere that is the host (with "http://"
 *  when it is not encrypted), on github.com "acme/widgets#12" or the path. */
export function goesTo(text: string, to: URL): string {
  if (to.protocol !== "https:" || to.host !== "github.com" || to.username || to.password) {
    const host = to.host.length > HOST_MAX ? `…${to.host.slice(1 - HOST_MAX)}` : to.host;
    return (to.protocol === "http:" ? "http://" : "") + host;
  }
  const path = to.pathname.replace(/\/+$/, "");
  const n = /^\/([\w.-]+\/[\w.-]+)\/(?:pull|issues|discussions)\/(\d+)(?=\/|$)/.exec(path);
  const name = n ? `${n[1]}#${n[2]}` : `github.com${path}`;
  const whole = [to.href, to.href.replace(/\/$/, "")].flatMap((a) => [a, a.slice("https://".length)]);
  const plain = !to.search && !to.hash;
  // "acme/widgets#12" and "acme/widgets", when that is all there is to the address
  if (plain && n && path === n[0]) whole.push(name);
  if (plain && /^\/[\w.-]+\/[\w.-]+$/.test(path)) whole.push(path.slice(1));
  if (whole.includes(text.trim())) return "";
  return name.length > PATH_MAX ? `${name.slice(0, PATH_MAX - 1)}…` : name;
}
