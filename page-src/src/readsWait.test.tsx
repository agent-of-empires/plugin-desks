// @vitest-environment jsdom
import { act, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ReadsWait } from "./components/ReadsWait";
import type { Desk } from "./useDesk";

afterEach(() => vi.useRealTimers());

it("says until when no pull request is read, and goes at that time with no word from the worker", () => {
  vi.useFakeTimers();
  const until = new Date(Date.now() + 60_000).toISOString();
  render(<ReadsWait d={{ s: { desks: { readsWait: { until, used: true } } } } as unknown as Desk} />);
  const status = screen.getByRole("status");
  expect(status.textContent).toMatch(/Not reading pull requests until .*request limit is used up/);
  act(() => void vi.advanceTimersByTime(60_000));
  expect(status.textContent).toBe("");
});
