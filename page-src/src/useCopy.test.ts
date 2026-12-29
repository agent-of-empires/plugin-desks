import { act, renderHook } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { toCopy, useCopy } from "./useCopy";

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

it("a long text that tries every way to read it is copied at once", () => {
  const fill = (part: string) => part.repeat(50_000 / part.length);
  for (const text of [`$ ${fill("\t#")}\\\n'`, `$ ${fill(" #'")}\n$ '`, `${fill("$ a\\\n")}'`, `${fill("\n")}x`, `${fill("\n \t#\n")}x`, `$ 5${fill(".")}x`]) {
    const from = performance.now();
    expect(toCopy(text)).toBe(text);
    expect(performance.now() - from, JSON.stringify(text.slice(0, 12))).toBeLessThan(100);
  }
});
