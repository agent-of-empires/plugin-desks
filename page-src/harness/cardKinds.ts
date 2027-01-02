// One card of each kind, to look at where a card's text and its answer land (tests/card-room.spec.ts).
import type { Item, Media, Payload } from "../src/types";
import { deskPayload, FULL, MEDIA, SAMPLE_PNG, summary } from "./fixtures";

const LONG = [
  "**Plan** for moving the plugin index to its own file, in five steps.",
  "",
  ...[
    "Read the old index once at start and write it to the new place, with the profile in the file's name.",
    "Keep the old file for one release, so that an older aoe on the same machine still starts.",
    "Fetch the index in the background, at most once an hour, and show the saved one until then.",
    "Say in `aoe plugin list` how old the index is, in the same words as the sidebar.",
    "Delete the code that parsed the index out of the config file, and its tests.",
  ].flatMap((t, i) => [`${i + 1}. **Step ${i + 1}.** ${t} The session writes a test for it before the change, and shows you the failing run in its report.`, ""]),
  "**What can go wrong**",
  "",
  "- Two aoe processes write the index at once. A lock file beside it settles who does; the other one reads.",
  "- A slow link: the first start without a saved index waits two seconds at most, then opens with an empty list.",
  "- A profile with a space or a slash in its name. The file's name takes a hash of it instead.",
  "",
  "**What I left out**",
  "",
  "The search over the index, which is issue #131, and signing it, which waits for the release after next. Neither gets harder with this change.",
  "",
  "**Cost:** about two hours of one session, and a review of some 300 lines. Nothing is published before you have seen the diff.",
].join("\n");

const kind = (key: string, title: string, num: number, card: Item["card"]): Item => ({
  key, title, num, repo: "acme/widgets", url: `https://github.com/acme/widgets/issues/${num}`, author: "grace", stage: "plan", state: "open", group: "need",
  updatedAt: "2026-12-10T13:50:00Z", session: `sess-${key}`, card, feed: [], history: [],
});

export const KINDS: Record<string, Item> = {
  short: kind("short", "Bump ratatui to 0.30", 61, {
    n: 1, body: "Approved at head, and its checks are green. Merge it?", buttons: [{ label: "Merge", rec: true }, { label: "Wait" }],
  }),
  plan: { ...structuredClone(FULL.w2), key: "plan" },
  long: kind("long", "Move the plugin index to its own file", 130, {
    n: 1, body: LONG, buttons: [{ label: "Send back" }, { label: "Approve plan", rec: true }, { label: "Drop" }],
  }),
  pics: kind("pics", "Sidebar keeps its scroll on refresh", 44, {
    n: 1, body: "The recording scrolls, refreshes three times and lands on the same row. Does it look right to you?",
    buttons: [{ label: "Looks right", rec: true }, { label: "Change it" }], why: "Its row stays at the top in all three.", media: 2,
  }),
  three: { ...structuredClone(FULL.w1), key: "three" },
  options: kind("options", "Pick the default theme", 88, {
    n: 1, body: "The new install needs a theme to start with. All of these pass the contrast check.",
    questions: [{
      id: "q1", header: "Theme", text: "Which one is the default?",
      options: ["Harbor", "Slate", "Paper", "Moss", "Ember", "Dusk", "Lagoon", "Quartz", "Maple"].map((label, i) => ({
        label, text: `Built in, ${i % 3 ? "dark" : "light"}. Used by ${40 - i * 4} people in the last survey.`, ...(i === 1 ? { rec: true } : {}),
      })),
    }],
  }),
  stale: {
    ...kind("stale", "Move the plugin index to its own file", 130, {
      n: 1, body: LONG, outdated: true, buttons: [{ label: "Send back" }, { label: "Approve plan", rec: true }, { label: "Drop" }],
    }),
  },
};

const PICS: Media = { key: "pics", items: [
  { kind: "image", name: "sidebar.png", caption: "The sidebar after the third refresh", src: SAMPLE_PNG },
  { kind: "image", name: "before.png", caption: "Before", src: SAMPLE_PNG },
] };
MEDIA.pics = PICS;

/** A Build desk with one card of each kind, in this order. */
export function kindsData(only = Object.keys(KINDS).filter((k) => k !== "stale")): { payload: Payload; full: Record<string, Item> } {
  const full = structuredClone(KINDS);
  return { payload: { ...deskPayload(null, 1, "idle", []), items: only.map((k) => ({ ...summary(full[k]), group: "need" })) }, full };
}
