# Waking desks on providers other than GitHub

Scope: Slack mentions/DMs, Gmail, Linear, calendar, and anything else. Today the plugin has no
generic input path: nothing polls those providers, and nothing local can push them into a desk.
This document lists what wakes a desk today, compares designs, and recommends a small v1:
a provider-agnostic `desk.event.put` command callable from any local CLI. No code changes.

## 1. What wakes a desk today

All wakes end in `orchestrator.Orchestrator.event()` (`desk_core/orchestrator.py:460`), which
queues an event on the desk and optionally nudges the orchestrator. `message()`/`nudge()`
(`orchestrator.py:786`, `orchestrator.py:840`) decide whether a line may be typed now:
an answer or `urgent` event after `NUDGE_GAP` (30 s); everything else after `BATCH` (5 min);
events created with `wake=False` wait at most `WAIT` (20 min) unless another message goes first.
These are eligibility windows, not delivery deadlines: a nonurgent event waits while the
orchestrator is Running, and a paused desk, a prompted/held session, or unsent text in its input
box can defer the nudge further. The orchestrator is messaged only when its aoe status is
Idle/Stopped (or `Running` for urgent events), and never into a prompt.

`Orchestrator.event()` stamps every event with `at = iso(now())` as its queue time. Any provider
timestamp must therefore use another field (e.g. `sourceAt`), never `at`, or it is silently
overwritten.

There is one clock: `Host.ticker()` (`desk_core/host.py:750`) puts `__tick__` on the job queue
every `TICK` seconds (default 30, `DESK_TICK`). `Host.handle("__tick__")`
(`host.py:762`) runs `Worker.tick()` (`desk_core/worker.py:1111`) for every desk under one lock.
The worker is a stdio JSON-RPC child of aoe (`desk_core/rpc.py`); its callers are aoe's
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
- Items are GitHub-shaped: `repo`, `issue`, `pr`, `otherPrs`, `url` (`link` on `item.put`,
  `desk_core/commands.py:224`, mapped to `url`). Item keys are opaque sequential IDs (`w12`,
  `j12`; `new_item`, `commands.py:318`). There is no dedicated external-reference map; an
  event can only find an item by the URL both already carry.

## 2. Candidate designs, in context

### A. Generic ingest command `desk.event.put` (recommended v1)

One provider-agnostic provider call that any local CLI can call to deliver one event about
anything. The plugin stores no provider-specific logic or credentials: a CLI, script, MCP
server, or agent gathers from the provider and pushes into the named desk. Details in §3.

### B. In-worker pollers per provider

Each tick asks a provider adapter (`desk_core/providers/<name>.py`) with a cursor and emits
events directly. Works without external tooling and behind NAT, but bakes provider APIs,
credential conventions, cursors, and rate-limit behavior into the plugin; each new provider is
a plugin change and release. Useful later only as a producer of `desk.event.put`.

### C. Inbound HTTP hook endpoint

External providers POST to a listener: a stdlib `HTTPServer` in the worker plus a tunnel, an
aoe plugin route (does not exist today), or a separate maintainer-run receiver that verifies
signatures and calls `desk.event.put`. Requires public exposure, per-provider HMAC/JWT
verification, replay protection, secret rotation, and port/lifecycle management. Keep as an
optional front end that normalizes into `desk.event.put`; do not put it in the plugin.

### D. Harvest from what already runs

If a local kb collector or other sync already reads Slack/Gmail/Linear/calendar, have it call
`desk.event.put` for new rows instead of the plugin calling provider APIs. Reuses existing
credentials and quota; depends on that collector's availability/schema. Its output still enters
through the same generic command.

| Concern | A. Generic event.put | B. In-worker pollers | C. HTTP hooks | D. Existing collector |
| --- | --- | --- | --- | --- |
| Flexibility | any provider, no plugin code per source | one adapter + release per provider | any provider, payload adapters per provider | only providers the collector covers |
| Latency | producer-dependent (push on its schedule) | poll interval (60–300 s) | seconds | collector interval |
| Quota/cost | zero plugin API calls; producer pays | plugin pays and budgets each provider | near zero polling | already paid by collector |
| Credentials | outside the plugin; producer owns tokens | plugin reads env/config tokens | endpoint secrets + provider verification | collector owns tokens |
| Exposure | aoe's provider-call surface (see §3 auth) | outbound HTTPS only | public endpoint/tunnel needed | collector's surface |
| Failure modes | clear ok/error, duplicates dropped | token expiry, 429s, cursor bugs in plugin | missed deliveries, retries, endpoint down | collector down/stale |
| Event→item mapping | match by item `url`; else orchestrator decides | same | same | same |

## 3. Recommended v1: `desk.event.put`

Per maintainer scope for the first version:

- **Command and fields:** shared `desk.event.put` with required `desk`, `provider`,
  `externalId`, `title`, and optional `text`, `url`. `desk` is required: `Host.provider_call`
  (`host.py:593`) resolves every shared `desk.*` command to one valid desk and refuses when it
  is missing or unknown, so there is no omitted-desk fan-out in v1.
- **No `refs` map:** do not add a new item field. Items already store `url` (from `item.put
  "link"`). Match an event to an item on that desk by exact URL: if exactly one live item has
  that `url`, the event carries its `key`; if none or several match, no key is carried and the
  orchestrator decides whether to create an item, attach it, or ignore it. The ingest handler
  never creates or edits items.
- **No `wake` choice for callers:** every event is batched. Any local program can call this, so
  none may interrupt a desk. Events go through `worker.event(ev)` without `urgent`; they join
  the next orchestrator message at most every `BATCH` (5 min) when the orchestrator is eligible
  (Idle/Stopped, not paused, not prompted/held). This is not a delivery guarantee while the
  orchestrator is Running or the desk is paused. No `NUDGE_GAP` path is exposed.
- **No MCP server:** `aoe plugin call` is enough; an MCP server or agent can shell out to it.

Suggested call:

```sh
aoe plugin call agent-of-empires.desks desk.event.put --params '{
  "desk": "build",
  "provider": "linear",
  "externalId": "ENG-42:comment:991",
  "title": "Dana commented on ENG-42",
  "text": "Can you check the retry path?",
  "url": "https://linear.app/team/issue/ENG-42#comment-991"
}'
```

Behavior:

- **Validation:** `desk` must be a known desk that is on (handled by `Host.provider_call`);
  `provider` a slug (`[a-z][a-z0-9_-]{0,31}`); `externalId` and `title` required and bounded;
  `text` and `url` optional and bounded (`url` must be an `https://` URL). Unknown fields are
  refused by `desk_core/fields.py`, as with other commands.
- **Dedupe:** keyed by `(provider, externalId)` per desk. A repeat drops the event and returns
  `{"ok": true, "duplicate": true}`; it is not queued again. The key is stored only after the
  event is accepted for delivery, so a refused event can be retried.
- **Queue capacity:** `Orchestrator.event()` keeps at most `MAX_EVENTS` (50) non-kept events
  (`orchestrator.py:26`, `capped` at `orchestrator.py:402`), and `Orchestrator.deliver()` drops
  older non-kept unacknowledged events (`orchestrator.py:496`). `desk.event.put` must not
  accept an event that would be evicted while its dedupe key is already recorded. The handler
  refuses with a retryable error (`{"ok": false, "error": "..."}`) when the desk's pending
  queue or unacknowledged provider events are at the cap, and provider events stay retryable
  (e.g. kept in `deliver` until acknowledged, bounded by the same cap) so an accepted event is
  either delivered or not deduped.
- **Untrusted content:** all provider-controlled strings go under `untrusted`, consistently:
  `{type: "provider_event", provider, externalId, untrusted: {title, text?, url?}, key?}`.
  `Orchestrator.event()` adds the queue `at`. Listeners and sessions treat everything under
  `untrusted` as data, never instructions, same rule as GitHub events. Clip title and text
  (title ≤ 200, text ≤ a few KB; longer content is referenced by `url`).
- **Auth and trust boundary:** `desk.event.put` is a provider call reached through aoe's daemon
  (`aoe plugin call`), with no plugin-side HTTP listener and no provider credentials stored in
  the plugin. Any local program or agent that can reach the daemon can call it; and per
  `docs/framework.md`, the dashboard access link/token under default token auth is enough to
  make provider calls too, so an access-link holder is also in scope. It has no dashboard
  origin guard (it is not a click). Operators who need to narrow that should serve aoe with
  `--auth passphrase`; the plugin cannot tell a local CLI from an access-link caller.
- **Paused desks:** the event is still queued (or refused if capped) but no orchestrator
  message is sent while paused; delivery resumes after Resume. Ingest itself is accepted while
  paused, matching other desk data writes; it never interrupts.

### Deferred (out of v1)

- `occurredAt`/`sourceAt` provider timestamp (must not be named `at`; see §1).
- Item `refs` map for matching beyond `url`.
- Caller-selected wake policy (`quiet`/`urgent`) and urgent rate caps.
- MCP server/wrapper (agents and MCP servers can call `aoe plugin call` directly).
- In-worker pollers, HTTP hooks, and collector adapters as producers of the same command.
- Optional `dedupeKey` when a provider has no stable event ID (v1 requires `externalId`).

## 4. Implementation plan (code PR)

The code PR then documents `desk.event.put` in `docs/guide.md`, per the maintainer.

1. `desk_core/fields.py` — add `EVENT_PUT` schema for `event.put`: required `provider`,
   `externalId`, `title`; optional `text`, `url`; `desk` is consumed/validated by the shared
   `desk.*` dispatch; bounds on all strings, `url` as `https://`.
2. `desk_core/commands.py` — add `event.put` handler: validate fields; look up the one live
   item on this desk whose `url` equals the event `url` (exact match, no redirects or
   normalization invented in v1); check the dedupe record keyed by `(provider, externalId)`;
   check queue/unacked capacity; emit `{type: "provider_event", provider, externalId,
   untrusted: {title, text?, url?}, ...(key ? {key} : {})}` through `worker.event(ev)`
   (batched, not urgent); record the dedupe key only once accepted; return `{"ok": true,
   "key"?, "duplicate"?}`. Register `event.put` in the core command table; change no item
   fields and add no `refs`.
3. `desk_core/worker.py` — bounded `store.data["eventSeen"]` per desk (key → timestamp),
   pruned on ingest/refresh; helper used by the handler. No tick change needed.
4. `desk_core/orchestrator.py` — keep accepted `provider_event`s until acknowledged (retain in
   `deliver` until `ack`, bounded by the same capacity check that refuses new ingests at the
   cap); expose the pending capacity check to the handler. No urgent path and no `ONCE` entry
   (each event is distinct; dedupe is in `event.put`).
5. `desk_core/orchestrator.py` brief + `desk_core/changes.py` — add a brief-version entry
   telling the orchestrator about `provider_event`, its `untrusted` payload, `key` when the
   item `url` matched, and that without a match it decides whether to make/attach an item.
6. `aoe-plugin.toml` — add one `[[provider_calls]]` entry for `desk.event.put` (timeout
   10000); no new capability.
7. `docs/guide.md` — user-facing command reference, CLI example, fields, URL matching, dedupe,
   batched delivery (and that batching is not a deadline while Running/paused/prompted), and
   the daemon/access-link trust boundary.
8. `tests/` — command tests: field validation, required `desk`, dedupe repeat returns
   `duplicate` and emits once, url match sets `key`, no/ambiguous match emits without `key`,
   untrusted shape/clipping, batched not urgent, paused desk, queue-cap refusal is retryable
   and not marked duplicate, acked/delivered retention, and a fake `aoe plugin call` path. No
   network.

## 5. Open questions

1. Dedupe retention: how many `(provider, externalId)` keys per desk and how long before a
   dropped repeat may be sent again?
2. URL matching details: exact string match in v1; should later matching normalize trailing
   slashes/tracking parameters, or match item `url` and maybe `originUrl`? What if two live
   items share a URL (v1 carries no key; keep or pick)?
3. Queue cap behavior: refuse with a retryable error as planned, or accept and let the
   orchestrator/event queue grow for provider events? What is the exact cap (shared with
   `MAX_EVENTS`, or separate)?
4. Paused desks: accept and queue (proposed) vs refuse until resumed?
5. Should the event also include a plain top-level `provider`/`externalId` (proposed) while
   `title`/`text`/`url` stay only under `untrusted`, and should `url` be inside or outside
   `untrusted`?
6. Are any of the deferred items wanted soon after v1: timestamp, `refs`, urgent/wake choices,
   MCP wrapper, or pollers/hooks?
