import { expect, it } from "vitest";
import { swipeFrom } from "./swipe";

/** What a finger from x 200 (or `from`) does with these [dx, dy, ms], up to the first word on it. */
const run = (moves: [number, number, number][], from = 200) => {
  const follow = swipeFrom({ x: from, y: 300, time: 0 }, 390);
  for (const [dx, dy, time] of moves) {
    const by = follow({ x: from + dx, y: 300 + dy, time });
    if (by !== undefined) return by;
  }
};

it.each([
  ["to the left", [[-40, 0, 40], [-100, 5, 90]], 1],
  ["to the right", [[40, 0, 40], [100, 5, 90]], -1],
  ["slowly, once it moves", [[-10, 0, 40], [-60, 0, 600], [-95, 0, 1200]], 1],
  ["not far enough", [[-40, 0, 40], [-90, 0, 90]], undefined],
  ["after a long press", [[-4, 0, 140], [-20, 0, 150], [-120, 0, 200]], 0],
  ["down the page", [[-4, 20, 40], [-120, 30, 90]], 0],
  ["more down than aside", [[-95, 100, 90]], 0],
] as [string, [number, number, number][], number | undefined][])("a finger %s", (_, moves, by) => expect(run(moves)).toBe(by));

it("leaves the edges to iOS", () => {
  const far: [number, number, number][] = [[-120, 0, 40]];
  expect([run(far, 32), run(far, 358), run(far, 357)]).toEqual([0, 0, 1]);
});
