import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Approvals } from "./components/Cards";
import type { Item } from "./types";
import type { Desk } from "./useDesk";

afterEach(cleanup);

const desk = (busy: Record<string, boolean> = {}, ro = false, connected = true) =>
  ({ s: { busy, connected }, ro, approval: vi.fn() } as unknown as Desk)

describe("approval card on the page", () => {
  it("renders with an approval present", () => {
    const s: Item = { key: "w2", approvals: [{ nonce: "n1", session: "sess-w1", tool: "Bash", target: "rm -rf /", buttons: [{ label: "Allow", decision: "allow" }] }] } as unknown as Item;
    render(<Approvals d={desk()} s={s} />);
    expect(screen.getByText("Bash: rm -rf /")).toBeTruthy();
    expect(screen.getByLabelText("Waiting for your approval")).toBeTruthy();
  });

  it("renders nothing without an approval", () => {
    const s: Item = { key: "w2", approvals: [] } as unknown as Item;
    const { container } = render(<Approvals d={desk()} s={s} />);
    expect(container.querySelector("[data-approvals]")).toBeNull();
  });

  it("clicking an approval button sends exactly one approval action with the expected payload", () => {
    const d = desk();
    const s: Item = { key: "w2", approvals: [{ nonce: "n1", session: "sess-w1", tool: "Bash", target: "rm -rf /", buttons: [{ label: "Allow", decision: "allow" }] }] } as unknown as Item;
    render(<Approvals d={d} s={s} />);
    fireEvent.click(screen.getByRole("button", { name: "Allow" }));
    expect(d.approval).toHaveBeenCalledTimes(1);
    expect(d.approval).toHaveBeenCalledWith("w2", "sess-w1", "n1", { decision: "allow" });
  });

  it("renders tool and target as plain text, not HTML", () => {
    const s: Item = { key: "w2", approvals: [{ nonce: "n2", session: "sess-w1", tool: "<img src=x>", target: "<script>alert(1)</script>", buttons: [{ label: "Allow", decision: "allow" }] }] } as unknown as Item;
    render(<Approvals d={desk()} s={s} />);
    const section = screen.getByLabelText("Waiting for your approval");
    expect(section.textContent).toContain("<img src=x>");
    expect(section.querySelector("img")).toBeNull();
    expect(section.querySelector("script")).toBeNull();
  });

  it("a destructive allow button does not send until confirmed", () => {
    const d = desk();
    const s: Item = { key: "w2", approvals: [{ nonce: "n4", session: "sess-w1", tool: "Bash", target: "rm -rf /", destructive: true, buttons: [{ label: "Allow", decision: "allow" }, { label: "Allow Always", decision: "always" }, { label: "Deny", decision: "deny" }] }] } as unknown as Item;
    render(<Approvals d={d} s={s} />);
    fireEvent.click(screen.getByRole("button", { name: "Allow" }));
    expect(d.approval).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Confirm" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    fireEvent.click(screen.getByRole("button", { name: "Allow Always" }));
    expect(d.approval).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    expect(d.approval).toHaveBeenCalledTimes(1);
    expect(d.approval).toHaveBeenCalledWith("w2", "sess-w1", "n4", { decision: "always" });
  });

  it("a destructive allow-kind choice option also needs confirm", () => {
    const d = desk();
    const s: Item = { key: "w2", approvals: [{ nonce: "n5", session: "sess-w1", tool: "Bash", target: "x", destructive: true, buttons: [{ label: "Allow once", option: "o1", kind: "allow_once" }, { label: "Deny", decision: "deny" }] }] } as unknown as Item;
    render(<Approvals d={d} s={s} />);
    fireEvent.click(screen.getByRole("button", { name: "Allow once" }));
    expect(d.approval).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Confirm" })).toBeTruthy();
  });

  it("disables buttons while read-only or busy", () => {
    const s: Item = { key: "w2", approvals: [{ nonce: "n3", session: "sess-w1", tool: "Bash", target: "x", buttons: [{ label: "Allow", decision: "allow" }] }] } as unknown as Item;
    const { rerender } = render(<Approvals d={desk({ "w2": true })} s={s} />);
    expect((screen.getByRole("button", { name: "Allow" }) as HTMLButtonElement).disabled).toBe(true);
    rerender(<Approvals d={desk({}, true)} s={s} />);
    expect((screen.getByRole("button", { name: "Allow" }) as HTMLButtonElement).disabled).toBe(true);
  });
});
