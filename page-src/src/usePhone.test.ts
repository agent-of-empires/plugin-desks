import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { PHONE, STACK } from "./usePhone";

const css = readFileSync("src/index.css", "utf8");
/** The @media queries of one @custom-variant block. */
const queries = (name: string) => {
  const block = css.split(`@custom-variant ${name} {`)[1].split("\n}")[0];
  return [...block.matchAll(/@media ([^{]+) \{/g)].map((m) => m[1]);
};

describe("the layouts", () => {
  it("are the same in the styles and in the page's code", () => {
    expect(queries("phone")).toEqual(PHONE.split(", "));
    expect(queries("stack")).toEqual([STACK]);
  });

  it("the page's colour on a phone is there from the first paint", () => {
    const query = css.match(/@media ([^{]+) \{\s*:root \{\s*--color-page:/)![1];
    expect(readFileSync("desk.html", "utf8")).toContain(`@media ${query} { html { background: var(--color-surface-900,`);
  });
});
