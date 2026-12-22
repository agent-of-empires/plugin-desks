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
