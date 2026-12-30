import { describe, expect, it } from "vitest";
import { deskPayload, FULL, groupedPayload, parkedPayload, payloadFor, PLUGIN, reviewPayload, RM, RP, summary, uiBody } from "../harness/fixtures";
import {
  type Action,
  ALL,
  askedAbout,
  askedText,
  besideDesk,
  replyGroups,
  saidOf,
  updatesOf,
  answerParams,
  buttonsOf,
  choose,
  clampWidth,
  CUT_MSG,
  cutAtLine,
  DEFAULT_FOLDS,
  deskStatus,
  draftKey,
  dueText,
  entries,
  fullOf,
  groups,
  headerTabs,
  historyLine,
  HOME,
  inAll,
  initialState,
  lastAnswerNote,
  LIST_MAX,
  LIST_MIN,
  listMax,
  noteOf,
  factOf,
  linkOf,
  mediaName,
  MANAGE,
  queueOf,
  tabsOf,
  pageEntries,
  splitLink,
  reducer,
  refOf,
  replyLink,
  replyName,
  replyWhere,
  watchAttention,
  resolveSel,
  roundsOf,
  selOf,
  stageLabel,
  stateWord,
  subgroups,
  toFind,
  tooMany,
  undoable,
  unanswered,
  type DeskState,
  unsent,
  wentTo,
} from "./model";
import type { CardReply, DeskList, DeskRow, FormAnswer, Frame, Item, Payload } from "./types";

// the build desk shown, as on its own page entry
const BUILD: DeskState = { ...initialState, desk: "build" };
const withPayload = (p: Payload, s: DeskState = BUILD) => reducer(s, { type: "payload", payload: p, err: "", now: 0 });

describe("groups", () => {
  it("puts open in Needs you, answered and active in In progress, ended in Done", () => {
    const g = groups(deskPayload());
    expect(g.need.map((x) => x.key)).toEqual(["w1", "w2", "w3", "w6", "w7"]);
    expect(g.done.map((x) => x.key)).toEqual(["w11", "w12"]);
    expect(g.wait.map((x) => x.key)).toEqual(["w9", "w5", "w8", "w10", "w4"]);
  });

  it("lists a parked item in its own group, folded", () => {
    const g = groups(parkedPayload());
    expect(g.need.map((x) => x.key)).toEqual(["w31"]);
    expect(g.wait.map((x) => x.key)).toEqual(["w8", "w32"]);
    expect(g.park.map((x) => x.key)).toEqual(["w30"]);
    expect(g.done.map((x) => x.key)).toEqual(["w11"]);
    expect(entries(parkedPayload(), DEFAULT_FOLDS).map((e) => e.key)).not.toContain("w30");
  });

  it("lists a late promise under Needs you, and a row has its status line, with since when for a wait", () => {
    const p = groupedPayload();
    const now = Date.now();
    const at = (h: number) => new Date(now + h * 3600_000).toISOString();
    const [a, b] = p.items!.filter((it) => it.group === "wait");
    Object.assign(a, { group: "late", due: { what: "Starts", at: at(-3), late: true } });
    Object.assign(b, { line: { of: "waits", text: "Waits for dana's review", at: at(-5) } });
    expect(entries(p).map((e) => e.group).slice(0, 4)).toEqual(["need", "need", "late", "wait"]);
    expect([dueText(a.due!.at, true), noteOf(b)]).toEqual(["3h late", "Waits for dana's review · 5h"]);
    // a typed note where no fact speaks; a stage is beside the row already
    expect([noteOf({ ...b, line: { of: "note", text: "Plan ready" } }), noteOf({ ...b, line: { of: "stage", text: "Build" } })]).toEqual(["Plan ready", ""]);
    expect([factOf({ ...b, line: { of: "pr", text: "PR #4 · The desk: fix CI" } }), factOf({ ...b, line: { of: "note", text: "x" } })]).toEqual([true, false]);
  });

  it("the last answer in a list row says what and when, also after it was read", () => {
    const at = "2026-12-10T12:05:00Z";
    const now = new Date("2026-12-10T14:05:00Z").getTime();
    expect(lastAnswerNote({ key: "w1", lastAnswer: { at, summary: "Approve plan" } }, now)).toBe("Answered 2h ago: Approve plan");
    expect(lastAnswerNote({ key: "w1", state: "answered", lastAnswer: { at, summary: "Merge" } }, now)).toBe("Sent 2h ago: Merge");
    expect(lastAnswerNote({ key: "w1", state: "answered", holdMs: 500, lastAnswer: { at, summary: "Merge" } }, now)).toBe("Sending 2h ago: Merge");
    expect(lastAnswerNote({ key: "w1", lastAnswer: { at, summary: "Reply: go" } })).toContain("Reply: go");
    expect(lastAnswerNote({ key: "w1" })).toBe("");
  });

  it("lists a stage the desk marks in its own group, folded", () => {
    const p = groupedPayload();
    const g = groups(p);
    expect([g.wait, g.waiting, g.queued, g.park].map((x) => x.map((it) => it.key))).toEqual([["w8", "w10"], ["w40", "w41"], ["w42"], ["w30"]]);
    expect(entries(p, DEFAULT_FOLDS).map((e) => e.key)).toEqual(["w1", "w2", "w8", "w10"]);
    expect(stateWord(g.waiting[0])).toBe("Waiting");
  });

  it("splits In progress by the desk's stage order", () => {
    const p = deskPayload();
    expect(subgroups(p).map((s) => s.label)).toEqual(["Idea", "Build", "Review", "Merge"]);
    const wait = entries(p).filter((e) => e.group === "wait");
    expect(wait.map((e) => `${e.sub}:${e.key}`)).toEqual(["idea:w9", "build:w5", "build:w8", "review:w10", "merge:w4"]);
  });

  it("puts a stage the desk did not list after the listed ones", () => {
    const p = deskPayload();
    p.items!.push({ key: "w99", title: "x", stage: "mystery", state: "active", group: "wait" });
    expect(subgroups(p).map((s) => s.id)).toEqual(["idea", "build", "review", "merge", "mystery"]);
  });

  it("leaves folded groups out of the visible rows", () => {
    const keys = entries(deskPayload(), { done: true, wait: true }).map((e) => e.key);
    expect(keys).toEqual(["w1", "w2", "w3", "w6", "w7"]);
  });
});

describe("names", () => {
  it("names an item by repo and number, else by key", () => {
    expect(refOf(FULL.w2)).toBe("widgets#52");
    expect(refOf(FULL.w6)).toBe("w6");
  });
  it("takes stage labels from the desk schema", () => {
    expect(stageLabel(deskPayload(), "plan")).toBe("Plan");
    expect(stageLabel(deskPayload(), "unknown")).toBe("unknown");
  });
  it("uses the key as the deep link, / and # as ~", () => {
    expect(linkOf("w12")).toBe("w12");
    expect(linkOf(RM)).toBe("acme~widgets~m19");
    expect(splitLink(`review.${linkOf("acme/widgets.js#4")}`)).toEqual(["review", "acme~widgets.js~4"]);
    expect(splitLink("build")).toEqual(["build", ""]);
  });
});

describe("pageEntries", () => {
  it("finds this plugin's page entry among others", () => {
    const body = uiBody({ build: deskPayload(), review: reviewPayload() });
    expect(((pageEntries(body, PLUGIN).desks as Frame).bodies!.build as Payload).desk?.title).toBe("Build desk");
    // the other plugin's entry of the same id is not this one's
    expect(pageEntries(body, "other.plugin").desks).toEqual({ bogus: true });
    expect(pageEntries({ entries: [] }, PLUGIN)).toEqual({});
  });
});

describe("one page, several desks", () => {
  const BOTH = { build: deskPayload(), review: reviewPayload() };
  /** What the worker publishes, with the desk a page shows, and the desks its clicks led to. */
  const shows = (open: string, acks?: Record<string, string>, on?: string[]) => pageEntries(uiBody(BOTH, on, open, acks), PLUGIN).desks;
  const entry = (s: DeskState, body: unknown) => reducer(s, { type: "entry", body, err: body ? "" : "none", now: 0 });
  const onBuild = reducer(initialState, { type: "desk", id: "build" });
  /** The Build desk's entry alone, with this body. */
  const build = (body: unknown) => ({ ...(shows("build") as Frame), bodies: { build: body } });

  it("with no link: the overview; with one desk that desk, and with none Manage desks", () => {
    let s = entry(reducer(initialState, { type: "context", ctx: { pageId: "desks", link: null } }), shows("build"));
    expect([s.desk, s.payload, s.waiting.length, s.desks?.rows.map((r) => r.id)]).toEqual([ALL, null, s.desks?.need, ["build", "review"]]);
    const one = pageEntries(uiBody({ review: reviewPayload() }), PLUGIN).desks;
    expect([entry(initialState, one).desk, entry(s, one).desk]).toEqual(["review", "review"]);
    s = reducer(entry(initialState, one), { type: "desk", id: ALL });
    expect(s.desk).toBe("review"); // its own overview
  });

  it("a link names a desk and an item in it, whichever desk another page shows", () => {
    let s = reducer(initialState, { type: "context", ctx: { link: "review.acme~widgets~m19" } });
    s = entry(s, shows("build"));
    expect([s.desk, selOf(s).key, s.view]).toEqual(["review", RM, "card"]);
    s = reducer(s, { type: "link", link: "build" });
    expect([s.desk, s.page, selOf(s).key]).toEqual(["build", "desk", "w1"]); // it was sent along: no wait
    s = reducer(s, { type: "link", link: "review.later" });
    expect(s.payload).toBeNull(); // looked for in what comes next
    expect(reducer(s, { type: "link", link: null }).desk).toBe(ALL); // aoe's Desks row
    expect(reducer(s, { type: "context", ctx: { readOnly: true, link: null } }).desk).toBe("review");
  });

  it("a link to a closed card opens its item, also again and also one the page has to ask for", () => {
    const link = (s: DeskState, l: string) => reducer(s, { type: "link", link: `build.${l}` });
    const start = entry(onBuild, shows("build"));
    let s = link(start, "w2.3");
    expect([selOf(s).key, s.view, s.went]).toEqual(["w2", "card", { desk: "build", link: "w2.3", key: "w2", n: 3, seq: 1 }]);
    const round = { n: 3, body: "Old?" };
    s = reducer(s, { type: "found", seq: 1, got: { key: "w2", n: 3, round } });
    const item = { key: "w2", history: [{ n: 2 }, { n: 4 }] };
    expect(roundsOf(item, wentTo(s)).map((h) => h.n)).toEqual([2, 3, 4]);
    expect(wentTo(reducer(s, { type: "select", key: "w1" }))).toBeNull();
    expect(link(s, "w2.3").went).toMatchObject({ seq: 2, n: 3 });
    expect(reducer(link(s, "w2.3"), { type: "found", seq: 1, got: { gone: true } }).went?.gone).toBeUndefined(); // the first one's answer

    // one that the list had no room for: no other card stands in its place, and it is asked for by the key the worker gives
    s = link(start, "acme~old~7.2");
    expect([selOf(s).entry, toFind(s.went, s)]).toEqual([null, true]);
    s = reducer(s, { type: "found", seq: 1, got: { key: "acme/old#7", n: 2, round } });
    expect([selOf(s).key, selOf(s).entry, s.went?.known]).toEqual(["acme/old#7", null, true]);
    s = entry(s, build({ ...s.payload, items: [...s.payload!.items!, { key: "acme/old#7", title: "Old", state: "done" }] }));
    expect([selOf(s).entry?.item.title, wentTo(s)?.n]).toEqual(["Old", 2]);
    // the whole was the key; and one that is gone
    expect(reducer(link(start, "v1.2"), { type: "found", seq: 1, got: { key: "v1.2" } }).went).toMatchObject({ key: "v1.2", n: undefined });
    expect(reducer(link(start, "zz.2"), { type: "found", seq: 1, got: { gone: true } }).went?.gone).toBe("card");
    // the worker could not be asked: no other card in its place, and one that is here opens all the same
    const unread = reducer(link(start, "zz.2"), { type: "found", seq: 1, got: null });
    expect([selOf(unread).entry, wentTo(unread)?.gone, toFind(unread.went, unread)]).toEqual([null, "unread", false]);
    expect(selOf(reducer(link(start, "w2.3"), { type: "found", seq: 1, got: null })).entry?.key).toBe("w2");
  });

  it("a push that repeats the link leaves the reader where they are", () => {
    let s = entry(reducer(initialState, { type: "context", ctx: { link: "build.w1" } }), shows("build"));
    s = reducer(s, { type: "select", key: "w2", view: true });
    s = reducer(s, { type: "context", ctx: { pageUpdated: true, link: "build.w1" } });
    expect([s.cur, s.ctx.pageUpdated]).toEqual(["w2", true]);
  });

  it("holds what it could still show: on every desk, until the card is closed", () => {
    const s = entry(onBuild, shows("build"));
    const w1 = draftKey(s.payload!.items!.find((it) => it.key === "w1")!);
    const after = (...actions: Action[]) => unsent(actions.reduce(reducer, s), 20_000);
    const draft = (key: string, text = "Looks"): Action => ({ type: "draft", key, text });
    expect([after(), after(draft(w1)), after(draft(w1), draft(w1, "")), after(draft("w1@99"))]).toEqual([false, true, false, false]);
    expect(after(draft(w1), { type: "desk", id: "review" })).toBe(true);
    expect(after({ type: "desk", id: MANAGE }, draft("new:name"))).toBe(true);
    // another device answered, the desk took the answer, the list had no room for the card, the desk was turned off
    const then = (change: (p: Payload) => unknown) => {
      const p = structuredClone(s.payload!);
      return unsent(entry(reducer(s, draft(w1)), build(change(p) ?? p)), 20_000);
    };
    const card = (p: Payload) => p.items!.find((it) => it.key === "w1")!;
    const less = (p: Payload) => p.items!.filter((it) => it.key !== "w1");
    expect(then((p) => void (card(p).state = "answered"))).toBe(true);
    expect(then((p) => void (card(p).state = "active"))).toBe(false);
    expect(then((p) => ({ ...p, items: less(p), omitted: 1 }))).toBe(true);
    expect(then((p) => ({ ...p, items: less(p) }))).toBe(false);
    expect(then(() => ({ v: 1, off: true, id: "build" }))).toBe(true);
    expect(after({ type: "form", key: w1, qid: "q", value: { picks: ["A"], other: "" } })).toBe(true);
    expect(after({ type: "reply", key: w1, i: 0, value: { body: "No" } })).toBe(true);
    const typed: Action = { type: "typed", desk: "review", text: "Why?" };
    expect([after(typed), after(typed, { ...typed, sent: true })]).toEqual([true, false]);
    expect([after({ ...typed, desk: "build w1" }), after({ ...typed, desk: "build gone" })]).toEqual([true, false]);
    const broadcast = (text: string): Action => ({ type: "broadcast", is: { text } });
    const out = { by: "p.m1", text: "Away", desks: ["build"] };
    const told = (text: string, why = "") =>
      reducer({ ...s, broadcast: { ...s.broadcast, text, out, sending: true } }, { type: "entry", body: { v: 1, desks: { ...s.desks, named: { "p.m1": why } } }, err: "", now: 0 }).broadcast;
    expect(told("Away")).toMatchObject({ text: "", sent: 1, done: 1, out: null, sending: false });
    expect(told("Away, back Monday")).toMatchObject({ text: "Away, back Monday", sent: 1, done: 0, out: null }); // its box stays open
    expect(told("Away", "No")).toMatchObject({ text: "Away", sent: 0, done: 0, why: "No" });
    expect([after(broadcast("Away")), after(broadcast("Away"), broadcast(" "))]).toEqual([true, false]);
    const busy = (at: number): Action => ({ type: "busy", key: "w1", busy: { at } });
    expect([after(busy(19_000)), after(busy(0))]).toEqual([true, false]);
  });

  it("the words of an answer to a label hold an update until it is read, and an Undo never overwrites newer ones", () => {
    const frame = (x: DeskState, press: unknown) => reducer(x, { type: "entry", body: { v: 1, press }, err: "", now: 0 } as Action);
    const gave = reducer(initialState, { type: "gave", by: "g1", label: "docs", text: "Go", all: true });
    const out = frame(gave, { by: "g1", label: "docs", left: 2, said: { by: "g1", n: 2 } });
    expect([unsent(out), unsent(frame(out, { left: 0, said: { by: "g1", n: 2 } }))]).toEqual([true, false]);
    const undone = { left: 0, said: { by: "g1", back: 2 } };
    expect(frame(out, undone).said).toEqual({ docs: "Go" });
    expect(frame(reducer(out, { type: "said", label: "docs", text: "Wait" }), undone).said).toEqual({ docs: "Wait" });
  });

  it("a question the desk refuses stays, also once its word for it is gone, and a newer one is never overwritten", () => {
    const s = entry(onBuild, shows("build"));
    const ask = (text: string, sent?: boolean): Action => ({ type: "typed", desk: "build w1", text, sent });
    const told = (x: DeskState, at?: number) => {
      const ctx = { ...s.payload!.ctx, ...(at ? { msgs: { "ask:w1": "Nothing sent" }, msgAt: { "ask:w1": at } } : {}) };
      return entry(x, build({ ...s.payload!, ctx } as Payload));
    };
    const left = (x: DeskState) => [askedText(x, "w1"), unsent(x, 20_000)];
    const typed = reducer(s, ask("Why?"));
    const sent = reducer(typed, ask("Why?", true));
    expect(left(told(sent))).toEqual(["", false]);
    expect(left(told(told(sent, 5)))).toEqual(["Why?", true]);
    // the refusal was here before the page knew that the question went out
    expect(left(told(reducer(told(typed, 5), ask("Why?", true))))).toEqual(["Why?", true]);
    // sent again: the old refusal says nothing about this one
    const again = [ask("Why?"), ask("Why?", true)].reduce(reducer, told(sent, 5));
    expect(left(told(told(again, 5)))).toEqual(["", false]);
    expect(left([ask("And CI?"), ask("Why?", true)].reduce(reducer, typed))).toEqual(["And CI?", true]);
  });

  it("an emoji is one character of a text, as the worker counts", () => {
    expect([tooMany("x".repeat(19_999) + "😀"), tooMany("x".repeat(20_000) + "😀")]).toEqual([0, 1]);
  });

  it("each desk keeps what was typed, selected and sent on it, also where two have an item of one name", () => {
    let s = entry(onBuild, shows("build"));
    s = reducer(reducer(s, { type: "select", key: "w2", view: true }), { type: "draft", key: "w2@1", text: "mine" });
    s = reducer(s, { type: "busy", key: "w2", busy: { at: 0 } });
    s = reducer(s, { type: "desk", id: "review" });
    expect([s.drafts, s.cur, s.view, s.busy]).toEqual([{}, RP, "list", {}]);
    s = reducer(s, { type: "draft", key: "w2@1", text: "another desk's w2" });
    // the answer on the first desk fails while the other is shown
    s = reducer(s, { type: "busy", key: "w2", busy: null, desk: "build" });
    s = reducer(s, { type: "msg", key: "w2", text: "Could not send that", desk: "build" });
    expect(s.msgs).toEqual({});
    s = reducer(s, { type: "desk", id: "build" }); // on a phone its list, with the card it had beside it elsewhere
    expect([s.drafts["w2@1"], s.cur, s.view, s.payload?.desk?.id, s.busy, s.msgs]).toEqual(["mine", "w2", "list", "build", {}, { w2: "Could not send that" }]);
  });

  it("a desk there was no room for keeps what it had, and follows once it is there", () => {
    let s = entry(onBuild, shows("build"));
    const f = shows("review") as Frame;
    s = entry(s, { ...f, bodies: { review: f.bodies!.review } });
    expect([s.desk, s.payload?.desk?.id, s.bodies.build]).toEqual(["build", "build", undefined]);
    s = entry(s, { ...f, bodies: { build: f.bodies!.build } });
    expect(Object.keys(s.bodies)).toEqual(["build"]);
    const p = deskPayload();
    p.items = [];
    s = entry(s, build(p));
    expect(s.payload?.items).toEqual([]);
  });

  it("a click leads where the worker says: from a desk that is gone to the overview", () => {
    let s = reducer(initialState, { type: "context", ctx: { link: "gone.w1" } });
    s = reducer(entry(s, shows("build")), { type: "asked", by: "me.1" });
    expect(s.desk).toBe("gone");
    s = entry(s, shows("review", { "other.1": "build" })); // another page's click
    expect(s.desk).toBe("gone");
    s = entry(s, shows("review", { "other.1": "review", "me.1": ALL }));
    expect([s.desk, s.asked]).toEqual([ALL, ""]);
    s = entry(s, shows("review", { "me.1": "review" })); // answered once
    expect(s.desk).toBe(ALL);
    s = reducer(reducer(reducer(s, { type: "desk", id: "review" }), { type: "asked", by: "me.2" }), { type: "desk", id: ALL });
    expect(entry(s, shows("review", { "me.2": "review" })).desk).toBe(ALL); // left meanwhile
  });

  it("the open desk's tab: back from Instructions, then the first that needs you, on a phone the list", () => {
    let s = entry(onBuild, shows("build"));
    s = reducer(reducer(s, { type: "select", key: "w8", view: true }), { type: "page", page: "instructions" });
    s = reducer(s, { type: "home" });
    expect([s.page, s.cur, s.view]).toEqual(["desk", "w8", "card"]);
    s = reducer(s, { type: "home" });
    expect([s.cur, s.view]).toEqual(["w1", "list"]);
  });

  it("a desk turned off shows no payload, and its cards come back when it is on again", () => {
    let s = entry(onBuild, build(deskPayload()));
    s = reducer(s, { type: "select", key: "w2" });
    s = entry(s, build({ v: 1, off: true, id: "build", title: "Build desk", turnOn: true }));
    expect(s.payload).toBeNull();
    expect(s.off?.title).toBe("Build desk");
    s = entry(s, build(deskPayload()));
    expect(s.off).toBeNull();
    expect(selOf(s).key).toBe("w2");
  });

  it("Turn on and Turn off are busy until the desk is that, refuses, or 15 seconds have passed", () => {
    const off = { v: 1, off: true, id: "build", title: "Build desk", turnOn: true };
    const press = (s: DeskState, on: boolean) => reducer(s, { type: "busy", key: "power", busy: { at: 0, state: String(on) } });
    const on = entry(onBuild, build(deskPayload()));
    const rev = (n: number, ctx = {}) => ({ ...deskPayload(), ctx: { ...deskPayload().ctx, rev: n, ...ctx } });
    let s = press(on, false);
    expect(entry(s, build(rev(7))).busy.power).toBeTruthy(); // a push from before the click was handled
    expect(entry(s, build(rev(7, { msgAt: { power: 5 } }))).busy.power).toBeUndefined();
    s = entry(s, build(off));
    expect(s.busy.power).toBeUndefined();
    s = entry(press(s, true), build(off));
    expect(s.busy.power).toBeTruthy();
    expect(entry(s, build({ ...off, msg: "Refused.", msgAt: 5 })).busy.power).toBeUndefined();
    expect(reducer(s, { type: "entry", body: build(off), err: "", now: 15_001 }).busy.power).toBeUndefined();
    expect(entry(s, build(deskPayload())).busy.power).toBeUndefined(); // its revisions start over
  });

  it("Notifications are busy until the desk saves them, refuses, or 15 seconds have passed", () => {
    const press = (s: DeskState, on: boolean) => reducer(s, { type: "busy", key: "notify", busy: { at: 0, state: String(on) } });
    const on = entry(onBuild, build(deskPayload()));
    const rev = (n: number, ctx = {}) => ({ ...deskPayload(), ctx: { ...deskPayload().ctx, rev: n, ...ctx } });
    let s = press(on, true);
    expect(entry(s, build(rev(7))).busy.notify).toBeTruthy(); // a push from before the click was handled
    expect(entry(s, build(rev(7, { msgAt: { notify: 5 } }))).busy.notify).toBeUndefined();
    s = entry(s, build(rev(8, { notify: true })));
    expect(s.busy.notify).toBeUndefined();
    s = entry(press(s, false), build(rev(8, { notify: true })));
    expect(s.busy.notify).toBeTruthy();
    expect(entry(s, build(rev(9, { notify: false, msg: "Refused.", msgAt: { notify: 5 } }))).busy.notify).toBeUndefined();
    expect(reducer(s, { type: "entry", body: build(rev(9, { notify: true })), err: "", now: 15_001 }).busy.notify).toBeUndefined();
    expect(entry(s, build(deskPayload())).busy.notify).toBeUndefined(); // its revisions start over
  });

  it("no entry yet: an error, and the payload stays", () => {
    let s = entry(onBuild, build(deskPayload()));
    s = entry(s, undefined);
    expect(s.err).toBe("none");
    expect(s.payload).not.toBeNull();
  });
});

describe("selection", () => {
  it("opens on the first that needs you, and the home with nothing", () => {
    expect(resolveSel(entries(deskPayload()), "", 0).key).toBe("w1");
    expect(resolveSel(entries(payloadFor("quiet")), "", 0).key).toBe("home");
  });
  it("moves to the next in Needs you when an answer moves the shown one on", () => {
    let s = withPayload(deskPayload());
    s = reducer(s, { type: "select", key: "w2" });
    const p = deskPayload();
    p.items = p.items!.map((x) => (x.key === "w2" ? { ...x, state: "answered" as const, group: "wait" as const } : x));
    p.ctx!.rev = 2;
    s = withPayload(p, s);
    expect(s.cur).toBe("w3");
    expect(s.armed?.key).toBe("w3");
  });
  it("keeps an item picked from In progress wherever it goes", () => {
    let s = withPayload(deskPayload());
    s = reducer(s, { type: "select", key: "w8" });
    const p = deskPayload();
    p.items = p.items!.map((x) => (x.key === "w8" ? { ...x, state: "open" as const, group: "need" as const } : x));
    s = withPayload(p, s);
    expect(s.cur).toBe("w8");
  });
  it("follows a deep link, and Instructions", () => {
    let s = withPayload(deskPayload(), { ...initialState, desk: "build" });
    s = reducer(s, { type: "link", link: "build.w11" });
    expect(s.cur).toBe("w11");
    expect(s.folded.done).toBe(false);
    s = reducer(s, { type: "link", link: "build.instructions" });
    expect(s.page).toBe("instructions");
  });
  it("go first and last jump over the list's open groups", () => {
    const s = withPayload(deskPayload());
    const list = entries(s.payload, s.folded).map((e) => e.key);
    expect(reducer(s, { type: "go", to: "last" }).cur).toBe(list[list.length - 1]);
    const middle = reducer(s, { type: "select", key: list[2] });
    expect(reducer(middle, { type: "go", to: "first" }).cur).toBe(list[0]);
    expect(reducer(middle, { type: "go", to: "last" }).cur).toBe(list[list.length - 1]);
  });
  it("opens Parked when a link names an item there", () => {
    let s = withPayload(parkedPayload(), { ...initialState, desk: "build" });
    s = reducer(s, { type: "link", link: "build.w30" });
    expect(s.cur).toBe("w30");
    expect(s.folded.park).toBe(false);
    expect(s.folded.done).toBe(true);
  });
  it("takes the saved folds from the worker", () => {
    const p = deskPayload();
    p.ctx!.folds = { need: true };
    const s = withPayload(p);
    expect(s.folded).toEqual({ waiting: true, queued: true, done: true, park: true, need: true });
  });
  it("takes the saved layout from the worker, and keeps a change made here until it comes back", () => {
    const p = deskPayload();
    let s = withPayload(structuredClone(p));
    expect(s.layout).toEqual({ width: null });
    p.ctx!.layout = { listWidth: 320 };
    s = withPayload(structuredClone(p), s);
    expect(s.layout).toEqual({ width: 320 });
    s = reducer(s, { type: "layout", width: 400 });
    expect(s.layout).toEqual({ width: 400 });
    // a push from before the save carries the old layout: the change stays
    s = withPayload({ ...structuredClone(p), ctx: { ...p.ctx, rev: 9 } }, s);
    expect(s.layout).toEqual({ width: 400 });
    p.ctx!.layout = { listWidth: 400 };
    s = withPayload(structuredClone(p), s);
    expect(s.layout).toEqual({ width: 400 });
    s = reducer(s, { type: "layout", width: null });
    expect(s.layout.width).toBeNull();
  });
  it("bounds the list's width: at least LIST_MIN, at most half the frame and LIST_MAX", () => {
    expect(clampWidth(100, 1440)).toBe(LIST_MIN);
    expect(clampWidth(500.4, 1440)).toBe(500);
    expect(clampWidth(900, 1440)).toBe(720);
    expect(clampWidth(2000, 4000)).toBe(LIST_MAX);
    expect(listMax(300)).toBe(LIST_MIN);
  });
});

describe("fullOf", () => {
  it("uses a cached full item only while its summary has not changed", () => {
    let s = withPayload(deskPayload("w2"));
    expect(fullOf(s, "w2")?.card?.body).toContain("three steps");
    s = withPayload(deskPayload("w1", 2), s);
    expect(fullOf(s, "w2")?.card?.body).toContain("three steps");
    const p = deskPayload("w1", 3);
    p.items = p.items!.map((x) => (x.key === "w2" ? { ...x, updatedAt: "2026-12-10T14:30:00Z" } : x));
    s = withPayload(p, s);
    expect(fullOf(s, "w2")).toBeNull();
  });
  it("a new line in the item's updates makes the cached item stale", () => {
    let s = withPayload(deskPayload("w8"));
    s = withPayload(deskPayload("w1", 2), s);
    expect(fullOf(s, "w8")?.feed).toHaveLength(4);
    const p = deskPayload("w1", 3);
    p.items = p.items!.map((x) => (x.key === "w8" ? { ...x, lastFeed: "2026-12-10T14:30:00Z" } : x));
    expect(fullOf(withPayload(p, s), "w8")).toBeNull();
  });
  it("never keeps a card cut to fit", () => {
    let s = withPayload(deskPayload("w7"));
    s = withPayload(deskPayload("w1", 2), s);
    expect(fullOf(s, "w7")).toBeNull();
  });
  it("clears a click's busy mark on a refusal or a move", () => {
    let s = withPayload(deskPayload("w2"));
    s = reducer(s, { type: "busy", key: "w2", busy: { at: 0, state: "open", updatedAt: FULL.w2.updatedAt, action: "Approve plan" } });
    const p = deskPayload("w2", 2);
    p.ctx!.msgs = { w2: "The card changed since you read it." };
    p.ctx!.msgAt = { w2: 1 };
    s = withPayload(p, s);
    expect(s.busy.w2).toBeUndefined();
  });
});

describe("an answer's params", () => {
  const forms = (key: string, n: number, a: Record<string, FormAnswer>) => ({ [`${key}@${n}`]: a });
  it("a form: every question answered, picks in the card's order, Other's text", () => {
    const f = forms("w1", 2, {
      q1: { picks: ["Push now"], other: "" },
      q2: { picks: [], other: "  me  ", otherOn: true },
      q3: { picks: ["e2e", "lint"], other: "" },
    });
    expect(answerParams(FULL.w1, f, "")).toEqual({
      params: { key: "w1", card: 2, answers: { q1: { picks: ["Push now"] }, q2: { picks: [], other: "me" }, q3: { picks: ["lint", "e2e"] } } },
    });
  });
  it("a form with a question left: refused, unless a reply was written; then the answered ones go along", () => {
    const f = forms("w1", 2, { q1: { picks: ["Not yet"], other: "" } });
    expect(answerParams(FULL.w1, f, "")).toEqual({ msg: "Answer every question first (Who and Checks), or write a reply." });
    expect(answerParams(FULL.w1, f, " Wait for the demo. ")).toEqual({
      params: { key: "w1", card: 2, answers: { q1: { picks: ["Not yet"] } }, text: "Wait for the demo." },
    });
    expect(answerParams(FULL.w1, {}, "Later")).toEqual({ params: { key: "w1", card: 2, text: "Later" } });
  });
  it("buttons: the clicked one, with the reply when there is one", () => {
    expect(answerParams(FULL.w2, {}, "", "Approve plan")).toEqual({ params: { key: "w2", card: 1, button: "Approve plan" } });
    expect(answerParams(FULL.w2, {}, "Split step 2", "Send back")).toEqual({ params: { key: "w2", card: 1, button: "Send back", text: "Split step 2" } });
    expect(answerParams(FULL.w2, {}, " ")).toEqual({ msg: "Pick one of the card's buttons." });
    expect(answerParams(FULL.w2, {}, "x", "Not on it")).toEqual({ msg: "Pick one of the card's buttons." });
  });
  it("buttons: the reply alone, with the drafted replies changed so far", () => {
    expect(answerParams(FULL.w2, {}, " Do step 3 first. ")).toEqual({ params: { key: "w2", card: 1, text: "Do step 3 first." } });
    expect(answerParams(FULL.w20, {}, "Redo 3", undefined, { "w20@4": { 3: { skip: true } } })).toEqual({
      params: { key: "w20", card: 4, text: "Redo 3", replies: [{ i: 3, skip: true }] },
    });
  });
  it("neither: the reply, which it needs", () => {
    expect(answerParams(FULL.w3, {}, "  ")).toEqual({ msg: "Write your reply first." });
    expect(answerParams(FULL.w3, {}, "Looks right")).toEqual({ params: { key: "w3", card: 3, text: "Looks right" } });
  });
  it("a card cut to fit sends nothing", () => {
    expect(answerParams(FULL.w7, {}, "x")).toEqual({ msg: CUT_MSG });
  });
  it("the recommended button first", () => {
    expect(buttonsOf(FULL.w2).map((b) => b.label)).toEqual(["Approve plan", "Send back", "Drop"]);
  });
  it("a reply and answers are kept per card", () => {
    expect(draftKey(FULL.w1)).toBe("w1@2");
    expect(draftKey({ ...FULL.w1, card: { n: 3 } })).toBe("w1@3");
  });
  it("one answer for a single question, any for a multi one; an Other with no words is no answer", () => {
    const none: FormAnswer = { picks: [], other: "" };
    expect(choose(choose(none, false, "a", true), false, "b", true).picks).toEqual(["b"]);
    expect(choose(choose(none, true, "a", true), true, "b", true).picks).toEqual(["a", "b"]);
    expect(choose({ picks: ["a"], other: "" }, false, null, true)).toEqual({ picks: [], other: "", otherOn: true });
    expect(unanswered(FULL.w1, forms("w1", 2, { q1: { picks: [], other: " ", otherOn: true } })).map((q) => q.header)).toEqual(["Push", "Who", "Checks"]);
  });
});

describe("words", () => {
  it("says what the desk is doing", () => {
    expect(deskStatus(null).label).toBe("Connecting");
    expect(deskStatus(payloadFor("warnings")).label).toBe("Stopped");
    expect(deskStatus(payloadFor("paused")).label).toBe("Paused");
    expect(deskStatus(payloadFor("thinking")).label).toBe("Orchestrator thinking");
  });
  it("cuts a long body at a line", () => {
    const [shown, rest] = cutAtLine("a\nbbbb\ncc", 7);
    expect(shown).toBe("a\nbbbb");
    expect(rest).toBe("cc");
    expect(cutAtLine("short", 600)).toEqual(["short", ""]);
  });
});

describe("media", () => {
  it("names an item by its file name, else its link, else its kind", () => {
    expect(mediaName({ kind: "file", name: "trace.json" })).toBe("trace.json");
    expect(mediaName({ kind: "video", link: "https://x.test/a/rec%20one.webm?x=1" })).toBe("rec one.webm");
    expect(mediaName({ kind: "image" })).toBe("Image");
  });
});

describe("fixtures", () => {
  it("cut summaries: the card's number only, no feed or history", () => {
    const s = summary(FULL.w8);
    expect(s.card).toBeUndefined();
    expect(s.lastFeed).toBe("2026-12-10T13:55:00Z");
    expect(summary(FULL.w1).card).toEqual({ n: 2 });
    expect(s).not.toHaveProperty("history");
    expect(s).not.toHaveProperty("feed");
  });
});

describe("a review round's replies on one card", () => {
  const card: Item = {
    key: "w9",
    repo: "acme/widgets",
    state: "open",
    card: {
      n: 3,
      body: "Three replies.",
      buttons: [{ label: "Post all", rec: true }, { label: "Hold" }],
      replies: [
        { i: 1, pr: 12, inReplyTo: 555, path: "src/a.py", line: 10, body: "Fixed in abc." },
        { i: 2, pr: 12, commentUrl: "https://github.com/acme/widgets/pull/12#issuecomment-9", body: "Done." },
        { i: 3, pr: 12, body: "Rebased." },
      ],
    },
  };
  const edit = (s: DeskState, i: number, value: { body?: string; skip?: boolean } | null) =>
    reducer(s, { type: "reply", key: draftKey(card), i, value });

  it("sends only the replies changed or skipped with the button", () => {
    let s = edit(BUILD, 1, { body: "Fixed in abc." }); // typed back to the draft: not a change
    s = edit(s, 2, { body: "  Done, thanks.  " });
    s = edit(s, 3, { skip: true });
    expect(answerParams(card, {}, "", "Post all", s.edits)).toEqual({
      params: { key: "w9", card: 3, button: "Post all", replies: [{ i: 2, body: "Done, thanks." }, { i: 3, skip: true }] },
    });
    s = edit(s, 3, null);
    expect(answerParams(card, {}, "", "Post all", s.edits)).toEqual({
      params: { key: "w9", card: 3, button: "Post all", replies: [{ i: 2, body: "Done, thanks." }] },
    });
    expect(answerParams(card, {}, "", "Post all")).toEqual({ params: { key: "w9", card: 3, button: "Post all" } });
  });

  it("sends the answers and the reply edits together when the card asks questions", () => {
    const asked: Item = { ...card, card: { ...card.card!, buttons: undefined, questions: [{ id: "q1", header: "Verdict", text: "Which?", options: [{ label: "Post" }, { label: "Hold" }] }] } };
    const forms = { [draftKey(asked)]: { q1: { picks: ["Post"], other: "", otherOn: false } } };
    expect(answerParams(asked, forms, "", undefined, edit(BUILD, 3, { skip: true }).edits)).toEqual({
      params: { key: "w9", card: 3, answers: { q1: { picks: ["Post"] } }, replies: [{ i: 3, skip: true }] },
    });
  });

  it("refuses a reply left empty unless it is skipped", () => {
    const s = edit(BUILD, 2, { body: "  " });
    expect(answerParams(card, {}, "", "Post all", s.edits)).toEqual({ msg: "Reply 2 is empty: write it, or skip it." });
    expect("params" in answerParams(card, {}, "", "Post all", edit(s, 2, { body: " ", skip: true }).edits)).toBe(true);
  });

  it("says where each reply goes and links what it answers", () => {
    const [a, b, c] = card.card!.replies!;
    expect(replyWhere(a)).toBe("PR #12 · review thread · src/a.py:10");
    expect(replyWhere(c)).toBe("PR #12 · comment on the PR");
    expect(replyLink(card, a)).toBe("https://github.com/acme/widgets/pull/12#discussion_r555");
    expect(replyLink(card, b)).toBe("https://github.com/acme/widgets/pull/12#issuecomment-9");
    expect(replyLink(card, c)).toBe("");
  });

  it("names a drafted review's parts, its review text as part 0", () => {
    const parts: CardReply[] = [
      { i: 0, kind: "review", pr: 12, body: "Add a test." },
      { i: 1, kind: "inline", pr: 12, path: "src/a.py", line: 10, body: "Why?" },
      { i: 2, kind: "inline", pr: 12, path: "README.md", body: "Say so." },
    ];
    const it: Item = { ...card, card: { ...card.card!, replies: parts } };
    expect(parts.map((r) => [replyName(r), replyWhere(r)])).toEqual([
      ["Review text", ""],
      ["Comment 1", "src/a.py:10"],
      ["Comment 2", "README.md"],
    ]);
    expect(answerParams(it, {}, "", "Hold", edit(BUILD, 0, { body: " " }).edits)).toEqual({ msg: "Review text is empty: write it, or skip it." });
    expect(answerParams(it, {}, "", "Hold", edit(BUILD, 0, { skip: true }).edits)).toEqual({
      params: { key: "w9", card: 3, button: "Hold", replies: [{ i: 0, skip: true }] },
    });
  });

  it("keeps edits per card: a new card starts from its drafts", () => {
    const s = edit(BUILD, 2, { body: "x" });
    const next = { ...card, card: { ...card.card!, n: 4 } };
    expect(answerParams(next, {}, "", "Post all", s.edits)).toEqual({ params: { key: "w9", card: 4, button: "Post all" } });
  });
});

describe("the PR's line from the desk's watch", () => {
  it("stands out only while a changes request or failing CI is still ours to answer", () => {
    const asked = { by: "robin", state: "CHANGES_REQUESTED" };
    const open = (w: object) => watchAttention({ pr: 12, state: "open", todo: "", changes: 1, ...w });
    expect(watchAttention(undefined)).toBe(false);
    expect(open({})).toBe(true);
    expect(open({ moves: [{ ...asked, headMoved: false, youPosted: false }] })).toBe(true);
    expect(open({ moves: [{ ...asked, headMoved: true, youPosted: false }] })).toBe(false);
    expect(open({ moves: [{ ...asked, headMoved: false, youPosted: true }] })).toBe(false);
    expect(open({ moves: [{ ...asked, you: true, headMoved: false, youPosted: false }] })).toBe(false);
    expect(open({ ci: "success", conflict: true, moves: [] })).toBe(true);
    expect(open({ ci: "failure", moves: [{ ...asked, headMoved: true }] })).toBe(true);
  });
});

describe("Manage desks", () => {
  const list = { rows: [{ id: "build", title: "Build desk" }], from: 0, total: 1, cards: 0, need: 0 };
  const entry = (s: DeskState, desks: unknown, body: object, acks = {}, now = 1000) =>
    reducer(s, { type: "entry", body: { v: 1, desks, acks, viewed: [MANAGE], bodies: body }, err: "", now });
  const page = (more = {}) => ({ [MANAGE]: { v: 1, manage: true, starters: [], ...more } });

  it("shows when there is no desk, and gives way to the one that was added", () => {
    let s = entry(initialState, { rows: [], from: 0, total: 0, cards: 0, need: 0 }, page());
    expect([s.desk, !!s.manage, s.payload]).toEqual([MANAGE, true, null]);
    s = reducer(s, { type: "busy", key: MANAGE, busy: { at: 1000, action: "desk.add" } });
    s = reducer(s, { type: "asked", by: "me.2" });
    s = entry(s, list, page(), { "me.1": MANAGE });
    expect(s.busy[MANAGE]).toBeTruthy(); // not answered yet
    s = entry(s, list, { build: { v: 1, desk: { id: "build" }, items: [], ctx: { rev: 1 } } }, { "me.2": "build" });
    expect([s.desk, s.manage, !!s.payload, s.busy[MANAGE]]).toEqual(["build", null, true, undefined]);
  });

  it("a refusal ends the wait, and an old one does not", () => {
    let s = entry(reducer(initialState, { type: "desk", id: MANAGE }), list, page({ msg: "Refused", msgAt: 1 }));
    s = reducer(s, { type: "busy", key: MANAGE, busy: { at: 1000, action: "desk.remove" } });
    s = reducer(s, { type: "asked", by: "me.1" });
    s = entry(s, list, page({ msg: "Refused", msgAt: 1 }));
    expect(s.busy[MANAGE]).toBeTruthy();
    expect(entry(s, list, page({ msg: "Refused", msgAt: 2 })).busy[MANAGE]).toBeUndefined();
    expect(entry(s, list, page({ msg: "Refused", msgAt: 1 }), {}, 20_000).busy[MANAGE]).toBeUndefined();
  });
});

describe("what waits, over every desk", () => {
  const bodies = () => ({ build: deskPayload(), review: reviewPayload() });
  const entry = (s: DeskState, b: Record<string, Payload>, now = 5000) =>
    reducer(s, { type: "entry", body: pageEntries(uiBody(b), PLUGIN).desks, err: "", now });
  const answered = (b: ReturnType<typeof bodies>, desk: "build" | "review", ...keys: string[]) => {
    for (const it of b[desk].items!) if (keys.includes(it.key)) Object.assign(it, { state: "answered", group: "wait" });
    b[desk].ctx!.rev! += keys.length;
    return b;
  };
  const press = (s: DeskState, key: string, action = "Approve") => reducer(s, { type: "busy", key, busy: { state: "open", at: 4000, action } });
  const openOnes = (b: Payload) => b.items!.filter((x) => x.state === "open").map((x) => x.key);

  it("an answer taken opens the card after it, from whichever desk, with its buttons held a moment", () => {
    const build = openOnes(deskPayload());
    const review = openOnes(reviewPayload());
    let s = entry(initialState, bodies());
    s = press(reducer(s, { type: "card", desk: "build", key: build[0], fromAll: true }), build[0]);
    s = entry(s, answered(bodies(), "build", build[0]));
    expect([s.desk, s.cur, s.view, s.fromAll, s.armed]).toEqual(["build", build[1], "card", true, { key: build[1], at: 5000, ms: 400 }]);
    // the last of the Build desk's: on to the Review desk's first
    const rest = answered(bodies(), "build", ...build.slice(0, -1));
    const last = build.at(-1)!;
    s = press(reducer(entry(initialState, rest), { type: "card", desk: "build", key: last }), last);
    s = entry(s, answered(bodies(), "build", ...build));
    expect([s.desk, selOf(s).key, s.view]).toEqual(["review", review[0], "card"]);
    // and the very last one leads back to All
    const none = answered(answered(bodies(), "build", ...build), "review", ...review.slice(1));
    s = press(reducer(entry(initialState, none), { type: "card", desk: "review", key: review[0] }), review[0]);
    expect(entry(s, answered(answered(bodies(), "build", ...build), "review", ...review)).desk).toBe(ALL);
  });

  const hold = (b: ReturnType<typeof bodies>, ms: number, ...keys: string[]) => {
    for (const it of b.build.items!) if (keys.includes(it.key)) Object.assign(it, { holdMs: ms });
    return b;
  };

  it("a held answer opens the next card at once, on a desk's own page the next row; Undo is offered there until the hold ends", () => {
    const [, b, c] = openOnes(deskPayload());
    // the Review desk's have waited longer than the Build desk's others: they come first on All only
    const frame = (bs: ReturnType<typeof bodies>) => {
      const body = pageEntries(uiBody(bs), PLUGIN).desks as Frame;
      const rank = (x: { desk: string; key: string }) => (x.desk === "review" ? 1 : x.key === b ? 0 : 2);
      return { type: "entry" as const, body: { ...body, waiting: [...body.waiting!].sort((x, y) => rank(x) - rank(y)) }, err: "", now: 5000 };
    };
    const later = (...k: string[]) => hold(answered(bodies(), "build", ...k), 2000, ...k);
    const open = (fromAll: boolean, key: string) => press(reducer(reducer(initialState, frame(bodies())), { type: "card", desk: "build", key, fromAll }), key);
    let s = reducer(open(false, b), frame(later(b)));
    expect([s.desk, s.cur, s.armed]).toEqual(["build", c, { key: c, at: 5000, ms: 400 }]);
    expect(reducer(open(true, b), frame(later(b)))).toMatchObject({ desk: "review", cur: openOnes(reviewPayload())[0] });

    // a second answer: each has its own time, the newest first, and on its own card neither is offered twice
    s = press(s, c, "Drop");
    expect(undoable(s, 5500)).toEqual([]); // u would be meant for the one on its way
    s = entry(s, hold(later(b, c), 1000, b), 6000);
    expect(undoable(s, 6500).map((x) => x.key)).toEqual([c, b]);
    expect(undoable(s, 7000).map((x) => x.key)).toEqual([c]);
    expect(undoable(reducer(s, { type: "select", key: c }), 6500).map((x) => x.key)).toEqual([b]);
    expect(undoable(s, 8000)).toEqual([]);
    // taken back
    expect(undoable(entry(s, later(b), 6600), 6700).map((x) => x.key)).toEqual([b]);
  });

  it("two answers in one push skip no row, and one that lands once another desk's card is open has its Undo there", () => {
    const [a, b, c] = openOnes(deskPayload());
    const later = (...k: string[]) => hold(answered(bodies(), "build", ...k), 2000, ...k);
    const first = press(reducer(entry(initialState, bodies()), { type: "card", desk: "build", key: a }), a);
    expect(entry(press(reducer(first, { type: "select", key: b }), b), later(a, b)).cur).toBe(c);
    const away = entry(reducer(first, { type: "card", desk: "review", key: openOnes(reviewPayload())[0] }), later(a));
    expect(undoable(away, 5500)).toMatchObject([{ desk: "build", key: a }]);
  });

  /** With every other card answered. */
  const lastOne = () => {
    const all = openOnes(deskPayload());
    const [last, ...others] = all;
    const rest = (...k: string[]) => answered(answered(bodies(), "build", ...others, ...k), "review", ...openOnes(reviewPayload()));
    const s = press(reducer(entry(initialState, rest()), { type: "card", desk: "build", key: last }), last);
    return { last, others, rest, s: entry(s, hold(rest(last), 2000, last)) };
  };

  it("after the last card the overview opens at once, with its Undo until the hold ends, and takes no second press", () => {
    const { last, others, rest, s } = lastOne();
    expect([s.desk, selOf(s).key, s.armed]).toEqual([ALL, HOME, { key: HOME, at: 5000, ms: 400 }]);
    expect(undoable(s, 5500)).toMatchObject([{ desk: "build", key: last, what: `You answered #${FULL[last].num}: Approve` }]);
    expect(undoable(s, 7000)).toEqual([]);
    // a later push, its hold shorter by then, keeps the end the first one gave, also after that end
    expect(entry(s, hold(rest(last), 1500, last), 6000).holds[`build ${last}`].end).toBe(7000);
    expect(entry(s, hold(rest(last), 1500, last), 7100).holds[`build ${last}`].end).toBe(7000);
    // a card that comes meanwhile opens on a wide frame, and has the Undo over it
    const came = hold(rest(last), 1500, last);
    Object.assign(came.build.items!.find((x) => x.key === others[0])!, { state: "open", group: "need" });
    const wide = entry({ ...s, wide: true }, came, 5500);
    expect([wide.cur, undoable(wide, 5600).map((x) => x.key)]).toEqual([others[0], [last]]);
    // and on its desk's tab it is the open one, as on any desk
    expect(selOf(reducer(entry(s, came, 5500), { type: "desk", id: "build" })).key).toBe(others[0]);
  });

  it("one desk: after the last card its list, with the Undo", () => {
    const [last, ...others] = openOnes(deskPayload());
    const only = (...k: string[]) => ({ build: answered(bodies(), "build", ...others, ...k).build });
    const s = press(reducer(entry(initialState, only()), { type: "card", desk: "build", key: last }), last);
    const b = only(last);
    Object.assign(b.build.items!.find((x) => x.key === last)!, { holdMs: 2000 });
    const x = entry(s, b);
    expect([x.desk, selOf(x).key, x.view, undoable(x, 5500).map((u) => u.key)]).toEqual(["build", HOME, "list", [last]]);
  });

  it("the words of the last answer still count as unsent on the overview", () => {
    const { last, rest } = lastOne();
    const s = reducer(reducer(entry(initialState, rest()), { type: "card", desk: "build", key: last }), { type: "draft", key: draftKey(FULL[last]), text: "After lunch" });
    expect(unsent(entry(press(s, last), hold(rest(last), 2000, last)), 60_000)).toBe(true);
  });

  it("a hold counts from when its desk's body came, also one no page showed, and anew for another answer", () => {
    const [a] = openOnes(reviewPayload());
    const sent = (at: string) => {
      const b = answered(bodies(), "review", a);
      Object.assign(b.review.items!.find((x) => x.key === a)!, { holdMs: 2000, updatedAt: at });
      return b;
    };
    let s = entry(reducer(entry(initialState, bodies()), { type: "desk", id: "build" }), sent("one"));
    s = reducer(s, { type: "card", desk: "review", key: a });
    expect(s.holds[`review ${a}`]).toEqual({ at: "one", end: 7000 });
    expect(entry(s, sent("two"), 6000).holds[`review ${a}`]).toEqual({ at: "two", end: 8000 });
    expect(entry(s, bodies(), 6000).holds).toEqual({});
  });

  it("Undo from the overview opens the card, and a refusal shows on it", () => {
    const { last, rest, s: was } = lastOne();
    let s = reducer(was, { type: "card", desk: "build", key: last, fromAll: true });
    s = reducer(s, { type: "busy", key: last, busy: { state: "answered", at: 6900, action: "undo" } });
    s = reducer(reducer(s, { type: "busy", key: last, busy: null }), { type: "msg", key: last, text: "Could not send that" });
    s = entry(s, rest(last), 7200);
    expect([s.desk, selOf(s).key, s.msgs[last]]).toEqual(["build", last, "Could not send that"]);
  });

  it("an answer refused, an Undo, and a card left meanwhile move nothing", () => {
    const [a, b] = openOnes(deskPayload());
    const s = reducer(entry(initialState, bodies()), { type: "card", desk: "build", key: a });
    expect(entry(press(s, a), bodies())).toMatchObject({ cur: a });
    const [last, ...others] = openOnes(deskPayload()).reverse();
    const undone = press(reducer(entry(initialState, answered(bodies(), "build", ...others)), { type: "card", desk: "build", key: last }), last, "undo");
    expect(entry(undone, answered(bodies(), "build", last, ...others)).desk).toBe("build");
    const left = reducer(press(s, a), { type: "select", key: b });
    expect(entry(left, answered(bodies(), "build", a))).toMatchObject({ cur: b });
  });

  it("with one desk the next is in that desk's order, and after the last its own home", () => {
    const keys = openOnes(deskPayload());
    const one = (...k: string[]) => ({ build: answered(bodies(), "build", ...k).build });
    let s = press(reducer(entry(initialState, one()), { type: "select", key: keys[1], view: true }), keys[1]);
    s = entry(s, one(keys[1]));
    expect([s.cur, s.view]).toEqual([keys[2], "card"]);
    s = press(reducer(entry(initialState, one(...keys.slice(1))), { type: "select", key: keys[0] }), keys[0]);
    expect(entry(s, one(...keys))).toMatchObject({ desk: "build", cur: HOME, view: "list" });
  });

  it("previous and next go over every desk; Back goes to All or to the desk's cards", () => {
    let s = entry(initialState, bodies());
    const q = queueOf(s);
    s = reducer(s, { type: "card", ...q[0], fromAll: true });
    expect(reducer(s, { type: "step", by: -1 })).toBe(s);
    for (const at of q.slice(1)) {
      s = reducer(s, { type: "step", by: 1 });
      expect([s.desk, selOf(s).key]).toEqual([at.desk, at.key]);
    }
    expect(q.at(-1)!.desk).toBe("review");
    expect(reducer(s, { type: "step", by: 1 })).toBe(s);
    expect(reducer(s, { type: "back" }).desk).toBe(ALL);
    expect(reducer(reducer(s, { type: "home" }), { type: "back" }).desk).toBe("review"); // its tab leads to its cards
    expect(reducer(reducer(initialState, { type: "link", link: "build.w1" }), { type: "back" })).toMatchObject({ desk: "build", view: "list" });
  });
});

describe("a card opened from All on a wide frame", () => {
  const bodies = () => ({ build: deskPayload(), review: reviewPayload() });
  const frame = (b: Record<string, Payload>, on?: string[]) => pageEntries(uiBody(b, on), PLUGIN).desks as Frame;
  const entry = (s: DeskState, f: Frame) => reducer(s, { type: "entry", body: f, err: "", now: 5000 });
  const all = entry({ ...initialState, wide: true }, frame(bodies()));
  const q = queueOf(all);
  const pick = (c: { desk: string; key: string }, s = all) => reducer(s, { type: "card", desk: c.desk, key: c.key, fromAll: true });

  it("the longest waiting opens by itself, with All's tab, as the desk's own card; its desk's tab and a link leave", () => {
    const s = all;
    expect([inAll(s), s.desk, selOf(s).key, tabsOf(s).selected, headerTabs(s).selected]).toEqual([true, q[0].desk, q[0].key, ALL, ALL]);
    expect(s.armed?.key).toBe(q[0].key); // nobody pressed for it: its buttons wait a moment
    expect(selOf(reducer(pick(q[2]), { type: "link", link: null })).key).toBe(q[0].key); // Back, or aoe's Desks row
    for (const a of [{ type: "home" }, { type: "link", link: "review.acme~widgets~m19" }, { type: "select", key: "w2", view: true }] as const)
      expect(inAll(reducer(s, a))).toBe(false);
    // the frame gets narrow, as with aoe's split view beside it, and wide again
    const narrow = reducer(s, { type: "wide", wide: false });
    expect([inAll(narrow), tabsOf(narrow).selected, selOf(narrow).key]).toEqual([false, q[0].desk, q[0].key]);
    expect(inAll(reducer(narrow, { type: "wide", wide: true }))).toBe(true);
    const one = entry({ ...initialState, wide: true }, frame({ build: deskPayload() }));
    expect(inAll(pick(q[0], one))).toBe(false); // one desk: no All to stay on
  });

  it("a card that comes opens in place of the work, but not of a question being written", () => {
    const b = bodies();
    b.review.items = b.review.items!.filter((x) => x.state !== "open");
    b.build.items = b.build.items!.filter((x) => x.state !== "open");
    const calm = entry({ ...initialState, wide: true }, frame(b));
    expect(calm.desk).toBe(ALL);
    expect(inAll(entry(calm, frame(bodies())))).toBe(true);
    const asking = entry(reducer(calm, { type: "asking", at: { desk: "build", at: "list" } }), frame(bodies()));
    expect([asking.desk, asking.waiting.length]).toEqual([ALL, q.length]);
    expect(reducer(asking, { type: "go", to: "next" }).desk).toBe(ALL); // nor by a key
    expect(selOf(reducer(asking, { type: "asking", at: null })).key).toBe(q[0].key);
    expect(inAll(entry(asking, frame(bodies(), ["review"])))).toBe(true); // that desk was turned off: its box is gone
    expect(entry({ ...calm, wide: false }, frame(bodies())).desk).toBe(ALL);
  });

  it("the arrow keys go through what waits on every desk", () => {
    const go = (s: DeskState, to: "prev" | "next" | "first" | "last") => reducer(s, { type: "go", to });
    expect(go(all, "prev")).toBe(all);
    let s = all;
    for (const c of q.slice(1)) {
      s = go(s, "next");
      expect([inAll(s), s.desk, selOf(s).key]).toEqual([true, c.desk, c.key]);
    }
    expect(new Set(q.map((c) => c.desk)).size).toBe(2);
    expect(go(s, "next")).toBe(s);
    expect(selOf(go(s, "prev")).key).toBe(q.at(-2)!.key);
    const first = go(all, "first");
    expect([first.desk, selOf(first).key]).toEqual([q[0].desk, q[0].key]);
    const last = go(all, "last");
    expect([last.desk, selOf(last).key]).toEqual([q.at(-1)!.desk, q.at(-1)!.key]);
    expect(go(entry(initialState, frame(bodies())), "next").desk).toBe(ALL); // a narrow frame's overview has no keys
  });

  it("a card its desk came without is passed over", () => {
    const f = frame(bodies());
    (f.bodies![q[0].desk] as Payload).items = [];
    expect(selOf(entry({ ...initialState, wide: true }, f)).key).toBe(q.find((c) => c.desk !== q[0].desk)!.key);
  });

  it("read-only, a desk the worker had no room for is passed over", () => {
    const f = frame(bodies());
    delete f.bodies!.build;
    const ro = entry({ ...initialState, wide: true, ctx: { ...initialState.ctx, readOnly: true } }, f);
    expect(ro.desk).toBe("review");
    expect(reducer(ro, { type: "go", to: "next" }).desk).toBe("review");
  });

  it("a card taken back, or whose desk was turned off, makes way for the longest waiting", () => {
    const b = bodies();
    const s = pick({ desk: "review", key: RM }, entry(all, frame(b)));
    b.review.items = b.review.items!.filter((x) => x.state !== "open");
    b.review.ctx!.rev! += 1;
    expect(entry(s, frame(b))).toMatchObject({ desk: "build", cur: q.find((c) => c.desk === "build")!.key });
    expect(entry(pick(q.find((c) => c.desk === "build")!), frame(bodies(), ["review"]))).toMatchObject({ desk: "review", cur: q.find((c) => c.desk === "review")!.key });
    expect(entry({ ...s, wide: false }, frame(b)).desk).toBe("review"); // a phone goes to the desk's cards, as before
  });

  it("the lines in progress are the last the worker sent", () => {
    const progress = { build: { rows: [{ key: "w8", title: "Plugin config format", live: true }] } };
    const s = entry(all, { ...frame(bodies()), progress });
    expect([s.progress, entry(s, frame(bodies())).progress]).toEqual([progress, {}]);
  });
});

describe("the line for when nothing waits", () => {
  const frame = (need: number) => ({ v: 1, desks: { rows: [{ id: "a", title: "A" }, { id: "b", title: "B" }], from: 0, total: 2, cards: need, need } });
  const entry = (s: DeskState, need: number) => reducer(s, { type: "entry", body: frame(need), err: "", now: 1000 });
  it("changes once each time nothing waits any more, not with every reading", () => {
    const seen: number[] = [];
    let s: DeskState = { ...initialState, quiet: 7 };
    for (const need of [2, 0, 0, 0, 1, 1, 0, 0]) seen.push((s = entry(s, need)).quiet);
    expect(seen).toEqual([7, 8, 8, 8, 8, 8, 9, 9]);
    expect(entry(initialState, 0).quiet).toBe(1);
    // neither going to a desk and back nor a failed read does
    s = reducer(reducer(reducer(s, { type: "desk", id: "a" }), { type: "error", err: "x" }), { type: "desk", id: ALL });
    expect(entry(s, 0).quiet).toBe(9);
  });
});

describe("the page's tabs", () => {
  const list = (rows: DeskRow[], more = {}) => ({ rows, from: 0, total: rows.length, cards: 3, need: 4, ...more });
  const on = (desk: string, desks: DeskList): DeskState => ({ ...initialState, desk, desks });
  const two: DeskRow[] = [{ id: "build", title: "Build desk", icon: "hammer", need: 3 }, { id: "docs", title: "Docs desk", state: "stopped" }];

  it("All with what waits, and a desk each with its count and mark; Manage desks is part of All", () => {
    const paused: DeskRow = { id: "x", title: "Review desk", state: "paused", need: 3 };
    expect(tabsOf(on("docs", list([...two, paused]))).tabs[3].label).toBe("Review desk, 3 need you, Paused");
    expect(headerTabs(on("docs", list(two)))).toEqual({
      selected: "docs",
      tabs: [
        { id: "all", title: "All", icon: "layout-grid", count: 4, label: "All desks, 4 need you" },
        { id: "build", title: "Build desk", icon: "hammer", count: 3, movable: true, label: "Build desk, 3 need you" },
        { id: "docs", title: "Docs desk", icon: undefined, count: 0, movable: true, mark: { icon: "octagon-alert", tone: "warning" }, label: "Docs desk, Stopped" },
      ],
    });
    expect(headerTabs(on(MANAGE, list(two))).selected).toBe(ALL);
  });

  it("a swipe goes from All through the desks in the header's order, and stops at both ends", () => {
    const beside = (desk: string) => ([-1, 1] as const).map((by) => besideDesk(on(desk, list(two)), by));
    expect([ALL, "build", "docs", "gone"].map(beside)).toEqual([[undefined, "build"], [ALL, "docs"], ["build", undefined], [undefined, undefined]]);
  });

  it("a move that fails goes back without the worker, another one stays, and its message is on every desk", () => {
    const rows = ["a", "b", "c"].map((id) => ({ id, title: id }));
    const order = (s: DeskState) => s.desks!.rows!.map((r) => r.id).join("");
    const move = (id: string, to: string, after: boolean): Action => ({ type: "move", move: { id, to, after, by: `${id}${to}` } });
    const sent = { type: "entry", body: { v: 1, desks: list(rows) }, err: "", now: 0 } as Action;
    const both = [sent, move("c", "a", false), move("a", "b", true)].reduce(reducer, { ...initialState, desk: ALL });
    expect([order(both), order(reducer(both, sent))]).toEqual(["cba", "cba"]);
    const failed = reducer(both, { type: "moved", by: "ca", why: "No." });
    expect([order(failed), failed.unmoved]).toEqual(["bac", "No."]);
    expect(reducer(failed, { type: "desk", id: "b" }).unmoved).toBe("No.");
    // the worker has it already, and says so later
    const had = { type: "entry", body: { v: 1, desks: list([rows[1], rows[0], rows[2]]) }, err: "", now: 0 } as Action;
    expect(order(reducer(failed, had))).toBe("bac");
  });

  it("one desk is a heading, and none leaves aoe's title", () => {
    expect(tabsOf(on("build", list(two.slice(0, 1))))).toEqual({ tabs: [{ id: "build", title: "Build desk", icon: "hammer" }], selected: "build" });
    expect(tabsOf(on(MANAGE, list(two.slice(0, 1)))).tabs.map((t) => t.title)).toEqual(["Manage desks"]);
    expect(headerTabs(on(MANAGE, list([])))).toEqual({ tabs: [], selected: null });
  });

  it("stays within aoe's 50 tabs and 80 characters, the open desk always among them", () => {
    const rows = Array.from({ length: 60 }, (_, i) => ({ id: `d${i}`, title: "x".repeat(i ? 10 : 90) }));
    const { tabs } = headerTabs(on("d55", list(rows)));
    expect([tabs.length, tabs[1].title.length, tabs[48].id, tabs[49].id]).toEqual([50, 80, "d47", "d55"]);
    expect(headerTabs(on("d3", list(rows))).tabs.map((t) => t.id).slice(1)).toEqual(rows.slice(0, 49).map((r) => r.id));
  });
});

describe("a question about a card", () => {
  const at = (m: number) => `2026-12-18T10:0${m}:00Z`;
  it("stays in the updates with its answer right under it, also once the card is recorded", () => {
    const it_ = {
      key: "w1",
      history: [{ n: 1, answer: { button: "Merge" }, reports: [{ at: at(5), text: "Merged." }] }],
      feed: [
        { at: at(1), by: "you" as const, text: "Did CI run?", card: 1, ask: true },
        { at: at(2), by: "orch" as const, text: "Rebasing first.", card: 2 },
        { at: at(3), by: "orch" as const, text: "Yes, green.", card: 1, re: at(1) },
        { at: at(4), by: "you" as const, text: "Merge", card: 1 },
        { at: at(5), by: "orch" as const, text: "Merged.", card: 1 },
      ],
    };
    expect(updatesOf(it_).map((e) => e.text)).toEqual(["Did CI run?", "Yes, green.", "Rebasing first."]);
  });
});

describe("what a question is about", () => {
  it("the open card, else the item's last card, else the item", () => {
    const history = [{ n: 1 }, { n: 3 }, { n: 2 }];
    expect(askedAbout({ key: "w1", card: { n: 4 }, history })).toBe(4);
    expect(askedAbout({ key: "w1", history })).toBe(3);
    expect(askedAbout({ key: "w1" })).toBeUndefined();
  });
});

describe("drafted parts by file", () => {
  const part = (i: number, path?: string, kind?: "review" | "inline") => ({ i, pr: 1, body: "b", ...(path ? { path } : {}), ...(kind ? { kind } : {}) });
  it("groups from two files on: the review text first, each file as it first comes, the rest last", () => {
    const one = [part(1, "a.rs"), part(2), part(3, "a.rs")];
    expect(replyGroups(one)).toEqual([{ name: null, parts: one }]);
    const g = replyGroups([part(0, undefined, "review"), part(1, "b.rs", "inline"), part(2, "a.rs", "inline"), part(3, "b.rs", "inline"), part(4)]);
    expect(g.map((x) => [x.name, x.parts.map((r) => r.i)])).toEqual([[null, [0]], ["b.rs", [1, 3]], ["a.rs", [2]], ["Conversation", [4]]]);
  });
});

describe("the record of an answer", () => {
  const LONG = "Wait for it. ".repeat(40).trim();
  it.each([
    ["a button", { button: "Merge", summary: "Merge" }, ["Merge", "", undefined]],
    ["a button with changed replies", { button: "Post all", summary: "Post all; replies: 1 edited, 1 skipped", text: "Go." }, ["Post all", "replies: 1 edited, 1 skipped", "Go."]],
    ["a button on a drafted review", { button: "Comment", summary: "Comment; comment 1 skipped", review: "comment 1 skipped" }, ["Comment", "Drafted review: comment 1 skipped.", undefined]],
    ["questions on a drafted review", { summary: "Push: Yes; comment 1 skipped", review: "comment 1 skipped" }, ["Push: Yes", "Drafted review: comment 1 skipped.", undefined]],
    ["questions", { summary: "Plan: Yes; Who: Other: me", text: "Soon." }, ["Plan: Yes; Who: Other: me", "", "Soon."]],
    ["their own words, not twice", { summary: "Reply: Wait a day.", text: "Wait\na day." }, ["", "", "Wait\na day."]],
    ["long words of their own, cut in the summary", { summary: `Reply: ${LONG.slice(0, 292)}…`, text: LONG }, ["", "", LONG]],
    ["a question headed Reply, and their own words", { summary: "Reply: Post it", text: "Keep it short." }, ["Reply: Post it", "", "Keep it short."]],
  ])("%s", (_, a, [what, changed, text]) => {
    expect(saidOf(a)).toEqual({ what, changed, text });
  });

  it("the folded history counts the decisions and says the last one", () => {
    const now = Date.parse("2026-12-10T14:00:00Z");
    const at = "2026-12-10T12:00:00Z";
    const asked = { n: 1, closed: "replaced" as const };
    expect(historyLine([asked], now)).toBe("History · 1 earlier card");
    expect(historyLine([{ n: 1, answer: { at, button: "Merge" } }, { ...asked, n: 2 }], now)).toBe("History · 1 decision · 2h ago: Merge");
    expect(historyLine([{ n: 1, answer: { at, summary: "Reply: Wait.", text: "Wait." } }, { n: 2, answer: { summary: "Plan: Yes" } }], now)).toBe("History · 2 decisions · last: Plan: Yes");
    expect(historyLine([{ n: 1, answer: { at, summary: "Reply: Wait.", text: "Wait." } }], now)).toBe("History · 1 decision · 2h ago: Wait.");
  });
});
