import { describe, expect, it } from "vitest";
import { approvalParams, approvalTitle } from "./model";
import type { Approval } from "./types";

describe("approvalTitle", () => {
  it("names a destructive approval", () => {
    expect(approvalTitle({ nonce: "n", destructive: true } as Approval)).toBe("Destructive action");
  });
  it("names a choice approval", () => {
    expect(approvalTitle({ nonce: "n", choice: true } as Approval)).toBe("Question");
  });
  it("names a plain approval", () => {
    expect(approvalTitle({ nonce: "n" } as Approval)).toBe("Approval needed");
  });
});

describe("approvalParams", () => {
  it("carries session and nonce for a normal button", () => {
    const a = { nonce: "n1", session: "S1" } as Approval;
    expect(approvalParams(a, { decision: "allow" }, "w1")).toEqual({ session: "S1", nonce: "n1", decision: "allow", key: "w1" });
  });
  it("carries option for a choice button", () => {
    const a = { nonce: "n2", session: "S2" } as Approval;
    expect(approvalParams(a, { option: "opt-1" })).toEqual({ session: "S2", nonce: "n2", option: "opt-1" });
  });
  it("carries cancel", () => {
    const a = { nonce: "n3", session: "S3" } as Approval;
    expect(approvalParams(a, { cancel: true })).toEqual({ session: "S3", nonce: "n3", cancel: true });
  });
  it("omits key when not given", () => {
    const a = { nonce: "n4", session: "S4" } as Approval;
    expect(approvalParams(a, { decision: "deny" })).not.toHaveProperty("key");
  });
});
