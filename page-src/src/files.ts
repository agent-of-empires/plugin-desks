// The files attached to a box, before they are sent: made ready, sent to the worker in slices one after the other, and
// kept there until the message that names them. The desk tells no agent of a file before that (desk_core/attachments.py).
import type { FileRef } from "./types";

export const FILES_MAX = 4;
export const BYTES_MAX = 10 * 1024 * 1024;
/** A photo before it is made smaller. */
const PHOTO_MAX = 60 * 1024 * 1024;
/** Pixels of a picture that is sent: a phone's screenshot stays as it is, and a long one readable. */
export const PIXELS_MAX = 4_000_000;
/** A PNG past this goes as a JPEG. */
const PNG_MAX = 5 * 1024 * 1024;
export const SLICE = 512 * 1024;
/** Requests of one slice that brought nothing, before the file is given up. */
const TRIES = 4;
/** What the file dialog offers. No image/heic: Safari would turn other pictures into it. */
export const ACCEPT = "image/*,application/pdf,text/*,.txt,.md,.log,.json,.csv,.yml,.yaml,.toml,.xml,.diff,.patch";

export interface Attached {
  id: string;
  name: string;
  type: string;
  size: number;
  /** what the browser gave; none after a reload */
  file?: Blob;
  /** what is sent */
  blob?: Blob;
  /** the picture, to show */
  url?: string;
  stage: "waiting" | "uploading" | "ready" | "failed";
  /** 0 to 1 */
  got: number;
  why?: string;
}
export type Reply = { got?: number; type?: string; gone?: boolean; why?: string; locked?: boolean };
/** A box as the worker keeps it. */
export type Draft = { text: string; files: { id: string; name: string; type?: string; size?: number; gone?: boolean }[] };

export interface Files {
  subscribe(fn: () => void): () => void;
  version(): number;
  list(box: string): Attached[];
  boxes(): string[];
  add(box: string, files: File[]): void;
  remove(box: string, id: string): void;
  retry(box: string): void;
  /** the files of one box into another, as many as it has room for */
  move(from: string, to: string): void;
  /** why some of the last files were not taken */
  refused(box: string): string;
  /** Send has to wait: one is on its way, or did not arrive */
  waits(box: string): boolean;
  /** one is not at the worker yet: it would be lost with the page */
  busy(): boolean;
  /** the message with these files went out: they are gone from the box */
  sent(box: string, ids: string[]): void;
  /** the desk refused that message: they are in the box again */
  back(box: string): void;
  restore(box: string, files: Draft["files"]): void;
  /** the uploads taken out of the box since this was last asked */
  dropped(box: string): string[];
  /** a picture asked for after a reload may be there now */
  look(): void;
  /** keeps what is typed, before the page may be left */
  keep(): void;
}

class Refusal extends Error {}

const LIMIT = "10 MB";
const LOCKED = "files need a signed-in dashboard. Start aoe with a passphrase and sign in";
const hex = () => [...crypto.getRandomValues(new Uint8Array(16))].map((b) => b.toString(16).padStart(2, "0")).join("");
const named = (name: string, ext: string) => `${name.replace(/\.[^./\\]{1,5}$/, "")}.${ext}`;

const base64 = (b: Blob) =>
  new Promise<string>((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(String(r.result).split(",")[1] || "");
    r.onerror = () => reject(r.error);
    r.readAsDataURL(b);
  });

/** What a file is by its first bytes; its name and the browser's word for it can be wrong. */
export function looksLike(b: Uint8Array, type = ""): "png" | "image" | "pdf" | "other" {
  const at = (s: string, i = 0) => [...s].every((c, n) => b[i + n] === c.charCodeAt(0));
  if (at("PNG\r\n", 1) || at("GIF8") || (at("RIFF") && at("WEBP", 8))) return "png";
  if (b[0] === 0xff && b[1] === 0xd8) return "image";
  if (at("%PDF-")) return "pdf";
  if (at("ftyp", 4) && /^(hei|hev|mif|msf|avi)/.test(String.fromCharCode(...b.slice(8, 12)))) return "image";
  return type.startsWith("image/") && !type.includes("svg") ? "image" : "other";
}

/** The picture drawn anew: at most PIXELS_MAX, the right way up, and without what the camera wrote into it, such as the
 *  place. An iPhone's HEIC becomes a JPEG where the browser can show it. */
async function redraw(file: Blob, png: boolean): Promise<Blob> {
  const url = URL.createObjectURL(file);
  const canvas = document.createElement("canvas");
  try {
    const img = new Image();
    img.src = url;
    await img.decode();
    const by = Math.min(1, Math.sqrt(PIXELS_MAX / (img.naturalWidth * img.naturalHeight)));
    canvas.width = Math.max(1, Math.floor(img.naturalWidth * by));
    canvas.height = Math.max(1, Math.floor(img.naturalHeight * by));
    const at = canvas.getContext("2d")!;
    const out = (type: string) => new Promise<Blob | null>((r) => canvas.toBlob(r, type, 0.88));
    const draw = () => at.drawImage(img, 0, 0, canvas.width, canvas.height);
    draw();
    const first = png ? await out("image/png") : null;
    if (first && first.size <= PNG_MAX) return first;
    // a JPEG has no transparency: white is under it, not black
    at.fillStyle = "#fff";
    at.fillRect(0, 0, canvas.width, canvas.height);
    draw();
    const got = await out("image/jpeg");
    if (!got) throw new Error("no picture");
    return got;
  } finally {
    URL.revokeObjectURL(url);
    canvas.width = canvas.height = 0; // Safari counts its memory until then
  }
}

export async function prepared(file: File): Promise<{ blob: Blob; name: string }> {
  const kind = looksLike(new Uint8Array(await file.slice(0, 16).arrayBuffer()), file.type);
  if (kind === "png" || kind === "image") {
    let blob: Blob;
    try {
      blob = await redraw(file, kind === "png");
    } catch {
      throw new Refusal("this browser can't open the picture. Save it as a JPEG or PNG, or attach a screenshot of it");
    }
    return { blob, name: named(file.name, blob.type === "image/png" ? "png" : "jpg") };
  }
  if (file.size > BYTES_MAX) throw new Refusal(`it is larger than ${LIMIT}`);
  if (kind === "other") {
    const bytes = await file.arrayBuffer();
    const text = await Promise.resolve(new TextDecoder("utf-8", { fatal: true })).then((d) => d.decode(bytes)).catch(() => "\0");
    if (text.includes("\0")) throw new Refusal("only pictures, PDFs and text files can be attached");
  }
  return { blob: file, name: file.name };
}

export function createFiles(o: {
  call: (params: object) => Promise<Reply>;
  /** a kept upload's picture, fetched after a reload: its URL once it is there */
  picture: (ref: FileRef, ask?: boolean) => string | undefined;
  keep: () => void;
  prepare?: typeof prepared;
  pause?: (ms: number) => Promise<unknown>;
}): Files {
  const { prepare = prepared, pause = (ms) => new Promise((r) => setTimeout(r, ms)) } = o;
  const boxes = new Map<string, Attached[]>();
  const out = new Map<string, Attached[]>(); // sent, and the desk may still refuse it
  const why = new Map<string, string>();
  const gone = new Map<string, string[]>();
  const subs = new Set<() => void>();
  let version = 0;
  let running = false;

  const changed = () => {
    version++;
    for (const fn of subs) fn();
  };
  const list = (box: string) => boxes.get(box) || [];
  const set = (box: string, files: Attached[]) => {
    if (files.length) boxes.set(box, files);
    else boxes.delete(box);
    changed();
  };
  const all = () => [...boxes].flatMap(([box, l]) => l.map((f) => ({ box, f })));
  const free = (l: Attached[] = []) => l.forEach((f) => f.file && f.url && URL.revokeObjectURL(f.url));
  const refuse = (box: string, line: string) => why.set(box, [why.get(box), line].filter(Boolean).join(" "));

  /** Where the file is now: it can move while it is on its way. */
  const boxOf = (f: Attached) => all().find((x) => x.f === f)?.box;

  const upload = async (f: Attached) => {
    let misses = 0;
    let at = 0;
    while (boxOf(f)) {
      let r: Reply = {};
      try {
        const b = await base64(f.blob!.slice(at, at + SLICE));
        r = await o.call({ upload: f.id, name: f.name, size: f.blob!.size, at, b });
      } catch {
        // counted below
      }
      if (r.why || r.locked) throw new Refusal(r.why || LOCKED);
      if (r.type) {
        f.type = r.type;
        return;
      }
      const to = r.gone ? 0 : (r.got ?? at);
      misses = to > at ? 0 : misses + 1;
      at = to;
      f.got = at / f.blob!.size;
      changed();
      if (misses >= TRIES) throw new Error("no answer");
      if (misses) await pause(misses * 1000);
    }
  };

  // one file at a time: a phone has memory for one large picture, and the worker has one pipe
  const run = async () => {
    if (running) return;
    running = true;
    let next;
    while ((next = all().find(({ f }) => f.stage === "waiting"))) {
      const { f } = next;
      f.stage = "uploading";
      changed();
      try {
        if (!f.blob) {
          try {
            const made = await prepare(f.file as File);
            if (made.blob.size > BYTES_MAX) throw new Refusal(`it is larger than ${LIMIT}`);
            Object.assign(f, { blob: made.blob, name: made.name, size: made.blob.size, type: made.blob.type });
            if (made.blob.type.startsWith("image/")) f.url = URL.createObjectURL(made.blob);
            changed();
          } catch (e) {
            // nothing of it can be sent: it leaves the box, with the reason
            const box = boxOf(f);
            if (box) {
              refuse(box, `${f.name} was not added: ${e instanceof Refusal ? e.message : "it could not be read"}.`);
              set(box, list(box).filter((x) => x !== f));
            }
            continue;
          }
        }
        await upload(f);
        f.stage = "ready";
        f.got = 1;
      } catch (e) {
        f.stage = "failed";
        f.why = e instanceof Refusal ? e.message : "";
      }
      changed();
    }
    running = false;
  };

  return {
    subscribe(fn) {
      subs.add(fn);
      return () => subs.delete(fn);
    },
    version: () => version,
    list,
    boxes: () => [...boxes.keys()],
    add(box, files) {
      why.delete(box);
      const room = FILES_MAX - list(box).length;
      const taken: Attached[] = [];
      for (const file of files) {
        const name = file.name || "file";
        if (!file.size) refuse(box, `${name} was not added: it is empty.`);
        else if (file.size > (file.type.startsWith("image/") ? PHOTO_MAX : BYTES_MAX)) refuse(box, `${name} was not added: it is larger than ${file.type.startsWith("image/") ? "60 MB" : LIMIT}.`);
        else if (taken.length < room) taken.push({ id: hex(), name, type: file.type, size: file.size, file, stage: "waiting", got: 0 });
        else if (!why.get(box)?.includes("at most")) refuse(box, `${FILES_MAX} files at most in one message: ${name} and what came after it was not added.`);
      }
      set(box, [...list(box), ...taken]);
      void run();
    },
    remove(box, id) {
      const f = list(box).find((x) => x.id === id);
      if (!f) return;
      why.delete(box);
      free([f]);
      gone.set(box, [...(gone.get(box) || []), id]);
      set(box, list(box).filter((x) => x !== f));
    },
    retry(box) {
      for (const f of list(box)) if (f.stage === "failed" && f.file) f.stage = "waiting";
      changed();
      void run();
    },
    move(from, to) {
      const files = list(from);
      const n = FILES_MAX - list(to).length;
      set(to, [...list(to), ...files.slice(0, n)]);
      set(from, files.slice(n));
    },
    refused: (box) => why.get(box) || "",
    waits: (box) => list(box).some((f) => f.stage !== "ready"),
    busy: () => all().some(({ f }) => f.stage !== "ready" && !!f.file),
    sent(box, ids) {
      free(out.get(box));
      why.delete(box);
      out.set(box, list(box).filter((f) => ids.includes(f.id)));
      set(box, list(box).filter((f) => !ids.includes(f.id)));
    },
    back(box) {
      const was = out.get(box);
      if (!was?.length || list(box).length) return;
      out.delete(box);
      set(box, was);
    },
    restore(box, files) {
      if (list(box).length) return;
      set(
        box,
        files.slice(0, FILES_MAX).map((f): Attached => {
          const ref = { id: f.id, name: f.name, type: f.type || "", size: f.size || 0 };
          if (!f.type) return { ...ref, stage: "failed", got: 0, why: f.gone ? "it was not sent for a day and is gone. Attach it again" : "the page closed before it arrived. Attach it again" };
          if (ref.type.startsWith("image/")) o.picture(ref, true);
          return { ...ref, stage: "ready", got: 1 };
        }),
      );
    },
    dropped(box) {
      const ids = gone.get(box) || [];
      gone.delete(box);
      return ids;
    },
    look() {
      let came = false;
      for (const { f } of all())
        if (!f.url && !f.file && f.stage === "ready" && f.type.startsWith("image/")) {
          f.url = o.picture(f);
          came ||= !!f.url;
        }
      if (came) changed();
    },
    keep: o.keep,
  };
}

/** What the line under the files says: what is on its way, or did not arrive. */
export function progressOf(files: Attached[]): { text: string; failed: boolean; again: boolean } | null {
  const bad = files.filter((f) => f.stage === "failed");
  if (bad.length) {
    const { name, why } = bad[0];
    const more = bad.length > 1 ? ` and ${bad.length - 1} more` : "";
    return { failed: true, again: bad.some((f) => !!f.file), text: `${name}${more} did not arrive${why ? `: ${why}` : ""}.` };
  }
  const left = files.findIndex((f) => f.stage !== "ready");
  if (left < 0) return null;
  const at = files.findIndex((f) => f.stage === "uploading");
  const f = files[at < 0 ? left : at];
  return { failed: false, again: false, text: `Uploading ${files.length > 1 ? `${(at < 0 ? left : at) + 1} of ${files.length}` : f.name}, ${Math.floor(f.got * 100)}%. Send waits for it.` };
}
