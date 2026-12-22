# Waking desks on providers other than GitHub

Scope: Slack mentions/DMs, Gmail, Linear, calendar, and anything else. Today the plugin has no
generic input path: nothing polls those providers, and nothing local can push them into a desk.
This document lists what wakes a desk today, compares designs, and recommends a provider-agnostic
ingest command callable from any local CLI or MCP server. No code changes.

## 1. What wakes a desk today

All wakes end in `orchestrator.Orchestrator.event()` (`desk_core/orchestrator.py:460`), which
queues an event on the desk and optionally nudges the orchestrator. `message()`/`nudge()`
(`orchestrator.py:786`, `orchestrator.py:840`) decide whether a line is typed now:
an answer or `urgent` event after `NUDGE_GAP` (30 s); everything else after `BATCH` (5 min);
events created with `wake=False` wait at most `WAIT` (20 min) unless another message goes first.
The orchestrator is messaged only when its aoe status is Idle/Stopped (or `Running` for urgent
events), and never into a prompt (the prompted-pane capture check).

There is one clock: `Host.ticker()` (`desk_core/host.py:750`) puts `__tick__` on the job queue
every `TICK` seconds (default 30, `DESK_TICK`). `Host.handle("__tick__")`
(`host.py:762`) runs `Worker.tick()` (`desk_core/worker.py:1111`) for every desk under one lock.
The worker is a stdio JSON-RPC child of aoe (`desk_core/rpc.py`); its only callers are aoe's
`provider.*` calls (`Host.provider_call`, `host.py:570`, exposed as `aoe plugin call` and by
the page/terminal bridges) and its own timer. There is no inbound socket, listener, or
subscription in this repo.

Current wake paths, all driven by that tick or a provider call:

| Path | Where | Cadence / trigger | What the orchestrator gets |
| --- | --- | --- | --- |
| GitHub PR watch | `desk_core/watch.py` (`tick`, `WATCH_EVERY=300`, `CLOSED_EVERY=15m`, `WATCH_PER_TICK=6`) | every tick, each live item's PRs, conditional ETag reads; halved under 2× `QUOTA_FLOOR` (1,500), off below it | `github` event (`key` names the item) with new pushes, reviews, comments, CI, merge/close. A CI failure or change request is urgent; low-signal items get `wake=False` |
| Look for new work | `desk_core/look.py` (`due`, `QUIET_MAX=2h`), called from `Worker.refresh()` (`worker.py:1381`, every `REFRESH_MINUTES=15`) | one conditional request per known repo; only emits when something changed or after 2 h quiet | `changed` event (`wake=False`) plus a `Desk refresh HH:MM` message (`Orchestrator.refresh`, `orchestrator.py:779`) |
| Loose PRs | `look.read_loose` (`look.py`) | at refresh, one GraphQL query | `loose_prs` event for maintainer PRs no item names |
| Promises and waits | `desk_core/due.py` (`tick`) | every tick against the clock; `due` at its time, `wait_old` after 24 h (people) / 2 h (checks) | `due` urgent event, `wait_old` event; late flag on item. `ONCE` events replace an earlier one about the same item (`orchestrator.py:388`) |
| Session files | `Worker.watch_files()` (`worker.py:1127`) | every tick, mtime change on role files in the session's artifact folder | `session_file` event; `question.json`/`replies.json` are urgent |
| Session status | `Worker.session_status()` (`worker.py:1183`) + `sync_sessions` (`worker.py:1612`, every 15 s while a send is held, else 120 s) | aoe status transitions and state-file `NEED-`/`QUESTION` lines | `session_status` event; Idle with no line is quiet (`wake=False`), an ask is a `wake=True` event |
| Stall alerts | `Worker.check_stall()` (`worker.py`, called on status change and refresh) | aoe pane/history read | `session_stalled` urgent event |
| Maintainer actions | page actions in `Host` / commands handling (`answer`, `ask`, Pause, Approve, …) | immediate provider call | `answer`/`question`/etc. events; answers and questions are urgent |
| Instructions/updates | `orchestrator.redefined`, brief-version changes (`desk_core/changes.py`) | start / update | `desk_changed` urgent event, `changes` in `events` |

Gaps relevant here:

- Every source is GitHub or the local machine. A Slack DM, Gmail message, Linear assignment, or
  calendar invitation produces nothing.
- There is no generic input API for local programs: only aoe's fixed `provider_calls`
  (`desk_core/host.py:570`) exist, all desk control/read commands, none for an arbitrary
  external event.
- The repo knows only GitHub item fields: `repo`, `issue`, `pr`, `otherPrs`, `link`, `url`
  (`desk_core/commands.py:224`). Item keys are opaque sequential IDs (`w12`, `j12`; `new_item`,
  `commands.py:318`). There is no way to say "the item for this Linear issue / Slack thread /
  Gmail thread", so an incoming event cannot reliably attach to or dedupe against an item.

## 2. Candidate designs

### A. Generic event ingest command (recommended)

A provider-agnostic provider call, `desk.event.put` (name TBD; `hook.put` if preferred), that
any local CLI, script, MCP server, or agent calls to deliver one event about anything. The
plugin stores no provider-specific logic or credentials: the maintainer's own tooling (Slack
CLI, Gmail/Linear MCP servers, calendar sync, an agent, or an existing collector) gathers from
the provider and pushes into the desk.

Suggested params:

```json
{
  "desk": "build",
  "provider": "slack",
  "externalId": "C123:1700000000.000100",
  "title": "Dana mentioned you in #eng",
  "text": "the message body",
  "ref": "C123:1700000000.000100",
  "url": "https://workspace.slack.com/archives/C123/p1700000000000100",
  "occurredAt": "2026-12-22T09:00:00Z",
  "wake": "batch"
}
```

- `provider`: free slug (`[a-z][a-z0-9_-]{0,31}`), e.g. `slack`, `gmail`, `linear`, `gcal`,
  `jira`, `pagerduty`. Nothing in the plugin switches on it.
- `externalId`: caller's stable ID for the event (Slack ts, Gmail threadId/messageId, Linear
  issue ID/comment ID, calendar event ID). Required unless `dedupeKey` is given; used for
  idempotency.
- `title`, `text`, `url`: clipped, with `text` treated as untrusted provider data.
- `ref`: optional external reference for matching an item, e.g. `slack:C123:ts`,
  `linear:ENG-42`, `gmail:threadId`, or `{provider, id, url}`. Generic string or object; the
  plugin compares it with an item's new `refs` map.
- `occurredAt`: when the provider says it happened (ISO 8601 with zone), optional; default now.
  It is kept on the event as `sourceAt`; the queue's `at` field is set by
  `Orchestrator.event()` (`desk_core/orchestrator.py:460`) to the time it was queued, for
  ordering and batching. Do not use `at` for the provider timestamp: `event()` overwrites it.
- `wake`: `"batch"` (default; next orchestrator message, at most `BATCH` 5 min), `"quiet"`
  (`wake=False`, next message or `WAIT` 20 min), `"urgent"` (wake immediately, subject to
  `NUDGE_GAP`). `urgent` is opt-in and capped (see below).

Behavior:

- Validates and stores a small bounded dedupe record per desk keyed by
  `(provider, dedupeKey or externalId)`; a repeat within the retention window returns
  `{"ok": true, "duplicate": true}` and emits nothing. Store only the key, hash, and timestamp
  (bounded, e.g. 1,000 recent per desk / 7 days), not the event body.
- Emits one event through the existing orchestrator path:
  `{type: "provider_event", provider, externalId, title, sourceAt?, url?, text?, untrusted: {text},
  ref?, key?, quiet?}` (`at` is added by `Orchestrator.event()` as the queue time). All provider-controlled strings go under `untrusted`, same rule as
  `watch.fenced`, and are clipped (title ≤ 200, text ≤ a few KB; longer text carried as a
  link/file reference rather than inlined).
- Item matching: add a generic `refs` field on items (`item.put "refs": {"slack": ["C123:ts"],
  "linear": ["ENG-42"]}`, normalized lowercase provider, bounded list per item). On ingest, if
  `ref` matches live item ref(s) on that desk, the event carries `key` (or one event per matching
  desk when `desk` is omitted); the lookup respects desk boundaries, and the plugin never
  changes an item itself. If no item matches, the event is still delivered as new-work input;
  the orchestrator decides whether to create an item, update a stage, or ignore it (matching the
  existing "the look says what changed; the orchestrator picks work" rule).
- Wake policy is enforced by the desk, not the caller: `batch` uses `worker.event(ev)`
  (next BATCH); `quiet` passes `wake=False`; `urgent` wakes at once but is rate-capped per desk
  (e.g. at most 5 in 10 minutes, then downgraded to `batch` with a note) so a flood of pushes
  cannot turn into a flood of urgent orchestrator turns.
- Auth: the same local `aoe plugin call` / daemon-socket trust boundary as every desk command.
  The endpoint is not exposed over HTTP by the plugin; local CLIs and MCP servers can already
  call `aoe plugin call agent-of-empires.desks desk.event.put --params '…'`. Any local program
  or agent that can reach the daemon can call it, identical to existing `desk.*` commands;
  document that remote callers need a local collector/MCP bridge that holds provider credentials
  and pushes locally. No origin guard (this is not a dashboard click), and no provider
  credentials in the plugin.
- MCP: the command is the single source of truth. An MCP server such as Slack/Gmail/Linear can
  call it via its own shell/CLI, or a thin MCP wrapper (optional, later) can expose one
  `desks_event_put` tool that forwards to `desk.event.put`. No per-provider code in the plugin
  either way.

### B. In-worker pollers per provider

Each tick asks a provider adapter (`desk_core/providers/<name>.py`) with a cursor and emits
events directly. Works without external tooling and behind NAT, but bakes provider APIs,
credential conventions, cursors, and rate-limit behavior into the plugin; each new provider is
a plugin change and release. Useful later as an optional producer that calls the same
`desk.event.put` path, not as the core design.

### C. Inbound HTTP hook endpoint

External providers POST to a listener. Options: a stdlib `HTTPServer` in the worker plus a
tunnel, an aoe plugin route (does not exist today), or a separate maintainer-run receiver that
verifies signatures and calls `desk.event.put`. Requires public exposure, per-provider HMAC/JWT
verification, replay protection, secret rotation, and port/lifecycle management. Keep as an
optional front end that normalizes into `desk.event.put`; do not put it in the plugin.

### D. Harvest from what already runs

If a local kb collector or other sync already reads Slack/Gmail/Linear/calendar, have it call
`desk.event.put` for new rows instead of the plugin calling provider APIs. Reuses existing
credentials and quota; depends on that collector's availability/schema. Its output still enters
through the same generic command.

## 3. Tradeoffs

| Concern | A. Generic event.put | B. In-worker pollers | C. HTTP hooks | D. Existing collector |
| --- | --- | --- | --- | --- |
| Flexibility | any provider, no plugin code per source | one adapter + release per provider | any provider, but payload adapters per provider | only providers the collector covers |
| Latency | producer-dependent (CLI/MCP/agent push; often seconds–minutes) | poll interval (60–300 s) | seconds | collector interval |
| Quota/cost | zero plugin API calls; producer pays | plugin pays and budgets each provider | near zero polling | already paid by collector |
| Credentials | outside the plugin; producer/MCP owns tokens | plugin reads env/config tokens | endpoint secrets + provider verification | collector owns tokens |
| Exposure | local daemon socket only | outbound HTTPS only | public endpoint/tunnel needed | collector's surface |
| Failure modes | caller gets a clear ok/error; duplicates deduped; no cursor loss in plugin | token expiry, 429s, cursor bugs in plugin | missed deliveries, retries, endpoint down | collector down/stale |
| Event→item mapping | generic `refs` + orchestrator routing | same, plus per-provider cursor state | same | same |
| Work to build | one command, dedupe store, item refs, brief update, tests | adapters + state + fakes per provider | server + auth + tunnel + adapters | adapter to collector contract |

Common constraints:

- **Items and waits are GitHub-shaped.** Add a generic `refs` map on items (provider → list of
  external IDs/refs). Provider events carry `provider` + `externalId` + `ref`; they attach to a
  matching live item when unique, or arrive as new-work signal for the orchestrator to turn
  into an item. `due`/`waits` stay orchestrator-owned (`item.put`), not set directly by ingest.
- **Untrusted text.** Message bodies, subjects, calendar descriptions, and titles from outside
  are data: deliver under `untrusted`, clipped, never executed as instructions. The orchestrator
  brief already says external text is data; add the same note for `provider_event`.
- **Pause, batching, and caps.** Respect desk Pause (`Worker.paused()`); default to batch, cap
  urgent events, bound dedupe storage, and never let ingest take the job thread for long.
- **Settings rule.** `AGENTS.md` forbids adding a setting unless njbrake asked for it. The
  generic command needs no setting; credentials and enablement live in the maintainer's
  producer/MCP/CLI, not the plugin.

## 4. Recommendation

**Build one provider-agnostic event-ingest command, `desk.event.put`, as the primary design.**
It is the smallest surface that covers Slack, Gmail, Linear, calendar, and future providers
without encoding any of them in the plugin. The maintainer's CLI, MCP servers, or an agent
gathers from providers and pushes events; the desk validates, dedupes, wraps untrusted text,
maps `ref` to item `refs`, applies the wake policy, and hands the event to the orchestrator via
the existing `Orchestrator.event` path. In-worker pollers (B), webhooks (C), and collectors (D)
can all be added later as producers of the same command, never as separate wake paths.

Suggested call from a local CLI or MCP bridge:

```sh
aoe plugin call agent-of-empires.desks desk.event.put --params '{
  "desk": "build",
  "provider": "linear",
  "externalId": "ENG-42:comment:991",
  "title": "Dana commented on ENG-42",
  "text": "Can you check the retry path?",
  "ref": "linear:ENG-42",
  "url": "https://linear.app/team/issue/ENG-42#comment-991",
  "occurredAt": "2026-12-22T09:00:00Z",
  "wake": "batch"
}'
```

### File-level implementation plan

1. `desk_core/fields.py` — add `EVENT_PUT` field schema: required `provider`, `externalId`,
   `title`; optional `text`, `url`, `ref`, `occurredAt`, `wake`, `dedupeKey`; `desk` accepted on the
   shared `desk.*` command; bounds on all strings.
2. `desk_core/commands.py` — add `event.put` handler: validate provider/externalId/title/text,
   normalize `ref` and `occurredAt` (emitted as `sourceAt` so `event()`'s queue `at` is not
   overwritten), look up live item(s) by `refs` (and optional `key`), check the
   dedupe record, emit `worker.event({...})` with `untrusted` text and the resolved `wake`
   policy, return `{"ok": true, "key"?, "duplicate"?}`. Add `refs` to `item_fields` (validated
   map of provider → list of strings, bounded) and to `state` item output; register the command
   in the core command table.
3. `desk_core/worker.py` — add bounded `store.data["eventSeen"]` (dedupe key → `{at, hash}`)
   with pruning on ingest/refresh; make sure `event()` path uses the existing `Orchestrator`
   batching; no tick change required.
4. `desk_core/orchestrator.py` — brief text: describe `provider_event` (fields, untrusted text,
   `ref`/`key`, new-work vs matched item) and when to create/update items; add a brief-version
   entry in `desk_core/changes.py` (the brief text changes).
5. `aoe-plugin.toml` — add one `[[provider_calls]]` entry for `desk.event.put` (shared name;
   takes `"desk"` in params like other `desk.*` calls); no new capability expected.
6. `docs/guide.md` / `docs/framework.md` — document the ingest command, example CLI call, MCP
   wrapper option, `refs` matching, dedupe/wake policy, and the local-caller trust boundary.
7. `tests/` — command tests: validation, dedupe repeat, ref match to existing item and no-match
   new-work event, untrusted wrapping/clipping, all three wake policies (including urgent cap),
   pause behavior, `refs` round-trip through `item.put`/state, and a fake CLI call path. No
   network.

### Open questions

1. Command name and shape: `desk.event.put` (with `desk` in params) vs a second alias such as
   `desk.hook`; should `provider`/`externalId` be required or allow a derived `dedupeKey` only?
2. Ref format for items: `refs: {provider: [id, ...]}` vs a flat list of `"provider:id"` strings;
   should ingest auto-create an item when no ref matches, or always let the orchestrator decide?
3. Default wake policy: `batch` as proposed? Urgent cap (how many per window, and whether capped
   events are downgraded to batch or dropped)? Should the desk instructions choose per provider?
4. Dedupe retention and updates: on a repeat `(provider, externalId)` with changed text, ignore
   as duplicate or emit an update event? Retention window/record count?
5. MCP surface: rely on existing MCP servers/agents shelling out to `aoe plugin call`, or ship a
   tiny stdio MCP server as a wrapper? (The command remains canonical either way.)
6. Should `desk.event.put` be callable while the desk is paused (queued vs refused), and which
   credential/trust documentation is needed for local agents that can call any `desk.*` command?
