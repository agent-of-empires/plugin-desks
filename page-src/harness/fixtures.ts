// Page payloads as desk_core/state.py builds them, with Build desk data: summaries for every
// item, and the full item for whichever one the page focuses. Shared by the Playwright harness
// and Vitest.
import REVIEW_JSON from "./review-desk.json" with { type: "json" };
import type { CardAction, DeskSchema, Item, Media, Orch, Payload } from "../src/types";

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
    question: { label: "Question" },
    task: { label: "Task" },
    stack: { label: "Open stack" },
    merge_stack: { label: "Merge stack" },
    new_issue: { label: "New issue" },
    comment: { label: "Comment" },
    labels: { label: "Labels" },
    rerequest: { label: "Re-request review" },
    dismiss: { label: "Dismiss review" },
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
    lastUpdate: "2026-12-10T13:55:00Z",
    updates: [
      { at: "2026-12-10T13:20:00Z", text: "Started step 1: the sidebar row reads the branch from the session." },
      { at: "2026-12-10T13:40:00Z", text: "Step 1 done; tests pass locally." },
      { at: "2026-12-10T13:55:00Z", text: "CI is green on build/w9-branch. Starting step 2." },
    ],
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
  w13: {
    key: "w13", title: "Ship the theme fix", num: 74, repo: R, url: `${URL}/issues/74`, stage: "build", state: "open",
    updatedAt: "2026-12-10T13:57:00Z", session: "sess-w13", rec: "submit",
    card: {
      kind: "question", n: 1, body: "The fix is committed on build/w13-theme. Two things before the PR.",
      questions: [
        {
          id: "q1", header: "Push", text: "Push the branch now?",
          options: [
            { label: "Push now", text: "The session pushes build/w13-theme to origin.", rec: true },
            { label: "Not yet", text: "Keep it local until the demo is recorded." },
          ],
        },
        {
          id: "q2", header: "Who", text: "Who pushes it?",
          options: [
            { label: "The session", text: "From its sandbox, with its own token." },
            { label: "You", text: "From your Mac; the desk shows the command." },
          ],
        },
        {
          id: "q3", header: "Checks", text: "Which checks should run first?", multi: true,
          options: [{ label: "lint" }, { label: "unit" }, { label: "e2e", text: "About 12 minutes." }],
        },
      ],
      actions: [{ action: "submit", label: "Submit", tone: "go", note: "optional", group: "decide", form: true }, ...DROP],
    },
    history: [],
  },
  w14: {
    key: "w14", title: "Sign in to grok", stage: "waiting on you", state: "open", updatedAt: "2026-12-10T13:58:00Z",
    note: "The release session waits on it.", rec: "done",
    card: {
      kind: "task", n: 1, body: "The release session needs grok signed in on this machine.",
      steps: [
        { text: "Sign in from a terminal.", command: "grok login" },
        { text: "Approve the sign-in on your phone." },
        { text: "Check it took.", command: "grok whoami" },
      ],
      actions: [
        { action: "done", label: "Done", tone: "go", note: "optional", group: "decide" },
        { action: "cant", label: "Can't do it", tone: "stop", note: "optional", group: "send" },
        ...DROP,
      ],
    },
    history: [],
  },
  w15: {
    key: "w15", title: "Split the config loader", num: 80, repo: R, url: `${URL}/pull/80`, stage: "merge", state: "open",
    updatedAt: "2026-12-10T13:56:00Z", session: "sess-w15", rec: "merge", head7: "8a1b2c3",
    card: {
      kind: "merge", n: 2, body: "#81 is approved and green; #80 and #82 wait on review.",
      targets: [{ label: "#81", url: `${URL}/pull/81`, text: "build/w15-parse into main" }],
      actions: [{ action: "merge", label: "Merge", tone: "go", note: "optional", group: "decide" }],
    },
    prs: [
      { label: "#80 (build/w15-split)", url: `${URL}/pull/80`, base: "main", state: "open" },
      { label: "#81 (build/w15-parse)", url: `${URL}/pull/81`, base: "main", state: "open" },
      { label: "#82 (build/w15-docs)", url: `${URL}/pull/82`, base: "main", state: "open", draft: true },
    ],
    history: [],
  },
  w16: {
    key: "w16", title: "Grok harness support", repo: "acme/plugin", stage: "pr", state: "open",
    updatedAt: "2026-12-10T13:57:30Z", session: "sess-w16", rec: "open_stack", head7: "1a2b3c4",
    card: {
      kind: "stack", n: 1, body: "Three branches, each on the one below. Tests pass on each.",
      targets: [
        { label: "build/w16-api", text: "into main", head7: "1a2b3c4" },
        { label: "build/w16-cli", text: "into build/w16-api", head7: "5d6e7f8" },
        { label: "build/w16-docs", text: "into build/w16-cli", head7: "9a0b1c2" },
      ],
      shown: [
        { field: "title.1", label: "1. build/w16-api: title", format: "plain", text: "feat: a grok harness API" },
        { field: "body.1", label: "1. build/w16-api: description", format: "markdown", text: "Adds the harness API." },
        { field: "title.2", label: "2. build/w16-cli: title", format: "plain", text: "feat: grok in the CLI" },
        { field: "body.2", label: "2. build/w16-cli: description", format: "markdown", text: "Wires it into `aoe add --tool`." },
        { field: "title.3", label: "3. build/w16-docs: title", format: "plain", text: "docs: grok" },
        { field: "body.3", label: "3. build/w16-docs: description", format: "markdown", text: "Documents the harness." },
      ],
      actions: [
        { action: "open_stack", label: "Open the stack", tone: "go", note: "optional", group: "decide" },
        { action: "edit_pr", label: "Edit with note", tone: "say", note: "required", group: "send" },
        ...DROP,
      ],
    },
    prs: [
      { label: "build/w16-api", base: "main" },
      { label: "build/w16-cli", base: "build/w16-api" },
      { label: "build/w16-docs", base: "build/w16-cli" },
    ],
    history: [],
  },
  w17: {
    key: "w17", title: "Cache the plugin index", num: 90, repo: R, url: `${URL}/pull/90`, stage: "review", state: "open",
    updatedAt: "2026-12-10T13:58:00Z", session: "sess-w17", rec: "submit", head7: "3c4d5e6",
    context: {
      about: "`aoe plugin update` reads the whole plugin index on every run, about 4 s on a slow link. This caches it for an hour, so an update you repeat starts at once.",
      origin: "Your New work: \"plugin update is slow, cache the index\"",
      now: "The work session pushed the cache and is waiting on CI; one test is <mark>flaky</mark>.",
      sessions: [{ id: "sess-w17", role: "work", status: "Waiting" }],
    },
    updates: [
      { at: "2026-12-10T13:20:00Z", text: "Plan approved: cache under ~/.cache/aoe, one hour." },
      { at: "2026-12-10T13:40:00Z", text: "Pushed the cache; 212 tests pass." },
      { at: "2026-12-10T13:55:00Z", text: "CI: test_update_twice failed once, passed on rerun." },
      { at: "2026-12-10T13:57:00Z", text: "Asked whether to retry the flaky test or skip it." },
    ],
    card: {
      kind: "question", n: 2,
      body: [
        '<div class="callout" data-tone="warn">',
        "",
        "**`test_update_twice` failed once on CI** and passed on rerun; the cache is not the cause.",
        "",
        "</div>",
        "",
        "Press <kbd>r</kbd> in the session to rerun it.",
        "",
        "<details><summary>CI runs, 3 jobs</summary>",
        "",
        "<table><thead><tr><th>Job</th><th>Result</th><th>Time</th><th>Runner</th><th>Note</th></tr></thead>",
        "<tbody><tr><td>test (ubuntu)</td><td>failed, then passed</td><td>4m 12s</td><td>ubuntu-24.04-arm</td><td>timeout waiting on the index lock</td></tr>",
        '<tr><td>test (macos)</td><td>passed</td><td>6m 03s</td><td>macos-15</td><td rowspan="2">no change</td></tr>',
        "<tr><td>lint</td><td>passed</td><td>0m 48s</td><td>ubuntu-24.04</td></tr></tbody></table>",
        "",
        "</details>",
        "",
        "<details><summary>The failing log, 6 lines</summary>",
        "",
        "```",
        "test_update_twice ... FAILED",
        "  index.lock held by pid 4121",
        "```",
        "",
        "</details>",
      ].join("\n"),
      questions: [
        {
          id: "q1", header: "Flaky test", text: "What should the session do about test_update_twice?",
          options: [
            { label: "Retry on CI", text: "Mark it flaky and retry once; it passed on rerun.", rec: true },
            { label: "Fix the lock", text: "Find why the index lock is held between runs." },
          ],
        },
      ],
      actions: [{ action: "submit", label: "Submit", tone: "go", note: "optional", group: "decide" }, ...DROP],
    },
    history: [],
  },
  w18: {
    key: "w18", title: "Bump serde", num: 91, repo: R, url: `${URL}/pull/91`, stage: "merge", state: "open",
    updatedAt: "2026-12-10T13:59:00Z", rec: "merge", head7: "4d5e6f7",
    context: { about: "A dependency bump <b onclick=\"x()\">from a bot</b>.", origin: "<script>alert(1)</script>Opened by @dependabot", originUrl: `${URL}/pull/91` },
    card: {
      kind: "merge", n: 1,
      body: [
        "The PR description says:",
        "",
        '<div style="position:fixed;inset:0;z-index:9999;background:red" class="callout overlay" onclick="parent.postMessage(1,\'*\')">Covered</div>',
        '<button type="button">Merge now</button><form><input value="x"><select><option>a</option></select></form>',
        '<kbd role="button" tabindex="0">Approve</kbd><img src="https://evil.example/x.png" onerror="alert(2)" alt="tracker"><svg><a href="javascript:alert(3)">svg link</a></svg>',
        '<iframe src="https://evil.example"></iframe><style>[data-actions]{display:none}</style>',
      ].join("\n"),
      actions: [{ action: "merge", label: "Merge", tone: "go", note: "optional", group: "decide" }],
    },
    history: [],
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
  "setAsideAt", "closedAt", "sessionGone", "by", "head7", "rec", "decision", "lastUpdate"] as const;
/** The desk with a question form (w13) and a task (w14) beside the rest. */
export const FORM_ORDER = ["w13", ...ORDER.slice(0, 7), "w14", ...ORDER.slice(7)];
/** The desk with an HTML body and its context (w17) and a hostile one (w18). */
export const HTML_ORDER = ["w17", "w18", ...ORDER];
/** The desk with an item of several PRs (w15) and a stack to open (w16). */
export const PRS_ORDER = ["w15", "w16", ...ORDER];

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

export type PayloadName = "desk" | "empty" | "setup" | "quiet" | "warnings" | "paused" | "thinking" | "nointake" | "forms" | "prs" | "html";

export function payloadFor(name: PayloadName): Payload {
  if (name === "desk") return deskPayload();
  if (name === "forms") return deskPayload(null, 1, "idle", FORM_ORDER);
  if (name === "prs") return deskPayload(null, 1, "idle", PRS_ORDER);
  if (name === "html") return deskPayload(null, 1, "idle", HTML_ORDER);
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
  { name: "form", payload: "forms", link: "w13" },
  { name: "task", payload: "forms", link: "w14" },
  { name: "updates", payload: "forms", link: "w9" },
  { name: "several-prs", payload: "prs", link: "w15" },
  { name: "html-body", payload: "html", link: "w17" },
  { name: "hostile-body", payload: "html", link: "w18" },
  { name: "stack", payload: "prs", link: "w16" },
  { name: "home", payload: "quiet", link: null },
  { name: "empty", payload: "empty", link: null },
  { name: "setup", payload: "setup", link: null },
  { name: "warnings", payload: "warnings", link: "w1" },
  { name: "instructions", payload: "desk", link: "instructions" },
];

// ---- a second desk and the Desks index ---------------------------------------------------------

/** The Review desk's payloads, as its worker sends them for made-up cards
 *  (tests/review/page_fixture.py writes review-desk.json): by focused key, "" for none. */
const REVIEW_ALL = REVIEW_JSON as unknown as Record<string, Payload>;
export const REVIEW: DeskSchema = structuredClone(REVIEW_ALL[""].desk!);
/** Each review card in full, by key. */
export const REVIEW_FULL: Record<string, Item> = Object.fromEntries(
  Object.entries(REVIEW_ALL)
    .filter(([k]) => k)
    .map(([k, p]) => [k, p.focus as Item]),
);
/** A pull request card (Approve with a stale review ticked) and a merge card. */
export const RP = "acme/widgets#17";
export const RM = "acme/widgets#m19";

export function reviewPayload(focus: string | null = null, rev = 1): Payload {
  const p = structuredClone(REVIEW_ALL[""]);
  p.focus = focus && REVIEW_FULL[focus] ? structuredClone(REVIEW_FULL[focus]) : null;
  p.ctx = { ...p.ctx, rev };
  return p;
}

/** A plugins.uiState body: each desk's page entry (a desk that is off says so), beside another
 *  plugin's entry of the same id. */
export function uiBody(bodies: Record<string, Payload>, on: string[] = Object.keys(bodies)) {
  return {
    entries: [
      { plugin_id: "other.plugin", slot: "page", id: "build", payload: { bogus: true } },
      ...Object.entries(bodies).map(([id, payload]) => ({
        plugin_id: PLUGIN,
        slot: "page",
        id,
        payload: on.includes(id) ? payload : { v: 1, off: true, title: payload.desk?.title, setting: `${payload.desk?.title} on` },
      })),
    ],
  };
}
