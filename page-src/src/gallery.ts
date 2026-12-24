// What the card shows of its media, and what of it to fetch first.
import { mediaName, posterOf, shownImage } from "./model";
import type { MediaItem, PicRef } from "./types";

/** The small preview the entry brought, or a text's own picture. */
export const previewOf = (m: MediaItem) => m.web || (m.kind === "video" ? posterOf(m) : shownImage(m) ? m.src! : "");
export const visual = (m: MediaItem) => m.kind !== "file" && !!(previewOf(m) || m.full || m.film || m.play || m.still);
export const nameOf = (m: MediaItem) => m.caption || mediaName(m);

let h264: boolean | undefined;
/** Whether this browser plays the MP4s the worker makes: H.264 with AAC, which some builds leave out. */
export const playsFilms = () => (h264 ??= !!document.createElement("video").canPlayType('video/mp4; codecs="avc1.640028, mp4a.40.2"'));

/** The video as the page can show it: where no MP4 plays, the silent moving picture of its first seconds. */
export function shownAs(m: MediaItem, films: boolean): MediaItem {
  if (films || !m.film) return m;
  return { ...m, film: undefined, ...(m.secs ? { note: `Shortened: the first 30 of ${m.secs} seconds.` } : {}) };
}

/** What to fetch, the most wanted first: what the viewer shows, then the sharp pictures and frames in the card's
 *  order. A video and an original are the largest by far: the one only once it is opened and plays, the other once
 *  the opened picture is zoomed in. */
export function wanted(items: MediaItem[], open: number | null, playing: boolean, zoomed = false): PicRef[] {
  const o = open === null ? undefined : items[open];
  const all = [
    o?.full,
    playing && !o?.film ? o?.play : undefined,
    o?.still,
    playing ? o?.film : undefined,
    zoomed ? o?.orig : undefined,
    ...items.map((m) => m.full || m.still),
  ];
  return [...new Map(all.filter((r) => !!r).map((r) => [r.id, r])).values()];
}
