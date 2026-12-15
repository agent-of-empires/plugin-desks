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
});
