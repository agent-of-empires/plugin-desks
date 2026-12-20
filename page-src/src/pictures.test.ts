import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { shownAs, wanted } from "./gallery";
import { createPictures, joined } from "./pictures";
import type { Media, MediaItem, PicRef, Piece } from "./types";
import { fitted, FIT, kept, resized, zoomed } from "./usePanZoom";

const ref = (id: string, size = 9000): PicRef => ({ id, size, type: "image/webp" });

/** A worker with files of `size` bytes, its piece in the entry, as desk_core/pieces.py sends it. */
function worker(sizes: Record<string, number>, piece = 3000) {
  const w = {
    up: undefined as Piece | undefined,
    media: undefined as Media | undefined,
    asked: [] as string[],
    online: true,
    desk: "build",
    deaf: false,
    of: "" as string | undefined,
    pics: null as unknown as ReturnType<typeof createPictures>,
  };
  w.pics = createPictures({
    act: async (method, p, desk) => {
      if (method === "media.want") w.of = desk;
      w.asked.push(method === "media.want" ? `${p.id}@${p.at}` : method);
      if (w.deaf) return;
      if (method === "media.stop") w.up = undefined;
      if (method !== "media.want") return;
      const id = p.id as string, at = p.at as number, size = sizes[id];
      w.up = size ? { id, at, size, b: btoa("x".repeat(Math.min(piece, size - at))) } : { id, gone: true };
    },
    desk: () => w.desk,
    read: async () => w.pics.take(w.up, w.media),
    can: () => w.online,
  });
  return w;
}

let blobs: Blob[] = [];
beforeEach(() => {
  vi.useFakeTimers();
  blobs = [];
  URL.createObjectURL = (b) => `blob:${blobs.push(b as Blob)}`;
  URL.revokeObjectURL = vi.fn();
});
afterEach(() => vi.useRealTimers());

it("a long text comes whole, before the pictures, over the pieces of the entry", async () => {
  const w = worker({ words1: 7000, a: 9000 });
  w.pics.show([ref("a")]);
  const text = { ...ref("words1", 7000), type: "text/plain" };
  w.pics.read(text);
  await vi.runAllTimersAsync();
  expect(w.pics.get(text)!.text).toBe("x".repeat(7000));
  expect(w.asked.findLastIndex((x) => x.startsWith("words1"))).toBeLessThan(w.asked.indexOf("a@3000"));
  expect(blobs).toHaveLength(1);
});

it("a text that failed on one desk is asked of the desk that shows it now", async () => {
  const w = worker({ words1: 2000 });
  const text = { ...ref("words1", 2000), type: "text/plain" };
  w.deaf = true;
  w.pics.read(text);
  await vi.runAllTimersAsync();
  expect(w.pics.get(text)!.failed).toBe(true);
  [w.deaf, w.desk] = [false, "review"];
  w.pics.read(text);
  await vi.runAllTimersAsync();
  expect([w.pics.get(text)!.text, w.of]).toEqual(["x".repeat(2000), "review"]);
});

describe("the large pictures", () => {
  it("come one after the other, the most wanted first, and asking stops with the last", async () => {
    const w = worker({ a: 9000, b: 4000 });
    w.pics.show([ref("b", 4000), ref("a")]);
    await vi.advanceTimersByTimeAsync(2000);
    expect(w.asked).toEqual(["b@0", "b@3000", "a@0", "a@3000", "a@6000", "media.stop"]);
    expect(w.pics.get(ref("a"))).toEqual({ url: "blob:2", got: 1, failed: undefined });
    expect(blobs.map((b) => [b.size, b.type])).toEqual([[4000, "image/webp"], [9000, "image/webp"]]);
    w.pics.show(null);
    w.pics.show([ref("a")]); // kept for the visit
    await vi.advanceTimersByTimeAsync(2000);
    expect(w.asked).toHaveLength(6);
  });

  it("stop when the card closes, and go on from where they were", async () => {
    const w = worker({ a: 900_000 });
    w.pics.show([ref("a", 900_000)]);
    await vi.advanceTimersByTimeAsync(300);
    w.pics.show(null);
    await vi.advanceTimersByTimeAsync(500);
    const n = w.asked.length;
    expect(w.asked.at(-1)).toBe("media.stop");
    await vi.advanceTimersByTimeAsync(5000);
    expect(w.asked).toHaveLength(n);
    const got = w.pics.get(ref("a", 900_000))!.got;
    expect(got).toBeGreaterThan(0);
    w.pics.show([ref("a", 900_000)]);
    expect(w.asked.at(-1)).toBe(`a@${got * 900_000}`);
  });

  it("wait for a connection, then go on with the next read", async () => {
    const w = worker({ a: 9000 });
    w.online = false;
    w.pics.show([ref("a")]);
    await vi.advanceTimersByTimeAsync(5000);
    expect(w.asked).toEqual([]);
    w.online = true;
    w.pics.take(undefined);
    await vi.advanceTimersByTimeAsync(1000);
    expect(w.pics.get(ref("a"))!.url).toBeTruthy();
  });

  it("give up on one the worker no longer has, and after four questions with no answer; retry asks again", async () => {
    const w = worker({ b: 100 });
    w.pics.show([ref("a"), ref("b", 100)]);
    await vi.advanceTimersByTimeAsync(1000);
    expect([w.pics.get(ref("a"))!.failed, !!w.pics.get(ref("b", 100))!.url]).toEqual([true, true]);
    const v = worker({ a: 9000 });
    v.deaf = true;
    v.pics.show([ref("a")]);
    await vi.advanceTimersByTimeAsync(20_000);
    expect(v.asked).toEqual(["a@0", "a@0", "a@0", "a@0", "media.stop"]);
    expect(v.pics.get(ref("a"))!.failed).toBe(true);
    v.deaf = false;
    v.pics.retry(ref("a"));
    await vi.advanceTimersByTimeAsync(1000);
    expect(v.pics.get(ref("a"))!.url).toBeTruthy();
  });

  it("come as the replies to requests where aoe has them, one slice at a time, with nothing asked of the entry", async () => {
    const w = worker({});
    const asked: string[] = [];
    const sizes: Record<string, number> = { a: 9000, b: 4000 };
    let running = 0, read = 0;
    const pics = createPictures({
      act: async (m) => void w.asked.push(m),
      slice: async (desk, id, at) => {
        asked.push(`${desk}/${id}@${at}${running++ ? " beside another" : ""}`);
        await new Promise((r) => setTimeout(r, 50));
        running--;
        return sizes[id] ? { at, size: sizes[id], b: btoa("x".repeat(Math.min(3000, sizes[id] - at))) } : { gone: true };
      },
      desk: () => "build",
      read: async () => void read++,
      can: () => true,
    });
    pics.show([ref("b", 4000), ref("none"), ref("a")]);
    await vi.advanceTimersByTimeAsync(70);
    expect(pics.get(ref("b", 4000))!.got).toBe(0.75);
    await vi.advanceTimersByTimeAsync(1000);
    expect(asked).toEqual(["build/b@0", "build/b@3000", "build/none@0", "build/a@0", "build/a@3000", "build/a@6000"]);
    expect(blobs.map((b) => b.size)).toEqual([4000, 9000]);
    expect(pics.get(ref("none"))!.failed).toBe(true);
    expect([w.asked, read]).toEqual([[], 0]);
  });

  it("are given up after four requests that failed or brought nothing, and stop with the card", async () => {
    const replies: (() => Promise<Piece>)[] = [
      () => Promise.reject({ code: "failed" }),
      async () => ({ at: 0, size: 5, b: btoa("other") }),
      async () => ({}),
      async () => null as unknown as Piece,
    ];
    let n = 0;
    const slice = vi.fn(() => replies[n++ % 4]());
    const pics = createPictures({ act: async () => {}, slice, desk: () => "build", read: async () => {}, can: () => true });
    pics.show([ref("a")]);
    await vi.advanceTimersByTimeAsync(10_000);
    expect([slice.mock.calls.length, pics.get(ref("a"))!.failed]).toEqual([4, true]);
    pics.retry(ref("a"));
    await vi.advanceTimersByTimeAsync(100);
    pics.show(null);
    await vi.advanceTimersByTimeAsync(10_000);
    expect(slice).toHaveBeenCalledTimes(5);
  });

  it("use pieces another page asked for, and take no odd one", () => {
    const w = worker({});
    w.online = false;
    w.pics.show([ref("a", 10)]);
    const take = (p: Piece) => w.pics.take(p);
    take({ id: "a", at: 5, size: 10, b: btoa("world") });
    take({ id: "a", at: 5, size: 10, b: btoa("world") });
    take({ id: "a", at: 8, size: 10, b: btoa("too long") });
    take({ id: "a", at: 0, size: 99, b: btoa("other") });
    take({ id: "z", at: 0, size: 10, b: btoa("other") });
    expect(w.pics.get(ref("a", 10))!.got).toBe(0.5);
    take({ id: "a", at: 0, size: 10, b: btoa("hello") });
    expect(w.pics.get(ref("a", 10))!.url).toBe("blob:1");
  });

  it("keep a card's media while another page's card is in focus, and ask for what they never saw", async () => {
    const w = worker({});
    const items: MediaItem[] = [{ kind: "image", name: "a.png" }];
    w.pics.take(undefined, { key: "w1", n: 2, items });
    const other: Media = { key: "w9", n: 1, items: [] };
    expect(w.pics.media("w1", 2, other)).toBe(items);
    expect(w.pics.media("w1", 3, other)).toEqual([]); // a new card since
    expect(w.pics.media("w1", undefined, other)).toEqual([]); // and none
    w.pics.ask("w5");
    w.pics.ask("w5");
    expect(w.asked).toEqual(["media.refs"]);
    w.pics.take({ page: "another", key: "w5", n: 1, items });
    expect(w.pics.media("w5", 1, other)).toEqual([]);
  });

  it("belong to their desk: another one's card by the same key has its own, and each is asked of its own desk", async () => {
    const of: (string | undefined)[] = [];
    let desk = "build";
    const pics = createPictures({ act: async (_m, _p, d) => void of.push(d), desk: () => desk, read: async () => {}, can: () => true });
    const items: MediaItem[] = [{ kind: "image", name: "a.png" }];
    pics.take(undefined, { key: "w1", n: 1, items });
    pics.show([ref("a")]);
    desk = "docs"; // the page goes on to another desk before the card closes
    expect(pics.media("w1", 1, undefined)).toEqual([]);
    await vi.advanceTimersByTimeAsync(3500);
    expect([...new Set(of)]).toEqual(["build"]);
    pics.show(null);
  });
});

it("keeps the previews while the entry leaves them out for a piece, for the same files only", () => {
  const w = worker({});
  const was: Media = { key: "w1", n: 1, items: [{ kind: "image", name: "a.png", src: "data:a", full: ref("a") }, { kind: "video", name: "b.mp4", poster: "data:b", still: ref("b") }] };
  const bare: Media = { ...was, items: was.items.map((m) => ({ ...m, src: undefined, poster: undefined })) };
  w.pics.take(undefined, was);
  w.pics.take(undefined, bare);
  expect(w.pics.media("w1", 1, bare)).toEqual(was.items);
  expect(w.pics.media("w1", 1, undefined)).toEqual(was.items);
  const other = { ...bare, items: [{ ...bare.items[0], full: ref("c") }, bare.items[1]] };
  expect(w.pics.media("w1", 1, other).map((m) => m.src || m.poster)).toEqual([undefined, "data:b"]);
  expect(w.pics.media("w1", 2, { ...bare, n: 2 }).map((m) => m.src || m.poster)).toEqual([undefined, undefined]);
});

it("ranges join where they touch", () => {
  expect(joined([[0, 5], [10, 15]], 5, 10)).toEqual([[0, 15]]);
  expect(joined([[10, 15]], 0, 5)).toEqual([[0, 5], [10, 15]]);
  expect(joined([[0, 15]], 3, 5)).toEqual([[0, 15]]);
});

it("fetches the opened one first, then what is sharp, and a moving picture only once it is opened and plays", () => {
  const items: MediaItem[] = [
    { kind: "image", full: ref("a"), orig: ref("o") },
    { kind: "video", still: ref("s"), play: ref("p") },
    { kind: "image", full: ref("b") },
  ];
  const ids = (...a: [number | null, boolean]) => wanted(items, ...a).map((r) => r.id).join("");
  expect(ids(0, true)).toBe("asb");
  expect(wanted(items, 0, true, true).map((r) => r.id).join("")).toBe("aosb"); // zoomed in: its original too
  expect(ids(null, true)).toBe("asb");
  expect(ids(2, true)).toBe("bas");
  expect(ids(1, true)).toBe("psab");
  expect(ids(1, false)).toBe("sab");
  const film: MediaItem = { kind: "video", still: ref("s"), play: ref("p"), film: ref("f"), secs: 95 };
  const one = (films: boolean, playing: boolean) => wanted([shownAs(film, films)], 0, playing).map((r) => r.id).join("");
  expect([one(true, true), one(true, false), one(false, true)]).toEqual(["sf", "s", "ps"]);
});

it("a video shows whole where MP4s play, and else says what its moving picture leaves out", () => {
  const m: MediaItem = { kind: "video", film: ref("f"), play: ref("p"), secs: 240, note: "Shortened: the first 180 of 240 seconds." };
  expect(shownAs(m, true)).toBe(m);
  expect(shownAs(m, false)).toMatchObject({ film: undefined, note: "Shortened: the first 30 of 240 seconds." });
  expect(shownAs({ ...m, secs: undefined, note: undefined }, false).note).toBeUndefined();
  const old: MediaItem = { kind: "video", play: ref("p"), note: "Shortened: the first 30 of 95 seconds." };
  expect(shownAs(old, true)).toBe(old);
});

it("zoom keeps the point under the finger, and the picture's edges outside the stage", () => {
  const stage = { w: 400, h: 800 };
  const pic = fitted({ w: 1600, h: 800 }, stage);
  expect(pic).toEqual({ w: 400, h: 200 });
  expect(fitted({ w: 100, h: 50 }, stage)).toEqual({ w: 100, h: 50 });
  const v = zoomed({ z: 1, x: 0, y: 0 }, 4, 8, { x: 100, y: 0 }, pic, stage);
  expect(v).toEqual({ z: 4, x: -300, y: 0 });
  expect(zoomed(v, 99, 8, { x: 0, y: 0 }, pic, stage).z).toBe(8);
  expect(kept({ z: 4, x: 900, y: 50 }, pic, stage)).toEqual({ z: 4, x: 600, y: 0 });
});

it("a stage that grows keeps the zoomed picture as large as it was, and refits the one that was fitted", () => {
  const n = { w: 1600, h: 800 };
  const a = { w: 800, h: 300 }, b = { w: 800, h: 320 };
  const was = fitted(n, a), now = fitted(n, b);
  const v = resized({ z: 2, x: 100, y: 20 }, was, now, 4, b);
  expect(v.z * now.w).toBeCloseTo(2 * was.w);
  expect([v.x, v.y]).toEqual([100, 20]);
  expect(resized(FIT, was, now, 4, b)).toBe(FIT);
});
