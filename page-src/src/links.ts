// Links a card may open. A body quotes strangers' text, so a link whose text is an address shows where it
// really goes when that is another one.
import { createContext } from "react";

/** Opens a web address in a new tab, through the dashboard (openUrl, aoe's plugin API 45); false when it refused.
 *  null: this dashboard can't, and a link is only text with its address as the tooltip. */
export type OpenUrl = (url: string) => Promise<boolean>;
export const LinksCtx = createContext<OpenUrl | null>(null);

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

const INVISIBLE = /[\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]/g;
const ADDRESS = /(?:https?:\/\/|www\.)[^\s<>"'`]+/gi;
/** a bare host, with or without a path: github.com/a/b */
const HOST = /^(?:[\p{L}\p{N}-]+\.)+\p{L}{2,}(?::\d+)?(?:[/?#]\S*)?$/u;
const CUT = /(?:…|\.\.\.)$/;
/** names of files that are also names of hosts */
const FILE = /^[\w.-]+\.(?:md|py|rs|sh|pl|cc|so|mov|zip|app|java|ml|tf|vue|ps)$/i;

const plain = (u: URL) => `${u.host.replace(/^www\./, "")}${decode(u.pathname)}${u.search}${u.hash}`.replace(/\/+$/, "");
const decode = (s: string) => {
  try {
    return decodeURI(s);
  } catch {
    return s;
  }
};

/** Whether the address named in a link's text is the one it opens. A cut one ("github.com/a/b…") is when it
 *  begins the same, past the host. */
function same(named: string, to: URL) {
  const cut = CUT.test(named);
  const s = named.replace(CUT, "").replace(/[.,;:!?)\]]+$/, "");
  const u = webUrl(/^https?:/i.test(s) ? s : `https://${s}`);
  if (!u || u.host.replace(/^www\./, "") !== to.host.replace(/^www\./, "")) return false;
  return plain(u) === plain(to) || (cut && plain(to).startsWith(plain(u)));
}

/** Where a link goes, to show beside its text: only when the text is, or holds, another address, or when the
 *  address itself is made to be misread. */
export function realTarget(text: string, to: URL): string {
  const t = text.replace(INVISIBLE, "").trim();
  const named = t.match(ADDRESS) || (HOST.test(t.replace(CUT, "")) && !(FILE.test(t) && to.pathname.includes(t)) ? [t] : []);
  const trick = !!to.username || !!to.password || /(^|\.)xn--/.test(to.hostname);
  if (named.every((n) => same(n, to)) && !trick) return "";
  const full = to.host + (to.pathname === "/" ? "" : to.pathname);
  return full.length > 60 ? `${full.slice(0, 59)}…` : full;
}
