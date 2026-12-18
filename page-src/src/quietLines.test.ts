import { describe, expect, it } from "vitest";
import { QUIET_LINES, quietLine } from "./quietLines";

describe("the lines for when nothing waits", () => {
  it("none comes back until all were shown, wherever it starts", () => {
    const n = QUIET_LINES.length;
    for (const start of [0, 1, n - 1, 12_345]) {
      const round = Array.from({ length: n }, (_, i) => quietLine(start + i));
      expect(new Set(round).size).toBe(n);
      expect(quietLine(start + n)).toBe(round[0]);
    }
  });

  it("each fits one line on a phone and ends as a sentence, and no two say nearly the same", () => {
    const words = (s: string) => new Set(s.toLowerCase().match(/[a-z']{4,}/g));
    const wrong = QUIET_LINES.filter((s) => s.length > 60 || !/[.?!]$/.test(s) || /--|[^\x20-\x7e]/.test(s));
    const alike = QUIET_LINES.flatMap((a, i) =>
      QUIET_LINES.slice(i + 1).filter((b) => {
        const [x, y] = [words(a), words(b)];
        const both = [...x].filter((w) => y.has(w)).length;
        return both > 1 && both / Math.min(x.size, y.size) >= 0.6;
      }).map((b) => [a, b]),
    );
    expect({ wrong, alike }).toEqual({ wrong: [], alike: [] });
  });
});
