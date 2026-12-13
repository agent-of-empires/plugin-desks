import { describe, expect, it } from "vitest";
import themes from "../harness/aoe-themes.json";
import { contrast, textOn } from "./bridge";
import { primaryOf, type Intent } from "./model";
import type { Card } from "./types";

const card = (kw: Partial<Card>): Card => ({ key: "acme/widgets#7", kind: "pr", num: "7", state: "open", ...kw });

describe("primaryOf: the filled button is the recommended action", () => {
  const table: [string, Partial<Card>, string | null, Intent | null][] = [
    ["APPROVE", { verdict: "APPROVE", rec: "approve" }, "approve", "go"],
    ["APPROVE over a change request", { verdict: "APPROVE", rec: "approve", blocked: "erin's change request" }, "approve_over", "go"],
    ["REQUEST_CHANGES", { verdict: "REQUEST_CHANGES", rec: "request_changes" }, "request_changes", "stop"],
    ["REQUEST_CHANGES, no rec", { verdict: "REQUEST_CHANGES" }, "request_changes", "stop"],
    ["COMMENT", { verdict: "COMMENT", rec: "comment" }, "comment", "say"],
    ["the verdict beats a stray rec", { verdict: "REQUEST_CHANGES", rec: "approve" }, "request_changes", "stop"],
    ["decline recommended, a comment drafted: the draft decides", { verdict: "COMMENT", rec: "decline" }, "comment", "say"],
    ["redrafted for a button", { verdict: "APPROVE", rec: "approve", draftFor: "comment" }, "comment", "say"],
    ["only a dismissal left", { verdict: "APPROVE", dismissOnly: true }, "dismiss_stale", "go"],
    ["no draft", { noDraft: true }, null, null],
    ["merge", { kind: "merge", rec: "merge" }, "merge", "go"],
    ["issue reply", { kind: "issue", rec: "issue_reply" }, "issue_reply", "say"],
    ["issue close", { kind: "issue", rec: "issue_close" }, "issue_close", "stop"],
    ["issue, no rec", { kind: "issue" }, "issue_reply", "say"],
    ["stale nudge", { kind: "stale", rec: "stale_nudge" }, "stale_nudge", "say"],
    ["stale close", { kind: "stale", rec: "stale_close" }, "stale_close", "stop"],
    ["fork CI", { kind: "ci", rec: "ci_approve", recNote: "Approve the runs you have read." }, "ci_approve", "go"],
    ["fork CI, read first", { kind: "ci", note: "Read #58's workflow change before ticking it." }, null, null],
    ["issue to skip", { kind: "issue", rec: "issue_skip" }, "set_aside", "say"],
    ["set aside", { state: "set_aside", verdict: "APPROVE" }, "bring_back", "go"],
    ["waiting on others", { section: "waiting", verdict: "APPROVE" }, "bring_back", "go"],
    ["with the reviewer", { state: "with_reviewer", verdict: "APPROVE" }, null, null],
    ["session closed", { state: "closed", verdict: "APPROVE" }, "bring_back", "go"],
    ["being brought back", { state: "closed", closed: { revive: "asked" } }, null, null],
    ["decline drafted", { verdict: "COMMENT", draftFor: "decline" }, "post_decline", "say"],
    ["working", { state: "working", verdict: "APPROVE" }, null, null],
    ["head moved: the old draft can't post, a new review can", { verdict: "APPROVE", headMoved: true }, "review_again", "go"],
    ["head moved, a new review already running", { verdict: "APPROVE", headMoved: true, again: { state: "running" } }, null, null],
    ["failed with no draft", { state: "failed", noDraft: true }, "review_again", "go"],
    ["merge with a moved head: no review to restart", { kind: "merge", headMoved: true }, "merge", "go"],
  ];
  it.each(table)("%s", (_, kw, action, tone) => {
    const p = primaryOf(card(kw));
    expect(p?.action ?? null).toBe(action);
    expect(p?.tone ?? null).toBe(tone);
  });
  it("a typed note makes Send back the primary, never a decide button", () => {
    expect(primaryOf(card({ verdict: "APPROVE" }), "is this tested?")).toEqual({ action: "send_back", tone: "say" });
    expect(primaryOf(card({ kind: "merge" }), "wait for Windows")?.action).toBe("merge");
  });
});

describe("primary fills meet WCAG AA on aoe's themes", () => {
  for (const name of ["dark", "light"] as const) {
    const v = (themes as unknown as Record<string, { cssVars: Record<string, string> }>)[name].cssVars;
    const fills: [Intent, string, string][] = [
      ["go", v["--color-brand-500"], v["--color-text-on-brand"]],
      ["stop", v["--color-status-error"], v["--color-text-on-status-error"]],
      ["say", v["--color-accent-500"], textOn(v["--color-accent-500"])!],
    ];
    it.each(fills)(`${name}: %s`, (_, fill, text) => {
      expect(contrast(fill, text)).toBeGreaterThanOrEqual(4.5);
    });
  }
  it("derives black or white text for an accent", () => {
    expect(textOn("#0d9488")).toBe("#000000");
    expect(textOn("#0f766e")).toBe("#ffffff");
    expect(textOn("teal")).toBeNull();
  });
});
