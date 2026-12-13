// Page payloads as review_desk/state.py builds them: summaries for every card, and the full
// card for whichever one the page asks to focus. Shared by the Playwright harness and Vitest.
import type { Card, Media, Orch, Payload } from "../src/types";

const FOOTER = "_Note: this review was drafted by Claude Opus 5.5 via back-and-forth with @alice. The reasoning and decisions are @alice's; the prose is Claude Opus 5.5's._";
const URL = "https://github.com/acme/widgets";
export const R = "acme/widgets";
/** A card key in acme/widgets: K("17"), K("i52"), K("ci"). */
export const K = (k: string) => `${R}#${k}`;
/** A card key's deep link value (review_desk/keys.py link_of). */
export const L = (k: string) => K(k).replace("/", "~").replace("#", "~");

/** Full cards by key; the summaries below are cut from these. */
export const FULL: Record<string, Card> = {
  [K("17")]: {
    key: K("17"), repo: R, kind: "pr", num: "17", state: "open", title: "Add --dry-run to aoe plugin update", author: "grace",
    url: `${URL}/pull/17`, head7: "c3d4e5f", rec: "approve", fit: "fits", verdict: "APPROVE",
    blocked: "erin's change request", session: "sess-17", updatedAt: "2026-12-10T13:40:00Z",
    checks: { state: "green", failing: [], pending: [] },
    brief: "**What:** `aoe plugin update --dry-run` prints the manifest diff and capability changes without installing.\n**Impact:** you see whether an update widens a plugin's grants before you approve it.\n**Verdict:** approve; two small nits, neither blocks.\n**Stale:** erin asked for a capability-diff test; it landed in c3d4e5f.",
    section: "needs_you", note: "Only you can unblock it; the author addressed erin.",
    what: "Adds a --dry-run flag to `aoe plugin update` that prints the manifest diff and the capability changes without installing.",
    impact: "Maintainers can see whether an update widens a plugin's grants before approving it.",
    fitNote: "Small, matches the plugin-trust direction in the roadmap.",
    findings: [
      "P3: src/plugin/update.rs:88 the diff header prints the old version twice",
      "P3: docs/plugins.md:140 mention that --dry-run exits 0 even when grants widen",
    ],
    stale: [{ login: "erin", head7: "a1b2c3d", why: "Asked for a test of the capability diff; added in c3d4e5f (tests/plugin_update.rs)." }],
    inline: [
      { path: "src/plugin/update.rs", line: 88, text: "The header prints `old_version` on both sides; the right side should be `new_version`." },
      { path: "docs/plugins.md", line: 140, text: "Worth one sentence that `--dry-run` exits 0 even when the grants widen, so scripts don't treat it as a gate." },
    ],
    qa: [{ q: "Does --dry-run touch the plugin dir at all?", a: "No. It reads the staged manifest into memory and never writes; update.rs:61 returns before the copy step." }],
    body: `Approve.\n\nTwo nits inline; neither blocks.\n\n- The diff header prints the old version on both sides.\n- The docs could say \`--dry-run\` exits 0 even when grants widen.\n\n${FOOTER}`,
  },
  [K("21")]: {
    key: K("21"), repo: R, kind: "pr", num: "21", state: "failed", title: "Faster tmux capture for large scrollback", author: "bob",
    url: `${URL}/pull/21`, head7: "9f8e7d6", rec: "request_changes", fit: "fits", verdict: "REQUEST_CHANGES",
    checks: { state: "failing", failing: ["Cargo Test (linux): failure"], pending: [] },
    brief: "**Verdict:** request changes for one bug: the last partial line is dropped when scrollback is a multiple of 4 KiB.\n**Checks:** the Linux tests fail on that bug.",
    session: "sess-21", updatedAt: "2026-12-10T13:55:00Z", section: "needs_you", stack: { on: 19, base: "tmux-chunks" },
    note: "Your request-changes post failed; the draft still stands.",
    result: "Error: gh: Validation Failed (HTTP 422): line 212 is not part of the diff. Redraft or hold.",
    decision: { action: "request_changes", reason: "" },
    what: "Captures tmux scrollback in 4 KiB chunks instead of one call, to cut the preview's first paint on big panes.",
    fitNote: "Fits: preview latency is a known complaint.",
    findings: [
      "P1: src/tmux/capture.rs:212 the chunk loop drops the last partial line when scrollback is a multiple of 4 KiB",
      "P2: src/tmux/capture.rs:190 no test covers a pane with exactly 0 lines",
    ],
    body: `Requesting changes for one bug.\n\n\`capture.rs:212\` drops the last partial line when the scrollback length is a multiple of 4 KiB; a test with a 8192-byte pane shows it.\n\n${FOOTER}`,
  },
  [K("i52")]: {
    key: K("i52"), repo: R, kind: "issue", num: "52", state: "open", title: "Sessions vanish from the sidebar after a sleep/wake on macOS",
    author: "heidi", url: `${URL}/issues/52`, opened: "2026-12-10T12:48:00Z", rec: "issue_reply", fit: "fits",
    session: "sess-i52", updatedAt: "2026-12-10T13:30:00Z", section: "needs_you",
    brief: "**What:** after a sleep the sidebar empties until the dashboard reloads; tmux still has the sessions.\n**Cause:** `web/src/lib/events.ts:44` clears the reconnect timer and never restarts it.\n**Verdict:** confirm, point at the line, and ask if they would like to send the fix.",
    note: "Outsider bug, cause confirmed, no insider reply yet.",
    what: "After the laptop sleeps, the sidebar shows no sessions until the dashboard reloads; tmux still has them.",
    checked: "Reproduced on main with a 30 s sleep: the SSE stream ends without an error event and the client never reconnects.",
    findings: ["P2: web/src/lib/events.ts:44 the reconnect timer is cleared on `visibilitychange` and never restarted"],
    related: "#3311 fixed the same symptom for the TUI in 1.24.",
    options: "Restart the timer on visibility, or reconnect on the next poll.",
    recNote: "Confirm, point at events.ts:44, and ask whether they'd like to send the fix.",
    body: `Thanks for the clear report. Reproduced on main: after a sleep the event stream ends without an error, and the reconnect timer in \`web/src/lib/events.ts:44\` is cleared on \`visibilitychange\` and never restarted.\n\nA fix is to restart the timer when the page becomes visible. Would you like to send a PR?\n\n${FOOTER.replace("review", "comment")}`,
  },
  [K("m40")]: {
    key: K("m40"), repo: R, kind: "merge", num: "40", state: "open", queue: true, title: "Bump ratatui to 0.30", author: "dave",
    url: `${URL}/pull/40`, head7: "4d5e6f7", rec: "merge", updatedAt: "2026-12-10T13:10:00Z", section: "needs_you",
    note: "Two maintainer approvals at head and green; nothing OS-sensitive.",
    what: "Moves to ratatui 0.30 and drops the vendored border patch.",
    checks: { state: "green", failing: [], pending: [], required: "passed" },
    recNote: "Approved at head and green.",
  },
  [K("s33")]: {
    key: K("s33"), repo: R, kind: "stale", num: "33", state: "open", title: "Configurable idle decay per profile", author: "niaj",
    url: `${URL}/pull/33`, head7: "8e9f0a1",
    rec: "stale_nudge", updatedAt: "2026-12-10T11:00:00Z", session: "sess-33", section: "needs_you",
    checks: { state: "green", failing: [], pending: [] },
    brief: "**Stale:** your change request from Nov 20 (tests for the profile override) has waited 16 days with no push or reply.\nNudge once now; close after another 14 days.",
    note: "Your change request has waited 16 days.",
    what: "Your change request from Nov 20: tests for the profile override.",
    stageNote: "16 days without a push or a reply after the change request.",
    recNote: "Nudge once; close after another 14 days.",
    body: `Checking in on this one: the change request from Nov 20 still stands (tests for the profile override). Are you still working on it? If not, no problem; say so and we'll take it from here.\n\n${FOOTER.replace("review", "comment")}`,
  },
  [K("ci")]: {
    key: K("ci"), repo: R, kind: "ci", num: "ci", state: "open", title: "Fork CI", rec: "ci_approve", updatedAt: "2026-12-10T13:50:00Z",
    section: "needs_you", note: "Read #58's workflow change before ticking it.",
    brief: "Approve #57 and #61: neither touches a workflow.\nRead #58 first: it changes `.github/workflows/ci.yml` to cache the cargo registry.",
    what: "Checks on fork PRs wait for a maintainer to approve each run; until then reviews see no CI.",
    recNote: "Approve the two that touch no workflow; read #58's workflow change first.",
    items: [
      { num: 57, title: "Fix typo in the README install section", author: "peggy", url: `${URL}/pull/57`, head7: "1a2b3c4", first: true, since: "2026-12-10T09:20:00Z" },
      { num: 58, title: "Cache cargo registry in CI", author: "niaj", url: `${URL}/pull/58`, head7: "5d6e7f8", risk: ".github/workflows/ci.yml", since: "2026-12-09T17:05:00Z" },
      { num: 61, title: "Make the session list sortable by last activity", author: "olivia", url: `${URL}/pull/61`, head7: "9a0b1c2", approved: true, since: "2026-12-10T12:40:00Z" },
    ],
  },
  [K("27")]: {
    key: K("27"), repo: R, kind: "pr", num: "27", state: "with_reviewer", title: "Plugin page: honour prefers-reduced-motion", author: "judy",
    url: `${URL}/pull/27`, head7: "77aa88b", session: "sess-27", rec: "approve", verdict: "APPROVE", fit: "fits",
    decision: { action: "send_back", reason: "Is the CSS change covered by a test?", at: "2026-12-10T13:58:00Z" },
    updatedAt: "2026-12-10T13:58:00Z", what: "Skips the plugin page's slide-in when the OS asks for reduced motion.",
    body: `Approve.\n\nThe animation now checks \`prefers-reduced-motion\` before it runs.\n\n${FOOTER}`,
  },
  [K("12")]: {
    key: K("12"), repo: R, kind: "pr", num: "12", state: "set_aside", title: "Experimental: remote sessions over QUIC", author: "mike",
    url: `${URL}/pull/12`, head7: "0c0c0c0", rec: "comment", verdict: "COMMENT", fit: "unclear", updatedAt: "2026-12-09T10:00:00Z",
    setAsideAt: "2026-12-09T10:00:00Z", session: "sess-12", body: `Comment.\n\n${FOOTER}`,
  },
  [K("m46")]: {
    key: K("m46"), repo: R, kind: "merge", num: "46", state: "open", queue: true, title: "Sandbox: mount the SSH agent socket read-only", author: "carol",
    url: `${URL}/pull/46`, head7: "46b46b4", rec: "merge", updatedAt: "2026-12-10T13:20:00Z", section: "waiting",
    note: "Waiting on the macOS test run.",
    checks: { state: "pending", failing: [], pending: ["Cargo Test (macos)"], required: "passed" },
    brief: "**Approvals:** bob and erin, at head.\n**Checks:** required ones passed; the macOS tests are still running and not required.",
  },
  [K("48")]: {
    key: K("48"), repo: R, kind: "pr", num: "48", state: "open", title: "Docs: list the theme tokens", author: "ivan",
    url: `${URL}/pull/48`, head7: "48c48c4", rec: "approve", fit: "fits", verdict: "APPROVE", updatedAt: "2026-12-10T12:10:00Z",
    session: "sess-48", section: "set_aside", note: "Fits; no P2+; bob is reviewing it.",
    what: "Adds a table of the theme tokens to docs/themes.md.", body: `Approve.\n\n${FOOTER}`,
  },
  [K("i55")]: {
    key: K("i55"), repo: R, kind: "issue", num: "55", state: "open", title: "Flaky: plugin_update_test on Windows", author: "erin",
    url: `${URL}/issues/55`, rec: "issue_skip", updatedAt: "2026-12-10T12:30:00Z", session: "sess-i55", section: "set_aside",
    note: "An insider's CI-flake follow-up; your rules skip those.", body: "",
  },
  [K("9")]: {
    key: K("9"), repo: R, kind: "pr", num: "9", state: "done", title: "Docs: clarify sandbox mounts", author: "erin", doneAt: "2026-12-10T10:15:00Z",
    url: `${URL}/pull/9`, head7: "3e3e3e3", session: "sess-9", verdict: "APPROVE", updatedAt: "2026-12-10T10:15:00Z",
    decision: { action: "approve", dismiss: ["bob"] },
    result: "Dismissed bob's review. Posted an approval at 3e3e3e3 (review 4412).",
    body: `Approve.\n\nThe mount table now matches what the sandbox does.\n\n${FOOTER}`,
  },
  // the PR moved after the draft; the orchestrator put it in waiting
  [K("35")]: {
    key: K("35"), repo: R, kind: "pr", num: "35", state: "failed", title: "Retry plugin installs on a flaky network", author: "frank",
    url: `${URL}/pull/35`, head7: "35a35a3", movedTo: "35f35f3", headMoved: true, rec: "request_changes", verdict: "REQUEST_CHANGES",
    session: "sess-35", updatedAt: "2026-12-10T13:45:00Z", section: "waiting", again: { state: "waiting" },
    note: "New commits; a fresh look comes next.",
    result: "New commits: the PR is at 35f35f3, and the draft reviewed 35a35a3. The draft can't be posted.",
    what: "Retries a failed plugin download three times with backoff.",
    findings: ["P1: src/plugin/fetch.rs:77 a retry after a partial write appends to the old file"],
    recNote: "One P1: a retry corrupts the archive.",
    body: `Requesting changes: a retry after a partial download appends to the old file (fetch.rs:77).\n\n${FOOTER}`,
  },
  // the review session gave no draft the desk could read
  [K("36")]: {
    key: K("36"), repo: R, kind: "pr", num: "36", state: "failed", noDraft: true, title: "Show the plugin's grants on its settings page", author: "grace",
    url: `${URL}/pull/36`, head7: "36b36b3", session: "sess-36", updatedAt: "2026-12-10T13:35:00Z", section: "needs_you",
    again: { state: "waiting" }, note: "Its review gave no usable draft.",
    result: "Couldn't read the review session's draft: no fenced block in the worker's last message.",
  },
  // made before the facts were read (an older worker): no title, no author; a new review runs
  [K("37")]: {
    key: K("37"), repo: R, kind: "pr", num: "37", state: "failed", title: "#37", url: `${URL}/pull/37`, head7: "37c37c3",
    movedTo: "37d37d3", headMoved: true, updatedAt: "2026-12-10T13:30:00Z", section: "waiting",
    again: { state: "running", session: "sess-37b", head7: "37d37d3", since: "2026-12-10T13:52:00Z" },
    result: "New commits: the PR is at 37d37d3, and the draft reviewed 37c37c3. The draft can't be posted.",
    body: `Approve.\n\n${FOOTER}`,
  },
  // the quiet desk's (payloadFor("quiet")): watched, each waiting on someone else
  [K("44")]: {
    key: K("44"), repo: R, kind: "pr", num: "44", state: "open", title: "Keep the sidebar scroll position on refresh", author: "ivan",
    url: `${URL}/pull/44`, head7: "44a44a4", section: "waiting", waitOn: "author", note: "erin asked for a test; no push since.",
    verdict: "COMMENT", rec: "comment", updatedAt: "2026-12-10T12:00:00Z", body: `Comment.\n\n${FOOTER}`,
  },
  [K("45")]: {
    key: K("45"), repo: R, kind: "pr", num: "45", state: "open", title: "Bump tokio to 1.48", author: "dependabot",
    url: `${URL}/pull/45`, head7: "45b45b4", section: "waiting", checks: { state: "pending", pending: ["macos"] },
    note: "Waiting on the macOS run.", verdict: "APPROVE", rec: "approve", updatedAt: "2026-12-10T12:10:00Z", body: `Approve.\n\n${FOOTER}`,
  },
  // review sessions closed (payloadFor("closed")): one closed, one being brought back, one
  // brought back; a card revised after Send back; a card with media from its PR description
  [K("38")]: {
    key: K("38"), repo: R, kind: "pr", num: "38", state: "closed", title: "Cache the plugin index between refreshes", author: "olivia",
    url: `${URL}/pull/38`, head7: "38a38a3", rec: "request_changes", fit: "fits", verdict: "REQUEST_CHANGES",
    updatedAt: "2026-12-10T13:40:00Z", section: "needs_you", note: "One P2: the cache never expires.",
    closed: { at: "2026-12-10T13:50:00Z", session: "sess-38", was: "open", how: "session.lifecycle.changed trashed at 2026-12-10T13:50:00Z" },
    what: "Keeps the plugin index in memory between refreshes.",
    findings: ["P2: src/plugin/index.rs:54 the cached index never expires, so a yanked version stays installable"],
    body: `Requesting changes: the cached index never expires (index.rs:54), so a yanked version stays installable.\n\n${FOOTER}`,
  },
  [K("39")]: {
    key: K("39"), repo: R, kind: "pr", num: "39", state: "closed", title: "Shorter tmux pane titles", author: "peggy",
    url: `${URL}/pull/39`, head7: "39b39b3", rec: "approve", verdict: "APPROVE", updatedAt: "2026-12-10T13:52:00Z", section: "needs_you",
    closed: {
      at: "2026-12-10T13:42:00Z", session: "sess-39", was: "open", how: "session.lifecycle.changed trashed at 2026-12-10T13:42:00Z",
      revive: "asked",
    },
    what: "Cuts tmux pane titles to the session name.",
    body: `Approve.\n\n${FOOTER}`,
  },
  [K("31")]: {
    key: K("31"), repo: R, kind: "pr", num: "31", state: "open", title: "Plugin settings: validate the port field", author: "frank",
    url: `${URL}/pull/31`, head7: "31d31d3", rec: "request_changes", fit: "fits", verdict: "REQUEST_CHANGES", session: "sess-31",
    updatedAt: "2026-12-10T13:59:30Z", section: "needs_you", note: "Redrafted as a change request.",
    back: { kind: "revised", at: "2026-12-10T13:59:30Z" },
    checks: { state: "green", failing: [], pending: [] },
    what: "Rejects a port outside 1 to 65535 in the plugin settings form.",
    findings: ["P2: web/src/plugins/Settings.tsx:71 the check runs on blur only, so Enter submits an invalid port"],
    qa: [{ q: "Make this a change request: Enter still submits a bad port.", a: "Redrafted as a change request around Settings.tsx:71." }],
    body: `Requesting changes: pressing Enter submits the form before the port check runs (Settings.tsx:71).\n\n${FOOTER}`,
  },
  [K("47")]: {
    key: K("47"), repo: R, kind: "pr", num: "47", state: "open", title: "Remember the last profile per window", author: "heidi",
    url: `${URL}/pull/47`, head7: "47e47e4", rec: "approve", fit: "fits", verdict: "APPROVE", session: "sess-47",
    updatedAt: "2026-12-10T13:58:00Z", section: "needs_you", note: "Brought back: its review session is open again.", pinned: true,
    checks: { state: "green", failing: [], pending: [] },
    what: "Each dashboard window reopens on the profile it last showed.",
    recNote: "Small and tested; approve.",
    body: `Approve.\n\nThe profile is kept per window in session storage, so two windows no longer fight.\n\n${FOOTER}`,
  },
  [K("50")]: {
    key: K("50"), repo: R, kind: "pr", num: "50", state: "open", title: "Sidebar: a compact density toggle", author: "judy",
    url: `${URL}/pull/50`, head7: "50f50f5", rec: "comment", fit: "fits", verdict: "COMMENT", session: "sess-50",
    updatedAt: "2026-12-10T13:59:00Z", section: "needs_you", note: "UI change; screenshots and a video in the description.",
    checks: { state: "green", failing: [], pending: [] },
    brief: "**What:** a toggle in the sidebar header switches rows to a compact height.\n**Verdict:** comment; the toggle has no accessible name.",
    findings: ["P2: web/src/sidebar/Density.tsx:22 the toggle button has no accessible name"],
    body: `Looks good in the screenshots. One thing: the toggle at Density.tsx:22 needs an aria-label.\n\n${FOOTER}`,
  },
};

const SUMMARY_KEYS = [
  "key", "repo", "kind", "num", "title", "author", "url", "head7", "state", "rec", "recNote", "fit", "verdict", "blocked",
  "dismissOnly", "result", "doneAt", "decision", "session", "opened", "what", "draftFor",
  "updatedAt", "section", "note", "pinned", "headMoved", "queue", "reviewAgain",
  "checks", "movedTo", "again", "stack", "noDraft", "waitOn", "closed", "back", "setAsideAt",
] as const;

export function summary(c: Card): Card {
  const out: Record<string, unknown> = {};
  for (const k of SUMMARY_KEYS) if (c[k] !== undefined && c[k] !== "") out[k] = c[k];
  if (c.kind === "pr" && c.stale) out.stale = c.stale.map((s) => ({ login: s.login, head7: s.head7 }));
  if (c.kind === "ci") out.items = c.items;
  return out as unknown as Card;
}

/** A small data: PNG, as the worker inlines an image small enough to send. */
export const SAMPLE_PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAKAAAABkCAIAAACO1KzYAAABPElEQVR42u3bPQqDMBiAYU8inUQodCgOHRwceqhOPYGHdXHWvf4NGlPDA+8NHvgg+ZLs8ayjV73eClQGGDBgwIABAwYswAIswIABAwYMGDBgwIC1C7i8V9HLb4UCBRgwYMCAAQMGLMACLMCAAQMGDBgwYMCAtQ/4H9aFGAALcPiadogSYMDXB/5829MCDPiwuq6fZkQnMqJndafGgC8JvKL7YwwYMGDAgAEDBuyYBBjwqcDWhYmfgwHHvYsOfpMFOPFlA2DAgL3JAgwYMGABFmABBgwYMGDAgP1s8HUFsAALMGBPdjaf7AAGDNiIBizAAizAgAEDdkwCDNi60CwFLMACDBgwYMCAjwd2TAIM2Ig2ogEDBgwYMGDAgGXhL8CAAQMGDBgwYMCABViABRgwYMCAAQMGDNi6UIC10Ag/cfbBeU48yQAAAABJRU5ErkJggg==";

/** The worker's media for a focused card (top level in the payload, beside focus). */
export const MEDIA: Record<string, Media> = {
  [K("50")]: {
    key: K("50"),
    items: [
      { kind: "image", link: "https://github.com/user-attachments/assets/0b7f6c1e-3d2a-4f5b-8c9d-1e2f3a4b5c6d", src: SAMPLE_PNG, alt: "Compact rows, dark theme", caption: "Before: the old rows, dark theme", by: "frank", where: "description" },
      {
        kind: "video", link: "https://github.com/user-attachments/assets/7d1e0c2a-5b8f-4c1e-9a3d-2f6b8e4c1a90", poster: SAMPLE_PNG,
        why: "videos can't play inside aoe", caption: "Demo: collapsing and expanding a group", by: "frank", where: "description",
      },
      {
        kind: "image", link: "https://github.com/user-attachments/assets/a1b2c3d4-e5f6-4a7b-8c9d-0e1f2a3b4c5d", alt: "The whole sidebar at 1440px",
        why: "2.4 MB: too large to send to the page.", caption: "The whole sidebar at 1440px", by: "grace", where: "review comment",
      },
      { kind: "image", link: "https://github.com/user-attachments/assets/b2c3d4e5-f6a7-4b8c-9d0e-1f2a3b4c5d6e", src: SAMPLE_PNG, alt: "After the fix", caption: "After: compact rows, dark theme", by: "frank", where: "comment" },
    ],
  },
};

const STATUS = { lastPass: "2026-12-10T14:00:00Z", nextPass: "2026-12-10T14:15:00Z" };

/** The orchestrator's queue order: the payload's card order. */
const ORDER = ["17", "i52", "21", "m40", "s33", "36", "ci", "m46", "35", "37", "48", "i55", "27", "12", "9"].map(K);

const ORCH: Orch = {
  status: "idle", session: "orch-2", gen: 2, genStarted: "2026-12-10T09:00:00Z", turns: 14,
  at: "2026-12-10T14:01:00Z", queued: false,
};

export const ORCH_STATES: Record<string, Orch> = {
  idle: ORCH,
  thinking: { ...ORCH, status: "thinking", queued: true },
  unavailable: { ...ORCH, status: "unavailable", reason: "Could not reach the orchestrator: session not running" },
  starting: { status: "thinking", session: "orch-1", gen: 1, genStarted: "2026-12-10T14:00:00Z", turns: 1, at: null, queued: false },
};

const SESSIONS: Payload["sessions"] = [
  { id: "orch-2", title: "Orchestrator", role: "orchestrator", state: "idle" },
  { id: "orch-1", title: "Earlier orchestrator session", role: "orchestrator", state: "idle", retired: true },
  { id: "sess-17", title: "Review #17 at c3d4e5f", role: "review", kind: "pr", num: 17, state: "carded", card: K("17") },
  { id: "sess-i52", title: "Triage issue #52", role: "review", kind: "issue", num: 52, state: "carded", card: K("i52") },
  { id: "sess-27", title: "Review #27 at 77aa88b", role: "review", kind: "pr", num: 27, state: "running", card: K("27"),
    item: "Plugin page: honour prefers-reduced-motion", author: "judy", since: "2026-12-10T13:20:00Z" },
  { id: "sess-41", title: "Review #41 at 41e41e4", role: "review", kind: "pr", num: 41, state: "running",
    item: "Faster session list on big profiles", author: "heidi", since: "2026-12-10T13:48:00Z" },
  { id: "sess-9", title: "Review #9 at 3e3e3e3", role: "review", kind: "pr", num: 9, state: "carded", card: K("9") },
];

const SKIPS: Payload["skips"] = [
  { repo: R, kind: "pr", num: 64, reason: "Docs-only; bob approved at head." },
  { repo: R, kind: "issue", num: 63, reason: "Opened before your issue window." },
];

export function deskPayload(focus: string | null = null, rev = 1, orch: keyof typeof ORCH_STATES = "idle"): Payload {
  return {
    v: 1,
    status: STATUS,
    cards: ORDER.map((k) => summary(FULL[k])),
    orch: ORCH_STATES[orch],
    skips: SKIPS,
    sessions: SESSIONS,
    focus: focus && FULL[focus] ? FULL[focus] : null,
    omitted: 0,
    ctx: { rev, repos: [R], maintainer: "dave" },
  };
}

/** #17 drafted under another verdict, for the primary-button checks: the same card, so the
 *  three verdicts compare side by side. */
export function verdictHarness(verdict: "APPROVE" | "REQUEST_CHANGES" | "COMMENT") {
  const rec = { APPROVE: "approve", REQUEST_CHANGES: "request_changes", COMMENT: "comment" }[verdict];
  const first = { APPROVE: "Approve.", REQUEST_CHANGES: "Request changes.", COMMENT: "Comment." }[verdict];
  const c: Card = { ...FULL[K("17")], verdict, rec, body: FULL[K("17")].body!.replace(/^Approve\./, first) };
  const full = { ...FULL, [c.key]: c };
  const payload = deskPayload();
  payload.cards = payload.cards!.map((x) => (x.key === c.key ? summary(c) : x));
  return { payload, full };
}

/** The second watched repository of the two-repo scene. */
export const R2 = "acme/gadgets";
const MOVED = ["i52", "m46", "i55"];

/** Full cards for the two-repo scene: three of the cards live in acme/gadgets. */
export const FULL2: Record<string, Card> = Object.fromEntries(
  Object.values(FULL).map((c) => {
    const k = c.key.split("#")[1];
    if (!MOVED.includes(k)) return [c.key, c];
    const m = { ...c, repo: R2, key: `${R2}#${k}`, url: c.url?.replace(R, R2) };
    return [m.key, m];
  }),
);

export function multiPayload(): Payload {
  const p = deskPayload();
  const to = (k: string) => (MOVED.includes(k.split("#")[1]) ? `${R2}#${k.split("#")[1]}` : k);
  return {
    ...p,
    cards: ORDER.map((k) => summary(FULL2[to(k)])),
    sessions: p.sessions?.map((x) => (x.card ? { ...x, card: to(x.card) } : x)),
    ctx: { ...p.ctx, repos: [R, R2] },
  };
}

export const emptyPayload = (): Payload => ({
  v: 1,
  status: { lastPass: "2026-12-10T14:00:00Z" },
  cards: [],
  orch: ORCH_STATES.starting,
  skips: [],
  sessions: [SESSIONS[0]],
  focus: null,
  omitted: 0,
  ctx: { rev: 1, repos: [] },
});

export type PayloadName =
  | "desk"
  | "empty"
  | "thinking"
  | "unavailable"
  | "multi"
  | "paused"
  | "orch-failed"
  | "orch-blocked"
  | "no-projects"
  | "orch-settings"
  | "github-quota"
  | "warnings"
  | "quiet"
  | "closed"
  | "setup";

/** What aoe returns for an adapter older than it accepts (aoe 1.27.0's wording; generic package). */
export const STALE_AGENT = {
  code: "incompatible_agent_version",
  reason: "incompatible agent: @agentclientprotocol/claude-agent-acp 0.99.1 installed; aoe requires >=0.103.0.",
  hint: "npm install -g @agentclientprotocol/claude-agent-acp@latest, or aoe acp doctor --fix",
};

export function payloadFor(name: PayloadName): Payload {
  if (name === "empty") return emptyPayload();
  if (name === "setup") {
    // a fresh desk: no instructions yet, the orchestrator waiting to set it up
    const p = emptyPayload();
    return { ...p, orch: ORCH_STATES.idle, sessions: p.sessions, ctx: { ...p.ctx, setup: true } };
  }
  if (name === "quiet") {
    // nothing needs you: reviews running, cards waiting on others, a few decided
    const p = deskPayload();
    const keep = new Set(["m46", "35", "27", "12", "9"].map(K));
    return { ...p, cards: [...p.cards!.filter((c) => keep.has(c.key)), summary(FULL[K("44")]), summary(FULL[K("45")])], skips: [] };
  }
  if (name === "closed") {
    const p = deskPayload();
    return {
      ...p,
      cards: [...["31", "50", "47"].map((k) => summary(FULL[K(k)])), ...p.cards!, ...["38", "39"].map((k) => summary(FULL[K(k)]))],
    };
  }
  if (name === "multi") return multiPayload();
  if (name === "paused") {
    const p = deskPayload();
    return { ...p, ctx: { ...p.ctx, paused: "2026-12-10T14:05:00Z" } };
  }
  if (name === "orch-failed") {
    const p = deskPayload(null, 1, "thinking");
    return { ...p, orch: { ...p.orch, failure: STALE_AGENT } };
  }
  if (name === "orch-blocked") {
    const p = deskPayload();
    return { ...p, orch: { ...p.orch, status: "blocked", session: null, reason: STALE_AGENT.code, failure: STALE_AGENT, blocked: true } };
  }
  if (name === "orch-settings") {
    const p = deskPayload();
    const failure = {
      code: "unknown_model",
      reason: "aoe refused the orchestrator model big-2: claude does not offer it.",
      hint: "change the Orchestrator session settings on the plugin's settings page in aoe",
    };
    return { ...p, orch: { ...p.orch, status: "blocked", session: null, reason: failure.code, failure, blocked: true } };
  }
  if (name === "github-quota") {
    const p = deskPayload();
    return {
      ...p,
      status: {
        ...p.status,
        github: {
          state: "used_up",
          resetAt: "2026-12-10T15:42:00Z",
          detail: "Primary rate limit (core), HTTP 403, request id 0000:1111:2222: API rate limit exceeded for user.",
        },
        readErrors: [{ repo: "grace/gizmo", reason: "Not Found (HTTP 404)", detail: "gh: Not Found (HTTP 404) (request id 3333:4444)" }],
      },
    };
  }
  if (name === "warnings") {
    // the banner with three at once (stopped, a repo that failed, quota used up); paused and
    // cards left out are no warnings
    const q = payloadFor("github-quota");
    const p = payloadFor("orch-blocked");
    return { ...p, status: q.status, omitted: 3, ctx: { ...p.ctx, paused: "2026-12-10T14:05:00Z" } };
  }
  if (name === "no-projects") {
    const p = emptyPayload();
    return {
      ...p,
      orch: { ...p.orch, status: "no_projects", reason: "No registered projects in this aoe profile" },
      ctx: { ...p.ctx, noProjects: "No registered projects in this aoe profile" },
    };
  }
  return deskPayload(null, 1, name === "desk" ? "idle" : name);
}

/** The screenshot set: the card each one opens on through the deep link (null: the first that
 *  needs you). `busy` scenes use fixtures-busy.json, a real desk's payload
 *  with placeholder logins (tests/desk.spec.ts loads it). */
export const SCENES: { name: string; payload: PayloadName | "busy"; link: string | null }[] = [
  { name: "review", payload: "desk", link: L("17") },
  { name: "issue", payload: "desk", link: L("i52") },
  { name: "merge", payload: "desk", link: L("m40") },
  { name: "stale", payload: "desk", link: L("s33") },
  { name: "fork-ci", payload: "desk", link: L("ci") },
  { name: "failed-post", payload: "desk", link: L("21") },
  { name: "with-reviewer", payload: "desk", link: L("27") },
  { name: "hidden", payload: "desk", link: L("48") },
  { name: "set-aside", payload: "desk", link: L("12") },
  { name: "orch-thinking", payload: "thinking", link: L("17") },
  { name: "orch-unavailable", payload: "unavailable", link: L("m40") },
  { name: "empty", payload: "empty", link: null },
  { name: "setup", payload: "setup", link: null },
  { name: "two-repos", payload: "multi", link: `${R2.replace("/", "~")}~i52` },
  { name: "two-repos-list", payload: "multi", link: null },
  { name: "instructions", payload: "desk", link: "instructions" },
  { name: "paused", payload: "paused", link: L("17") },
  { name: "busy", payload: "busy", link: null },
  { name: "busy-pr", payload: "busy", link: L("6807") },
  { name: "busy-failed", payload: "busy", link: L("5058") },
  { name: "busy-merge", payload: "busy", link: L("m6683") },
  { name: "head-moved", payload: "desk", link: L("35") },
  { name: "no-draft", payload: "desk", link: L("36") },
  { name: "untitled", payload: "desk", link: L("37") },
  { name: "done", payload: "desk", link: L("9") },
  { name: "home", payload: "desk", link: "home" },
  { name: "home-quiet", payload: "quiet", link: null },
  { name: "closed", payload: "closed", link: L("38") },
  { name: "bringing-back", payload: "closed", link: L("39") },
  { name: "brought-back", payload: "closed", link: L("47") },
  { name: "revised", payload: "closed", link: L("31") },
  { name: "media", payload: "closed", link: L("50") },
];
