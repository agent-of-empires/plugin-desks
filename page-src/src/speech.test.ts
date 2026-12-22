import { expect, it, vi } from "vitest";
import type { Bridge, Listener } from "./bridge";
import { cancelSpeech, connectSpeech, edited, finishSpeech, leaveSpeech, replaced, retrySpeech, startSpeech, type Box } from "./speech";

/** aoe as the page sees it: `push` sends what a recording does, `calls` has what the page asked. */
function host() {
  let tell: Listener = () => {};
  let id = 0;
  const calls: string[] = [];
  const bridge: Bridge = {
    ready: Promise.resolve(),
    subscribe: (l) => ((tell = l), () => {}),
    call: (async (method: string, p: { id?: number }) => (
      calls.push(p.id ? `${method} ${p.id}` : method), method === "speech.start" ? { id: ++id } : null
    )) as Bridge["call"],
  };
  connectSpeech(bridge);
  return { calls, push: (state: string, text = "", more = {}) => tell("speech", { id, state, text, settled: 0, ...more }) };
}
function field(text: string, at = text.length) {
  const f = { text, box: {} as Box };
  f.box = { read: () => ({ text: f.text, start: at, end: at }), write: (t) => void (f.text = t), focus: () => {} };
  return f;
}
/** Starts one, and lets aoe answer with its number. */
async function start(f: ReturnType<typeof field>) {
  startSpeech("reply", f.box);
  await Promise.resolve();
  await Promise.resolve();
}
const FAILED = { message: "No answer", retry: true };

it("writes the words at the cursor, takes an edit back meanwhile, and ends with the final text", async () => {
  const aoe = host();
  const f = field("Yes, tests first.", 4);
  await start(f);
  aoe.push("recording", "but run");
  expect(f.text).toBe("Yes, but run tests first.");
  expect(edited("reply", "Yes, but")).toBe(f.text);
  const finished = finishSpeech("reply");
  aoe.push("done", "but run the");
  expect(await finished).toBe(true);
  expect(f.text).toBe("Yes, but run the tests first.");
  expect(aoe.calls).toEqual(["speech.start", "speech.stop 1"]);
});

it("keeps the words when the field goes and brings the old text back on Cancel; what aoe says later changes neither", async () => {
  const aoe = host();
  const f = field("Yes");
  await start(f);
  aoe.push("recording", "but");
  leaveSpeech("reply");
  aoe.push("recording", "but run");
  expect(f.text).toBe("Yes but");

  // before aoe has given it a number
  startSpeech("reply", f.box);
  cancelSpeech("reply");
  await vi.waitFor(() => expect(aoe.calls).toEqual(["speech.start", "speech.cancel 1", "speech.start", "speech.cancel 2"]));
  aoe.push("recording", "late");
  expect(f.text).toBe("Yes but");
});

it("hears what aoe says before it gives the number, and nothing meant for an earlier recording", async () => {
  const aoe = host();
  const f = field("");
  startSpeech("reply", f.box);
  aoe.push("cancelled");
  await vi.waitFor(async () => expect(await finishSpeech("reply")).toBe(true));
  startSpeech("reply", f.box);
  await vi.waitFor(() => (aoe.push("recording", "second"), expect(f.text).toBe("second")));
  leaveSpeech("reply");
});

it("puts the words after a text the field got meanwhile, instead of undoing it", async () => {
  const aoe = host();
  const f = field("sent already");
  await start(f);
  f.box.read = () => ({ text: f.text, start: f.text.length, end: f.text.length });
  f.text = "";
  aoe.push("done", "Next.");
  expect(f.text).toBe("Next.");

  await start(f);
  f.text = "";
  cancelSpeech("reply");
  expect(f.text).toBe("");
});

it.each([
  ["follows an edit around the words", "run clippy", ["Please run clippy", "Please run clippy now"], edited, true, "Please run Clippy. now"],
  ["goes with the words", "run clippy", [""], edited, false, ""],
  ["stays without any words, and takes what was typed since", "", ["Please"], edited, true, "Please run Clippy."],
  ["goes when the text was sent", "run clippy", [""], replaced, false, ""],
] as const)("after a failure Try again %s", async (_name, draft, edits, change, offered, end) => {
  const aoe = host();
  const f = field("");
  await start(f);
  f.box.read = () => ({ text: f.text, start: f.text.length, end: f.text.length });
  aoe.push("recording", draft);
  const finished = finishSpeech("reply");
  aoe.push("failed", draft, FAILED);
  expect(await finished).toBe(false);
  expect(f.text).toBe(draft);
  for (const edit of edits) change("reply", (f.text = edit));
  retrySpeech();
  await Promise.resolve();
  expect(aoe.calls.at(-1)).toBe(offered ? "speech.retry 1" : "speech.cancel 1");
  aoe.push("done", "run Clippy.");
  expect(f.text).toBe(end);
});
