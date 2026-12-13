// End to end on a real aoe, desktop: every decision a card offers, timed from the click to
// what the maintainer sees, with the fake gh's write log as the record of what reached GitHub.
//
// What the maintainer sees after a click: the pressed button spins at once and the others go
// inert; once the worker has the decision the card leaves Needs you (to In progress, queued and
// then working while the orchestrator carries it out through the desk's guarded commands, then
// Done and set aside with its result) and the next card slides into place. The click itself
// writes nothing to GitHub: the fake orchestrator takes the decision and posts it.
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { dirname } from "node:path";
import { expect, test, type FrameLocator, type Page } from "@playwright/test";
import { agent, card, clickAndTimePending, deskCall, gh, K, L, REPO, RIG, rigSh, noteBox, openDesk, postAction, reads, shot, store, writes, writesFor } from "./rig";

const PENDING_MS = 100;
/** A decision posts in the orchestrator's next turn: aoe reports the fake Idle some seconds
 *  after its last turn ends, and the desk messages it then. */
const TURN_MS = 45_000;
const RESULT = /Posted|Merged|Added to the merge queue|approved \d+ run|Dismissed|nothing to approve/;

test.beforeEach(() => {
  gh({});
  agent({});
});

const row = (frame: FrameLocator, key: string) => frame.locator(`nav [data-key="${key}"]`);
const main = (frame: FrameLocator) => frame.getByRole("main", { name: "Card" });
const button = (frame: FrameLocator, name: string | RegExp) => main(frame).getByRole("button", { name, exact: typeof name === "string" });

/** The card is open in full: its draft is on screen and its buttons are live. */
async function opened(frame: FrameLocator, n: number | string) {
  await expect(main(frame).locator("article")).toHaveAttribute("aria-label", new RegExp(`#${n}$`));
  await expect(frame.getByText("Loading the full card…")).toHaveCount(0);
}

async function show(frame: FrameLocator, key: string, n: number | string) {
  await row(frame, key).click();
  await opened(frame, n);
}

/** Decided: the worker says done, and the card's row shows the result. Returns ms since t0. */
async function decided(frame: FrameLocator, key: string, t0: number) {
  await expect(row(frame, key)).toContainText(RESULT, { timeout: TURN_MS });
  const ms = Date.now() - t0;
  expect(card(key).state).toBe("done");
  return ms;
}

const reviewsOf = (n: number) => writesFor(n).filter((w) => w.method === "POST" && w.path.endsWith(`/pulls/${n}/reviews`));
const note = (s: string) => {
  test.info().annotations.push({ type: "timing", description: s });
  console.log(`timing: ${s}`);
};

const TONE: Record<string, string> = { APPROVE: "go", REQUEST_CHANGES: "stop", COMMENT: "say" };

async function postAndCheck(page: Page, n: number, label: string, event: string) {
  const { frame, errors } = await openDesk(page, L(n));
  await opened(frame, n);
  // the draft's verdict is the filled button, in its intent's colour
  const prim = main(frame).locator('[data-primary="true"]');
  await expect(prim).toHaveAccessibleName(label);
  await expect(prim).toHaveAttribute("data-tone", TONE[event]);
  await shot(page, `desktop-primary-${n}`);
  const shown = card(K(n)).body!;
  await expect(main(frame).getByText(shown.split("\n")[0], { exact: false }).first()).toBeAttached();
  const t0 = Date.now();
  const ms = await clickAndTimePending(page, label, { double: true });
  expect(ms, `${label} shows pending within ${PENDING_MS} ms`).toBeLessThan(PENDING_MS);
  const seen = await decided(frame, K(n), t0);
  const posted = reviewsOf(n);
  expect(posted, "one review on GitHub for a double click").toHaveLength(1);
  expect(posted[0].body).toMatchObject({ event, body: shown });
  note(`#${n} ${label}: pending after ${ms.toFixed(0)} ms, decided on screen after ${seen} ms`);
  expect(errors).toEqual([]);
  return frame;
}

test("a card the page has only in summary, clicked during a slow GitHub read: full card under 2 s, then the post", async ({ page }) => {
  test.setTimeout(180_000);
  const { frame } = await openDesk(page, L(17));
  await opened(frame, 17);
  // #33 is not open, recent or a neighbour: the page has its summary only
  expect((store() as { recent?: string[] }).recent || []).not.toContain(K(33));
  expect(store().focus).not.toBe(K(33));
  // every list read takes 4 s: a whole pass takes many seconds; the card's own reads stay quick
  gh({ latency_ms: { read: 4000 }, slow_match: "pulls?" });
  const from = reads().length;
  const last = store().status?.lastPass || "";
  expect((await postAction(page, { paused: true }, "desk.pause")).status).toBeLessThan(300);
  await expect.poll(() => store().paused, { timeout: 60_000 }).toBeTruthy();
  expect((await postAction(page, { paused: false }, "desk.pause")).status).toBeLessThan(300);
  // the catch-up pass is on its slow list read now
  await expect.poll(() => store().paused, { timeout: 10_000 }).toBeFalsy();
  await page.waitForTimeout(1500);
  try {
    const t0 = Date.now();
    await row(frame, K(33)).click();
    await opened(frame, 33);
    const full = Date.now() - t0;
    const t1 = Date.now();
    const pending = await clickAndTimePending(page, "Approve");
    await expect(main(frame).locator("[data-click-status]")).toHaveText("Queuing…");
    await expect(row(frame, K(33))).toContainText(/queued|working|Posted/);
    const inPass = (store().status?.lastPass || "") === last;
    const ms = await decided(frame, K(33), t1);
    note(`during a slow read: full card ${full} ms after the click, Queuing… after ${pending.toFixed(0)} ms, decided ${ms} ms after the click; the read pass still running: ${inPass}`);
    expect(inPass, "the decision was queued while the GitHub pass was still running").toBe(true);
    expect(full).toBeLessThan(2000);
    expect(pending).toBeLessThan(PENDING_MS);
    expect(ms, "carried out by the orchestrator in its next turn").toBeLessThan(TURN_MS);
    expect(reviewsOf(33)).toHaveLength(1);
  } finally {
    gh({});
    await expect.poll(() => (store().status?.lastPass || "") > last, { timeout: 120_000 }).toBe(true);
    console.log(`slow pass: ${reads().length - from} reads`);
  }
});

test("approve: pending at once, one review with the shown text, decided; a double click posts once", async ({ page }) => {
  const frame = await postAndCheck(page, 18, "Approve", "APPROVE");
  await shot(page, "desktop-approve-decided");
  // the decided card, opened again, offers nothing that posts
  await show(frame, K(18), 18);
  await expect(main(frame).getByRole("heading", { name: "Done", exact: true })).toBeVisible();
  await expect(button(frame, /^Approve/)).toHaveCount(0);
});

test("approve over a change request and dismiss it: one dismissal, one review", async ({ page }) => {
  const { frame } = await openDesk(page, L(17));
  await opened(frame, 17);
  const t0 = Date.now();
  expect(await clickAndTimePending(page, "Approve and dismiss erin's review", { taps: 3 })).toBeLessThan(PENDING_MS);
  await decided(frame, K(17), t0);
  expect(writesFor(17).map((x) => [x.method, x.path.replace("repos/acme/widgets/", "")])).toEqual([
    ["PUT", "pulls/17/reviews/501/dismissals"],
    ["POST", "pulls/17/reviews"],
  ]);
});

test("request changes and comment: each is the filled button on its card, and posts once with the shown text", async ({ page }) => {
  await postAndCheck(page, 21, "Request changes", "REQUEST_CHANGES");
  await postAndCheck(page, 22, "Comment", "COMMENT");
});

test("a gh failure: the guarded command says so and the orchestrator's retry posts once", async ({ page }) => {
  gh({ fail: [{ method: "POST", match: "/pulls/19/reviews", message: "gh: Server Error (HTTP 502)", times: 1 }] });
  const { frame } = await openDesk(page, L(19));
  await opened(frame, 19);
  const t0 = Date.now();
  expect(await clickAndTimePending(page, "Approve")).toBeLessThan(PENDING_MS);
  await decided(frame, K(19), t0);
  note(`gh failure then retry: decided after ${Date.now() - t0} ms`);
  expect(reviewsOf(19)).toHaveLength(1);
  expect(readFileSync(`${RIG}/state/orchestrator.log`, "utf8")).toContain("GitHub refused it: Server Error (HTTP 502)");
});

test("slow gh (8 s): clearly pending, the page stays usable, and the result shows when gh returns", async ({ page }) => {
  gh({ latency_ms: { write: 8000 } });
  const { frame } = await openDesk(page, L(20));
  await opened(frame, 20);
  const t0 = Date.now();
  expect(await clickAndTimePending(page, "Approve")).toBeLessThan(PENDING_MS);
  await expect(row(frame, K(20))).toContainText(/queued|working/, { timeout: 2000 });
  // working once the orchestrator takes the decision, in its next turn
  await expect(row(frame, K(20))).toContainText("working", { timeout: TURN_MS });
  note(`slow gh: working shown after ${Date.now() - t0} ms`);
  await shot(page, "desktop-slow-gh-working");
  // another card opens and works while this one waits on gh; this one offers no second post
  await show(frame, K(23), 23);
  await expect(button(frame, "Approve")).toBeEnabled();
  await show(frame, K(20), 20);
  await expect(main(frame).getByRole("heading", { name: "Working" })).toBeVisible();
  await expect(button(frame, /^Approve/)).toHaveCount(0);
  await expect(row(frame, K(20))).toContainText(RESULT, { timeout: TURN_MS });
  const posted = reviewsOf(20);
  expect(posted).toHaveLength(1);
  const lag = Date.now() - posted[0].t * 1000;
  note(`slow gh: decided ${Date.now() - t0} ms after the click, ${lag.toFixed(0)} ms after gh returned`);
  expect(lag, "the result shows soon after gh returns, not at the next slow poll").toBeLessThan(1500);
});

test("send back: a note comes back answered, a rewrite comes back revised; nothing posts until a decide", async ({ page }) => {
  const { frame } = await openDesk(page, L(23));
  await opened(frame, 23);
  await (await noteBox(frame, 23)).fill("Why rename it?");
  await expect(button(frame, "Approve")).toBeEnabled(); // a decision would take the note to the orchestrator
  expect(await clickAndTimePending(page, "Send back with note")).toBeLessThan(PENDING_MS);
  // the scripted session answers within a poll, so "with reviewer" may never be on screen
  await expect.poll(() => card(K(23)).back?.kind, { timeout: 30_000 }).toBe("answered");
  expect(JSON.stringify(card(K(23)).qa || "")).toContain("E2E answer to: Why rename it?");
  await expect(row(frame, K(23))).toContainText("answered");
  await show(frame, K(23), 23);
  await expect(main(frame).getByText("E2E answer to: Why rename it?")).toBeVisible();
  expect(await clickAndTimePending(page, "Rewrite as comment")).toBeLessThan(PENDING_MS);
  await expect.poll(() => card(K(23)).body || "", { timeout: 30_000 }).toContain("Redraft 1 as comment");
  expect(card(K(23)).back?.kind).toBe("revised");
  expect(reviewsOf(23)).toHaveLength(0);
  await show(frame, K(23), 23);
  await expect(main(frame).getByText(/Redraft 1 as comment/).first()).toBeAttached({ timeout: 30_000 });
  await expect(button(frame, "Approve")).toHaveCount(0);
  const t0 = Date.now();
  expect(await clickAndTimePending(page, "Comment", { double: true })).toBeLessThan(PENDING_MS);
  await decided(frame, K(23), t0);
  const posted = reviewsOf(23);
  expect(posted).toHaveLength(1);
  expect(posted[0].body).toMatchObject({ event: "COMMENT" });
  expect(String(posted[0].body!.body)).toContain("Redraft 1 as comment");
});

test("rewrite as decline: the reviewer drafts it, then one comment with it and the PR left open", async ({ page }) => {
  const { frame } = await openDesk(page, L(24));
  await opened(frame, 24);
  await (await noteBox(frame, 24)).fill("Telemetry is out of scope");
  expect(await clickAndTimePending(page, "Rewrite as decline")).toBeLessThan(PENDING_MS);
  await expect(async () => {
    await show(frame, K(24), 24);
    await expect(button(frame, "Post the decline")).toBeVisible({ timeout: 3000 });
  }).toPass({ timeout: 30_000 });
  await expect(main(frame).getByText(/Declining PR 24/).first()).toBeAttached();
  const t0 = Date.now();
  expect(await clickAndTimePending(page, "Post the decline", { double: true })).toBeLessThan(PENDING_MS);
  await decided(frame, K(24), t0);
  const w = writesFor(24);
  expect(w.map((x) => x.method + " " + x.path.replace("repos/acme/widgets/", ""))).toEqual(["POST issues/24/comments"]);
  expect(String(w[0].body!.body)).toContain("Declining PR 24");
});

test("a decision is queued and can be undone; with a note the orchestrator posts its adjusted text", async ({ page }) => {
  agent({ hold_decisions: true });
  let { frame } = await openDesk(page, L(34));
  await opened(frame, 34);
  await (await noteBox(frame, 34)).fill("Thank them for the benchmark");
  expect(await clickAndTimePending(page, "Approve")).toBeLessThan(PENDING_MS);
  await expect(row(frame, K(34))).toContainText("queued");
  expect(card(K(34)).decision).toMatchObject({ action: "approve", note: "Thank them for the benchmark" });
  await show(frame, K(34), 34);
  await expect(main(frame).getByRole("heading", { name: "Queued" })).toBeVisible();
  await shot(page, "desktop-queued");
  await button(frame, "Undo").click();
  await expect.poll(() => card(K(34)).state).toBe("open");
  expect(writesFor(34)).toHaveLength(0);
  // the orchestrator takes the next one: take, a dry run, then the post with the text it adjusted
  agent({});
  ({ frame } = await openDesk(page, L(34)));
  await opened(frame, 34);
  await (await noteBox(frame, 34)).fill("Thank them for the benchmark");
  const t0 = Date.now();
  expect(await clickAndTimePending(page, "Approve")).toBeLessThan(PENDING_MS);
  await decided(frame, K(34), t0);
  const posted = reviewsOf(34);
  expect(posted).toHaveLength(1);
  expect(posted[0].body).toMatchObject({ event: "APPROVE" });
  expect(String(posted[0].body!.body)).toContain("Adjusted to the note: Thank them for the benchmark.");
  expect(card(K(34)).result).toContain("adjusted to your note");
  await show(frame, K(34), 34);
  await expect(main(frame)).toContainText("Adjusted to the note: Thank them for the benchmark.");
});

test("merge: the orchestrator's merge card, one merge at the shown head", async ({ page }) => {
  const { frame } = await openDesk(page, L("m30"));
  await opened(frame, 30);
  const label = (await button(frame, /merge/i).first().getAttribute("aria-label")) || "";
  const t0 = Date.now();
  expect(await clickAndTimePending(page, label, { double: true })).toBeLessThan(PENDING_MS);
  await decided(frame, K("m30"), t0);
  const m = writes().filter((w) => w.method === "MERGE");
  expect(m).toHaveLength(1);
  expect(m[0].body).toMatchObject({ head: expect.stringMatching(/^a0030a0/) });
});

test("fork CI: only the PR with a held fork run is listed, and only that run is approved", async ({ page }) => {
  const { frame } = await openDesk(page, L("ci"));
  await expect(frame.getByRole("checkbox", { name: /#31/ })).toBeVisible();
  await expect(frame.getByRole("checkbox", { name: /#32/ })).toHaveCount(0); // review relay runs only
  await frame.getByRole("checkbox", { name: /#31/ }).check(); // it touches a workflow: not ticked by default
  await shot(page, "desktop-fork-ci");
  const t0 = Date.now();
  expect(await clickAndTimePending(page, "Approve CI runs for 1 PR", { double: true })).toBeLessThan(PENDING_MS);
  await decided(frame, K("ci"), t0);
  const runs = writes().filter((w) => w.path.includes("/actions/runs/"));
  expect(runs.map((w) => w.path)).toEqual(["repos/acme/widgets/actions/runs/7001/approve"]);
});

test("stale nudge and issue reply post one comment each", async ({ page }) => {
  let { frame } = await openDesk(page, L("s28"));
  await opened(frame, 28);
  let t0 = Date.now();
  expect(await clickAndTimePending(page, "Post nudge", { double: true })).toBeLessThan(PENDING_MS);
  await decided(frame, K("s28"), t0);
  expect(writesFor(28).map((w) => w.method)).toEqual(["POST"]);
  ({ frame } = await openDesk(page, L("i52")));
  await opened(frame, 52);
  t0 = Date.now();
  expect(await clickAndTimePending(page, "Post reply", { double: true })).toBeLessThan(PENDING_MS);
  await decided(frame, K("i52"), t0);
  expect(writesFor(52).filter((w) => w.path.endsWith("/comments"))).toHaveLength(1);
});

test("pause and resume", async ({ page }) => {
  const { frame } = await openDesk(page);
  const t0 = Date.now();
  expect(await clickAndTimePending(page, "Pause")).toBeLessThan(PENDING_MS);
  await expect(frame.getByRole("button", { name: "Resume" })).toBeVisible({ timeout: 3000 });
  note(`pause shown after ${Date.now() - t0} ms`);
  await expect.poll(() => store().paused).toBeTruthy();
  await shot(page, "desktop-paused");
  await frame.getByRole("button", { name: "Resume" }).click();
  await expect(frame.getByRole("button", { name: "Pause" })).toBeVisible({ timeout: 3000 });
  await expect.poll(() => store().paused).toBeFalsy();
});

test("instructions: the orchestrator's command saves them, and the page shows them after a reload", async ({ page }) => {
  const text = `E2E instructions ${Date.now()}`;
  const before = writes().length;
  expect(deskCall("desk.instructions.put", { text, why: "e2e" }).ok).toBe(true);
  await expect.poll(() => store().instructions).toBe(text);
  const { frame } = await openDesk(page, "instructions");
  await expect(frame.getByRole("article", { name: "Desk instructions" })).toContainText(text);
  expect(writes()).toHaveLength(before);
});

test("switching cards mid-post: the other card is live, and only the clicked one posts", async ({ page }) => {
  gh({ latency_ms: { write: 3000 } });
  const { frame } = await openDesk(page, L(25));
  await opened(frame, 25);
  const t0 = Date.now();
  expect(await clickAndTimePending(page, "Approve")).toBeLessThan(PENDING_MS);
  await show(frame, K(26), 26);
  await expect(button(frame, "Approve")).toBeEnabled();
  await decided(frame, K(25), t0);
  expect(reviewsOf(25)).toHaveLength(1);
  expect(reviewsOf(26)).toHaveLength(0);
});

test("the same decision sent twice at once, past the page's guard, posts once", async ({ page }) => {
  gh({ latency_ms: { write: 1000 } });
  await openDesk(page, L(29));
  const c = card(K(29));
  const params = { key: K(29), action: "approve", reason: "", seen: { updatedAt: c.updatedAt, head7: c.head7 } };
  const sent = await Promise.all([postAction(page, params), postAction(page, params)]);
  expect(sent.map((r) => r.status)).toEqual([202, 202]);
  await expect.poll(() => card(K(29)).state, { timeout: TURN_MS }).toBe("done");
  expect(reviewsOf(29)).toHaveLength(1);
});

test("reload mid-post: after the reload the card is posting or decided, never postable twice", async ({ page }) => {
  gh({ latency_ms: { write: 3000 } });
  const { frame } = await openDesk(page, L(26));
  await opened(frame, 26);
  const t0 = Date.now();
  expect(await clickAndTimePending(page, "Approve")).toBeLessThan(PENDING_MS);
  await page.reload();
  const again = (await openDesk(page, L(26))).frame;
  await expect(row(again, K(26))).toContainText(/queued|working|Posted/);
  await expect(button(again, "Approve")).toHaveCount(0);
  await decided(again, K(26), t0);
  expect(reviewsOf(26)).toHaveLength(1);
});

test("a read with nothing changed on GitHub: under 30 requests, almost all 304s", async ({ page }) => {
  test.setTimeout(300_000);
  await openDesk(page);
  // Resume forces a read; the first catches up with what earlier tests changed, the second finds
  // nothing new. Sent as the page's Pause and Resume buttons send them.
  const pass = async () => {
    await page.waitForTimeout(1100); // lastPass counts seconds, and a quiet read takes less than one
    const last = store().status?.lastPass || "";
    const from = reads().length;
    expect((await postAction(page, { paused: true }, "desk.pause")).status).toBeLessThan(300);
    await expect.poll(() => store().paused, { timeout: 60_000 }).toBeTruthy(); // after any read in progress
    expect((await postAction(page, { paused: false }, "desk.pause")).status).toBeLessThan(300);
    await expect.poll(() => store().paused, { timeout: 60_000 }).toBeFalsy();
    await expect.poll(() => (store().status?.lastPass || "") > last, { timeout: 60_000 }).toBe(true);
    return reads().slice(from);
  };
  await pass();
  const second = await pass();
  const fresh = second.filter((r) => r.status === 200).map((r) => r.path);
  console.log(`unchanged read: ${second.length} requests, ${fresh.length} counted: ${fresh.join(", ")}`);
  expect(second.length).toBeLessThan(30);
  expect(fresh.length).toBeLessThan(10);
});

test("a terminal review: the plan, aoe add, the result file, a card; a trashed session leaves the card ready to decide and is purged", async ({ page }) => {
  test.setTimeout(180_000);
  const before = writes().length;
  const plan = deskCall("desk.review.start", { repo: REPO, kind: "pr", num: 32, focus: "e2e" }) as unknown as {
    ok: boolean; state: string; title: string; head: string; run: string[]; attach: Record<string, unknown> };
  expect([plan.ok, plan.state]).toEqual([true, "plan"]);
  expect(plan.title).toMatch(/^#32 /);
  expect(plan.run[0]).toContain("--terminal-view");
  const id = /ID:\s+(\w+)/.exec(rigSh(plan.run[0]))![1];
  // the attach puts the brief in the session's aoe artifact folder, never in the checkout
  const att = deskCall("desk.session.attach", { ...plan.attach, session: id }) as unknown as {
    ok: boolean; send: string; results: { json: string } };
  expect(att.ok).toBe(true);
  expect(existsSync(`${dirname(att.results.json)}/brief.md`)).toBe(true);
  expect(existsSync(`${RIG}/projects/widgets/.review-desk`)).toBe(false);
  rigSh(att.send);
  // what the session leaves in its result file, read back as the orchestrator would
  writeFileSync(att.results.json, JSON.stringify({ kind: "pr_review", pr: 32, head: plan.head, verdict: "COMMENT", rec: "comment",
    recNote: "Terminal draft.", what: "E2E PR 32.", findings: [], inline: [], body: "Comment. PR 32 terminal draft." }));
  const put = deskCall("desk.card.put", { key: K(32), section: "needs_you", draft: JSON.parse(readFileSync(att.results.json, "utf8")) });
  expect([put.ok, put.session]).toEqual([true, id]);
  const { frame } = await openDesk(page, L(32));
  await opened(frame, 32);
  await expect(main(frame)).toContainText("PR 32 terminal draft");

  // the session is trashed (aoe's own Remove): the card and its draft stay, ready to decide, and the
  // trashed session still counts and is listed for the orchestrator to purge
  const counted = deskCall("desk.state", {}).sessionsCounted as number;
  rigSh(`aoe remove ${id}`);
  await expect.poll(() => card(K(32))?.session, { timeout: 30_000 }).toBeUndefined();
  const st = deskCall("desk.state", {}) as unknown as { purge: { id: string; run: string }[]; sessionsCounted: number };
  expect(st.purge.map((x) => x.id)).toEqual([id]);
  expect(st.sessionsCounted).toBe(counted);
  // its next turn purges it with the listed command: the container goes, and the count with it
  rigSh(st.purge[0].run);
  await expect.poll(() => (deskCall("desk.state", {}).purge as unknown[]).length, { timeout: 30_000 }).toBe(0);
  expect(deskCall("desk.state", {}).sessionsCounted).toBe(counted - 1);
  expect(card(K(32)).state).toBe("open");
  await expect(row(frame, K(32))).not.toContainText("session closed");
  await expect(main(frame)).toContainText("PR 32 terminal draft");
  await expect(button(frame, "Comment")).toBeVisible({ timeout: 10_000 });
  await expect(button(frame, "Bring back")).toHaveCount(0);
  expect(writes()).toHaveLength(before);
  expect(deskCall("desk.card.drop", { key: K(32) }).ok).toBe(true); // later scenes expect no extra card in Needs you
});
