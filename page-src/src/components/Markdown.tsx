import { createContext, useContext, type ReactNode } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import { LinksCtx, goesTo, webUrl } from "../links";
import { REHYPE, REMARK, TONES } from "../sanitize";
import { WebLink } from "./WebLink";

/** Where a body's folds keep their open state: d.s.open, under the card's id. */
export interface Folds {
  id: string;
  open: Record<string, boolean>;
  set: (key: string, open: boolean) => void;
}

const FoldsCtx = createContext<Folds | undefined>(undefined);

function Fold({ i, dflt, children }: { i: unknown; dflt: boolean; children: ReactNode }) {
  const folds = useContext(FoldsCtx);
  // stored as flipped from the markup's own open, since the store keeps only what is true
  const key = `${folds?.id}:fold:${i}`;
  const open = folds ? dflt !== !!folds.open[key] : dflt;
  return (
    <details
      open={open}
      onToggle={(e) => {
        const now = e.currentTarget.open;
        if (folds && now !== open) folds.set(key, now !== dflt);
      }}
    >
      {children}
    </details>
  );
}

const tone = (t: unknown) => (TONES.includes(String(t)) ? String(t) : "info");

type Node = { value?: string; tagName?: string; properties?: { alt?: unknown }; children?: Node[] };
/** the text as it shows, an image's too */
const textOf = (n: Node | undefined): string =>
  n?.value ?? (n?.tagName === "img" ? `[${n.properties?.alt || "image"}]` : (n?.children || []).map(textOf).join(""));

/** A web link opens through the dashboard; any other, and each one in a dashboard that can't open it, is inert text
 *  with its address as the tooltip: a click on it would navigate the frame, which the dashboard then removes. */
function Anchor({ href, text, children }: { href?: string; text: string; children: ReactNode }) {
  const open = useContext(LinksCtx);
  const to = webUrl(href);
  const real = to && goesTo(text, to);
  return (
    <>
      {to && open ? (
        <WebLink url={to.href} className="md-link">
          {children}
        </WebLink>
      ) : (
        <span className="md-link" title={href}>
          {children}
        </span>
      )}
      {real && <span className="md-real"> ({real})</span>}
    </>
  );
}

// one set for every body, so a fold keeps its element (and focus) across renders
const COMPONENTS: Components = {
  a: ({ href, node, children }) => (
      <Anchor href={href} text={textOf(node as Node)}>
        {children}
      </Anchor>
    ),
  // images cannot load: their text, with the address as the tooltip
  img: ({ alt, src }) => <span title={typeof src === "string" ? src : undefined}>[{alt || "image"}]</span>,
  table: ({ children }) => (
      <div className="md-table">
        <table>{children}</table>
      </div>
    ),
  details: ({ node, children }) => (
      <Fold i={node?.properties?.dataFold} dflt={!!node?.properties?.open}>
        {children}
      </Fold>
    ),
  div: ({ node, children }) => (
      <div role="note" data-callout={tone(node?.properties?.dataTone)}>
        {children}
      </div>
    ),
  aside: ({ node, children }) => (
      <div role="note" data-callout={tone(node?.properties?.dataTone)}>
        {children}
      </div>
    ),
};

/** A body as GitHub will render it: GFM, single newlines as breaks, and the HTML SCHEMA allows. */
export function Markdown({ text, folds }: { text: string; folds?: Folds }) {
  return (
    <FoldsCtx.Provider value={folds}>
      <div className="draft-md">
        <ReactMarkdown remarkPlugins={REMARK} rehypePlugins={REHYPE as never} components={COMPONENTS}>
          {text}
        </ReactMarkdown>
      </div>
    </FoldsCtx.Provider>
  );
}
