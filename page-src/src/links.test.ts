import { describe, expect, it } from "vitest";
import { goesTo, webUrl } from "./links";

const goes = (text: string, href: string) => goesTo(text, webUrl(href)!);

describe("what a link opens", () => {
  it("only an absolute web address", () => {
    expect(webUrl("https://github.com/acme/widgets")?.href).toBe("https://github.com/acme/widgets");
    for (const x of ["mailto:a@example.com", "/settings", "#top", "javascript:alert(1)", "//evil.example", "https://", undefined, ""])
      expect(webUrl(x), String(x)).toBeNull();
  });
});

describe("where a link goes, beside its text", () => {
  it("is the real host, whatever the text says", () => {
    for (const t of ["Sign in at github.com", "see github.com/acme/widgets/pull/1", "(github.com/acme)", "→ github.com/acme",
      "github.com/acme/widgets, PR 12", "140.82.121.4", "github\u200b.com", "[github.com/acme]", "the fix", "evil.example", "https://evil.example/"])
      expect(goes(t, "https://evil.example/"), t).toBe("evil.example");
    expect(goes("github.com", "http://2130706433/")).toBe("http://127.0.0.1");
    expect(goes("github.com", "https://github.com@evil.example/a")).toBe("evil.example");
    expect(goes("https://github.com/acme", "https://x:y@github.com/acme")).toBe("github.com");
    expect(goes("github.com", "https://gіthub.com/")).toMatch(/^xn--/); // a Cyrillic і
    expect(goes("github.com", "https://github.com:8443/acme")).toBe("github.com:8443");
    expect(goes("github.com", "https://gist.github.com/acme")).toBe("gist.github.com");
  });
  it("keeps the end of a long host", () => {
    const shown = goes("github.com", `https://github.com.login.session.${"a".repeat(60)}.evil.example/acme`);
    expect(shown).toMatch(/^…a+\.evil\.example$/);
    expect(shown).toHaveLength(60);
  });
  it("says when the address is not encrypted", () => {
    expect(goes("https://example.com/a", "http://example.com/a")).toBe("http://example.com");
    expect(goes("https://github.com/acme/widgets", "http://github.com/acme/widgets")).toBe("http://github.com");
  });
  it("on github.com is the repository and number, or the path", () => {
    const pull = "https://github.com/acme/widgets/pull/12";
    for (const t of ["acme/widgets#13", "acme/other#12", "#13", "PR 13", "widgets", "the fix", "https://github.com/acme/widgets/pull/13", "evil.example",
      "acme/widgets#12 [evil.example]"])
      expect(goes(t, pull), t).toBe("acme/widgets#12");
    expect(goes("acme/widgets#12", `${pull}/files#diff-1`)).toBe("acme/widgets#12");
    expect(goes("media.py", "https://github.com/acme/widgets/blob/main/a.py#L3")).toBe("github.com/acme/widgets/blob/main/a.py");
    expect(goes("acme/widgets", "https://github.com/login/oauth/authorize?client_id=1")).toBe("github.com/login/oauth/authorize");
  });
  it("and is left out only for a github.com link whose whole text is its address", () => {
    for (const [t, h] of [
      ["acme/widgets#12", "https://github.com/acme/widgets/pull/12"],
      ["https://github.com/acme/widgets/pull/12", "https://github.com/acme/widgets/pull/12"],
      ["github.com/acme/widgets", "https://github.com/acme/widgets/"],
      ["acme/widgets", "https://github.com/acme/widgets"],
      ["https://github.com/acme/widgets/pull/12#discussion_r1", "https://github.com/acme/widgets/pull/12#discussion_r1"],
    ])
      expect(goes(t, h), t).toBe("");
    expect(goes("acme/widgets", "https://github.com/acme/widgets?tab=x")).toBe("github.com/acme/widgets");
  });
});
