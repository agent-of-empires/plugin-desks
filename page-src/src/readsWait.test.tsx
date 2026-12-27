// @vitest-environment jsdom
import { act, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ReadsWait } from "./components/ReadsWait";
import type { Desk } from "./useDesk";

afterEach(() => vi.useRealTimers());

it("says until when no pull request is read, and goes at that time with no word from the worker", () => {
  vi.useFakeTimers();
  const desk = (readsWait?: object) => ({ s: { desks: { readsWait } } }) as unknown as Desk;
  const { rerender } = render(<ReadsWait d={desk()} />);
  act(() => void vi.advanceTimersByTime(3_600_000));
  rerender(<ReadsWait d={desk({ until: new Date(Date.now() + 60_000).toISOString(), used: true })} />);
  const status = screen.getByRole("status");
  expect(status.textContent).toMatch(/Not reading pull requests until .*request limit is reached/);
  act(() => void vi.advanceTimersByTime(60_000));
  expect(status.textContent).toBe("");
});
