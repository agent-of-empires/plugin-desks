// A card with three pictures and a video, as the worker sends them: small previews and ids in the payload, the
// large forms as files the harness hands out in pieces.
import { deflateSync } from "node:zlib";
import type { Media } from "../src/types";

/** A PNG of w by h with some noise, so that it takes several pieces. */
function png(w: number, h: number, hue: number, noisy = true) {
  const crc = (b: Buffer) => {
    let c = ~0;
    for (const x of b) {
      c ^= x;
      for (let k = 0; k < 8; k++) c = (c >>> 1) ^ (c & 1 ? 0xedb88320 : 0);
    }
    return ~c >>> 0;
  };
  const chunk = (kind: string, data: Buffer) => {
    const body = Buffer.concat([Buffer.from(kind), data]);
    const out = Buffer.alloc(body.length + 8);
    out.writeUInt32BE(data.length, 0);
    body.copy(out, 4);
    out.writeUInt32BE(crc(body), body.length + 4);
    return out;
  };
  const rows = Buffer.alloc(h * (1 + w * 3));
  let r = 7;
  for (let y = 0; y < h; y++)
    for (let x = 0; x < w; x++) {
      r = (r * 1103515245 + 12345) & 0x7fffffff;
      const at = y * (1 + w * 3) + 1 + x * 3;
      const n = noisy && x < 24 ? r % 256 : 0;
      rows[at] = (hue + n) % 256;
      rows[at + 1] = (x * 2) % 256;
      rows[at + 2] = y % 256;
    }
  const head = Buffer.alloc(13);
  head.writeUInt32BE(w, 0);
  head.writeUInt32BE(h, 4);
  head.set([8, 2, 0, 0, 0], 8);
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 13, 10, 26, 10]),
    chunk("IHDR", head),
    chunk("IDAT", deflateSync(rows)),
    chunk("IEND", Buffer.alloc(0)),
  ]);
}

const small = (w: number, h: number, hue: number) => `data:image/png;base64,${png(w, h, hue, false).toString("base64")}`;
/** red, then blue, over and over */
const MOVING = "UklGRtQAAABXRUJQVlA4WAoAAAACAAAALwAAHQAAQU5JTQYAAAD/////AABBTk1GUgAAAAAAAAAAAC8AAB0AAJABAAJWUDggOgAAADADAJ0BKjAAHgA/cbbTYbSvKqYlaAKQLglnAM8oDwp4UAAA/uC5fqo7HJz//BBfiD9QajElbQAnyABBTk1GTgAAAAAAAAAAAC8AAB0AAJABAABWUDggNgAAALQCAJ0BKjAAHgA/cbbTYYJWgAAC4JZwDMHA8KeFAAD+645f/wQX4g/UGtLEYXFN1cwgDmQAAA==";

const full = [png(1440, 900, 20), png(1440, 900, 120), png(780, 1688, 200), png(1280, 800, 60)];
const b64 = full.map((f) => f.toString("base64"));

/** The first picture as its session wrote it: twice the pixels of the sharp form. */
const original = png(2880, 1800, 20);

export const FILES: Record<string, string> = { o1: original.toString("base64"), a1: b64[0], a2: b64[1], a3: b64[2], a4: b64[3], a5: MOVING };

const ref = (i: number) => ({ id: `a${i + 1}`, type: "image/png", size: full[i].length });
export const PICTURES: Media = {
  key: "w3",
  items: [
    { kind: "image", name: "before.png", caption: "Before: the list with no filter", src: small(48, 30, 20), w: 2880, h: 1800, full: ref(0),
      orig: { id: "o1", type: "image/png", size: original.length } },
    { kind: "image", name: "after.png", caption: "After: the filter above the list", src: small(48, 30, 120), w: 1440, h: 900, full: ref(1) },
    { kind: "image", name: "phone.png", caption: "On a phone", src: small(20, 43, 200), w: 780, h: 1688, full: ref(2) },
    { kind: "video", name: "demo.webm", caption: "Filtering the list", poster: small(48, 30, 60), w: 1280, h: 800, still: ref(3),
      play: { id: "a5", type: "image/webp", size: Buffer.from(MOVING, "base64").length }, note: "Shortened: the first 30 of 95 seconds." },
  ],
};
