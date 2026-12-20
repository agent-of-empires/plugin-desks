import { createContext, useContext, useState, type ReactNode } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import { ImagesCtx, LinksCtx, goesTo, webUrl } from "../links";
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

const hasImage = (n: Node | undefined): boolean => n?.tagName === "img" || !!n?.children?.some(hasImage);

const InLinkCtx = createContext(false);

/** An image of a body, or its text where it can't load. A broken one links to its address, unless it is in a link. */
function WebImage({ src, alt, title, width, height }: { src?: string; alt?: string; title?: string; width?: number | string; height?: number | string }) {
  const allowed = useContext(ImagesCtx);
  const inLink = useContext(InLinkCtx);
  const [broken, setBroken] = useState(false);
  const text = `[${alt || "image"}]`;
  if (!allowed) return <span title={src}>{text}</span>;
  if (!broken && webUrl(src)?.protocol === "https:")
    return (
      <img src={src} alt={alt || "image"} title={title} width={width} height={height} loading="lazy" referrerPolicy="no-referrer" draggable={false} onError={() => setBroken(true)} />
    );
  return inLink ? text : <Anchor href={src} text={text}>{text}</Anchor>;
}

/** A web link opens through the dashboard; any other, and each one in a dashboard that can't open it, is inert text
 *  with its address as the tooltip: a click on it would navigate the frame, which the dashboard then removes.
 *  An image can show any text, so its link always has the address, and before it: after a tall one it is out of sight. */
function Anchor({ href, text, image, children }: { href?: string; text: string; image?: boolean; children: ReactNode }) {
  const open = useContext(LinksCtx);
  const to = webUrl(href);
  const above = useContext(ImagesCtx) && image;
  const real = to && goesTo(above ? "" : text, to);
  return (
    <InLinkCtx value>
      {above && real && <span className="md-real">({real}) </span>}
      {to && open ? (
        <WebLink url={to.href} className="md-link">
          {children}
        </WebLink>
      ) : (
        <span className="md-link" title={href}>
          {children}
        </span>
      )}
      {!above && real && <span className="md-real"> ({real})</span>}
    </InLinkCtx>
  );
}

// one set for every body, so a fold keeps its element (and focus) across renders
const COMPONENTS: Components = {
  a: ({ href, node, children }) => (
      <Anchor href={href} text={textOf(node as Node)} image={hasImage(node as Node)}>
        {children}
      </Anchor>
    ),
  img: ({ src, alt, title, width, height }) => (
      <WebImage key={String(src)} src={typeof src === "string" ? src : undefined} alt={alt} title={title} width={width} height={height} />
    ),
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
