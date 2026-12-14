import rehypeRaw from "rehype-raw";
import rehypeSanitize, { type Options as Schema } from "rehype-sanitize";
import remarkBreaks from "remark-breaks";
import remarkGfm from "remark-gfm";

// Bodies quote untrusted GitHub text, and a page action from this page counts as the maintainer's
// click on the dashboard: markup must never run script, add a control or sit over the card's
// buttons. So only the tags and attributes below survive (no style, no class but "callout", no
// id, no handler), and buttons, choices, the form and the note stay outside the body, in code.
export const TONES = ["info", "warn", "danger"];

/** The HTML a body may carry, with what Markdown itself writes (h1 to h6, del, a, img). */
export const SCHEMA: Schema = {
  tagNames: [
    "details", "summary", "table", "thead", "tbody", "tr", "th", "td", "kbd", "mark", "code", "pre",
    "sub", "sup", "br", "hr", "strong", "em", "ul", "ol", "li", "p", "blockquote", "h1", "h2", "h3",
    "h4", "h5", "h6", "del", "a", "img", "div", "aside",
  ],
  attributes: {
    a: ["href", "title"],
    img: ["src", "alt", "title"],
    th: ["colSpan", "rowSpan"],
    td: ["colSpan", "rowSpan"],
    details: ["open"],
    div: [["className", "callout"], ["dataTone", ...TONES]],
    aside: [["dataTone", ...TONES]],
  },
  protocols: { href: ["http", "https", "mailto"], src: ["http", "https"] },
  // dropped with their content; any other tag not listed is unwrapped to its text
  strip: [
    "script", "style", "template", "noscript", "title", "textarea", "select", "option", "button",
    "svg", "math", "iframe", "object", "embed", "frame", "frameset",
  ],
  required: {},
  clobber: [],
  clobberPrefix: "",
  allowComments: false,
  allowDoctypes: false,
};

type El = { type: string; tagName?: string; properties?: Record<string, unknown>; children?: El[]; value?: string };

/** Markdown's task-list checkboxes become ☐ and ☑ before the raw HTML is read, so no input survives. */
function taskBoxes() {
  const walk = (n: El) =>
    n.children?.forEach((c, i) => {
      if (c.type === "element" && c.tagName === "input" && c.properties?.type === "checkbox")
        n.children![i] = { type: "text", value: c.properties.checked ? "☑" : "☐" };
      else walk(c);
    });
  return (tree: El) => walk(tree);
}

/** After the sanitizer: a div that is not a callout is unwrapped, and each fold is numbered. */
function settle() {
  return (tree: El) => {
    let fold = 0;
    const walk = (n: El) => {
      if (!n.children) return;
      n.children = n.children.flatMap((c) => {
        if (c.type !== "element") return [c];
        walk(c);
        const cls = c.properties?.className;
        if (c.tagName === "div" && !(Array.isArray(cls) && cls.includes("callout"))) return c.children || [];
        if (c.tagName === "details") c.properties = { ...c.properties, dataFold: fold++ };
        return [c];
      });
    };
    walk(tree);
  };
}

export const REMARK = [remarkGfm, remarkBreaks];
export const REHYPE = [taskBoxes, rehypeRaw, [rehypeSanitize, SCHEMA], settle] as const;

/** Whether a body has folds of its own, so the page shows it whole. */
export const hasFolds = (text: string) => /<details[\s>]/i.test(text);
