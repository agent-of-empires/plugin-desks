// Page payloads as desk_core builds them for the redesigned desks, with Build desk data:
// summaries for every item, and the full item for whichever one the page focuses. Shared by
// the Playwright harness and Vitest.
import type { DeskSchema, Item, Media, Orch, Payload, SessionPanes } from "../src/types";

export const PLUGIN = "agent-of-empires.desks";
export const R = "acme/widgets";
const URL = `https://github.com/${R}`;

/** The Build desk's schema. */
export const DESK: DeskSchema = {
  id: "build",
  title: "Build desk",
  prefix: "build",
  stages: [
    { id: "idea", label: "Idea" },
    { id: "plan", label: "Plan" },
    { id: "build", label: "Build" },
    { id: "demo", label: "Demo" },
    { id: "review", label: "Review" },
    { id: "merge", label: "Merge" },
    { id: "waiting", label: "Waiting", group: "waiting" },
    { id: "queued", label: "Queued", group: "queued" },
    { id: "done", label: "Done" },
  ],
};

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
    key: "w1", title: "Ship the theme fix", url: `${URL}/issues/74`, num: 74, repo: R, author: "grace", stage: "build", state: "open",
    note: "Two things before the PR.", updatedAt: "2026-12-10T13:57:00Z", session: "sess-w1",
    context: { about: "The light theme drew borders in the dark theme's colour.", origin: "Issue #74", originUrl: `${URL}/issues/74`, now: "The fix is committed on build/w1-theme." },
    card: {
      n: 2, body: "The fix is committed on build/w1-theme. Two things before the PR.",
      questions: [
        {
          id: "q1", header: "Push", text: "Push the branch now?",
          options: [
            { label: "Not yet", text: "Keep it local until the demo is recorded." },
            { label: "Push now", text: "The session pushes build/w1-theme to origin.", rec: true },
          ],
        },
        {
          id: "q2", header: "Who", text: "Who opens the PR?",
          options: [
            { label: "The session", text: "From its sandbox, with its own token." },
            { label: "You", text: "From your Mac." },
          ],
        },
        {
          id: "q3", header: "Checks", text: "Which checks should run first?", multi: true,
          options: [{ label: "lint" }, { label: "unit" }, { label: "e2e", text: "About 12 minutes." }],
        },
      ],
    },
    feed: [
      { at: "2026-12-10T12:10:00Z", by: "orch", text: "Started the session on build/w1-theme.", card: 1 },
      { at: "2026-12-10T12:40:00Z", by: "you", text: "Check the sidebar too, it has the same border." },
      { at: "2026-12-10T12:45:00Z", by: "orch", text: "Told the session; it fixed the sidebar in the **same commit**." },
    ],
    history: [
      { n: 1, at: "2026-12-10T12:00:00Z", body: "Start a session on #74?", buttons: [{ label: "Start", rec: true }, { label: "Not now" }],
        answer: { at: "2026-12-10T12:05:00Z", button: "Start" }, closed: "answered", closedAt: "2026-12-10T12:06:00Z",
        reports: [{ at: "2026-12-10T12:10:00Z", text: "Started the session on build/w1-theme." }] },
    ],
  },
  w2: {
    key: "w2", title: "Add --dry-run to aoe plugin update", url: `${URL}/issues/52`, num: 52, repo: R, author: "grace",
    stage: "plan", state: "open", note: "Plan ready: three steps, one risk.", updatedAt: "2026-12-10T13:40:00Z", session: "sess-w2",
    card: { n: 1, body: PLAN_BODY, buttons: [{ label: "Send back" }, { label: "Approve plan", rec: true }, { label: "Drop" }] },
    feed: [],
    history: [],
  },
  w3: {
    key: "w3", title: "Sidebar keeps its scroll on refresh", url: `${URL}/issues/44`, num: 44, repo: R, author: "ivan",
    stage: "demo", state: "open", note: "Demo recorded.", updatedAt: "2026-12-10T13:20:00Z", session: "sess-w3",
    card: { n: 3, body: "The recording scrolls, refreshes three times and lands on the same row. Does it look right to you? Say what you see." },
    feed: [],
    history: [],
  },
  w6: {
    key: "w6", title: "Sign in to grok", state: "open", updatedAt: "2026-12-10T13:58:00Z", note: "The release session waits on it.",
    card: {
      n: 1,
      body: "The release session needs grok signed in on this machine.\n\n1. Run `grok login` in a terminal.\n2. Approve the sign-in on your phone.",
      buttons: [{ label: "Done", rec: true }, { label: "Can't do it" }],
    },
    feed: [],
    history: [],
  },
  w7: {
    key: "w7", title: "A card too long for the page", num: 77, repo: R, url: `${URL}/issues/77`, stage: "plan", state: "open",
    updatedAt: "2026-12-10T13:30:00Z", session: "sess-w7",
    card: { n: 1, body: "", cut: true },
    feed: [],
    history: [],
  },
  w4: {
    key: "w4", title: "Bump ratatui to 0.30", url: `${URL}/pull/61`, num: 61, repo: R, author: "dave", stage: "merge", state: "answered",
    note: "Approved and green.", updatedAt: "2026-12-10T13:55:00Z",
    card: { n: 2, body: "Approved at head, checks green. Merge it?", buttons: [{ label: "Merge", rec: true }, { label: "Wait" }] },
    answer: { n: 2, at: "2026-12-10T13:55:00Z", button: "Merge", text: "Squash it, please." },
    feed: [],
    history: [],
  },
  w5: {
    key: "w5", title: "Plugin config format", url: `${URL}/issues/55`, num: 55, repo: R, stage: "build", state: "answered",
    updatedAt: "2026-12-10T13:50:00Z", session: "sess-w5",
    card: {
      n: 1, body: "The session needs a format for per-plugin config.",
      questions: [
        { id: "q1", header: "Format", text: "Which format?", options: [{ label: "JSON", rec: true }, { label: "TOML" }] },
        { id: "q2", header: "Where", text: "Where does it live?", options: [{ label: "Beside the plugin" }, { label: "In config.toml" }] },
      ],
    },
    answer: {
      n: 1, at: "2026-12-10T13:50:00Z",
      answers: [
        { id: "q1", header: "Format", question: "Which format?", picks: ["JSON"] },
        { id: "q2", header: "Where", question: "Where does it live?", picks: [], other: "Next to the manifest" },
      ],
    },
    feed: [],
    history: [],
  },
  w8: {
    key: "w8", title: "Show the session's branch in the sidebar", num: 70, repo: R, url: `${URL}/issues/70`, stage: "build",
    state: "active", note: "Working on step 2 of 3.", updatedAt: "2026-12-10T13:35:00Z", session: "sess-w8",
    context: { about: "The sidebar row shows the session's branch.", now: "Step 2 of 3.", sessions: [{ id: "sess-w8", role: "work", status: "Running" }] },
    feed: [
      { at: "2026-12-10T13:20:00Z", by: "orch", text: "Started step 1: the sidebar row reads the branch from the session." },
      { at: "2026-12-10T13:40:00Z", by: "orch", text: "Step 1 done; tests pass locally.", card: 1 },
      { at: "2026-12-10T13:50:00Z", by: "you", text: "Keep the branch name short on a phone." },
      { at: "2026-12-10T13:55:00Z", by: "orch", text: "Noted: it truncates past 24 characters on a phone." },
    ],
    history: [
      { n: 1, at: "2026-12-10T13:00:00Z", body: "Plan: three steps.", buttons: [{ label: "Approve plan", rec: true }, { label: "Send back" }],
        answer: { at: "2026-12-10T13:05:00Z", button: "Approve plan", text: "Go." }, closed: "answered", closedAt: "2026-12-10T13:06:00Z",
        reports: [{ at: "2026-12-10T13:20:00Z", text: "The session started step 1." }] },
    ],
  },
  w9: {
    key: "w9", title: "Retry flaky sandbox image pulls", stage: "idea", state: "active", updatedAt: "2026-12-10T13:59:00Z",
    note: "Looking into it.", context: { origin: "Your message: \"retry flaky sandbox image pulls\"" }, feed: [], history: [],
  },
  w10: {
    key: "w10", title: "Cache the plugin index", num: 90, repo: R, url: `${URL}/pull/90`, stage: "review", state: "active",
    updatedAt: "2026-12-10T13:30:00Z", note: "Waiting on CI.", feed: [], history: [],
  },
  w11: {
    key: "w11", title: "Fix the help text for aoe add", num: 40, repo: R, url: `${URL}/pull/40`, stage: "done", state: "done",
    result: "Merged as 4d5e6f7.", updatedAt: "2026-12-10T09:00:00Z", closedAt: "2026-12-10T09:00:00Z", feed: [],
    history: [
      { n: 1, at: "2026-12-09T10:00:00Z", body: "**Plan**: reword the help text in two places.", closed: "answered", closedAt: "2026-12-09T10:05:00Z",
        answer: { at: "2026-12-09T10:04:00Z", summary: "Approve plan" }, reports: [{ at: "2026-12-09T11:00:00Z", text: "Started sess-w11 on build/w11." }] },
      { n: 2, at: "2026-12-09T15:00:00Z", body: "Open the PR?", questions: [{ id: "q1", header: "Draft", text: "Open as a draft?", options: [{ label: "Yes" }, { label: "No" }] }],
        closed: "answered", closedAt: "2026-12-09T15:10:00Z", answer: { at: "2026-12-09T15:09:00Z", summary: "Draft: No", text: "Ready for review." },
        reports: [{ at: "2026-12-09T15:20:00Z", text: "Opened #40." }] },
      { n: 3, at: "2026-12-10T08:30:00Z", body: "Merge #40?", closed: "ended", closedAt: "2026-12-10T09:00:00Z",
        reports: [{ at: "2026-12-10T09:00:00Z", text: "Merged as 4d5e6f7." }] },
    ],
  },
  w17: {
    key: "w17", title: "Cache the plugin index", num: 90, repo: R, url: `${URL}/pull/90`, stage: "review", state: "open",
    updatedAt: "2026-12-10T13:58:00Z", session: "sess-w17",
    context: {
      about: "`aoe plugin update` reads the whole plugin index on every run, about 4 s on a slow link. This caches it for an hour, so an update you repeat starts at once.",
      origin: "Your message: \"plugin update is slow, cache the index\"",
      now: "The work session pushed the cache and is waiting on CI; one test is <mark>flaky</mark>.",
      sessions: [{ id: "sess-w17", role: "work", status: "Waiting" }],
    },
    feed: [
      { at: "2026-12-10T13:40:00Z", by: "orch", text: "Pushed the cache; 212 tests pass." },
      { at: "2026-12-10T13:57:00Z", by: "orch", text: "CI: `test_update_twice` failed once, passed on rerun.", card: 2 },
    ],
    card: {
      n: 2,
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
    },
    history: [
      { n: 1, at: "2026-12-10T13:00:00Z", body: "Cache the index for an hour under `~/.cache/aoe`?", buttons: [{ label: "Approve plan", rec: true }, { label: "Send back" }],
        answer: { at: "2026-12-10T13:10:00Z", button: "Approve plan" }, closed: "answered", closedAt: "2026-12-10T13:12:00Z",
        reports: [{ at: "2026-12-10T13:20:00Z", text: "Told the session to start; it is on build/w17-cache." }] },
    ],
  },
  w18: {
    key: "w18", title: "Bump serde", num: 91, repo: R, url: `${URL}/pull/91`, stage: "merge", state: "open",
    updatedAt: "2026-12-10T13:59:00Z",
    context: { about: "A dependency bump <b onclick=\"x()\">from a bot</b>.", origin: "<script>alert(1)</script>Opened by @dependabot", originUrl: `${URL}/pull/91` },
    card: {
      n: 1,
      body: [
        "The PR description says:",
        "",
        '<div style="position:fixed;inset:0;z-index:9999;background:red" class="callout overlay" onclick="parent.postMessage(1,\'*\')">Covered</div>',
        '<button type="button">Merge now</button><form><input value="x"><select><option>a</option></select></form>',
        '<kbd role="button" tabindex="0">Approve</kbd><img src="https://evil.example/x.png" onerror="alert(2)" alt="tracker"><svg><a href="javascript:alert(3)">svg link</a></svg>',
        '<iframe src="https://evil.example"></iframe><style>[data-actions]{display:none}</style>',
      ].join("\n"),
      buttons: [{ label: "Merge", rec: true }, { label: "Wait" }],
    },
    feed: [],
    history: [],
  },
  w20: {
    key: "w20", title: "Answer the review on #6858", num: 6858, repo: R, url: `${URL}/pull/6858`, stage: "review", state: "open",
    updatedAt: "2026-12-10T13:58:30Z", session: "sess-w20",
    context: { about: "The plugin index cache PR got a review round.", origin: "PR #6858", now: "The session drafted a reply to each comment." },
    watch: { pr: 6858, state: "open", ci: "failure", approved: 1, changes: 1, at: "2026-12-10T13:58:00Z",
      todo: "PR #6858 · The desk: fix CI, answer robin", more: ["PR #6858: open · CI failing · 1 approval · 1 review to answer (robin)"] },
    card: {
      n: 4, body: "The session drafted **3 replies** to the review on #6858. Post them all, or edit or skip any first.",
      buttons: [{ label: "Post all", rec: true }, { label: "Hold" }],
      replies: [
        { i: 1, pr: 6858, inReplyTo: 555, path: "src/index.rs", line: 42, body: "Fixed in abc1234: the cache now keys on the profile.",
          quote: { by: "carol", text: "This key has no profile in it, so two profiles read one cache." } },
        { i: 2, pr: 6858, commentUrl: `${URL}/pull/6858#issuecomment-9`, body: "Good catch. The TTL is now a setting, default 15 minutes.",
          quote: { by: "dave", text: "Why 15 minutes? Can it be set?" } },
        { i: 3, pr: 6858, body: "Rebased on main; CI is green." },
      ],
    },
    feed: [],
    history: [
      { n: 3, at: "2026-12-10T11:00:00Z", body: "Two replies to the first round.", replies: 2, buttons: [{ label: "Post all", rec: true }],
        answer: { at: "2026-12-10T11:05:00Z", button: "Post all", summary: "Post all; replies: 1 edited" }, closed: "answered",
        closedAt: "2026-12-10T11:06:00Z", reports: [{ at: "2026-12-10T11:10:00Z", text: "Posted: [reply](https://github.com/acme/widgets/pull/6858#discussion_r1)" }] },
    ],
  },
  w12: {
    key: "w12", title: "Rewrite the TUI in a new toolkit", stage: "done", state: "dropped", result: "Dropped: out of scope.",
    updatedAt: "2026-12-10T08:00:00Z", closedAt: "2026-12-10T08:00:00Z", feed: [], history: [],
  },
  w40: {
    key: "w40", title: "Keep the old config keys for a release", num: 150, repo: R, url: `${URL}/pull/150`, author: "heidi", stage: "waiting",
    state: "active", note: "Heidi answers the review.", updatedAt: "2026-12-10T12:10:00Z",
    context: { about: "A contributor's PR that keeps the old keys working.", now: "Waiting for Heidi's next push." },
    feed: [], history: [],
  },
  w41: {
    key: "w41", title: "Publish the package on a new index", num: 151, repo: R, url: `${URL}/issues/151`, stage: "waiting",
    state: "active", note: "The index reviews the name.", updatedAt: "2026-12-10T11:50:00Z", feed: [], history: [],
  },
  w42: {
    key: "w42", title: "Sort the plugin list by last use", num: 152, repo: R, url: `${URL}/issues/152`, stage: "queued",
    state: "active", note: "After the config PR.", updatedAt: "2026-12-10T11:40:00Z", feed: [], history: [],
  },
  w30: {
    key: "w30", title: "Shelved parser split", num: 140, repo: R, url: `${URL}/pull/140`, author: "sam", stage: "review",
    state: "active", parked: true, note: "Waiting on the author.", updatedAt: "2026-12-10T13:40:00Z",
    context: { about: "The parser split is set aside until the author answers.", now: "Parked." },
    feed: [], history: [],
  },
  w31: {
    key: "w31", title: "Theme tokens", num: 141, repo: R, url: `${URL}/pull/141`, author: "robin", stage: "review",
    state: "open", parked: true, note: "A card is still open.", updatedAt: "2026-12-10T13:50:00Z",
    context: { about: "Theme tokens are parked, and a card is still open.", now: "Needs a decision." },
    watch: {
      pr: 141, state: "open", ci: "success", approved: 0, changes: 1, at: "2026-12-10T13:49:00Z",
      todo: "PR #141 · The desk: make the changes robin asked for",
      more: ["PR #141: open · CI passing · changes requested by robin, nothing pushed since"],
      moves: [{ by: "robin", state: "CHANGES_REQUESTED", at: "2026-12-10T12:00:00Z", commit: "aaa", headMoved: false, youPosted: false }],
    },
    card: {
      n: 1, body: "Robin asked for a change on the token names, and nothing has been pushed since.",
      buttons: [{ label: "Leave it parked", rec: true }, { label: "Unpark" }],
    },
    feed: [], history: [],
  },
  w32: {
    key: "w32", title: "Push after review", num: 142, repo: R, url: `${URL}/pull/142`, author: "robin", stage: "review",
    state: "active", note: "Head moved.", updatedAt: "2026-12-10T13:55:00Z",
    context: { about: "A push landed after robin's review.", now: "In review." },
    watch: {
      pr: 142, state: "open", ci: "pending", approved: 0, changes: 1, at: "2026-12-10T13:54:00Z",
      todo: "PR #142: open · CI running", more: ["PR #142: open · CI running · pushed since robin's review"],
      moves: [{ by: "robin", state: "CHANGES_REQUESTED", at: "2026-12-10T11:00:00Z", commit: "bbb", headMoved: true, youPosted: false }],
    },
    feed: [], history: [],
  },
  // began as an issue, and has its PR now
  w33: {
    key: "w33", title: "Keep the sort order after a restart", num: 120, repo: R, url: `${URL}/issues/120`, author: "grace",
    stage: "review", state: "open", note: "PR open, CI green.", updatedAt: "2026-12-10T13:56:00Z", session: "sess-w33",
    prUrl: `${URL}/pull/143`,
    context: { about: "The session list forgets its sort order when aoe restarts.", origin: "Issue #120", originUrl: `${URL}/issues/120`, now: "The PR is open." },
    watch: { pr: 143, state: "open", ci: "success", approved: 1, changes: 0, at: "2026-12-10T13:55:00Z", todo: "PR #143: open", more: ["PR #143: open · CI passing · 1 approval"] },
    card: { n: 2, body: "The PR is approved and its checks pass. Merge it?", buttons: [{ label: "Merge", rec: true }, { label: "Wait" }] },
    feed: [], history: [],
  },
  w34: {
    key: "w34", title: "Cache the plugin index per profile", num: 151, repo: R, url: `${URL}/pull/151`, author: "dana",
    stage: "review", state: "open", note: "Reviewed: one blocking bug.", updatedAt: "2026-12-10T13:57:00Z", session: "sess-w34",
    context: { about: "Dana's PR keeps the plugin index on disk between runs.", origin: "Opened by @dana", now: "The review is drafted." },
    watch: { pr: 151, state: "open", ci: "success", approved: 0, changes: 0, at: "2026-12-10T13:56:00Z", todo: "PR #151: open", more: ["PR #151: open · CI passing"] },
    card: {
      n: 2, body: "**Request changes.** Two profiles share one cache file, so one shows the other's plugins. The rest is sound, and its tests pass.",
      buttons: [{ label: "Request changes", rec: true }, { label: "Comment" }, { label: "Hold" }],
      replies: [
        { i: 0, kind: "review", pr: 151, body: "Two profiles share one cache file, so switching profiles shows the wrong plugins.\n\nPlease put the profile in the file's name and add a test that switches." },
        { i: 1, kind: "inline", pr: 151, path: "src/plugins/index.rs", line: 42, body: "This path has no profile in it." },
        { i: 2, kind: "inline", pr: 151, path: "src/plugins/index.rs", line: 88, body: "Nit: `unwrap_or_default` reads better here." },
        { i: 3, kind: "inline", pr: 151, path: "docs/plugins.md", body: "Say how long the cache lives." },
      ],
    },
    feed: [],
    history: [
      { n: 1, at: "2026-12-10T11:00:00Z", body: "**Comment.** A first look at the cache.", buttons: [{ label: "Comment", rec: true }, { label: "Hold" }],
        answer: { at: "2026-12-10T11:05:00Z", button: "Comment", review: "review text edited; comment 1 as drafted; comment 2 skipped", summary: "Comment; review text edited; comment 1 as drafted; comment 2 skipped" },
        closed: "answered", closedAt: "2026-12-10T11:06:00Z", reports: [{ at: "2026-12-10T11:10:00Z", text: "Posted the review on #151." }] },
    ],
  },
};

/** The session panes of item w1, as desk_core/panes.py makes them. */
export const PANES: Record<string, SessionPanes> = {
  w1: {
    ok: true, key: "w1", session: "sess-w1-abcdef",
    panes: {
      diff: {
        branch: "build/w1-theme", base: "main",
        text: "diff --git a/src/theme.css b/src/theme.css\n@@ -12,4 +12,4 @@\n-.card { border-color: #333; }\n+.card { border-color: var(--border); }\n+.sidebar { border-color: var(--border); }",
      },
      terminal: {
        session: "sess-w1-abcdef", status: "Running",
        text: "$ claude\n> Fix the borders in the light theme.\nUpdated src/theme.css and src/sidebar.css.\nTests: 3 passed.\n",
      },
      agent: {
        session: "sess-w1-abcdef",
        sessions: [{ id: "sess-w1-abcdef", role: "work", status: "Running", state: "running", live: true, current: true, title: "w1: Ship the theme fix" }],
      },
      links: {
        items: [{ label: "#74", url: "https://github.com/acme/widgets/issues/74" }, { label: "Pull request", url: "https://github.com/acme/widgets/pull/75" }],
        todo: "Checks pass; waiting for your answer.",
      },
    },
  },
};

// a full item's lastFeed is its newest feed line, as in its summary
for (const it of Object.values(FULL)) if (it.feed?.length) it.lastFeed = it.feed[it.feed.length - 1].at;

/** The demo card's media pick: an image, a video with its frame, a file. */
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

// each item's group, as the worker sends it (group_of in desk_core/state.py)
for (const it of Object.values(FULL)) {
  const ended = it.state === "done" || it.state === "dropped";
  const stage = DESK.stages!.find((s) => s.id === it.stage?.toLowerCase());
  it.group = it.state === "open" ? "need" : ended ? "done" : it.state === "answered" ? "wait" : it.parked ? "park" : stage?.group || "wait";
}

export const ORDER = ["w1", "w2", "w3", "w6", "w7", "w4", "w5", "w8", "w9", "w10", "w11", "w12"];
/** The desk with an HTML body and its context (w17) and a hostile one (w18). */
export const HTML_ORDER = ["w17", "w18", ...ORDER];
const SUMMARY = ["key", "title", "url", "num", "repo", "author", "stage", "state", "group", "parked", "note", "asks", "result", "updatedAt", "session",
  "closedAt", "sessionGone", "lastFeed", "line"] as const;

/** An answer in a line, as card.summary in desk_core/card.py makes it. */
function answerLine(a: {
  summary?: string; button?: string; text?: string; review?: string;
  answers?: { header: string; picks?: string[]; other?: string }[];
}): string {
  if (a.summary) return a.summary;
  const parts: string[] = a.button ? [a.button] : [];
  for (const x of a.answers || []) {
    const got = [...(x.picks || []), ...(x.other ? [`Other: ${x.other}`] : [])];
    parts.push(`${x.header}: ${got.join(", ")}`);
  }
  if (a.review) parts.push(a.review);
  if (!parts.length && a.text) parts.push("Reply: " + a.text.trim().split(/\s+/).join(" "));
  const s = parts.join("; ");
  return s.length <= 300 ? s : s.slice(0, 299) + "…";
}

/** An item's summary. */
export function summary(it: Item): Item {
  const out: Record<string, unknown> = {};
  for (const k of SUMMARY) if (it[k] !== undefined && it[k] !== "") out[k] = it[k];
  if (it.card) out.card = { n: it.card.n };
  if (it.state !== "done" && it.state !== "dropped") {
    if (it.answer) out.lastAnswer = { at: it.answer.at, summary: answerLine(it.answer) };
    else {
      const h = [...(it.history || [])].reverse().find((h) => h.answer);
      if (h?.answer) out.lastAnswer = { at: h.answer.at || h.closedAt, summary: answerLine(h.answer) };
    }
  }
  return out as unknown as Item;
}

const STATUS = { lastPass: "2026-12-10T14:00:00Z" };

export const ORCH_STATES: Record<string, Orch> = {
  idle: { status: "idle", session: "orch-2", gen: 2, genStarted: "2026-12-10T11:00:00Z", turns: 7, at: "2026-12-10T13:58:00Z" },
  thinking: { status: "thinking", session: "orch-2", gen: 2, genStarted: "2026-12-10T11:00:00Z", turns: 8, at: "2026-12-10T13:59:00Z", queued: true },
  blocked: {
    status: "blocked", reason: "create failed twice", session: null, gen: 2, blocked: true,
    failure: { code: "create_failed", reason: "The desk's aoe profile does not exist.", hint: "run aoe profile list on the computer that runs aoe to see the ones there are" },
  },
};

/** A short desk: an open card on a parked item, one parked row, and a PR pushed since a review. */
export function parkedPayload(focus: string | null = "w31") {
  return deskPayload(focus, 1, "idle", ["w31", "w8", "w32", "w30", "w11"]);
}

export const GROUPED = ["w1", "w2", "w8", "w10", "w40", "w41", "w42", "w30", "w11"];
/** A desk with items in every group. */
export const groupedPayload = (focus: string | null = null) => deskPayload(focus, 1, "idle", GROUPED);

/** The last lines of the items' updates, as `latest` in desk_core/state.py picks them. */
export const latestOf = (keys: string[], full = FULL): Payload["latest"] =>
  keys
    .flatMap((key) => (full[key].feed || []).slice(-2).map(({ at, by, text }) => ({ key, at, by, text: text.slice(0, 200) })))
    .sort((a, b) => b.at.localeCompare(a.at))
    .slice(0, 6);

export function deskPayload(focus: string | null = null, rev = 1, orch: keyof typeof ORCH_STATES = "idle", keys = ORDER): Payload {
  const f = focus ? FULL[focus] : undefined;
  return {
    v: 1,
    status: { ...STATUS },
    items: keys.map((k) => summary(FULL[k])),
    focus: f ? structuredClone(f) : null,
    omitted: 0,
    omittedDone: 0,
    ctx: {
      rev,
      paused: null,
      noProjects: null,
      setup: false,
      maintainer: "alice",
      folds: {},
      notify: false,
      every: null,
      everyAll: 0,
      orchSession: { own: {}, global: { agent: "claude", model: "" }, now: { agent: "claude", model: "" }, target: { agent: "claude", model: "" } },
      msgs: {},
      msgAt: {},
    },
    orch: ORCH_STATES[orch],
    sessions: [
      { id: "sess-w1", title: "w1 Ship the theme fix", key: "w1", role: "work", state: "idle", since: "2026-12-10T12:00:00Z" },
      { id: "sess-w8", title: "w8", key: "w8", role: "work", state: "running", live: true, since: "2026-12-10T12:00:00Z" },
      { id: "orch-2", title: "Build orchestrator", role: "orchestrator", state: "idle" },
    ],
    desk: structuredClone(DESK),
    latest: latestOf(keys),
    ...(f && MEDIA[f.key] ? { media: structuredClone(MEDIA[f.key]) } : {}),
  };
}

export type PayloadName = "desk" | "empty" | "setup" | "starting" | "failed" | "noproject" | "quiet" | "warnings" | "paused" | "thinking" | "html" | "replies" | "review";

export function payloadFor(name: PayloadName): Payload {
  if (name === "desk") return deskPayload();
  if (name === "html") return deskPayload(null, 1, "idle", HTML_ORDER);
  if (name === "review") return deskPayload(null, 1, "idle", ["w34", ...ORDER]);
  if (name === "replies") return deskPayload(null, 1, "idle", ["w20", ...ORDER]);
  if (name === "thinking") return deskPayload(null, 1, "thinking");
  if (name === "quiet") return deskPayload(null, 1, "idle", ["w4", "w5", "w8", "w9", "w10", "w11", "w12"]);
  if (name === "empty") {
    return deskPayload(null, 1, "idle", []);
  }
  if (name === "setup") {
    const p = deskPayload(null, 1, "idle", []);
    p.ctx!.setup = true;
    p.ctx!.step = { state: "ready", since: p.orch!.genStarted, session: p.orch!.session! };
    return p;
  }
  if (name === "starting" || name === "failed" || name === "noproject") {
    const p = deskPayload(null, 1, name === "failed" ? "blocked" : "idle", []);
    p.ctx!.setup = true;
    if (name === "starting") p.ctx!.step = { state: "starting", since: new Date(Date.now() - 12_000).toISOString() };
    else if (name === "failed")
      p.ctx!.step = {
        state: "failed", reason: "An on_create hook of aoe failed.", hint: "run aoe logs -n 50 on the computer that runs aoe to see why",
        log: [1, 2].map((n) => `12:0${3 + n}:1${n} orchestrator failed (create_failed: An on_create hook of aoe failed.); ${n} in a row`),
      };
    else {
      p.ctx!.noProjects = "No registered projects in this aoe profile";
      p.ctx!.step = { state: "failed", reason: "The desk has no project to start sessions in.", hint: "choose a folder", project: true, folders: ["/home/alice/src/widgets", "/home/alice/src/docs"] };
    }
    if (name !== "failed") p.orch = { status: name === "starting" ? "starting" : "no_projects", session: null, gen: 0 };
    return p;
  }
  if (name === "paused") {
    const p = deskPayload();
    p.ctx!.paused = "2026-12-10T13:00:00Z";
    return p;
  }
  // every warning at once
  const p = deskPayload(null, 1, "blocked");
  p.status = { ...STATUS, disk: { freeGB: 12, floorGB: 40, low: true }, sandboxDisk: { freeGB: 9, floorGB: 15, low: true, runtime: "Docker" } };
  return p;
}

/** The scenes the layout test opens: a payload and a deep link. */
export const SCENES: { name: string; payload: PayloadName; link: string | null }[] = [
  { name: "questions", payload: "desk", link: "w1" },
  { name: "buttons", payload: "desk", link: "w2" },
  { name: "reply", payload: "desk", link: "w3" },
  { name: "task", payload: "desk", link: "w6" },
  { name: "cut", payload: "desk", link: "w7" },
  { name: "sent", payload: "desk", link: "w4" },
  { name: "sent-form", payload: "desk", link: "w5" },
  { name: "active", payload: "desk", link: "w8" },
  { name: "done-history", payload: "desk", link: "w11" },
  { name: "html-body", payload: "html", link: "w17" },
  { name: "hostile-body", payload: "html", link: "w18" },
  { name: "replies", payload: "replies", link: "w20" },
  { name: "review", payload: "review", link: "w34" },
  { name: "home", payload: "quiet", link: null },
  { name: "empty", payload: "empty", link: null },
  { name: "setup", payload: "setup", link: null },
  { name: "noproject", payload: "noproject", link: null },
  { name: "nostart", payload: "failed", link: null },
  { name: "warnings", payload: "warnings", link: "w1" },
  { name: "instructions", payload: "desk", link: "instructions" },
];

// ---- a change to the desk instructions ----------------------------------------------------------

const RERUN = "\n- Rerun a failed CI job once without asking.";
const RULES_BEFORE = `## Sessions

- Start work sessions sandboxed, on Claude.

## Asking first

- Post only what I approved on a card.
- Open a PR or merge only after my answer.${RERUN}`;
export const RULES_NOW = RULES_BEFORE.replace("Open a PR or merge only after my answer.", "Merge only after my answer; open a draft PR without asking.");
const v = (id: number, at: string, by: string, kind: string, why: string, text: string, diff: string) => ({ id, at, by, kind, why, text, diff });
/** the harness's history for them, newest last */
export const RULES_VERSIONS = [
  v(1, "2026-12-08T09:10:00Z", "orchestrator", "orchestrator", "Set up with the maintainer", RULES_BEFORE, "+## Sessions"),
  v(2, "2026-12-09T16:10:00Z", "orchestrator", "orchestrator", "Drop the rerun rule", RULES_BEFORE.replace(RERUN, ""), "@@ -8,2 +8 @@\n-- Rerun a failed CI job once without asking."),
  v(3, "2026-12-09T16:40:00Z", "you", "restore", "Restored version 1", RULES_BEFORE, "@@ -8 +8,2 @@\n+- Rerun a failed CI job once without asking."),
  v(4, "2026-12-10T13:20:00Z", "orchestrator", "orchestrator", "Draft PRs without asking", RULES_NOW,
    "@@ -8 +8 @@\n-- Open a PR or merge only after my answer.\n+- Merge only after my answer; open a draft PR without asking."),
];

// ---- a second desk -----------------------------------------------------------------------------

export const REVIEW: DeskSchema = { id: "review", title: "Review desk", prefix: "review", stages: [{ id: "review", label: "Review" }, { id: "merge", label: "Merge" }] };
/** A pull request to review and one to merge: keys with / and #, as the Review desk names them. */
export const RP = "acme/widgets#17";
export const RM = "acme/widgets#m19";
export const REVIEW_FULL: Record<string, Item> = {
  [RP]: {
    key: RP, title: "Cache the plugin index", num: 17, repo: R, url: `${URL}/pull/17`, author: "erin", stage: "review", state: "open",
    updatedAt: "2026-12-10T13:00:00Z", card: { n: 1, body: "The draft review approves it.", buttons: [{ label: "Approve", rec: true }, { label: "Request changes" }] },
    feed: [], history: [],
  },
  [RM]: {
    key: RM, title: "Merge the cache PR", num: 19, repo: R, url: `${URL}/pull/19`, stage: "merge", state: "open",
    updatedAt: "2026-12-10T13:10:00Z", card: { n: 1, body: "Approved and green.", buttons: [{ label: "Merge", rec: true }] },
    feed: [], history: [],
  },
};

export function reviewPayload(focus: string | null = null, rev = 1): Payload {
  const p = deskPayload(null, rev, "idle", []);
  p.items = Object.values(REVIEW_FULL).map(summary);
  p.focus = focus && REVIEW_FULL[focus] ? structuredClone(REVIEW_FULL[focus]) : null;
  p.desk = structuredClone(REVIEW);
  p.sessions = [];
  p.orch = { ...p.orch, session: "orch-review" };
  return p;
}

/** A plugins.uiState body: the one page entry, with every desk's body (one that is off says so), beside another
 *  plugin's entry of the same id. `open` is the desk the worker knows a page to show; `acks` answers the pages'
 *  clicks. */
export function uiBody(
  bodies: Record<string, Payload>,
  on: string[] = Object.keys(bodies),
  open = Object.keys(bodies)[0],
  acks: Record<string, string> = {},
) {
  const rows = Object.entries(bodies).map(([id, b]) => {
    const need = (b.items || []).filter((x) => x.state === "open").length;
    return { id, title: b.desk!.title!, ...(!on.includes(id) ? { state: "off" as const } : need ? { need } : {}) };
  });
  const waiting = Object.entries(bodies)
    .filter(([id]) => on.includes(id))
    .flatMap(([id, b]) => (b.items || []).filter((x) => x.state === "open").map((x) => ({ desk: id, key: x.key, title: x.title, num: x.num, repo: x.repo, at: x.updatedAt, ask: x.note })));
  const desks = { rows, from: 0, total: rows.length, cards: waiting.length, need: waiting.length };
  const of = (id: string) => (on.includes(id) ? bodies[id] : { v: 1, off: true, id, title: bodies[id].desk?.title, turnOn: true });
  const payload = {
    v: 1, desks, waiting, acks, viewed: [open],
    bodies: Object.fromEntries(Object.keys(bodies).map((id) => [id, of(id)])),
  };
  return {
    entries: [
      { plugin_id: "other.plugin", slot: "page", id: "desks", payload: { bogus: true } },
      { plugin_id: PLUGIN, slot: "page", id: "desks", payload },
    ],
  };
}
