import { describe, expect, it } from "vitest";
import { realTarget, webUrl } from "./links";

const real = (text: string, href: string) => realTarget(text, webUrl(href)!);

describe("what a link opens", () => {
  it("only an absolute web address", () => {
    expect(webUrl("https://github.com/acme/widgets")?.href).toBe("https://github.com/acme/widgets");
    for (const x of ["mailto:a@example.com", "/settings", "#top", "javascript:alert(1)", "//evil.example", "https://", undefined, ""])
      expect(webUrl(x), String(x)).toBeNull();
  });
});

describe("where a link really goes", () => {
  it("shows when its text is another address", () => {
    expect(real("github.com/acme/widgets", "https://evil.example/login")).toBe("evil.example/login");
    expect(real("https://github.com/acme", "https://github.com.evil.example/acme")).toBe("github.com.evil.example/acme");
    expect(real("see https://github.com/acme/widgets/pull/1 first", "https://github.com/acme/widgets/pull/2")).toBe("github.com/acme/widgets/pull/2");
    expect(real("www.example.com", "https://evil.example")).toBe("evil.example");
    expect(real("github​.com", "https://evil.example")).toBe("evil.example");
    expect(real("github.com…", "https://evil.example")).toBe("evil.example");
    expect(real("README.md", "https://evil.example/")).toBe("evil.example");
  });
  it("shows when the address is written to be misread", () => {
    expect(real("https://github.com@evil.example/a", "https://github.com@evil.example/a")).toBe("evil.example/a");
    expect(real("gіthub.com", "https://gіthub.com/")).toMatch(/^xn--/); // a Cyrillic і
  });
  it("and not when the text says it, or names no address", () => {
    for (const [t, h] of [
      ["https://github.com/acme/widgets/", "https://github.com/acme/widgets"],
      ["www.example.com", "http://www.example.com"],
      ["example.com/a", "https://www.example.com/a"],
      ["https://github.com/acme/widgets/pull…", "https://github.com/acme/widgets/pull/12"],
      ["the fix", "https://github.com/acme/widgets/pull/12"],
      ["acme/widgets#12", "https://github.com/acme/widgets/pull/12"],
      ["v1.28.0", "https://github.com/acme/widgets/releases/tag/v1.28.0"],
      ["media.py", "https://github.com/acme/widgets/blob/main/media.py#L3"],
      ["https://example.com/a?b=1#c", "https://example.com/a?b=1#c"],
      ["https://example.com/ä", "https://example.com/%C3%A4"],
    ])
      expect(real(t, h), t).toBe("");
  });
});
