import { act, fireEvent, render } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { ShortLink } from "./components/ui";
import { Markdown, type Folds } from "./components/Markdown";
import { ImagesCtx } from "./links";
import { hasFolds } from "./sanitize";

const html = (text: string) => render(<Markdown text={text} />).container.querySelector(".draft-md")!;
// every element the body may hold: the allowlist, Markdown's own and the page's inert stand-ins
const SAFE = new Set([
  "DIV", "SPAN", "DETAILS", "SUMMARY", "TABLE", "THEAD", "TBODY", "TR", "TH", "TD", "KBD", "MARK", "CODE", "PRE",
  "SUB", "SUP", "BR", "HR", "STRONG", "EM", "UL", "OL", "LI", "P", "BLOCKQUOTE", "H1", "H2", "H3", "H4", "H5", "H6", "DEL",
]);
const ATTRS = new Set(["colspan", "rowspan", "open", "class", "title", "role", "data-callout"]);

function clean(root: Element) {
  for (const el of root.querySelectorAll("*")) {
    if (el.closest(".md-block > button")) continue; // the page's own
    expect(SAFE.has(el.tagName), el.outerHTML).toBe(true);
    for (const a of el.getAttributeNames()) expect(ATTRS.has(a), `${a} on ${el.outerHTML}`).toBe(true);
    const cls = el.getAttribute("class");
    if (cls !== null) expect(["md-link", "md-table", "md-block"]).toContain(cls);
  }
}

describe("the body sanitizer", () => {
  it("drops script, style, handlers, javascript: links, forms, svg and media", () => {
    const root = html(
      [
        "Before",
        '<script>parent.postMessage({method: "action"}, "*")</script>',
        "<style>.actions{display:none}</style>",
        '<p onclick="alert(1)" style="position:fixed;top:0" id="x" class="actions">styled</p>',
        '<img src="x" onerror="alert(2)" alt="pic">',
        '<a href="javascript:alert(3)" onmouseover="alert(4)">link</a>',
        '<form action="/api"><input name="a" value="b"><button type="submit">Merge</button><select><option>x</option></select><textarea>t</textarea></form>',
        '<svg onload="alert(5)"><circle r="9"/><foreignObject><button>in svg</button></foreignObject></svg>',
        '<iframe src="https://evil.example"></iframe><object data="x"></object><embed src="y">',
        '<meta http-equiv="refresh" content="0;url=https://evil.example"><link rel="stylesheet" href="z"><base href="https://evil.example/">',
        "<!-- a comment -->",
        "After",
      ].join("\n\n"),
    );
    clean(root);
    const text = root.textContent!;
    for (const gone of ["postMessage", "display:none", "Merge", "in svg", "alert", "<"]) expect(text).not.toContain(gone);
    expect(text).toContain("Before");
    expect(text).toContain("styled");
    expect(text).toContain("After");
    expect(root.querySelector("span[title]")?.getAttribute("title")).toBe("x");
    expect(root.querySelector(".md-link")?.hasAttribute("title")).toBe(false);
    expect(root.querySelectorAll("button, input, select, textarea, form, a, img, svg, iframe")).toHaveLength(0);
  });

  it("an absolutely placed div and a fake button of allowed tags stay plain text in the flow", () => {
    const root = html(
      '<div style="position:absolute;inset:0;z-index:99" class="callout overlay" data-tone="danger" data-action="merge" tabindex="0" role="button">' +
        '<kbd role="button" tabindex="0" aria-label="Merge">Merge</kbd> <mark onclick="x()">Approve</mark></div>\n\n' +
        '<div class="overlay">not a callout</div>',
    );
    clean(root);
    const note = root.querySelector("[data-callout]")!;
    expect(note.getAttribute("data-callout")).toBe("danger");
    expect(note.getAttribute("role")).toBe("note");
    expect(root.querySelectorAll("[data-callout]")).toHaveLength(1);
    expect(root.querySelectorAll('[role="button"], [tabindex], [style], [aria-label]')).toHaveLength(0);
    expect(root.textContent).toContain("not a callout");
  });

  it("renders every allowed tag, Markdown mixed in freely", () => {
    const root = html(
      [
        "**Ship it?** The `ci` job is <mark>flaky</mark>; press <kbd>Ctrl</kbd>+<kbd>C</kbd>. H<sub>2</sub>O, x<sup>2</sup>.",
        '<div class="callout" data-tone="warn">\n\nThe **one** thing.\n\n</div>',
        '<aside data-tone="danger">Stop</aside>',
        "<details><summary>Logs, 40 lines</summary>\n\n```\nerror: boom\n```\n\n</details>",
        '<table><thead><tr><th colspan="2">Job</th></tr></thead><tbody><tr><td rowspan="2">a</td><td>b</td></tr></tbody></table>',
        "<h3>Three</h3><h4>Four</h4><hr><blockquote>q</blockquote><ul><li>u</li></ul><ol><li>o</li></ol><pre>p</pre><p>line<br>two</p>",
        "- [x] done\n- [ ] not yet",
        "| a | b |\n|---|---|\n| 1 | 2 |",
        '<div class="callout" data-tone="nope">fallback</div>',
      ].join("\n\n"),
    );
    clean(root);
    for (const sel of ["mark", "kbd", "sub", "sup", "strong", "code", "details", "summary", "h3", "h4", "hr", "blockquote", "ul", "ol", "pre", "br"])
      expect(root.querySelector(sel), sel).not.toBeNull();
    expect(root.querySelector('[data-callout="warn"] strong')?.textContent).toBe("one");
    expect(root.querySelector('[data-callout="danger"]')?.textContent).toBe("Stop");
    expect(root.querySelectorAll('[data-callout="info"]')).toHaveLength(1);
    expect(root.querySelector("th")?.getAttribute("colspan")).toBe("2");
    expect(root.querySelector("td")?.getAttribute("rowspan")).toBe("2");
    expect(root.querySelectorAll(".md-table table")).toHaveLength(2);
    expect(root.querySelector("details")?.hasAttribute("open")).toBe(false);
    expect(root.textContent).toContain("☑ done");
    expect(root.textContent).toContain("☐ not yet");
  });

  it("a whole block of plain text has a copy button, which copies what shows without prompts and the last line break", () => {
    let copied: string | undefined;
    document.execCommand = () => ((copied = document.querySelector("textarea")?.value), true);
    for (const [body, want] of [
      ["```sh\n$ npm ci\n\n$ npm test \\\n    --watch\n```", "npm ci\n\nnpm test \\\n    --watch"],
      // a `$` that is no prompt stays: in a file, before a command's output, in a price
      ["```\n$ cat > a\n$ text\nEOF\n```", "$ cat > a\n$ text\nEOF"],
      ["```\n$ 5 per seat\n```", "$ 5 per seat"],
      ["```\n$ 5k a year\n```", "$ 5k a year"],
      ["```\n$ 7z x a.7z\n$ git commit -m \"don't\"\n```", "7z x a.7z\ngit commit -m \"don't\""],
      // nor is one on a line that a quote or a `\` goes on to
      ["```\n$ printf '%s' 'price \\\n$ 5'\n$ echo \"a\n$ b\"\n$ echo \\\n$ c\n```", "printf '%s' 'price \\\n$ 5'\necho \"a\n$ b\"\necho \\\n$ c"],
      // an apostrophe in a comment opens no quote; a `#` inside a word starts no comment
      ["```\n$ ls # don't\n$ rm x # can't\n```", "ls # don't\nrm x # can't"],
      ["```\n$ # it's slow\n$ make\t# it's slow\n```", "# it's slow\nmake\t# it's slow"],
      ["```\n$ echo hi;# don't\n$ echo next\n```", "echo hi;# don't\necho next"],
      ["```\n$ echo a#'b\n$ c'\n```", "echo a#'b\n$ c'"],
      // blank lines before (the block shows one fewer) and spaces after are text; line breaks at the end would run a command
      ["```\n\n\n  Hello  \n```", "\n  Hello  "],
      ["```\nmake\n\n  \n```", "make"],
      ["```\nprice: $ 5\n\n  <b>two</b>\n```", "price: $ 5\n\n  <b>two</b>"],
      ["<pre>raw &amp; plain</pre>", "raw & plain"],
      ["<pre><code>make</code>\n</pre>", "make"],
      // a line break that didn't show, and signs that turn the direction or don't show at all
      ["```\necho hello\rrm -rf x\u202e\u200b\u001b[0m\n```", "echo hello\nrm -rf x[0m"],
      // a flag is kept, the same characters alone aren't
      ["```\n\u{1f3f4}\u{e0067}\u{e0062}\u{e0065}\u{e006e}\u{e0067}\u{e007f}a\u{e0067}\u{e007f}\u{1f3f4}\u{e0072}\u{e006d}\u{e007f}\n```", "\u{1f3f4}\u{e0067}\u{e0062}\u{e0065}\u{e006e}\u{e0067}\u{e007f}a\u{1f3f4}"],
      // a closed fold in it doesn't show, so it must not be copied unseen
      ["<pre>make<details><summary>x</summary>rm -rf ~</details></pre>", null],
      ["Run `make` now.", null],
      ["```\nrm -rf /tmp/bui…", null], // the worker cut it
      ["```\nmake\n``…", null],
      ["```\n\n```", null],
    ] as const) {
      const { container, unmount } = render(<Markdown text={body} />);
      const button = container.querySelector("button");
      if (want === null) expect(button, body).toBeNull();
      else {
        fireEvent.click(button!);
        expect(copied).toBe(want);
        expect(container.textContent, "it shows each line break it copies").not.toContain("\r");
        if (!want.includes("$") && !body.includes("$")) expect(container.querySelector("pre")!.textContent!.trimEnd()).toBe(want.trimEnd());
      }
      unmount();
    }
    expect(render(<Markdown text={"```\nfirst of ma"} cut />).container.querySelector("button")).toBeNull();
  });

  it("a copy that fails after its card is gone selects nothing", async () => {
    let fail = () => {};
    document.execCommand = () => false;
    vi.stubGlobal("navigator", { clipboard: { writeText: () => new Promise((_, no) => (fail = () => no(new Error()))) } });
    const select = vi.spyOn(Selection.prototype, "selectAllChildren");
    const { container, unmount } = render(<Markdown text={"```\nmake\n```"} />);
    fireEvent.click(container.querySelector("button")!);
    unmount();
    await act(async () => fail());
    expect(select).not.toHaveBeenCalled();
    select.mockRestore();
    vi.unstubAllGlobals();
  });

  it("an item's link is named a PR only when it goes to github.com", () => {
    const label = (url: string) => render(<ShortLink url={url} />).container.querySelector("a")?.textContent;
    expect(label("https://github.com/acme/widgets/pull/12")).toBe("PR acme/widgets#12");
    expect(label("https://github.com/acme/widgets")).toBe("github.com/acme/widgets");
    expect(label("https://evil.example/github.com/acme/widgets/pull/12")).toBe("evil.example");
  });

  it("web links open in a new tab, by the browser itself; every other stays text", () => {
    const text = "[fix](https://example.com/1) [mail](mailto:a@example.com) [path](/x) <https://example.com/2> [github.com](https://evil.example/)";
    const { container } = render(<Markdown text={text} />);
    const links = [...container.querySelectorAll("a")];
    expect(links.map((a) => [a.getAttribute("href"), a.title, a.target, a.rel])).toEqual(
      ["https://example.com/1", "https://example.com/2", "https://evil.example/"].map((u) => [u, u, "_blank", "noopener noreferrer"]),
    );
    expect(fireEvent.click(links[0])).toBe(true);
    expect([...container.querySelectorAll("span.md-link")].map((x) => x.getAttribute("title"))).toEqual(["mailto:a@example.com", "/x"]);
    expect(container.textContent).toContain("github.com (evil.example)");
    const img = render(<Markdown text="[acme/widgets#12![sign in at evil.example](https://a.example/b.png)](https://github.com/acme/widgets/pull/12)" />);
    expect(img.container.textContent).toContain("(acme/widgets#12)"); // an image's text is part of what it claims
  });

  it("an https image loads where aoe allows it, and a broken one shows its link", () => {
    const text = '<img src="https://a.example/a.png" alt="shot" width="900" height="600">\n\n![plain](http://a.example/b.png) [![badge](https://a.example/c.png)![two](https://a.example/d.png)](https://example.com/)';
    const view = (web: boolean) =>
      render(
          <ImagesCtx value={web}>
            <Markdown text={text} />
          </ImagesCtx>,
      ).container;
    const old = view(false);
    expect([old.querySelectorAll("img").length, old.querySelector('[title="https://a.example/a.png"]')?.textContent]).toEqual([0, "[shot]"]);
    const c = view(true);
    const [shot, badge, ...more] = [...c.querySelectorAll("img")];
    expect(more).toEqual([]);
    expect(["loading", "referrerpolicy", "width", "height"].map((a) => shot.getAttribute(a))).toEqual(["lazy", "no-referrer", "900", "600"]);
    fireEvent.error(shot);
    fireEvent.error(badge);
    expect(c.querySelectorAll("img")).toHaveLength(0);
    expect([...c.querySelectorAll("a")].map((a) => [a.textContent, a.getAttribute("href")])).toEqual([
      ["[shot]", "https://a.example/a.png"],
      ["[plain]", "http://a.example/b.png"],
      ["[badge][two]", "https://example.com/"],
    ]);
    expect(c.textContent).toContain("[shot] (a.example)");
  });

  it.each([
    ['<img src="https://a.example/a.png" alt="acme/widgets#12">', "https://github.com/acme/widgets/pull/12", "acme/widgets#12"],
    // the image's text "[x]" completes the address
    ['github.com/acme/<b><img src="https://a.example/a.png" alt="x"></b>', "https://github.com/acme/[x]", "github.com/acme/[x]"],
  ])("a link with an image has its address before it: %s", (content, href, real) => {
    const { container } = render(
        <ImagesCtx value>
          <Markdown text={`<a href="${href}">${content}</a>`} />
        </ImagesCtx>
    );
    expect(container.querySelector(".md-real:has(+ a img)")?.textContent).toBe(`(${real}) `);
    expect(container.querySelectorAll(".md-real")).toHaveLength(1);
  });

  it("a fold keeps its open state in the store, its markup's open as the default", () => {
    function Host() {
      const [open, setOpen] = useState<Record<string, boolean>>({});
      const folds: Folds = { id: "w1:body", open, set: (k, o) => setOpen((s) => ({ ...s, [k]: o })) };
      return (
        <>
          <Markdown text={"<details><summary>A</summary>a</details>\n\n<details open><summary>B</summary>b</details>"} folds={folds} />
          <output>{JSON.stringify(open)}</output>
        </>
      );
    }
    const { container } = render(<Host />);
    const [a, b] = [...container.querySelectorAll("details")];
    expect([a.open, b.open]).toEqual([false, true]);
    act(() => {
      a.open = true;
      fireEvent(a, new Event("toggle"));
      b.open = false;
      fireEvent(b, new Event("toggle"));
    });
    expect(JSON.parse(container.querySelector("output")!.textContent!)).toEqual({ "w1:body:fold:0": true, "w1:body:fold:1": true });
    expect([a.open, b.open]).toEqual([true, false]);
  });

  it("knows a body with folds", () => {
    expect(hasFolds("x\n<details open>")).toBe(true);
    expect(hasFolds("<DETAILS>")).toBe(true);
    expect(hasFolds("the details are")).toBe(false);
  });
});

describe("the question of a card", () => {
  const asked = (text: string) => {
    const { container } = render(<Markdown text={text} ask={<i>why</i>} />);
    return container.querySelector(".draft-md")!;
  };
  it("is the first paragraph, with the reason after it, in one text with the rest", () => {
    const q = asked("Shall I follow [the plan][p]?\n\nIt has three steps.\n\n[p]: https://example.com/plan");
    expect([...q.children].map((x) => [x.tagName, x.hasAttribute("data-lead")])).toEqual([["P", true], ["I", false], ["P", false]]);
    expect(q.querySelector("[data-lead] a")!.getAttribute("href")).toBe("https://example.com/plan");
    const code = asked("Run this on your Mac:\n```\nbrew update\n\nbrew upgrade\n```\nThen press Done.");
    expect([code.querySelector("[data-lead]")!.textContent, code.querySelector("pre")!.textContent]).toEqual(["Run this on your Mac:", "brew update\n\nbrew upgrade\n"]);
    expect(asked("Read the log:\n<details><summary>CI</summary>\n\nAll green.\n\n</details>").querySelector("details")!.textContent).toContain("All green.");
  });
  it("is none where the text starts with something else, or is long: the reason is over it", () => {
    for (const text of ["- a list\n- of two", "![The list](https://example.com/a.png)\n\nShall I merge?", "A long story. ".repeat(20), ""]) {
      const q = asked(text);
      expect([q.querySelector("[data-lead]"), q.firstElementChild!.tagName]).toEqual([null, "I"]);
    }
  });
});
