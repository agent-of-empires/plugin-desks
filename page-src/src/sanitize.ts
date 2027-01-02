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
    img: ["src", "alt", "title", "width", "height"],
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

/** What a link's text may hold, each once: no block, line or box of its own can push the address beside it away. */
const IN_LINK = ["strong", "em", "del", "code", "kbd", "mark", "sub", "sup", "img"];
/** characters that draw nothing, with those that turn the direction; not the joiners, which emoji and some scripts need */
// The flags of England, Scotland and Wales are written with such characters: $1 keeps them.
const UNSEEN = /(\u{1f3f4}\u{e0067}\u{e0062}(?:\u{e0065}\u{e006e}\u{e0067}|\u{e0073}\u{e0063}\u{e0074}|\u{e0077}\u{e006c}\u{e0073})\u{e007f})|(?![\u200c\u200d])\p{Cf}/gu;
/** white space, and the letters that draw as it */
const BLANK = /[\s\u115f\u1160\u2800\u3164\uffa0]+/g;
const oneLine = (s: string) => s.replace(UNSEEN, "$1").replace(BLANK, " ");

/** A link's content as one run of inline text, with single spaces and one image at most: more are their text. */
function inline(kids: El[]): El[] {
  let space = true; // none at the start
  let images = 0;
  const walk = (l: El[], open: string[]): El[] =>
    l.flatMap((c): El[] => {
      if (c.type === "text") {
        let value = oneLine(c.value || "");
        if (space) value = value.replace(/^ /, "");
        if (value) space = value.endsWith(" ");
        return value ? [{ ...c, value }] : [];
      }
      if (c.type !== "element") return [];
      const tag = c.tagName!;
      if (tag === "img") {
        space = false;
        const alt = oneLine(String(c.properties?.alt || "")).trim();
        return [images++ ? { type: "text", value: `[${alt || "image"}]` } : { ...c, properties: { ...c.properties, alt } }];
      }
      if (IN_LINK.includes(tag) && !open.includes(tag)) {
        const children = walk(c.children || [], [...open, tag]);
        return children.length ? [{ ...c, children }] : [];
      }
      const apart = IN_LINK.includes(tag) ? [] : [{ type: "text", value: " " }];
      return walk([...apart, ...(c.children || []), ...apart], open);
    });
  return walk(kids, []);
}

/** A block's text as it shows, since its button copies it: any line break is one, and nothing unseen is in it. */
const inBlock = (s: string) => s.replace(/\r\n?/g, "\n").replace(UNSEEN, "$1").replace(/(?![\t\n])\p{Cc}/gu, "");

/** After the sanitizer: a div that is not a callout is unwrapped, each fold is numbered, a link holds one line of
 *  text, and a block only what shows. */
function settle() {
  return (tree: El) => {
    let fold = 0;
    const walk = (n: El, block = false) => {
      if (!n.children) return;
      n.children = n.children.flatMap((c) => {
        if (block && c.type === "text") return [{ ...c, value: inBlock(c.value || "") }];
        if (c.type !== "element") return [c];
        if (c.tagName === "a") return [{ ...c, children: inline(c.children || []) }];
        walk(c, block || c.tagName === "pre");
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

/** A question, or a paragraph of its size: longer, it reads better in the size of the text. */
const LEAD_MAX = 240;
const words = (n: El): string => n.value ?? (n.children || []).map(words).join("");
/** After all else, for a card: marks a first paragraph that asks, and makes a place for the reason after it, or over a
 *  text that starts otherwise. The body stays one text, so links, code and folds in it stay whole. */
function lead() {
  return (tree: El) => {
    const all = (tree.children ||= []);
    const i = all.findIndex((c) => c.type !== "text" || c.value?.trim());
    const long = all[i]?.tagName === "p" ? words(all[i]).trim().length : 0; // none in one that is only a picture
    const asks = long > 0 && long <= LEAD_MAX;
    if (asks) all[i].properties = { ...all[i].properties, dataLead: "" };
    all.splice(asks ? i + 1 : 0, 0, { type: "element", tagName: "hr", properties: { dataReason: "" }, children: [] });
  };
}
export const REHYPE_CARD = [...REHYPE, lead] as const;

/** Whether a body has folds of its own, so the page shows it whole. */
export const hasFolds = (text: string) => /<details[\s>]/i.test(text);
