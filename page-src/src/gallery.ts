// What the card shows of its media, and what of it to fetch first.
import { mediaName, posterOf, shownImage } from "./model";
import type { MediaItem, PicRef } from "./types";

/** The small preview the entry brought. */
export const previewOf = (m: MediaItem) => (m.kind === "video" ? posterOf(m) : shownImage(m) ? m.src! : "");
export const visual = (m: MediaItem) => m.kind !== "file" && !!(previewOf(m) || m.full || m.play || m.still);
export const nameOf = (m: MediaItem) => m.caption || mediaName(m);

/** What to fetch, the most wanted first: the picture on the viewer, the sharp pictures and frames in the card's
 *  order, then the videos, when they are to play by themselves. */
export function wanted(items: MediaItem[], open: number | null, playing: boolean, calm: boolean): PicRef[] {
  const o = open === null ? undefined : items[open];
  const all = [
    o?.full,
    playing ? o?.play : undefined,
    o?.still,
    ...items.map((m) => m.full || m.still),
    ...(calm ? [] : items.map((m) => m.play)),
  ];
  return [...new Map(all.filter((r) => !!r).map((r) => [r.id, r])).values()];
}
