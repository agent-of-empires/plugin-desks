// What is typed and attached in a question or a reply, kept by the worker: this frame has no storage, and a phone may
// load the page anew while its camera or photo library is open.
import type { Draft, Files } from "./files";
import type { Action, DeskState } from "./model";

const LATER = 600;
/** After a save that failed. */
const AGAIN = 3000;

/** The box of a question (its id in `typed`), and of a reply: the names the worker clears when they went out. */
export const askBox = (id: string) => `ask ${id}`;
export const replyBox = (desk: string, draft: string) => `reply ${desk} ${draft}`;

export function createDrafts(o: {
  get: () => DeskState;
  dispatch: (a: Action) => void;
  files: Files;
  save: (p: object) => Promise<unknown>;
  load: () => Promise<{ drafts?: Record<string, Draft> }>;
  can: () => boolean;
  /** whether the worker can be asked, also before the desks are here */
  ask: () => boolean;
}) {
  const saved = new Map<string, string>(); // "": not known, its last save failed
  const owed = new Map<string, string[]>(); // the uploads taken out that the worker was not told of
  let left = new Map<string, Draft>(); // of the desks not shown yet
  let timer: ReturnType<typeof setTimeout> | undefined;
  let loading: Promise<unknown> | undefined;
  let was: unknown[] = [];

  const now = () => {
    const s = o.get();
    const out = new Map<string, string>();
    for (const [id, t] of Object.entries(s.typed)) out.set(askBox(id), t.sent ? "" : t.text);
    // a desk that was left may still have words to save
    const desks = Object.entries({ ...s.kept, [s.desk]: s });
    const shown = (box: string) => desks.some(([desk]) => box.startsWith(replyBox(desk, "")));
    for (const box of [...saved.keys(), ...o.files.boxes()]) if (box.startsWith("ask ") ? !out.has(box) : shown(box)) out.set(box, "");
    for (const [desk, { drafts }] of desks) for (const [k, text] of Object.entries(drafts || {})) if (k.includes("@")) out.set(replyBox(desk, k), text);
    return out;
  };
  const later = (ms: number) => (timer ??= setTimeout(flush, ms));
  const flush = () => {
    clearTimeout(timer);
    timer = undefined;
    if (!o.can()) return;
    for (const [box, text] of now()) {
      const files = o.files.list(box).map(({ id, name }) => ({ id, name }));
      const is = JSON.stringify([text, files]);
      if (is === (saved.get(box) ?? '["",[]]')) continue;
      saved.set(box, is);
      const gone = [...(owed.get(box) || []), ...o.files.dropped(box)];
      owed.set(box, gone);
      o.save({ box, text, files, gone }).then(
        () => owed.set(box, (owed.get(box) || []).filter((id) => !gone.includes(id))),
        () => {
          if (saved.get(box) === is) saved.set(box, "");
          later(AGAIN);
        },
      );
    }
  };
  /** The kept drafts into their boxes, where nothing is typed by now. */
  const restore = () => {
    const s = o.get();
    for (const [box, d] of left) {
      const ask = box.startsWith("ask ");
      const key = box.slice(ask ? 4 : replyBox(s.desk, "").length);
      if (!ask && !(s.payload && box.startsWith(replyBox(s.desk, "")))) continue;
      left.delete(box);
      if (ask ? s.typed[key] : s.drafts[key] || o.files.list(box).length) continue;
      saved.set(box, JSON.stringify([d.text, d.files.map(({ id, name }) => ({ id, name }))]));
      if (d.files.length) o.files.restore(box, d.files);
      if (d.text) o.dispatch(ask ? { type: "typed", desk: key, text: d.text } : { type: "draft", key, text: d.text });
    }
  };
  return {
    flush,
    /** Every caller waits for the one read there is; after a failed one the next asks again. */
    load() {
      if (!loading && o.ask())
        loading = o.load().then(
          (r) => {
            left = new Map(Object.entries(r?.drafts || {}));
            restore();
          },
          () => (loading = undefined),
        );
      return loading;
    },
    /** After every change: what is new goes out a little later. */
    changed() {
      const s = o.get();
      const is = [s.typed, s.drafts, s.desk, s.kept, s.payload, o.files.version(), o.can()];
      if (is.every((x, i) => x === was[i])) return;
      was = is;
      if (left.size) restore();
      later(LATER);
    },
  };
}
