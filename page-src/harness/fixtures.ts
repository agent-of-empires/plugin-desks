// Page payloads as desk_core/state.py builds them, with Build desk data: summaries for every
// item, and the full item for whichever one the page focuses. Shared by the Playwright harness
// and Vitest.
import type { CardAction, DeskIndex, DeskRow, DeskSchema, HomeItem, Item, Media, Orch, Payload } from "../src/types";

export const PLUGIN = "dev.njbrake.desks";
export const R = "acme/widgets";
const URL = `https://github.com/${R}`;

/** The Build desk's schema (desks/build, Desk.schema). */
export const DESK: DeskSchema = {
  id: "build",
  title: "Build desk",
  prefix: "build",
  stages: [
    { id: "idea", label: "Idea" },
    { id: "start", label: "Start" },
    { id: "plan", label: "Plan" },
    { id: "build", label: "Build" },
    { id: "demo", label: "Demo" },
    { id: "pr", label: "Open PR" },
    { id: "review", label: "Review" },
    { id: "merge", label: "Merge" },
    { id: "done", label: "Done" },
    { id: "dropped", label: "Dropped" },
  ],
  kinds: {
    start: { label: "Start" },
    plan: { label: "Plan" },
    decision: { label: "Decision" },
    demo: { label: "Demo" },
    pr: { label: "Open PR" },
    reply: { label: "Reply" },
    merge: { label: "Merge" },
  },
  intake: { label: "New work", placeholder: "An idea, an issue number or an issue URL" },
};

const DROP: CardAction[] = [{ action: "drop", label: "Drop", tone: "stop", note: "optional", group: "aside" }];
const SEND_BACK: CardAction = { action: "send_back", label: "Send back with note", tone: "say", note: "required", group: "send" };

const PLAN_BODY = [
  "**Plan** for `aoe plugin update --dry-run`, in three steps.",
  "",
  "1. Read the staged manifest into memory and diff it against the installed one.",
  "2. Print the capability changes, widened grants first.",
  "3. Exit 0 without copying anything; the docs say so.",
  "",
  "**Risk:** the diff reads the staged manifest before its signature check; step 1 moves the check first.",
  "",
  "**Tests:** a unit test per step, and one end to end run against a plugin whose grants widen.",
  "",
  "**Out of scope:** an interactive confirm; that is issue #58.",
  "",
  "**Why this order:** step 2 needs the diff from step 1, and step 3 is the only one that touches the CLI flags, so it lands last and alone.",
].join("\n");

export const SAMPLE_PNG =
  "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAKAAAABkCAIAAACO1KzYAAABPElEQVR42u3bPQqDMBiAYU8inUQodCgOHRwceqhOPYGHdXHWvf4NGlPDA+8NHvgg+ZLs8ayjV73eClQGGDBgwIABAwYswAIswIABAwYMGDBgwIC1C7i8V9HLb4UCBRgwYMCAAQMGLMACLMCAAQMGDBgwYMCAtQ/4H9aFGAALcPiadogSYMDXB/5829MCDPiwuq6fZkQnMqJndafGgC8JvKL7YwwYMGDAgAEDBuyYBBjwqcDWhYmfgwHHvYsOfpMFOPFlA2DAgL3JAgwYMGABFmABBgwYMGDAgP1s8HUFsAALMGBPdjaf7AAGDNiIBizAAizAgAEDdkwCDNi60CwFLMACDBgwYMCAjwd2TAIM2Ig2ogEDBgwYMGDAgGXhL8CAAQMGDBgwYMCABViABRgwYMCAAQMGDNi6UIC10Ag/cfbBeU48yQAAAABJRU5ErkJggg==";

/** Full items by key; the summaries are cut from these. */
export const FULL: Record<string, Item> = {
  w1: {
    key: "w1", title: "Add --dry-run to aoe plugin update", url: `${URL}/issues/52`, num: 52, repo: R, author: "grace",
    stage: "plan", state: "open", note: "Plan ready: three steps, one risk.", updatedAt: "2026-12-10T13:40:00Z",
    session: "sess-w1", rec: "approve_plan",
    card: {
      kind: "plan", n: 1, body: PLAN_BODY,
      ticks: [
        { id: "t1", label: "Keep the old --check flag as an alias", on: true },
        { id: "t2", label: "Write the docs page in the same PR", url: `${URL}/blob/main/docs/plugins.md`, on: false },
      ],
      actions: [{ action: "approve_plan", label: "Approve plan", tone: "go", note: "optional", group: "decide" }, SEND_BACK, ...DROP],
    },
    history: [{ kind: "start", n: 1, action: "start", at: "2026-12-10T12:00:00Z", result: "Started sess-w1 on branch build/w1." }],
  },
  w2: {
    key: "w2", title: "Plugin config format", url: `${URL}/issues/55`, num: 55, repo: R, stage: "build", state: "open",
    note: "Two ways to store the config; the session needs you to pick.", updatedAt: "2026-12-10T13:30:00Z", session: "sess-w2",
    rec: "pick",
    card: {
      kind: "decision", n: 1, body: "The session needs a format for per-plugin config before it writes the loader.",
      choices: [
        { id: "json", label: "Keep JSON", text: "No new dependency. Comments are not allowed.", pick: true },
        { id: "toml", label: "Move to TOML", text: "Matches `config.toml`. Adds the `toml` crate." },
      ],
      actions: [
        { action: "pick", label: "Pick Keep JSON", tone: "go", note: "optional", group: "decide", choice: "json" },
        { action: "pick", label: "Pick Move to TOML", tone: "go", note: "optional", group: "decide", choice: "toml" },
        { action: "other", label: "Other with note", tone: "say", note: "required", group: "send" },
        ...DROP,
      ],
    },
    history: [],
  },
  w3: {
    key: "w3", title: "Sidebar keeps its scroll on refresh", url: `${URL}/issues/44`, num: 44, repo: R, author: "ivan",
    stage: "demo", state: "open", note: "Demo recorded: scroll kept across three refreshes.", updatedAt: "2026-12-10T13:20:00Z",
    session: "sess-w3", head7: "c3d4e5f", rec: "demo_ok",
    card: {
      kind: "demo", n: 1, body: "The sidebar keeps its scroll position across a refresh. The recording scrolls, refreshes three times and lands on the same row.",
      actions: [{ action: "demo_ok", label: "Looks right", tone: "go", note: "optional", group: "decide" }, SEND_BACK, ...DROP],
    },
    history: [
      { kind: "plan", n: 1, action: "approve_plan", at: "2026-12-10T11:00:00Z" },
      { kind: "demo", n: 1, action: "send_back", note: "The header overlaps on a narrow window.", result: "Fixed in two commits.", at: "2026-12-10T12:30:00Z" },
    ],
  },
  w4: {
    key: "w4", title: "Faster tmux capture for large scrollback", url: `${URL}/issues/21`, num: 21, repo: R, stage: "pr", state: "failed",
    note: "Opening the PR failed; the text still stands.", result: "gh: Validation Failed (HTTP 422): a pull request already exists for acme:build/w4.",
    updatedAt: "2026-12-10T13:55:00Z", session: "sess-w4", head7: "9f8e7d6", rec: "open_pr",
    decision: { action: "open_pr", at: "2026-12-10T13:54:00Z" },
    card: {
      kind: "pr", n: 1, body: "Ready for a PR: tests pass, the demo was approved.",
      shown: [
        { field: "title", label: "Title", format: "plain", text: "Capture tmux scrollback in 4 KiB chunks" },
        { field: "body", label: "Description", format: "markdown", text: "Captures scrollback in **4 KiB chunks** instead of one call.\n\n- First paint on a 50k line pane: 900 ms to 140 ms\n- Closes #21" },
      ],
      actions: [
        { action: "open_pr", label: "Open PR", tone: "go", note: "optional", group: "decide" },
        { action: "open_draft", label: "Open as draft", tone: "say", note: "optional", group: "decide" },
        { action: "edit_pr", label: "Edit with note", tone: "say", note: "required", group: "send" },
        ...DROP,
      ],
    },
    history: [{ kind: "demo", n: 1, action: "demo_ok", at: "2026-12-10T13:00:00Z" }],
  },
  w5: {
    key: "w5", title: "Bump ratatui to 0.30", url: `${URL}/pull/61`, num: 61, repo: R, author: "dave", stage: "merge", state: "open",
    note: "Approved and green; CODEOWNERS has not reviewed.", updatedAt: "2026-12-10T13:10:00Z", head7: "4d5e6f7", rec: "merge",
    card: {
      kind: "merge", n: 1, body: "Approved at head, checks green. An admin merge goes past the CODEOWNERS review, which is out until Monday.",
      actions: [
        { action: "merge", label: "Add to the merge queue", tone: "go", note: "optional", group: "decide" },
        { action: "merge_admin", label: "Admin merge", tone: "stop", note: "optional", group: "decide", switch: "Merge past branch protection: required review from CODEOWNERS" },
        ...DROP,
        { action: "drop_close", label: "Drop and close the PR", tone: "stop", note: "optional", group: "aside" },
      ],
    },
    history: [],
  },
  w6: {
    key: "w6", title: "Reply to erin on the cache PR", url: `${URL}/pull/38`, num: 38, repo: R, stage: "review", state: "decided",
    updatedAt: "2026-12-10T13:58:00Z", rec: "post_reply", decision: { action: "post_reply", at: "2026-12-10T13:58:00Z" },
    card: {
      kind: "reply", n: 1, body: "erin asked whether the cache expires.",
      shown: [{ field: "reply", label: "Reply", format: "markdown", text: "It does now: entries expire after 10 minutes (index.rs:54)." }],
      actions: [
        { action: "post_reply", label: "Post reply", tone: "go", note: "optional", group: "decide" },
        { action: "change_reply", label: "Change it", tone: "say", note: "required", group: "send" },
        { action: "leave_reply", label: "Leave it", tone: "say", note: "optional", group: "aside" },
        ...DROP,
      ],
    },
    history: [],
  },
  w7: {
    key: "w7", title: "Config reload without restart", num: 63, repo: R, url: `${URL}/issues/63`, stage: "build", state: "working",
    updatedAt: "2026-12-10T13:50:00Z", session: "sess-w7", rec: "approve_plan",
    decision: { action: "approve_plan", at: "2026-12-10T13:45:00Z", takenAt: "2026-12-10T13:46:00Z" },
    card: { kind: "plan", n: 1, body: "Watch the config file and reload on change.", actions: [] },
    history: [],
  },
  w8: {
    key: "w8", title: "Retry flaky sandbox image pulls", stage: "idea", state: "active", by: "you", updatedAt: "2026-12-10T13:59:00Z",
    idea: "Retry flaky sandbox image pulls\n\nThree times with a backoff; the CI logs show one in twenty fail.", history: [],
  },
  w9: {
    key: "w9", title: "Show the session's branch in the sidebar", num: 70, repo: R, url: `${URL}/issues/70`, stage: "build",
    state: "active", note: "Working on step 2 of 3.", updatedAt: "2026-12-10T13:35:00Z", session: "sess-w9", history: [],
  },
  w10: {
    key: "w10", title: "Dark mode for the settings page", num: 71, repo: R, url: `${URL}/issues/71`, stage: "start", state: "set_aside",
    setAsideAt: "2026-12-10T10:00:00Z", updatedAt: "2026-12-10T10:00:00Z", rec: "start",
    card: {
      kind: "start", n: 1, body: "Small and self-contained.",
      actions: [
        { action: "start", label: "Start", tone: "go", note: "optional", group: "decide" },
        { action: "not_now", label: "Not now", tone: "say", note: "optional", group: "aside" },
        ...DROP,
      ],
    },
    history: [],
  },
  w11: {
    key: "w11", title: "Fix the help text for aoe add", num: 40, repo: R, url: `${URL}/pull/40`, stage: "done", state: "done",
    result: "Merged as 4d5e6f7.", updatedAt: "2026-12-10T09:00:00Z", closedAt: "2026-12-10T09:00:00Z", history: [],
  },
  w12: {
    key: "w12", title: "Rewrite the TUI in a new toolkit", stage: "dropped", state: "dropped", result: "Dropped: out of scope.",
    updatedAt: "2026-12-10T08:00:00Z", closedAt: "2026-12-10T08:00:00Z", history: [],
  },
};

/** The demo card's media pick (worker.show_media): an image, a video with its frame, a file. */
export const MEDIA: Record<string, Media> = {
  w3: {
    key: "w3",
    items: [
      { kind: "image", name: "sidebar.png", caption: "The sidebar after the third refresh", src: SAMPLE_PNG },
      { kind: "video", name: "refresh.webm", caption: "Three refreshes", poster: SAMPLE_PNG, link: "https://github.com/user-attachments/assets/refresh.webm", why: "the page cannot play video; open the recording" },
      { kind: "file", name: "trace.json", why: "not an image or a video" },
    ],
  },
};

const ORDER = ["w4", "w1", "w2", "w3", "w5", "w6", "w7", "w9", "w8", "w10", "w11", "w12"];
const SUMMARY = ["key", "title", "url", "num", "repo", "author", "stage", "state", "note", "result", "updatedAt", "session",
  "setAsideAt", "closedAt", "sessionGone", "by", "head7", "rec", "decision"] as const;

/** An item's summary (state.py summary). */
export function summary(it: Item): Item {
  const out: Record<string, unknown> = {};
  for (const k of SUMMARY) if (it[k] !== undefined && it[k] !== "") out[k] = it[k];
  if (it.card) out.card = { kind: it.card.kind, n: it.card.n };
  return out as unknown as Item;
}

const STATUS = { lastPass: "2026-12-10T14:00:00Z", nextPass: "2026-12-10T14:15:00Z" };

export const ORCH_STATES: Record<string, Orch> = {
  idle: { status: "idle", session: "orch-2", gen: 2, genStarted: "2026-12-10T11:00:00Z", turns: 7, at: "2026-12-10T13:58:00Z" },
  thinking: { status: "thinking", session: "orch-2", gen: 2, genStarted: "2026-12-10T11:00:00Z", turns: 8, at: "2026-12-10T13:59:00Z", queued: true },
  blocked: {
    status: "blocked", reason: "create failed twice", session: null, gen: 2, blocked: true,
    failure: { code: "create_failed", reason: "aoe add exited 1: no such profile", hint: "check the desk's profile setting" },
  },
};

export function deskPayload(focus: string | null = null, rev = 1, orch: keyof typeof ORCH_STATES = "idle", keys = ORDER): Payload {
  const f = focus ? FULL[focus] : undefined;
  return {
    v: 1,
    status: { ...STATUS },
    items: keys.map((k) => summary(FULL[k])),
    focus: f ? structuredClone(f) : null,
    omitted: 0,
    ctx: { rev, repos: [R], paused: null, noProjects: null, setup: false, maintainer: "alice", folds: {}, msgs: {}, msgAt: {} },
    orch: ORCH_STATES[orch],
    sessions: [
      { id: "sess-w1", title: "w1 Add --dry-run", key: "w1", role: "work", state: "idle", since: "2026-12-10T12:00:00Z" },
      { id: "orch-2", title: "Build orchestrator", role: "orchestrator", state: "idle" },
    ],
    desk: structuredClone(DESK),
    ...(f && MEDIA[f.key] ? { media: structuredClone(MEDIA[f.key]) } : {}),
  };
}

export type PayloadName = "desk" | "empty" | "setup" | "quiet" | "warnings" | "paused" | "thinking" | "nointake";

export function payloadFor(name: PayloadName): Payload {
  if (name === "desk") return deskPayload();
  if (name === "thinking") return deskPayload(null, 1, "thinking");
  if (name === "quiet") return deskPayload(null, 1, "idle", ["w6", "w7", "w9", "w8", "w10", "w11", "w12"]);
  if (name === "empty") return deskPayload(null, 1, "idle", []);
  if (name === "nointake") {
    const p = deskPayload();
    p.desk!.intake = null;
    return p;
  }
  if (name === "setup") {
    const p = deskPayload(null, 1, "idle", []);
    p.ctx!.setup = true;
    return p;
  }
  if (name === "paused") {
    const p = deskPayload();
    p.ctx!.paused = "2026-12-10T13:00:00Z";
    return p;
  }
  // every warning at once
  const p = deskPayload(null, 1, "blocked");
  p.status = {
    ...STATUS,
    readErrors: [{ repo: R, reason: "HTTP 502 from GitHub" }],
    github: { state: "low", resetAt: "2026-12-10T15:00:00Z" },
    disk: { freeGB: 12, floorGB: 40, low: true },
  };
  return p;
}

/** The scenes the layout test opens: a payload and a deep link. */
export const SCENES: { name: string; payload: PayloadName; link: string | null }[] = [
  { name: "plan", payload: "desk", link: "w1" },
  { name: "decision", payload: "desk", link: "w2" },
  { name: "demo", payload: "desk", link: "w3" },
  { name: "failed-pr", payload: "desk", link: "w4" },
  { name: "merge", payload: "desk", link: "w5" },
  { name: "queued", payload: "desk", link: "w6" },
  { name: "idea", payload: "desk", link: "w8" },
  { name: "home", payload: "quiet", link: null },
  { name: "empty", payload: "empty", link: null },
  { name: "setup", payload: "setup", link: null },
  { name: "warnings", payload: "warnings", link: "w1" },
  { name: "instructions", payload: "desk", link: "instructions" },
];

// ---- a second desk and the Desks index ---------------------------------------------------------

/** A second desk beside the Build desk, so two desks are tested side by side. Only its words
 *  differ: the page has no code of its own for it. */
export const REVIEW: DeskSchema = {
  id: "review",
  title: "Review desk",
  prefix: "review",
  stages: [
    { id: "triage", label: "Triage" },
    { id: "review", label: "Review" },
    { id: "merge", label: "Merge" },
    { id: "done", label: "Done" },
  ],
  kinds: { review: { label: "Review" }, merge: { label: "Merge" } },
  intake: null,
};

const APPROVE: CardAction = { action: "approve", label: "Approve", tone: "go", note: "optional", group: "decide" };
const CHANGES: CardAction = { action: "changes", label: "Request changes", tone: "say", note: "required", group: "send" };

export const REVIEW_FULL: Record<string, Item> = {
  p17: {
    key: "p17", title: "Fix the resize flicker on narrow windows", url: `${URL}/pull/17`, num: 17, repo: R, author: "erin",
    stage: "review", state: "open", note: "Small and tested; CI green.", updatedAt: "2026-12-10T13:10:00Z", head7: "1a2b3c4",
    rec: "approve",
    card: { kind: "review", n: 1, body: "The flicker came from a second layout pass. **One change**, one test.", actions: [APPROVE, CHANGES] },
    history: [],
  },
  p18: {
    key: "p18", title: "Bump the tmux minimum to 3.3", url: `${URL}/pull/18`, num: 18, repo: R, author: "dave",
    stage: "merge", state: "open", note: "Approved and green.", updatedAt: "2026-12-10T13:05:00Z", head7: "5e6f7a8",
    rec: "merge",
    card: { kind: "merge", n: 1, body: "Approved at the head; checks pass.", actions: [{ action: "merge", label: "Merge", tone: "go", note: "optional", group: "decide" }] },
    history: [],
  },
  p19: {
    key: "p19", title: "Document the sandbox image tags", url: `${URL}/pull/19`, num: 19, repo: R, author: "carol",
    stage: "triage", state: "active", updatedAt: "2026-12-10T12:00:00Z", history: [],
  },
};

export function reviewPayload(focus: string | null = null, rev = 1): Payload {
  const f = focus ? REVIEW_FULL[focus] : undefined;
  return {
    v: 1,
    status: { lastPass: "2026-12-10T14:00:00Z", nextPass: "2026-12-10T14:15:00Z" },
    items: ["p17", "p18", "p19"].map((k) => summary(REVIEW_FULL[k])),
    focus: f ? structuredClone(f) : null,
    omitted: 0,
    ctx: { rev, repos: [R], paused: null, noProjects: null, setup: false, maintainer: "alice", folds: {}, msgs: {}, msgAt: {} },
    orch: { status: "idle", session: "orch-r1", gen: 1, genStarted: "2026-12-10T10:00:00Z", turns: 3, at: "2026-12-10T13:50:00Z" },
    sessions: [{ id: "orch-r1", title: "Review orchestrator", role: "orchestrator", state: "idle" }],
    desk: structuredClone(REVIEW),
  };
}

export const ABOUT: Record<string, string> = {
  build: "An idea or an issue to a merged pull request.",
  review: "Pull requests and issues from others, reviewed and answered with you.",
};

const NEED = ["open", "failed"];

/** The Desks index (the "desk" page entry) for these desk payloads: every desk, on or off. */
export function indexPayload(
  bodies: Record<string, Payload>,
  opts: { on?: string[]; from?: "setting" | "page" | null; unknown?: string[]; setup?: string[]; rev?: number; status?: DeskIndex["status"] } = {},
): DeskIndex {
  const ids = ["build", "review"];
  const on = opts.on ?? ids;
  const desks: DeskRow[] = ids.map((id) => {
    const p = bodies[id];
    const setup = (opts.setup || []).includes(id) || !!p?.ctx?.setup;
    return {
      id,
      title: id === "build" ? "Build desk" : "Review desk",
      icon: id === "build" ? "hammer" : "inbox",
      about: ABOUT[id],
      on: on.includes(id),
      setup: on.includes(id) && setup,
      need: (p?.items || []).filter((x) => NEED.includes(x.state || "")).length,
      paused: p?.ctx?.paused ?? null,
      orch: on.includes(id) ? ((p?.orch?.status as DeskRow["orch"]) ?? null) : null,
    };
  });
  const items: HomeItem[] = [];
  for (const k of desks) {
    if (!k.on || k.setup) continue;
    const p = bodies[k.id];
    for (const it of p?.items || [])
      if (NEED.includes(it.state || ""))
        items.push({
          ...it,
          desk: k.id,
          stageLabel: p.desk?.stages?.find((x) => x.id === it.stage)?.label || it.stage,
          kindLabel: it.card?.kind ? p.desk?.kinds?.[it.card.kind]?.label || it.card.kind : "",
        });
  }
  return {
    v: 1,
    rev: opts.rev ?? 1,
    desks,
    choice: { from: opts.from === undefined ? (on.length ? "page" : null) : opts.from, enabled: on, unknown: opts.unknown || [] },
    home: { items: items.slice(0, 60), more: Math.max(0, items.length - 60) },
    status: { disk: { freeGB: 300, floorGB: 40, low: false }, github: null },
    msgs: {},
    msgAt: {},
  };
}

/** A plugins.uiState body: the index and each desk that is on, beside another plugin's entry. */
export function uiBody(index: DeskIndex | null, bodies: Record<string, Payload>) {
  const on = new Set((index?.desks || []).filter((d) => d.on).map((d) => d.id));
  return {
    entries: [
      { plugin_id: "other.plugin", slot: "page", id: "desk", payload: { bogus: true } },
      ...(index ? [{ plugin_id: PLUGIN, slot: "page", id: "desk", payload: index }] : []),
      ...Object.entries(bodies)
        .filter(([id]) => on.has(id))
        .map(([id, payload]) => ({ plugin_id: PLUGIN, slot: "page", id, payload })),
    ],
  };
}
