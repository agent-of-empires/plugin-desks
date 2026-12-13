import { describe, expect, it } from "vitest";
import { deskPayload, FULL, indexPayload, payloadFor, PLUGIN, reviewPayload, RM, RP, summary, uiBody } from "../harness/fixtures";
import {
  chooserOf,
  deskBodies,
  deskLine,
  findIndex,
  homeRows,
  modeOf,
  needAll,
  selOf,
  splitLink,
  stageWords,
  cardStatus,
  cutAtLine,
  decideParams,
  deskStatus,
  did,
  entries,
  findEntry,
  fullOf,
  groupOf,
  groups,
  homeOf,
  initialState,
  keyOfLink,
  linkOf,
  mediaName,
  mediaOf,
  ordered,
  primaryOf,
  reducer,
  refOf,
  resolveSel,
  stageLabel,
  subgroups,
  tickedOf,
  type DeskState,
} from "./model";
import type { Item, Payload } from "./types";

// the build desk shown, as on its own page entry
const BUILD: DeskState = { ...initialState, desk: "build" };
const withPayload = (p: Payload, s: DeskState = BUILD) => reducer(s, { type: "payload", payload: p, err: "", now: 0 });

describe("groups", () => {
  it("puts open and failed in Needs you, ended in Done, the rest in In progress", () => {
    const g = groups(deskPayload());
    expect(g.need.map((x) => x.key)).toEqual(["w4", "w1", "w2", "w3", "w5"]);
    expect(g.done.map((x) => x.key)).toEqual(["w11", "w12"]);
    expect(g.wait.map((x) => x.key).sort()).toEqual(["w10", "w6", "w7", "w8", "w9"].sort());
    expect(groupOf({ key: "x" })).toBe("need");
    expect(groupOf({ key: "x", state: "active" })).toBe("wait");
  });

  it("splits In progress by the desk's stage order, set aside last", () => {
    const p = deskPayload();
    expect(subgroups(p).map((s) => s.label)).toEqual(["Idea", "Build", "Review", "Set aside"]);
    const wait = entries(p).filter((e) => e.group === "wait");
    expect(wait.map((e) => `${e.sub}:${e.key}`)).toEqual(["idea:w8", "build:w7", "build:w9", "review:w6", "set_aside:w10"]);
  });

  it("puts a stage the desk did not list after the listed ones", () => {
    const p = deskPayload();
    p.items!.push({ key: "w99", title: "x", stage: "mystery", state: "active" });
    expect(subgroups(p).map((s) => s.id)).toEqual(["idea", "build", "review", "mystery", "set_aside"]);
  });

  it("leaves folded groups out of the visible rows", () => {
    const keys = entries(deskPayload(), { done: true, wait: true }).map((e) => e.key);
    expect(keys).toEqual(["w4", "w1", "w2", "w3", "w5"]);
  });
});

describe("names", () => {
  it("names an item by repo and number, else by key", () => {
    expect(refOf(FULL.w1)).toBe("widgets#52");
    expect(refOf(FULL.w8)).toBe("w8");
  });
  it("takes stage labels from the desk schema", () => {
    expect(stageLabel(deskPayload(), "pr")).toBe("Open PR");
    expect(stageLabel(deskPayload(), "unknown")).toBe("unknown");
  });
  it("uses the key as the deep link", () => {
    expect(linkOf("w12")).toBe("w12");
    expect(keyOfLink("w12")).toBe("w12");
  });
  it("says what a decision did in the card's button words", () => {
    expect(did({ action: "merge" }, FULL.w5.card!.actions)).toBe("Add to the merge queue");
    expect(did({ action: "pick", choice: "Keep JSON" }, FULL.w2.card!.actions)).toBe("Pick: Keep JSON");
    expect(did({ action: "approve_plan" })).toBe("Approve plan");
    // the label the worker kept at the click wins over the card's buttons now
    expect(did({ action: "merge", label: "Merge" }, FULL.w5.card!.actions)).toBe("Merge");
  });
});

describe("stageWords", () => {
  const p = deskPayload();
  const item = (stage: string, kind?: string, history: { kind: string }[] = []) =>
    ({ key: "x", stage, state: "open", card: kind ? { kind, n: history.length + 1 } : null, history }) as unknown as Item;
  it("names the stage once when the card is the stage's own", () => {
    expect(stageWords(p, item("start", "start"))).toEqual({ stage: "Start", kind: "" });
    expect(stageWords(p, item("plan", "plan", [{ kind: "start" }]))).toEqual({ stage: "Plan", kind: "" });
  });
  it("adds the kind when it differs from the stage", () => {
    expect(stageWords(p, item("build", "decision", [{ kind: "start" }, { kind: "plan" }]))).toEqual({ stage: "Build", kind: "Decision" });
  });
  it("numbers a second card of the same kind, not the item's card count", () => {
    expect(stageWords(p, item("plan", "plan", [{ kind: "start" }, { kind: "plan" }]))).toEqual({ stage: "Plan 2", kind: "" });
    expect(stageWords(p, item("build", "decision", [{ kind: "decision" }, { kind: "decision" }]))).toEqual({ stage: "Build", kind: "Decision 3" });
  });
  it("names only the stage with no card", () => {
    expect(stageWords(p, item("idea"))).toEqual({ stage: "Idea", kind: "" });
  });
});

describe("findEntry", () => {
  it("finds this plugin's page entries by id among others", () => {
    const b = deskPayload();
    const r = reviewPayload();
    const ix = indexPayload({ build: b, review: r });
    const body = uiBody(ix, { build: b, review: r });
    expect(findEntry(body, PLUGIN, "build")).toBe(b);
    expect(findEntry(body, PLUGIN, "review")).toBe(r);
    // "desk" is the Desks index, not the other plugin's entry of the same id
    expect(findEntry(body, PLUGIN)).toBe(ix);
    expect(findIndex(body, PLUGIN)).toBe(ix);
    expect(Object.keys(deskBodies(body, PLUGIN))).toEqual(["build", "review"]);
    expect(findEntry(body, "other.plugin", "build")).toBeNull();
    expect(findEntry({ entries: [] }, PLUGIN, "build")).toBeNull();
    expect(findIndex({ entries: [] }, PLUGIN)).toBeNull();
  });
  it("a desk that is off has no entry", () => {
    const b = deskPayload();
    const r = reviewPayload();
    const body = uiBody(indexPayload({ build: b, review: r }, { on: ["build"] }), { build: b, review: r });
    expect(Object.keys(deskBodies(body, PLUGIN))).toEqual(["build"]);
  });
});

describe("desks", () => {
  const bodies = () => ({ build: deskPayload(), review: reviewPayload() });
  const at = (s: DeskState, ix = indexPayload(bodies()), b: Record<string, Payload> = bodies()) =>
    reducer(s, { type: "uistate", index: ix, bodies: b, err: "", now: 0 });

  it("the combined Home: each desk's rows with their desk, its count, and none from a desk that is off", () => {
    const ix = indexPayload(bodies());
    expect(needAll(ix)).toBe(11);
    const rows = homeRows(ix);
    const R = "acme/widgets";
    const REVIEW = [RP, `${R}#18`, RM, `${R}#ci`, `${R}#i23`, `${R}#s24`];
    expect(rows.map((r) => `${r.desk.id}:${r.item.key}`)).toEqual([
      "build:w4", "build:w1", "build:w2", "build:w3", "build:w5", ...REVIEW.map((k) => `review:${k}`),
    ]);
    expect(rows[5].item.kindLabel).toBe("Review");
    const one = indexPayload(bodies(), { on: ["review"] });
    expect(homeRows(one).map((r) => r.item.key)).toEqual(REVIEW);
    expect(needAll(one)).toBe(6);
    // a desk not set up is counted as set up, not by its cards
    const setup = indexPayload(bodies(), { setup: ["review"] });
    expect(needAll(setup)).toBe(5);
    expect(homeRows(setup).every((r) => r.desk.id === "build")).toBe(true);
    expect(deskLine(setup.desks[1])).toBe("Set up");
    expect(deskLine(setup.desks[0])).toBe("5 need you");
  });

  it("the chooser: first time, later, from the setting, read-only", () => {
    const none = indexPayload(bodies(), { on: [] });
    expect(chooserOf(none, false)).toMatchObject({ ticked: [], first: true, locked: false, fromSetting: false });
    expect(modeOf({ index: none, desk: "", choosing: false })).toBe("choose");
    const both = indexPayload(bodies());
    expect(chooserOf(both, false)).toMatchObject({ ticked: ["build", "review"], first: false, locked: false });
    expect(chooserOf(both, true).locked).toBe(true);
    const set = indexPayload(bodies(), { on: ["build"], from: "setting", unknown: ["triage"] });
    expect(chooserOf(set, false)).toMatchObject({ ticked: ["build"], fromSetting: true, locked: true, unknown: ["triage"] });
    expect(modeOf({ index: both, desk: "", choosing: false })).toBe("home");
    expect(modeOf({ index: both, desk: "", choosing: true })).toBe("choose");
    expect(modeOf({ index: set, desk: "review", choosing: false })).toBe("off");
    expect(modeOf({ index: null, desk: "build", choosing: false })).toBe("desk");
  });

  it("opened as a desk's page entry: that desk; as the Desks page: its Home", () => {
    let s = reducer(initialState, { type: "context", ctx: { pageId: "review" } });
    s = at(s);
    expect(s.desk).toBe("review");
    expect(s.payload?.desk?.title).toBe("Review desk");
    expect(selOf(s).key).toBe(RP);
    let h = reducer(initialState, { type: "context", ctx: { pageId: "desk" } });
    h = at(h);
    expect(h.desk).toBe("");
    expect(h.payload).toBeNull();
  });

  it("switching desks keeps each desk's place, and a Home row opens its card in its desk", () => {
    let s = at(reducer(initialState, { type: "context", ctx: { pageId: "build" } }));
    s = reducer(s, { type: "select", key: "w2" });
    s = reducer(s, { type: "note", key: "w2", text: "half typed" });
    s = reducer(s, { type: "desk", desk: "review", now: 0 });
    expect(s.desk).toBe("review");
    expect(selOf(s).key).toBe(RP);
    expect(s.notes.w2).toBeUndefined();
    const keys = (s.payload?.items || []).map((x) => x.key);
    expect(keys).toContain(RM);
    expect(keys).not.toContain("w2");
    s = reducer(s, { type: "desk", desk: "build", now: 0 });
    expect(s.cur).toBe("w2");
    expect(s.notes.w2).toBe("half typed");
    s = reducer(s, { type: "desk", desk: "", now: 0 });
    expect(s.payload).toBeNull();
    s = reducer(s, { type: "desk", desk: "review", key: RM, now: 0 });
    expect(s.cur).toBe(RM);
    expect(s.view).toBe("card");
  });

  it("a deep link on the Desks page names its desk; a desk's own link is its key", () => {
    expect(splitLink("build.w12", ["build", "review"])).toEqual({ desk: "build", key: "w12" });
    expect(splitLink("triage.w1", ["build", "review"])).toBeNull();
    expect(splitLink("w12")).toBeNull();
    let s = reducer(initialState, { type: "context", ctx: { pageId: "desk", link: "review.acme~widgets~m19" } });
    s = at(s);
    expect(s.desk).toBe("review");
    expect(selOf(s).key).toBe(RM);
  });

  it("the index drops a desk: back to Home; a desk turned off shows no payload", () => {
    let s = at(reducer(initialState, { type: "context", ctx: { pageId: "review" } }));
    expect(s.payload).not.toBeNull();
    const off = indexPayload(bodies(), { on: ["build"] });
    s = at(s, off, { build: deskPayload() });
    expect(s.desk).toBe("review");
    expect(s.payload).toBeNull();
    expect(modeOf(s)).toBe("off");
    const gone = { ...off, desks: off.desks.filter((d) => d.id !== "review") };
    s = at(s, gone, { build: deskPayload() });
    expect(s.desk).toBe("");
  });
});

describe("buttons", () => {
  it("puts the recommended button first", () => {
    expect(primaryOf(FULL.w4)?.action).toBe("open_pr");
    expect(ordered(FULL.w5).map((a) => a.action)).toEqual(["merge", "merge_admin", "drop", "drop_close"]);
  });
  it("recommends the picked choice's button", () => {
    expect(primaryOf(FULL.w2)?.choice).toBe("json");
  });
  it("recommends nothing on an item not waiting on you", () => {
    expect(primaryOf(FULL.w6)).toBeNull();
    expect(primaryOf({ ...FULL.w1, rec: undefined })).toBeNull();
  });
});

describe("decideParams", () => {
  const act = (it: Item, a: string, choice?: string) => it.card!.actions!.find((x) => x.action === a && (!choice || x.choice === choice))!;

  it("sends the action, the note, the card version seen and the ticks", () => {
    const r = decideParams(FULL.w1, act(FULL.w1, "approve_plan"), "  ship it  ", {}, {});
    expect(r).toEqual({
      params: { key: "w1", action: "approve_plan", reason: "ship it", seen: { updatedAt: FULL.w1.updatedAt, head7: "" }, ticks: ["t1"] },
    });
  });
  it("sends the head the card showed", () => {
    const r = decideParams(FULL.w3, act(FULL.w3, "demo_ok"), "", {}, {});
    expect("params" in r && r.params.seen).toEqual({ updatedAt: FULL.w3.updatedAt, head7: "c3d4e5f" });
  });
  it("asks for the note a button requires", () => {
    expect(decideParams(FULL.w1, act(FULL.w1, "send_back"), " ", {}, {})).toEqual({ msg: "Write your note first.", note: true });
  });
  it("sends the choice of a choice button", () => {
    const r = decideParams(FULL.w2, act(FULL.w2, "pick", "toml"), "", {}, {});
    expect("params" in r && r.params.choice).toBe("toml");
  });
  it("holds a switch button until its switch is on, then sends it", () => {
    const b = act(FULL.w5, "merge_admin");
    expect(decideParams(FULL.w5, b, "", {}, {})).toEqual({ msg: "Turn the switch on first." });
    const r = decideParams(FULL.w5, b, "", {}, { merge_admin: true });
    expect("params" in r && r.params.switches).toEqual({ merge_admin: true });
  });
  it("refuses a card cut to fit", () => {
    const cut = { ...FULL.w1, card: { ...FULL.w1.card!, cut: true } };
    expect("msg" in decideParams(cut, act(cut, "approve_plan"), "", {}, {})).toBe(true);
  });
  it("takes the ticks the maintainer set over the card's", () => {
    expect(tickedOf(FULL.w1, {})).toEqual(["t1"]);
    expect(tickedOf(FULL.w1, { w1: ["t2"] })).toEqual(["t2"]);
  });
});

describe("selection", () => {
  it("opens on the first that needs you, and the home with nothing", () => {
    expect(resolveSel(entries(deskPayload()), "", 0).key).toBe("w4");
    expect(resolveSel(entries(payloadFor("quiet")), "", 0).key).toBe("home");
  });
  it("moves to the next in Needs you when a decision moves the shown one on", () => {
    let s = withPayload(deskPayload());
    s = reducer(s, { type: "select", key: "w1" });
    const p = deskPayload();
    p.items = p.items!.map((x) => (x.key === "w1" ? { ...x, state: "decided" as const } : x));
    p.ctx!.rev = 2;
    s = withPayload(p, s);
    expect(s.cur).toBe("w2");
    expect(s.armed?.key).toBe("w2");
  });
  it("keeps an item picked from In progress wherever it goes", () => {
    let s = withPayload(deskPayload());
    s = reducer(s, { type: "select", key: "w9" });
    const p = deskPayload();
    p.items = p.items!.map((x) => (x.key === "w9" ? { ...x, state: "open" as const } : x));
    s = withPayload(p, s);
    expect(s.cur).toBe("w9");
  });
  it("follows a deep link, and Instructions", () => {
    let s = withPayload(deskPayload());
    s = reducer(s, { type: "link", link: "w11" });
    expect(s.cur).toBe("w11");
    expect(s.folded.done).toBe(false);
    s = reducer(s, { type: "link", link: "instructions" });
    expect(s.page).toBe("instructions");
  });
  it("takes the saved folds from the worker", () => {
    const p = deskPayload();
    p.ctx!.folds = { need: true };
    const s = withPayload(p);
    expect(s.folded).toEqual({ done: true, need: true });
  });
});

describe("fullOf", () => {
  it("uses a cached full item only while its summary has not changed", () => {
    let s = withPayload(deskPayload("w1"));
    expect(fullOf(s, "w1")?.card?.body).toContain("three steps");
    s = withPayload(deskPayload("w2", 2), s);
    expect(fullOf(s, "w1")?.card?.body).toContain("three steps");
    const p = deskPayload("w2", 3);
    p.items = p.items!.map((x) => (x.key === "w1" ? { ...x, updatedAt: "2026-12-10T14:30:00Z" } : x));
    s = withPayload(p, s);
    expect(fullOf(s, "w1")).toBeNull();
  });
  it("clears a click's busy mark on a refusal", () => {
    let s = withPayload(deskPayload("w1"));
    s = reducer(s, { type: "busy", key: "w1", busy: { at: 0, state: "open", updatedAt: FULL.w1.updatedAt, action: "approve_plan" } });
    const p = deskPayload("w1", 2);
    p.ctx!.msgs = { w1: "Write your note first." };
    p.ctx!.msgAt = { w1: 1 };
    s = withPayload(p, s);
    expect(s.busy.w1).toBeUndefined();
  });
});

describe("words", () => {
  it("shows a refusal or result verbatim", () => {
    expect(cardStatus(FULL.w4, FULL.w4.card!.actions)).toEqual({ tone: "err", title: "Failed: Open PR", text: FULL.w4.result });
    expect(cardStatus(FULL.w6, FULL.w6.card!.actions)?.title).toBe("Queued: Post reply");
    expect(cardStatus(FULL.w1)).toBeNull();
    expect(cardStatus(FULL.w8)?.title).toBe("No card now");
  });
  it("says what the desk is doing", () => {
    expect(deskStatus(null).label).toBe("Connecting");
    expect(deskStatus(payloadFor("warnings")).label).toBe("Stopped");
    expect(deskStatus(payloadFor("paused")).label).toBe("Paused");
    expect(deskStatus(payloadFor("thinking")).label).toBe("Orchestrator thinking");
  });
  it("sums up the home", () => {
    const h = homeOf(deskPayload());
    expect(h.title).toBe("5 cards need you.");
    expect(h.busy.map((x) => x.key)).toEqual(["w7", "w6"]);
    expect(h.stages.map((x) => x.label)).toEqual(["Idea", "Build"]);
    expect(homeOf(payloadFor("empty")).title).toBe("Nothing needs you.");
  });
  it("cuts a long body at a line", () => {
    const [shown, rest] = cutAtLine("a\nbbbb\ncc", 7);
    expect(shown).toBe("a\nbbbb");
    expect(rest).toBe("cc");
    expect(cutAtLine("short", 600)).toEqual(["short", ""]);
  });
});

describe("media", () => {
  it("shows the focused item's media only", () => {
    const p = deskPayload("w3");
    expect(mediaOf(p, "w3").map((m) => m.kind)).toEqual(["image", "video", "file"]);
    expect(mediaOf(p, "w1")).toEqual([]);
  });
  it("names an item by its file name, else its link, else its kind", () => {
    expect(mediaName({ kind: "file", name: "trace.json" })).toBe("trace.json");
    expect(mediaName({ kind: "video", link: "https://x.test/a/rec%20one.webm?x=1" })).toBe("rec one.webm");
    expect(mediaName({ kind: "image" })).toBe("Image");
  });
});

describe("fixtures", () => {
  it("cut summaries as state.py does: no body, no actions", () => {
    const s = summary(FULL.w1);
    expect(s.card).toEqual({ kind: "plan", n: 1 });
    expect(s).not.toHaveProperty("history");
  });
});
