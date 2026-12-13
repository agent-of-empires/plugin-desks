import { describe, expect, it } from "vitest";
import { deskPayload, FULL, K, L, MEDIA, payloadFor, R, SAMPLE_PNG, summary } from "../harness/fixtures";
import { age, cardStatus, DEFAULT_FOLDS, GROUPS, HOME, mediaBy, mediaName, mediaOf, posterOf, primaryOf, renewing, homeOf, rewritesOf, decideOf, shownImage, readLine, waitReason, ciPicked, clock, cutAtLine, deskStatus, readingLine, decideParams, did, entries, findEntry, fullOf, groups, initialState, keyOfLink, linkOf, picked, reducer, resolveSel, selOf, titleOf } from "./model";
import type { Card, Payload } from "./types";

describe("findEntry", () => {
  it("takes this plugin's desk entry, not another plugin's", () => {
    const body = { entries: [{ plugin_id: "x", slot: "page", id: "desk", payload: { bogus: 1 } }, { plugin_id: "me", slot: "page", id: "desk", payload: { v: 1 } }] };
    expect(findEntry(body, "me")).toEqual({ v: 1 });
    expect(findEntry({ entries: [] }, "me")).toBeNull();
  });
});

describe("groups and selection", () => {
  it("splits cards into Needs you, In progress and Done and set aside", () => {
    const g = groups(deskPayload());
    expect(g.need.map((c) => c.key)).toEqual([K("17"), K("i52"), K("21"), K("m40"), K("s33"), K("36"), K("ci")]);
    // his own follow-ups first, then new reviews, then what waits on others
    expect(g.wait.map((c) => c.key)).toEqual([K("27"), K("35"), K("37"), K("m46")]);
    // newest first
    expect(g.done.map((c) => c.key)).toEqual([K("i55"), K("48"), K("9"), K("12")]);
  });
  it("a Bring back wins, and an unplaced card needs you", () => {
    const p = deskPayload();
    p.cards = p.cards!.map((c) => (c.key === K("48") ? { ...c, pinned: true } : c.key === K("i55") ? { ...c, section: undefined } : c));
    const g = groups(p);
    expect(g.need.map((c) => c.key)).toContain(K("48"));
    expect(g.need.map((c) => c.key)).toContain(K("i55"));
    expect(g.done.map((c) => c.key)).toEqual([K("9"), K("12")]);
  });
  it("a card back from the reviewer goes to the top of Needs you until opened", () => {
    const p = deskPayload();
    const back = summary(FULL[K("31")]);
    p.cards = [...p.cards!, back];
    expect(groups(p).need[0].key).toBe(K("31"));
    p.cards = [...p.cards.slice(0, -1), { ...back, back: { kind: "revised" as const, seen: true } }];
    expect(groups(p).need.at(-1)!.key).toBe(K("31"));
  });
  it("generation age", () => {
    const now = Date.parse("2026-12-10T14:00:00Z");
    expect(age("2026-12-10T13:30:00Z", now)).toBe("30m");
    expect(age("2026-12-10T09:00:00Z", now)).toBe("5h");
    expect(age("2026-12-07T14:00:00Z", now)).toBe("3d");
    expect(age(null, now)).toBe("");
  });
  it("lists every group in order, a running review in In progress, skips last, folded groups left out", () => {
    const p = deskPayload();
    expect(entries(p).map((e) => e.key)).toEqual([
      K("17"), K("i52"), K("21"), K("m40"), K("s33"), K("36"), K("ci"),
      K("27"), K("35"), K("37"), "run:sess-41", K("m46"),
      K("i55"), K("48"), K("9"), K("12"), `${R}:pr:64`, `${R}:issue:63`,
    ]);
    expect(entries(p, DEFAULT_FOLDS).map((e) => e.group)).not.toContain("done");
    expect(GROUPS.map((g) => g.label)).toEqual(["Needs you", "In progress", "Done and set aside"]);
  });
  it("a Needs you pick moves on to the same position once its card leaves; another pick stays", () => {
    const list = entries(deskPayload());
    expect(resolveSel(list, K("m40"), 0).key).toBe(K("m40"));
    expect(resolveSel(list, "gone", 2)).toMatchObject({ idx: 2, key: K("21") });
    expect(resolveSel(list, "gone", 99)).toMatchObject({ idx: 6, key: K("ci") });
    expect(resolveSel(list, K("m46"), 3, true).key).toBe(K("m40")); // left Needs you for In progress
    expect(resolveSel(list, K("m46"), 3, false).key).toBe(K("m46")); // picked in In progress
    expect(resolveSel(list, "", 0).key).toBe(K("17"));
  });
  it("arrow keys walk the open groups, and a pick opens its group", () => {
    let s = reducer(initialState, { type: "payload", payload: deskPayload(), err: "", now: 0 });
    expect(selOf(s).key).toBe(K("17"));
    s = reducer(s, { type: "go", to: "next" });
    expect(selOf(s).key).toBe(K("i52"));
    s = reducer(s, { type: "go", to: "prev" });
    s = reducer(s, { type: "go", to: "prev" });
    expect(selOf(s).key).toBe(K("17"));
    s = reducer(s, { type: "select", key: K("m46") });
    for (let i = 0; i < 5; i++) s = reducer(s, { type: "go", to: "next" });
    expect(selOf(s).key).toBe(K("m46")); // Done and set aside is folded: skipped
    s = reducer(s, { type: "fold", group: "done", folded: false });
    s = reducer(s, { type: "go", to: "next" });
    expect(selOf(s).key).toBe(K("i55"));
    s = reducer(s, { type: "fold", group: "done", folded: true });
    s = reducer(s, { type: "select", key: K("48"), view: true });
    expect([s.folded.done, s.view, selOf(s).key]).toEqual([false, "card", K("48")]);
  });
  it("Done and set aside starts folded; saved folds win", () => {
    let s = reducer(initialState, { type: "payload", payload: deskPayload(), err: "", now: 0 });
    expect(s.folded).toEqual({ done: true });
    const p = deskPayload();
    p.ctx = { ...p.ctx, folds: { wait: true } };
    s = reducer(initialState, { type: "payload", payload: p, err: "", now: 0 });
    expect(s.folded).toEqual({ wait: true, done: true });
    // a later payload with the same saved folds leaves a click's change alone
    s = reducer(s, { type: "fold", group: "need", folded: true });
    s = reducer(s, { type: "payload", payload: { ...p, ctx: { ...p.ctx, rev: 99 } }, err: "", now: 1 });
    expect(s.folded.need).toBe(true);
  });
  it("a deep link selects its card once the payload arrives", () => {
    let s = reducer(initialState, { type: "context", ctx: { link: L("i52") } });
    s = reducer(s, { type: "payload", payload: deskPayload(), err: "", now: 0 });
    expect([s.cur, s.view]).toEqual([K("i52"), "card"]);
    s = reducer(initialState, { type: "context", ctx: { link: L("i55") } });
    s = reducer(s, { type: "payload", payload: deskPayload(), err: "", now: 0 });
    expect([selOf(s).key, s.folded.done]).toEqual([K("i55"), false]); // a set-aside card opens its group
  });
  it("reads repo links, links from before keys named the repo, and the instructions link", () => {
    expect(keyOfLink("acme~widgets~m40")).toBe("acme/widgets#m40");
    expect(keyOfLink("acme~wid.gets_2~ci")).toBe("acme/wid.gets_2#ci");
    expect(linkOf("acme/wid.gets_2#ci")).toBe("acme~wid.gets_2~ci");
    expect(linkOf(K("17"))).toMatch(/^[A-Za-z0-9._~-]{1,128}$/);
    // an old link: the one card with that number
    let s = reducer(initialState, { type: "context", ctx: { link: "m40" } });
    s = reducer(s, { type: "payload", payload: deskPayload(), err: "", now: 0 });
    expect([selOf(s).key, s.view]).toEqual([K("m40"), "card"]);
    // the same number in two repos: no guess
    expect(keyOfLink("17", [K("17"), "acme/gadgets#17"])).toBe("17");
    s = reducer(initialState, { type: "context", ctx: { link: "instructions" } });
    expect(s.page).toBe("instructions");
    s = reducer(s, { type: "link", link: L("i52") });
    expect([s.page, s.cur]).toEqual(["desk", K("i52")]);
  });
});

describe("picks and decide params", () => {
  const pr = summary(FULL[K("17")]);
  it("ticks every stale review when the recommendation approves", () => {
    expect(picked(pr, {})).toEqual(["erin"]);
    expect(picked(pr, { [K("17")]: [] })).toEqual([]);
  });
  it("ticks fork PRs that touch no risky path", () => {
    expect(ciPicked(FULL[K("ci")], {})).toEqual(["57", "61"]);
  });
  it("Send back needs a note or a rewrite; a decision takes the note along for the orchestrator", () => {
    expect(decideParams(pr, "send_back", " ", {})).toEqual({ msg: "Write your note to the reviewer first." });
    const seen = { updatedAt: pr.updatedAt, head7: pr.head7 };
    expect(decideParams(pr, "approve_over", " say thanks ", {})).toEqual({
      params: { key: K("17"), action: "approve_over", reason: "say thanks", dismiss: ["erin"], seen },
    });
    expect(decideParams(pr, "send_back", " tested? ", {})).toEqual({ params: { key: K("17"), action: "send_back", reason: "tested?", seen } });
    expect(decideParams(pr, "send_back", "", {}, "comment")).toEqual({ params: { key: K("17"), action: "send_back", reason: "", rewrite: "comment", seen } });
  });
  it("sends the ticked dismissals with an approval, and no note to set aside", () => {
    const seen = { updatedAt: pr.updatedAt, head7: pr.head7 };
    expect(decideParams(pr, "approve_over", "", {})).toEqual({ params: { key: K("17"), action: "approve_over", reason: "", dismiss: ["erin"], seen } });
    expect(decideParams(pr, "set_aside", "note", {})).toEqual({ params: { key: K("17"), action: "set_aside", reason: "", seen } });
    // a fork CI click names the head of every PR on the card it came from
    const ci = FULL[K("ci")];
    const r = decideParams(ci, "ci_approve", "", { [`ci:${K("ci")}`]: ["57"] });
    expect("params" in r && r.params.seen).toEqual({
      updatedAt: ci.updatedAt,
      head7: "",
      heads: Object.fromEntries((ci.items || []).map((i) => [String(i.num), i.head7])),
    });
    expect(decideParams(FULL[K("ci")], "ci_approve", "", { [`ci:${K("ci")}`]: [] })).toEqual({ msg: "Tick a pull request first." });
  });
  it("only the draft's own verdict decides; the others are Send back's rewrites", () => {
    expect(decideOf(pr)).toEqual(["approve_over"]);
    expect(rewritesOf(pr)).toEqual(["request_changes", "comment", "decline"]);
    const declined = { ...pr, draftFor: "decline" };
    expect(decideOf(declined)).toEqual(["post_decline"]);
    expect(rewritesOf(declined)).toEqual(["approve", "request_changes", "comment"]);
    expect(rewritesOf(summary(FULL[K("i52")]))).toEqual([]);
  });
  it("describes a decision in words", () => {
    expect(did({ action: "approve", dismiss: ["a", "b"] })).toBe("Approve, and dismiss the stale reviews from a and b");
    expect(did({ action: "ci_approve", picks: ["57"] })).toBe("Approve CI runs for #57");
    expect(did({ action: "send_back", rewrite: "request_changes" })).toBe("Rewrite as change request");
  });
});

describe("busy", () => {
  it("clears once a new revision shows the card changed", () => {
    let s = reducer(initialState, { type: "payload", payload: deskPayload(null, 1), err: "", now: 0 });
    s = reducer(s, { type: "busy", key: K("17"), busy: { state: "open", updatedAt: FULL[K("17")].updatedAt, at: 0 } });
    s = reducer(s, { type: "payload", payload: deskPayload(null, 1), err: "", now: 1 });
    expect(s.busy[K("17")]).toBeDefined();
    const moved = deskPayload(null, 2);
    moved.cards = moved.cards!.map((c) => (c.key === K("17") ? { ...c, state: "working" } : c));
    s = reducer(s, { type: "payload", payload: moved, err: "", now: 2 });
    expect(s.busy[K("17")]).toBeUndefined();
  });

  it("clears when the worker answers the click with a message, even one it wrote before", () => {
    const withMsg = (rev: number, at: number) => {
      const p = deskPayload(null, rev);
      p.ctx = { ...p.ctx, msgs: { [K("17")]: "The card changed since you read it." }, msgAt: { [K("17")]: at } };
      return p;
    };
    let s = reducer(initialState, { type: "payload", payload: withMsg(1, 100), err: "", now: 0 });
    s = reducer(s, { type: "busy", key: K("17"), busy: { state: "open", updatedAt: FULL[K("17")].updatedAt, at: 0, action: "approve" } });
    s = reducer(s, { type: "payload", payload: withMsg(2, 100), err: "", now: 1 });
    expect(s.busy[K("17")]?.action).toBe("approve"); // the old message, unchanged: still waiting
    s = reducer(s, { type: "payload", payload: withMsg(3, 105), err: "", now: 2 });
    expect(s.busy[K("17")]).toBeUndefined(); // the same words, written again for this click
  });

  it("keeps Retry pending until a push shows the desk no longer blocked", () => {
    const blocked = (rev: number) => {
      const p = deskPayload(null, rev);
      p.orch = { ...p.orch, status: "blocked" };
      return p;
    };
    let s = reducer(initialState, { type: "payload", payload: blocked(1), err: "", now: 0 });
    s = reducer(s, { type: "busy", key: "retry", busy: { at: 0, action: "retry" } });
    s = reducer(s, { type: "payload", payload: blocked(2), err: "", now: 1 });
    expect(s.busy.retry).toBeDefined();
    s = reducer(s, { type: "payload", payload: deskPayload(null, 3), err: "", now: 2 });
    expect(s.busy.retry).toBeUndefined();
  });

  it("keeps Pause pending until a push shows the desk paused", () => {
    let s = reducer(initialState, { type: "payload", payload: deskPayload(null, 1), err: "", now: 0 });
    s = reducer(s, { type: "busy", key: "pause", busy: { at: 0, state: "true", action: "pause" } });
    s = reducer(s, { type: "payload", payload: deskPayload(null, 2), err: "", now: 1 });
    expect(s.busy.pause).toBeDefined();
    const paused = deskPayload(null, 3);
    paused.ctx = { ...paused.ctx, paused: "2026-12-10T00:00:00Z" };
    s = reducer(s, { type: "payload", payload: paused, err: "", now: 2 });
    expect(s.busy.pause).toBeUndefined();
  });

  it("keeps full cards from earlier pushes, but shows one only while the card is unchanged", () => {
    const k17 = K("17"), k52 = K("i52");
    const p1 = { ...deskPayload(k17), details: { [k52]: FULL[k52] } };
    let s = reducer(initialState, { type: "payload", payload: p1, err: "", now: 1 });
    expect(fullOf(s, k52)?.key).toBe(k52); // sent along with the focused card
    // the next push focuses another card and carries no details: the cache still has both
    s = reducer(s, { type: "payload", payload: deskPayload(K("m40")), err: "", now: 2 });
    expect(fullOf(s, k17)?.body).toBe(FULL[k17].body);
    expect(fullOf(s, k52)?.key).toBe(k52);
    // #17's card changes on the worker: the kept copy is stale, so it is not shown
    const moved = deskPayload(K("m40"));
    moved.cards = moved.cards!.map((c) => (c.key === k17 ? { ...c, updatedAt: "2026-12-10T23:00:00Z" } : c));
    s = reducer(s, { type: "payload", payload: moved, err: "", now: 3 });
    expect(fullOf(s, k17)).toBeNull();
  });

  it("arms a card the selection moved to on its own, not one the maintainer opened", () => {
    let s = reducer(initialState, { type: "payload", payload: deskPayload(K("17")), err: "", now: 1 });
    expect(s.cur).toBe(K("17"));
    expect(s.armed).toBeUndefined();
    // #17 is decided and leaves Needs you: the next card slides into its place
    const next = deskPayload(null);
    next.cards = next.cards!.map((c) => (c.key === K("17") ? { ...c, state: "done", section: "needs_you" } : c));
    s = reducer(s, { type: "payload", payload: next, err: "", now: 5000 });
    expect(s.cur).not.toBe(K("17"));
    expect(s.armed).toEqual({ key: s.cur, at: 5000 });
  });
});

describe("readingLine", () => {
  it("names the repos, the ones read so far and the requests sent", () => {
    const since = new Date(Date.now() - 11 * 60000).toISOString();
    expect(readingLine({ since, repos: 2, done: 1, requests: 245 })).toBe(
      "Reading GitHub · 2 repos (1 read) · 245 requests, started 11m ago",
    );
    expect(readingLine({ since, repos: 1, done: 0, requests: 1 })).toBe(
      "Reading GitHub · 1 repo · 1 request, started 11m ago",
    );
  });
});

describe("cutAtLine", () => {
  it("keeps what fits, cuts at the last line break before the limit, else at the limit", () => {
    expect(cutAtLine("short", 600)).toEqual(["short", ""]);
    const lines = ["a".repeat(300), "b".repeat(250), "c".repeat(100)].join("\n");
    expect(cutAtLine(lines, 600)).toEqual(["a".repeat(300) + "\n" + "b".repeat(250), "c".repeat(100)]);
    expect(cutAtLine("x".repeat(700), 600)).toEqual(["x".repeat(600), "x".repeat(100)]);
  });
});

describe("card and desk status in plain words", () => {
  const card = (kw: Partial<Card>): Card => ({ key: "acme/widgets#7", kind: "pr", num: "7", state: "open", head7: "aaaaaaa", ...kw });
  it("no title: the kind, never the number twice", () => {
    expect(titleOf(card({ title: "#7" }))).toBe("Pull request");
    expect(titleOf(card({ kind: "issue", title: "" }))).toBe("Issue");
    expect(titleOf(card({ title: "Fix it" }))).toBe("Fix it");
  });
  it("a card's status is its state and the guard's words verbatim, nothing written by code", () => {
    const moved = cardStatus(card({ state: "failed", headMoved: true, movedTo: "bbbbbbb", again: { state: "waiting" } }))!;
    expect(moved).toEqual({ tone: "warn", title: "New commits since the draft", text: "aaaaaaa → bbbbbbb" });
    expect(cardStatus(card({ state: "failed", noDraft: true, result: "Couldn't read it." }))).toEqual({ tone: "err", title: "No usable draft", text: "Couldn't read it." });
    const post = cardStatus(card({ state: "failed", decision: { action: "approve" }, result: "GitHub refused it: 422." }))!;
    expect(post).toEqual({ tone: "err", title: "Failed", text: "GitHub refused it: 422." });
    expect(cardStatus(card({ state: "done", result: "Posted the review at aaaaaaa." }))).toEqual({ tone: "info", title: "Done", text: "Posted the review at aaaaaaa." });
    expect(cardStatus(card({}))).toBeNull();
    for (const st of ["failed", "done"] as const)
      expect(cardStatus(card({ state: st, decision: { action: "approve" } }))).not.toHaveProperty("text", expect.any(String));
  });
  it("a decision: Queued with Undo, then Working, then Done", () => {
    const dec = { action: "approve", at: "2026-12-10T13:00:00Z", note: "thank them for the test" };
    expect(cardStatus(card({ state: "decided", decision: dec }))).toEqual({ tone: "info", title: "Queued" });
    expect(cardStatus(card({ state: "working", decision: dec }))).toEqual({ tone: "info", title: "Working" });
    expect(groups({ ...deskPayload(), cards: [card({ state: "decided" }), card({ key: "acme/widgets#8", state: "working" })] }).wait).toHaveLength(2);
    expect(primaryOf(card({ state: "decided", decision: dec }))).toBeNull();
  });
  it("the orchestrator's note is a set-aside or waiting card's text, as it wrote it", () => {
    expect(cardStatus(card({ section: "set_aside", note: "Out of scope." }))).toMatchObject({ title: "Set aside", text: "Out of scope." });
    expect(cardStatus(card({ section: "set_aside" }))).toEqual({ tone: "info", title: "Set aside", text: undefined });
  });
  it("Admin merge only when offered with its reason, and never in place of Merge", () => {
    const m = card({ kind: "merge", key: "acme/widgets#m7", rec: "merge" });
    expect(decideOf(m)).toEqual(["merge"]);
    expect(decideOf({ ...m, offer: ["merge_admin"] })).toEqual(["merge"]); // no reason: not offered
    const admin = { why: "A flaky check unrelated to the docs.", bypasses: "the required check e2e" };
    expect(decideOf({ ...m, offer: ["merge_admin"], admin })).toEqual(["merge", "merge_admin"]);
    expect(decideOf({ ...m, offer: ["merge_admin"], admin, ready: false, rec: "merge_admin" })).toEqual(["merge_admin"]);
    expect(primaryOf({ ...m, offer: ["merge_admin"], admin, ready: false, rec: "merge_admin" })).toEqual({ action: "merge_admin", tone: "stop" });
  });
  it("Approve and queue only when the orchestrator offers it", () => {
    const own = card({ verdict: "APPROVE" });
    expect(decideOf(own)).toEqual(["approve"]);
    expect(decideOf({ ...own, offer: ["approve_queue"] })).toEqual(["approve", "approve_queue"]);
    // over a change request it is Approve over, never queued
    expect(decideOf({ ...own, offer: ["approve_queue"], blocked: "erin's change request" })).toEqual(["approve_over"]);
    expect(did({ action: "approve_queue" })).toBe("Approve and queue");
    expect(decideParams({ ...own, offer: ["approve_queue"] }, "approve_queue", "", {})).toMatchObject({ params: { action: "approve_queue", reason: "" } });
  });
  it("the desk at a glance", () => {
    const p = (kw: Partial<Payload>): Payload => ({ ...deskPayload(), ...kw });
    expect(deskStatus(null).label).toBe("Connecting");
    expect(deskStatus(p({ orch: { status: "blocked" } }))).toMatchObject({ tone: "err", label: "Stopped" });
    expect(deskStatus(p({ orch: { status: "waiting" } }))).toMatchObject({ tone: "warn", label: "Orchestrator waits", sub: "open its session" });
    const base = deskPayload();
    expect(deskStatus({ ...base, ctx: { ...base.ctx, paused: "2026-12-10T14:05:00Z" } })).toMatchObject({
      label: "Paused",
      sub: `since ${clock("2026-12-10T14:05:00Z")}`,
    });
    expect(deskStatus(p({ orch: { status: "thinking", queued: true } }))).toMatchObject({ tone: "busy", label: "Orchestrator thinking", sub: "more queued" });
    expect(deskStatus(p({ orch: { status: "idle" }, status: { ...base.status, reading: { since: "", repos: 3, done: 1, requests: 9 } } }))).toMatchObject({
      label: "Reading GitHub",
      sub: "2 of 3 repos",
    });
    expect(deskStatus(p({ orch: { status: "idle", at: "2026-12-10T14:00:00Z" }, status: { ...base.status, lastPass: undefined } })).sub).toBe(
      `since ${clock("2026-12-10T14:00:00Z")}`,
    );
  });
});

describe("the desk home", () => {
  it("opens when nothing needs you, and stays picked", () => {
    const p = deskPayload();
    p.cards = p.cards!.filter((c) => c.section === "waiting" || c.state === "done");
    const list = entries(p);
    expect(resolveSel(list, "", 0).key).toBe(HOME);
    expect(resolveSel(entries(deskPayload()), HOME, 0).key).toBe(HOME);
    expect(resolveSel(entries(deskPayload()), "", 0).key).toBe(K("17"));
  });
  it("a Needs you pick that leaves an empty queue goes home", () => {
    const p = deskPayload();
    p.cards = p.cards!.map((c) => (c.key === K("17") ? c : c.section === "needs_you" ? { ...c, section: "waiting" as const } : c));
    const after = { ...p, cards: p.cards!.map((c) => (c.key === K("17") ? { ...c, state: "done" as const } : c)) };
    expect(resolveSel(entries(after), K("17"), 0, true).key).toBe(HOME);
  });
  it("groups what waits by whom, and says it in one line", () => {
    const h = homeOf(payloadFor("quiet"));
    expect(h.title).toBe("Nothing needs you.");
    expect(h.waiting.map((w) => w.reason)).toEqual(["commits", "author", "ci"]);
    expect(h.running.map((r) => r.id)).toEqual(["sess-41"]); // #27's session is with its card: shown once, as busy
    expect(h.busy.map((c) => c.key)).toEqual([K("27")]);
    expect(h.line).toBe("1 review running, 1 being posted or with the reviewer, 1 waiting on its author, 2 waiting on CI, 1 with new commits.");
    expect(h.decided.map((c) => c.key)).toEqual([K("9")]);
    expect(waitReason({ key: "k", num: 1, waitOn: "review" })).toBe("review");
  });
  it("when GitHub was read and when it reads next", () => {
    const p = deskPayload();
    expect(readLine(p)).toBe(`GitHub read at ${clock(p.status!.lastPass)}; the next read is at ${clock(p.status!.nextPass)}.`);
    expect(readLine({ ...p, ctx: { ...p.ctx, paused: "2026-12-10T14:05:00Z" } })).toMatch(/; no reads while paused\.$/);
  });
});

describe("a no-draft card and its new review", () => {
  it("needs you until a new review is on its way, then waits for it", () => {
    const c = summary(FULL[K("36")]);
    expect(groups(deskPayload()).need.map((x) => x.key)).toContain(K("36"));
    const on = { ...c, again: { state: "running" as const, session: "s", head7: "36b36b3" } };
    expect(renewing(on)).toBe(true);
    expect(waitReason(on)).toBe("again");
    expect(groups({ ...deskPayload(), cards: [on] }).wait.map((x) => x.key)).toEqual([K("36")]);
    expect(cardStatus(c)?.title).toBe("No usable draft");
  });
});

describe("closed review sessions", () => {
  const sum = (k: string) => summary(FULL[K(k)]);

  it("a closed card is under Done and set aside; one being brought back is in progress", () => {
    const g = groups(payloadFor("closed"));
    expect(g.done.map((c) => c.key)).toContain(K("38"));
    expect(g.wait.map((c) => c.key)).toContain(K("39"));
    expect(g.need.map((c) => c.key)).toEqual(expect.arrayContaining([K("47"), K("50")]));
  });

  it("Bring back is the way on; a card being brought back offers nothing", () => {
    expect(primaryOf(sum("38"))).toEqual({ action: "bring_back", tone: "go" });
    expect(primaryOf(sum("39"))).toBeNull();
    expect(cardStatus(sum("38"))).toEqual({ tone: "info", title: "Session closed" });
    expect(cardStatus(sum("39"))).toEqual({ tone: "info", title: "Bringing back" });
  });
});

describe("media from the PR or issue", () => {
  it("only for the card it names; only data: images show", () => {
    const p = { ...payloadFor("closed"), media: MEDIA[K("50")] };
    expect(mediaOf(p, K("50"))).toHaveLength(4);
    expect(mediaOf(p, K("47"))).toEqual([]);
    expect(mediaOf({ ...p, media: null }, K("50"))).toEqual([]);
    expect(mediaOf(p, K("50")).map(shownImage)).toEqual([true, false, false, true]);
    expect(shownImage({ kind: "image", link: "https://x/y.png", src: "https://x/y.png" })).toBe(false);
    expect(shownImage({ kind: "video", link: "https://x/y.mp4", src: SAMPLE_PNG })).toBe(false);
  });
  it("names an item by its alt, else its file name, else its kind", () => {
    expect(mediaName({ kind: "image", link: "https://x/a.png", alt: " Dark " })).toBe("Dark");
    expect(mediaName({ kind: "video", link: "https://x/demo%20run.mp4?raw=1" })).toBe("demo run.mp4");
    expect(mediaName({ kind: "video", link: "https://github.com/user-attachments/assets/7d1e0c2a" })).toBe("Video");
    expect(mediaName({ kind: "file", link: "https://x/%E0%A4%A" })).toBe("File");
  });
  it("marks each item with who posted it and where", () => {
    expect(mediaBy({ kind: "image", link: "l", by: "bob", where: "review comment" })).toBe("@bob in a review comment");
    expect(mediaBy({ kind: "image", link: "l", where: "description" })).toBe("in the description");
    expect(mediaBy({ kind: "image", link: "l" })).toBe("");
  });
  it("a video shows only a data: image as its poster", () => {
    expect(posterOf({ kind: "video", link: "l", poster: SAMPLE_PNG })).toBe(SAMPLE_PNG);
    expect(posterOf({ kind: "video", link: "l", poster: "https://x/p.jpg" })).toBe("");
    expect(posterOf({ kind: "image", link: "l", poster: SAMPLE_PNG })).toBe("");
  });
});
