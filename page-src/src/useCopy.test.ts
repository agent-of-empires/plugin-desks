import { act, renderHook } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { useCopy } from "./useCopy";

afterEach(() => vi.useRealTimers());

it("a second copy says how it went for as long as the first", async () => {
  vi.useFakeTimers();
  const { result } = renderHook(() => useCopy("x"));
  const copy = () => act(() => result.current[1]());
  await copy();
  act(() => vi.advanceTimersByTime(1400));
  await copy();
  act(() => vi.advanceTimersByTime(1400));
  expect(result.current[0]).not.toBe("");
  act(() => vi.advanceTimersByTime(100));
  expect(result.current[0]).toBe("");
});
