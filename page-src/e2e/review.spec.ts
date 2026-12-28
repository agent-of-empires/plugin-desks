// End to end on a real aoe, desktop, the Review desk: turned on on its page, its
// orchestrator (scripts/e2e/fake_review.py) finds the open PRs with gh, starts a real review
// session for each one to review and writes a card from the session's result file. Every answer
// relayed to the card's session. The relay has no posting rule. This fake chooses to post what
// the answer approved, after a re-check of the head, whose link the orchestrator
// reports on the card's record; the orchestrator merges, approves runs and posts its own drafts.
// The fake gh's write log
// is the record of what reached GitHub. The desk writes nothing to GitHub.
//
// What the maintainer sees after a click: the pressed button spins at once and the others go
// inert; the answer shows as sent, with Undo, until the orchestrator reads it; then the card
// closes into its record with what the orchestrator reported doing.
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { expect, test, type FrameLocator, type Page } from "@playwright/test";
import {
  artifacts, clickAndTimePending, deskCall, hostSessions, openDesk, PLUGIN, postAction, reviewAgent, reviewItem,
  reviewsOf, RIG, rigSh, shot, STATE, store, tellOrchestrator, toCards, until, viewing, writes, writesFor, type Item,
} from "./rig";

/** The fixture's PRs a review session reads. */
const REVIEWED = [11, 12, 13, 14, 15, 16, 17, 18, 19, 22];
const PENDING_MS = 100;
/** An answer is carried out in the orchestrator's next turn: aoe reports the fake Idle some
 *  seconds after its last turn ends, and the desk messages it then. */
const TURN_MS = 60_000;

const review = () => store("review");
const open = (it: Item | undefined) => !!it && it.state === "open" && !!it.card;
const K = (n: number) => reviewItem(n)!.key;
/** What the PR's review session drafted, as the card shows it and as it should post. */
const draft = (n: number): string => JSON.parse(readFileSync(`${STATE}/review-drafts.json`, "utf8"))[String(n)].draft;

/** Open an item from the Review desk's list, whichever desk the page went on to. */
const pick = async (frame: FrameLocator, key: string) => (await toCards(frame, "review")).locator(`[data-key="${key}"]`).click();
const main = (frame: FrameLocator) => frame.getByRole("main", { name: "Card" });
const actions = (frame: FrameLocator) => main(frame).locator("[data-actions]");
const button = (frame: FrameLocator, name: string) => actions(frame).getByRole("button", { name, exact: true });
const replyBox = (frame: FrameLocator) => main(frame).getByRole("textbox", { name: /^Reply on / });
const sent = (frame: FrameLocator) => main(frame).locator("[data-sent]");

/** The item's card, open in full. */
async function opened(frame: FrameLocator, n: number) {
  await expect(main(frame).locator("article")).toHaveAttribute("aria-label", new RegExp(`#${n} `));
  await expect(frame.getByText("Loading the full card…")).toHaveCount(0);
}

/** The Review desk's page, on the item for PR (or issue) n. */
async function onCard(page: Page, n: number) {
  const key = K(n);
  const { frame, errors } = await openDesk(page, key, "review");
  await opened(frame, n);
  return { frame, errors, key };
}

/** Carried out: the item ended done; returns it. */
const done = (key: string, what: string) => until(key, (it) => it.state === "done", what, TURN_MS, "review");

/** The answers the orchestrator read for an item, from its event log. */
const readAnswers = (key: string) =>
  readFileSync(`${STATE}/review-events.jsonl`, "utf8").split("\n").filter(Boolean).map((l) => JSON.parse(l))
    .filter((e) => e.as === "answer" && e.key === key);

const note = (s: string) => {
  test.info().annotations.push({ type: "timing", description: s });
  console.log(`timing: ${s}`);
};

test("turned on on its page: a Review orchestrator starts, and each PR comes up on a card from its review session", async ({ page }) => {
  test.setTimeout(300_000);
  const { frame } = await openDesk(page, undefined, "review");
  await frame.getByRole("main", { name: "Desk off" }).getByRole("button", { name: "Turn on" }).click();
  await expect(frame.getByRole("navigation", { name: "Cards" })).toBeVisible({ timeout: 60_000 });
  await expect.poll(() => hostSessions().map((s) => s.title), { timeout: 60_000 }).toEqual(
    expect.arrayContaining(["Build orchestrator", "Review orchestrator"]));
  await expect.poll(() => { try { return !!review().instructions; } catch { return false; } }, { timeout: 120_000 }).toBe(true);
  // every PR to review has its own review session, and a card from what the session wrote
  const items = () => Object.values(review().items);
  await expect.poll(() => REVIEWED.filter((n) => !open(items().find((it) => it.pr === n))), { timeout: 240_000 }).toEqual([]);
  for (const n of REVIEWED) {
    const it = items().find((x) => x.pr === n)!;
    expect(it.session, `#${n} has a review session`).toBeTruthy();
    expect(review().sessions[it.session!]?.role).toBe("review");
    expect(it.card?.body).toContain("The review, as it will post");
    expect(it.card?.body).toContain(draft(n));
  }
  // the merge card, the fork runs and the issue's reply need no session
  await expect.poll(() => [20, 52].filter((n) => !open(reviewItem(n))), { timeout: 60_000 }).toEqual([]);
  await expect.poll(() => open(items().find((it) => it.title === "Fork CI runs waiting")), { timeout: 60_000 }).toBe(true);
  // no desk-wide conversation: the orchestrator finds the work, or is asked in its session
  await expect(frame.getByRole("region", { name: "Desk conversation" })).toHaveCount(0);
  expect(JSON.parse(rigSh(`aoe plugin call ${PLUGIN} review.state --params '{}'`)).ok).toBe(true);
  expect(writes().filter((w) => !w.path.endsWith("/pulls") && !w.path.includes("/pulls/101/"))).toEqual([]);
  await shot(page, "review-0-on");
});

test("approve: the recommended button first and filled, pending at once; a double click posts one review with the shown text", async ({ page }) => {
  const { frame, errors, key } = await onCard(page, 11);
  const first = actions(frame).getByRole("button").first();
  await expect(first).toHaveAccessibleName("Approve");
  await expect(first).toHaveAttribute("data-primary", "true");
  await expect(main(frame)).toContainText(draft(11));
  await shot(page, "review-1-approve");
  const t0 = Date.now();
  const ms = await clickAndTimePending(page, "Approve", { double: true });
  expect(ms, `Approve shows pending within ${PENDING_MS} ms`).toBeLessThan(PENDING_MS);
  const it = await done(key, "the approval posted");
  note(`#11 Approve: pending after ${ms.toFixed(0)} ms, done after ${Date.now() - t0} ms`);
  const posted = reviewsOf(11);
  expect(posted, "one review on GitHub for a double click").toHaveLength(1);
  expect(posted[0].body).toMatchObject({ event: "APPROVE", body: draft(11), commit_id: expect.stringMatching(/^a0011a0/) });
  expect(readAnswers(key), "one answer for a double click").toHaveLength(1);
  expect(it.history?.at(-1)).toMatchObject({ n: 1, closed: "answered", answer: { button: "Approve" } });
  // the orchestrator's report on the card
  expect(it.history?.at(-1)?.reports?.map((r) => r.text)).toEqual([
    `Posted: [PR #11 approve review](https://github.com/acme/widgets/pull/11#pullrequestreview-1010)`]);
  // the done card, opened again, offers only the reply box and its Send, with no review buttons left
  await onCard(page, 11);
  await expect(replyBox(frame)).toBeVisible();
  await expect(actions(frame).getByRole("button")).toHaveCount(1);
  await expect(actions(frame).getByRole("button")).toHaveText("Send");
  await expect(actions(frame).getByRole("button", { name: "Approve" })).toHaveCount(0);
  // the page shows a link inert, its target as the tooltip
  await expect(main(frame).locator('[title="https://github.com/acme/widgets/pull/11#pullrequestreview-1010"]').first()).toHaveText("PR #11 approve review");
  await shot(page, "review-1-done");

  // a card whose review asks for changes: that is its filled button, and it posts as such
  const second = await onCard(page, 12);
  await expect(actions(second.frame).getByRole("button").first()).toHaveAccessibleName("Request changes");
  await expect(button(second.frame, "Request changes")).toHaveAttribute("data-primary", "true");
  expect(await clickAndTimePending(page, "Request changes")).toBeLessThan(PENDING_MS);
  await done(second.key, "the change request posted");
  expect(reviewsOf(12)).toHaveLength(1);
  expect(reviewsOf(12)[0].body).toMatchObject({ event: "REQUEST_CHANGES", body: draft(12) });
  expect([...errors, ...second.errors]).toEqual([]);
});

test("Change it: the reply reaches the review session, its redraft comes back on a new card; nothing posts until a button says so", async ({ page }) => {
  const REPLY = "Make it a comment: ask why the size option was renamed.";
  const { frame, errors, key } = await onCard(page, 13);
  const sid = reviewItem(13)!.session!;
  await replyBox(frame).fill(REPLY);
  expect(await clickAndTimePending(page, "Change it")).toBeLessThan(PENDING_MS);
  // the desk wrote the answer into the session's own folder for it
  const answers = `${artifacts(sid)}/answers`;
  await expect.poll(() => { try { return readdirSync(answers).map((f) => readFileSync(`${answers}/${f}`, "utf8")).join("\n"); } catch { return ""; } },
    { timeout: TURN_MS }).toContain(REPLY);
  // the session's rewritten result.json is the next card: a comment now, with the redraft
  const two = await until(key, (it) => open(it) && it.card?.n === 2, "the redraft's card", TURN_MS, "review");
  expect(two.card?.buttons?.map((b) => b.label)).toEqual(["Comment", "Change it"]);
  expect(two.card?.body).toContain(`Redraft 1 as comment: ${REPLY}`);
  expect(two.history?.[0]).toMatchObject({ n: 1, closed: "answered", answer: { button: "Change it", text: REPLY } });
  expect(two.history?.[0].reports?.[0].text).toBe("Sent your reply to the review session; it is redrafting.");
  expect(reviewsOf(13)).toHaveLength(0);
  await onCard(page, 13);
  await expect(main(frame)).toContainText("Redraft 1 as comment");
  await expect(button(frame, "Approve")).toHaveCount(0);
  await shot(page, "review-2-redraft");

  // "this one", typed in the orchestrator's session: answered on the open card's feed, the card left as it is
  await viewing(key, "review");
  tellOrchestrator("This one: Why a comment and not an approval?", "review");
  await until(key, (it) => (it.feed || []).some((f) => f.by === "orch" && f.text.startsWith("Noted: Why a comment")), "the reply on its feed", TURN_MS, "review");
  await expect(main(frame)).toContainText("Noted: Why a comment and not an approval?");
  expect(reviewItem(13)!.card?.n).toBe(2);

  expect(await clickAndTimePending(page, "Comment", { double: true })).toBeLessThan(PENDING_MS);
  await done(key, "the redraft posted");
  const posted = reviewsOf(13);
  expect(posted).toHaveLength(1);
  expect(posted[0].body).toMatchObject({ event: "COMMENT" });
  expect(String(posted[0].body!.body)).toContain(`Redraft 1 as comment: ${REPLY}`);
  expect(errors).toEqual([]);
});

test("Undo: an answer the orchestrator has not read is taken back; answered again with a reply, the posted text follows it", async ({ page }) => {
  const REPLY = "Thank them for the benchmark.";
  reviewAgent({ hold: true });
  const key = K(14);
  try {
    const at = await onCard(page, 14);
    await replyBox(at.frame).fill(REPLY);
    expect(await clickAndTimePending(page, "Approve")).toBeLessThan(PENDING_MS);
    await until(key, (it) => it.state === "answered", "answered, not read", 15_000, "review");
    // the page moves on to the next card at its next poll: wait for that, then back to this one
    await expect(main(at.frame).locator("article")).not.toHaveAttribute("aria-label", /#14 /);
    await pick(at.frame, key);
    await opened(at.frame, 14);
    await expect(sent(at.frame)).toContainText("You answered: Approve.");
    await expect(sent(at.frame)).toContainText(`Your words: ${REPLY}`);
    await expect(button(at.frame, "Approve")).toHaveCount(0);
    // the desk told the orchestrator, which read nothing while held
    await expect.poll(() => readFileSync(`${STATE}/review-orchestrator.log`, "utf8"), { timeout: 30_000 }).toContain("hold: no events read");
    await shot(page, "review-3-sent");
    await sent(at.frame).getByRole("button", { name: "Undo" }).click();
    await until(key, (it) => it.state === "open" && !it.answer, "open again", 15_000, "review");
    await expect(button(at.frame, "Approve")).toBeEnabled();
    expect(writesFor(14)).toEqual([]);
  } finally {
    reviewAgent({});
  }
  const { frame, errors } = await onCard(page, 14);
  await expect(replyBox(frame), "kept over Undo and a reload").toHaveValue(REPLY);
  expect(await clickAndTimePending(page, "Approve")).toBeLessThan(PENDING_MS);
  const it = await done(key, "posted with the reply");
  expect(readAnswers(key), "only the answer that was not taken back").toHaveLength(1);
  const posted = reviewsOf(14);
  expect(posted).toHaveLength(1);
  expect(posted[0].body).toMatchObject({ event: "APPROVE" });
  expect(String(posted[0].body!.body)).toBe(`${draft(14)}\n\nAdjusted to your reply: ${REPLY}`);
  expect(it.result).toContain("adjusted to your reply");
  await onCard(page, 14);
  await expect(main(frame)).toContainText("PR #14 approve review, adjusted to your reply");
  expect(errors).toEqual([]);
});

test("while one answer waits, another card stays live; a reload keeps the answer, never answerable twice", async ({ page }) => {
  reviewAgent({ hold: true });
  const key = K(15);
  try {
    const at = await onCard(page, 15);
    expect(await clickAndTimePending(page, "Approve")).toBeLessThan(PENDING_MS);
    await until(key, (it) => it.state === "answered", "answered, not read", 15_000, "review");
    await pick(at.frame, K(16));
    await opened(at.frame, 16);
    await expect(button(at.frame, "Approve")).toBeEnabled();
    await page.reload();
    const again = await onCard(page, 15);
    await expect(sent(again.frame)).toContainText("You answered: Approve.");
    await expect(button(again.frame, "Approve")).toHaveCount(0);
    await shot(page, "review-4-reloaded");
    expect(writesFor(15)).toEqual([]);
  } finally {
    reviewAgent({});
  }
  // the orchestrator reads it at its next turn
  tellOrchestrator("Carry on.", "review");
  await done(key, "posted after the hold");
  expect(reviewsOf(15)).toHaveLength(1);
  expect(reviewsOf(16)).toHaveLength(0);
  expect(open(reviewItem(16))).toBe(true);
});

test("the same answer sent twice at once, past the page's guard: one is kept, one review posts", async ({ page }) => {
  const { key } = await onCard(page, 17);
  const it = reviewItem(17)!;
  const params = { desk: "review", key, card: it.card!.n, button: "Approve" };
  const res = await Promise.all([postAction(page, "answer", params), postAction(page, "answer", params)]);
  expect(res.map((r) => r.status < 300)).toEqual([true, true]);
  await done(key, "posted once");
  expect(readAnswers(key)).toHaveLength(1);
  expect(reviewsOf(17)).toHaveLength(1);
});

test("a drafted review: the text edited and a comment skipped; what posts is what was left", async ({ page }) => {
  const key = K(21);
  await until(key, open, "its card", 60_000, "review");
  const { frame, errors } = await onCard(page, 21);
  expect(reviewItem(21)!.card).toMatchObject({ head: expect.stringMatching(/^a0021a0/) });
  const list = main(frame).getByRole("region", { name: "Drafted review" });
  await list.locator("summary").click();
  await expect(list.locator("[data-reply-text='0']")).toHaveText(draft(21));
  await expect(list.locator("[data-reply-where]")).toHaveText(["src/cache.ts:21", "src/cache.ts:40"]);
  await list.locator("[data-reply-edit='0']").click();
  await list.getByRole("textbox", { name: "Review text" }).fill("Please put a bound on the cache.");
  await list.locator("[data-reply-skip='2']").check();
  await shot(page, "review-7-drafted");
  expect(await clickAndTimePending(page, "Request changes", { double: true })).toBeLessThan(PENDING_MS);
  await done(key, "the review posted as left");
  const posted = reviewsOf(21);
  expect(posted).toHaveLength(1);
  expect(posted[0].body).toEqual({
    event: "REQUEST_CHANGES", body: "Please put a bound on the cache.", commit_id: expect.stringMatching(/^a0021a0/),
    comments: [{ path: "src/cache.ts", line: 21, body: "This grows without a bound." }],
  });
  const left = "review text edited; comment 1 as drafted; comment 2 skipped";
  expect(readAnswers(key)[0]).toMatchObject({ button: "Request changes", review: left });
  await onCard(page, 21);
  await expect(main(frame).locator("[data-record-changed]")).toHaveText(`Drafted review: ${left}.`);
  await shot(page, "review-7-record");
  expect(errors).toEqual([]);
});

test("merge: the orchestrator's merge card, re-checked, one merge at the shown head", async ({ page }) => {
  const { frame, key } = await onCard(page, 20);
  await expect(main(frame)).toContainText("approved at a0020a0");
  expect(await clickAndTimePending(page, "Merge", { double: true })).toBeLessThan(PENDING_MS);
  await done(key, "merged");
  const m = writes().filter((w) => w.method === "MERGE" && w.path.endsWith("/pulls/20/merge"));
  expect(m).toHaveLength(1);
  expect(m[0].body).toMatchObject({ head: expect.stringMatching(/^a0020a0/), how: "squash" });
});

test("fork CI: the held runs on one card, picked as many as wanted; only the picked run is approved", async ({ page }) => {
  const key = Object.values(review().items).find((it) => it.title === "Fork CI runs waiting")!.key;
  const { frame, errors } = await openDesk(page, key, "review");
  const run31 = main(frame).getByRole("checkbox", { name: /#31 run 7001/ });
  await expect(run31).toBeVisible();
  await expect(main(frame).getByRole("checkbox", { name: /#32 run 7002/ })).toBeVisible();
  await run31.check();
  await shot(page, "review-5-fork-ci");
  expect(await clickAndTimePending(page, "Submit answers", { double: true })).toBeLessThan(PENDING_MS);
  await done(key, "the picked run approved");
  expect(writes().filter((w) => w.path.includes("/actions/runs/")).map((w) => w.path)).toEqual(["repos/acme/widgets/actions/runs/7001/approve"]);
  expect(readAnswers(key)[0].answers[0].picks).toEqual(["#31 run 7001"]);
  expect(errors).toEqual([]);
});

test("an issue's drafted reply posts one comment", async ({ page }) => {
  const { frame, key } = await onCard(page, 52);
  await expect(main(frame)).toContainText("Set its size to 100%");
  expect(await clickAndTimePending(page, "Post reply", { double: true })).toBeLessThan(PENDING_MS);
  await done(key, "the reply posted");
  const w = writesFor(52);
  expect(w.map((x) => `${x.method} ${x.path}`)).toEqual(["POST repos/acme/widgets/issues/52/comments"]);
  expect(String(w[0].body!.body)).toContain("Set its size to 100%");
});

test("pause and resume: this desk only, and Resume sends the orchestrator one catch-up refresh", async ({ page }) => {
  const { frame } = await openDesk(page, undefined, "review");
  const refreshes = () => readFileSync(`${STATE}/review-events.jsonl`, "utf8").split("\n").filter((l) => l.includes('"typed"') && l.includes("Desk refresh")).length;
  const before = refreshes();
  const t0 = Date.now();
  await frame.getByRole("button", { name: /^Desk status/ }).click(); // its page stays open over the two clicks
  await frame.getByRole("button", { name: "Pause" }).click();
  await expect(frame.getByRole("button", { name: "Resume" })).toBeVisible({ timeout: 3000 });
  note(`pause shown after ${Date.now() - t0} ms`);
  await expect.poll(() => review().paused).toBeTruthy();
  expect(store("build").paused ?? null).toBeNull();
  await shot(page, "review-6-paused");
  await frame.getByRole("button", { name: "Resume" }).click();
  await expect(frame.getByRole("button", { name: "Pause" })).toBeVisible({ timeout: 3000 });
  await expect.poll(() => review().paused).toBeFalsy();
  await expect.poll(refreshes, { timeout: TURN_MS }).toBe(before + 1);
});

test("instructions: the orchestrator's command makes a card, the page approves it, and shows them after a reload", async ({ page }) => {
  const line = `E2E line ${Date.now()}`;
  const was = review().instructions;
  const text = `${was}\n- ${line}\n`;
  const before = writes().length;
  reviewAgent({ hold: true });
  const put = deskCall("review.instructions.put", { text, why: "e2e" });
  expect(put.ok && put.card).toBe(1);
  const { frame } = await openDesk(page, put.key as string, "review");
  await expect(main(frame).getByRole("region", { name: "Proposed change" })).toContainText(line);
  await shot(page, "review-instructions-card");
  await actions(frame).getByRole("button", { name: "Approve" }).click();
  await expect(main(frame).getByRole("button", { name: "Undo" })).toBeVisible();
  expect(review().instructions).toBe(was); // it can still be taken back
  reviewAgent({});
  await expect.poll(() => review().instructions, { timeout: TURN_MS }).toBe(text);
  await done(put.key as string, "the change in use");
  await page.goto("about:blank");
  await openDesk(page, "instructions", "review");
  const doc = frame.getByRole("article", { name: "Desk instructions" });
  await expect(doc).toContainText(line);
  // its History shows the change, with no notice of it; the text before it can be read
  await frame.getByRole("button", { name: "History" }).click();
  const hist = frame.getByRole("complementary", { name: "History" });
  await hist.getByRole("button", { name: /Approved: e2e/ }).first().click();
  await expect(hist.getByLabel("Change")).toContainText(line);
  await hist.getByRole("button", { name: "Show the text before" }).click();
  await expect(doc).toContainText("Not in use.");
  await expect(doc).not.toContainText(line);
  await doc.getByRole("button", { name: "Back to the change" }).click();
  await expect(doc).toContainText(line);
  await page.reload();
  await expect(frame.getByRole("article", { name: "Desk instructions" })).toContainText(line, { timeout: 30_000 });
  expect(writes()).toHaveLength(before);
});

test("a review session trashed in aoe: its brief was never in the checkout, it is purged, and its card stays ready to answer", async ({ page }) => {
  test.setTimeout(180_000);
  const { key } = await onCard(page, 18);
  const sid = reviewItem(18)!.session!;
  // the brief went into the session's aoe artifact folder, never into the checkout
  expect(readFileSync(`${artifacts(sid)}/brief.md`, "utf8")).toContain("You are a review session of the Review desk");
  expect(existsSync(`${artifacts(sid)}/result.json`)).toBe(true);
  expect(rigSh(`git -C ${RIG}/projects/widgets status --porcelain`).trim()).toBe("");
  const before = writes().length;
  const counted = deskCall("review.state").sessionsCounted as number;
  rigSh(`aoe remove ${sid} </dev/null`);
  // the purge event: the orchestrator purges with the listed line, and forgets it
  await expect.poll(() => readFileSync(`${STATE}/review-events.jsonl`, "utf8").split("\n").filter(Boolean).map((l) => JSON.parse(l))
    .some((e) => e.as === "event" && e.type === "purge" && e.session === sid), { timeout: TURN_MS }).toBe(true);
  await expect.poll(() => (deskCall("review.state").purge as unknown[]).length, { timeout: TURN_MS }).toBe(0);
  await expect.poll(() => hostSessions().some((s) => s.id === sid), { timeout: TURN_MS }).toBe(false);
  expect(deskCall("review.state").sessionsCounted).toBe(counted - 1);
  expect(review().trashed?.[sid]).toBeUndefined();
  // the card and its draft stay, ready to answer
  const it = reviewItem(18)!;
  expect([it.state, it.card?.n]).toEqual(["open", 1]);
  const { frame, errors } = await onCard(page, 18);
  await expect(main(frame)).toContainText(draft(18));
  await expect(button(frame, "Comment")).toBeEnabled();
  expect(writes()).toHaveLength(before);
  expect(key).toBe(it.key);
  expect(errors).toEqual([]);
});
