import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AnswerBar } from "./components/AnswerBar";

afterEach(cleanup);

it("the second press of a double click never reaches a button that came to that spot; a press elsewhere, or by key, does", () => {
  const undo = vi.fn();
  const bar = (label: string, press = () => {}) => (
    <AnswerBar>
      <button key={label} onClick={press}>{label}</button>
    </AnswerBar>
  );
  const { rerender } = render(bar("Merge"));
  fireEvent.click(screen.getByText("Merge"), { detail: 1, clientX: 500, clientY: 130 });
  rerender(bar("Undo", undo));
  fireEvent.click(screen.getByText("Undo"), { detail: 2, clientX: 502, clientY: 131 });
  expect(undo).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("Undo"), { detail: 1, clientX: 502, clientY: 170 });
  fireEvent.click(screen.getByText("Undo"), { detail: 0 });
  expect(undo).toHaveBeenCalledTimes(2);
});

it("the second tap of a double one on an option answers no option of the question that came there; the next tap does", () => {
  const picked = vi.fn();
  const bar = (q: string) => (
    <AnswerBar>
      <label key={q} onClick={() => picked(q)}>{q}</label>
    </AnswerBar>
  );
  const { rerender } = render(bar("Push it?"));
  const now = vi.spyOn(performance, "now");
  const tap = (q: string, at: number) => {
    now.mockReturnValue(at);
    fireEvent.click(screen.getByText(q), { detail: 1, clientX: 195, clientY: 584 });
  };
  tap("Push it?", 1000);
  rerender(bar("Who reviews?"));
  tap("Who reviews?", 1260);
  expect(picked.mock.calls).toEqual([["Push it?"]]);
  tap("Who reviews?", 2000);
  expect(picked).toHaveBeenLastCalledWith("Who reviews?");
  now.mockRestore();
});
