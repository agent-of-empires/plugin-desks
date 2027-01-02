import { createContext, useContext, useRef, useState, type ComponentProps, type ReactNode } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import { ImagesCtx, goesTo, webUrl } from "../links";
import { REHYPE, REHYPE_CARD, REMARK, TONES } from "../sanitize";
import type { MediaItem } from "../types";
import { toCopy, useCopy } from "../useCopy";
import { CopyMark } from "./ui";
import { Viewer } from "./Viewer";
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

/** The text of a block that holds nothing else, else "": markup in it may hide some, and only what shows is copied. */
const plainOf = (n: Node | undefined): string => {
  const kids = n?.children || [];
  if (kids.every((c) => c.value !== undefined)) return kids.map((c) => c.value).join("");
  const [code, ...more] = kids.filter((c) => c.value?.trim() !== "");
  return n?.tagName === "pre" && code.tagName === "code" && !more.length ? plainOf(code) : "";
};

/** Whether the page shows a body whole; one cut short has no copy buttons, since its last block may be cut too. */
const WholeCtx = createContext(true);

/** A block of text and its copy button, beside it so that it covers none. */
function Block({ text, children }: { text: string; children: ReactNode }) {
  const pre = useRef<HTMLPreElement>(null);
  const plain = toCopy(text);
  const [done, copy] = useCopy(plain);
  // what the worker cuts short ends with "…" (state.py clip): half a command must not be copied
  if (!useContext(WholeCtx) || !plain.trim() || plain.trimEnd().endsWith("…")) return <pre>{children}</pre>;
  return (
    <div className="md-block">
      <pre ref={pre}>{children}</pre>
      <button
        type="button"
        onClick={async () => {
          if (!(await copy()) && pre.current) getSelection()?.selectAllChildren(pre.current); // the card may be gone by then
        }}
        title={done === "no" ? "Not copied: the text is selected, so copy it by hand" : "Copy"}
        aria-label={`Copy ${plain.trimStart().split("\n", 1)[0].slice(0, 60)}`}
      >
        <CopyMark done={done} />
        {done && <span aria-hidden>{done === "ok" ? "Copied" : "Not copied"}</span>}
      </button>
    </div>
  );
}

/** What stands after the question of a card. */
const ReasonCtx = createContext<ReactNode>(null);

const InLinkCtx = createContext(false);
/** Opens a picture of the text in the viewer. */
const OpenCtx = createContext<(img: HTMLImageElement) => void>(() => {});

/** An icon or a badge has nothing more to show: under this many pixels high or wide, as large as the text asks for it. */
const ICON_PX = 48;
function isIcon({ naturalWidth: w, naturalHeight: h }: HTMLImageElement, width: unknown, height: unknown) {
  const shrunk = Math.min(1, (Number(width) || w) / w, (Number(height) || h) / h);
  return !(Math.min(w, h) * shrunk >= ICON_PX);
}

/** An image of a body, or its text where it can't load. A broken one links to its address, unless it is in a link.
 *  Outside a link it opens in the viewer, unless it is an icon. */
function WebImage({ src, alt, title, width, height }: { src?: string; alt?: string; title?: string; width?: number | string; height?: number | string }) {
  const allowed = useContext(ImagesCtx);
  const inLink = useContext(InLinkCtx);
  const open = useContext(OpenCtx);
  const [broken, setBroken] = useState(false);
  const [icon, setIcon] = useState<boolean | null>(null); // known once it is there
  const text = `[${alt || "image"}]`;
  if (!allowed) return <span title={src}>{text}</span>;
  if (!broken && webUrl(src)?.protocol === "https:")
    return (
      <img
        src={src}
        alt={alt || "image"}
        title={title}
        width={width}
        height={height}
        loading="lazy"
        referrerPolicy="no-referrer"
        draggable={false}
        onError={() => setBroken(true)}
        onLoad={(e) => setIcon(isIcon(e.currentTarget, width, height))}
        data-picture={inLink || icon ? undefined : ""}
        {...(!inLink && icon === false && {
          role: "button",
          tabIndex: 0,
          "aria-haspopup": "dialog",
          "aria-label": `${alt || "image"}: view full size`,
          onClick: (e) => {
            e.preventDefault(); // in a fold's summary it would turn the fold too
            open(e.currentTarget);
          },
          onKeyDown: (e) => {
            if ((e.key !== "Enter" && e.key !== " ") || e.ctrlKey || e.metaKey || e.altKey) return;
            e.preventDefault();
            if (!e.repeat) open(e.currentTarget);
          },
        } satisfies ComponentProps<"img">)}
      />
    );
  return inLink ? text : <Anchor href={src} text={text}>{text}</Anchor>;
}

/** A web link opens in a new tab; any other is inert text with its address as the tooltip: a click on it would navigate
 *  the frame, which the dashboard then removes.
 *  An image can show any text, so its link always has the address, and before it: after a tall one it is out of sight. */
function Anchor({ href, text, image, children }: { href?: string; text: string; image?: boolean; children: ReactNode }) {
  const to = webUrl(href);
  const above = useContext(ImagesCtx) && image;
  const real = to && goesTo(above ? "" : text, to);
  return (
    <InLinkCtx value>
      {above && real && <span className="md-real">({real}) </span>}
      {to ? (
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
  p: ({ node, children }) => (node?.properties?.dataLead === "" ? <p data-lead className="text-title leading-snug font-medium">{children}</p> : <p>{children}</p>),
  hr: ({ node }) => (node?.properties?.dataReason === "" ? <ReasonCtx.Consumer>{(reason) => reason}</ReasonCtx.Consumer> : <hr />),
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
  pre: ({ node, children }) => <Block text={plainOf(node as Node)}>{children}</Block>,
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

/** What the viewer needs only for a card's attached media. */
const NO_MEDIA = { pics: { get: () => null, retry: () => {} }, readOnly: false, playing: false, setPlaying: () => {}, original: false, setZoomed: () => {} };

/** A body as GitHub will render it: GFM, single newlines as breaks, and the HTML SCHEMA allows. `ask`: it is a card's,
 *  whose first paragraph asks; this stands after it. */
export function Markdown({ text, folds, cut = false, ask }: { text: string; folds?: Folds; cut?: boolean; ask?: ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  const from = useRef<HTMLElement>(null);
  const [shown, setShown] = useState<{ items: MediaItem[]; at: number } | null>(null);
  const open = (img: HTMLImageElement) => {
    const all = [...box.current!.querySelectorAll<HTMLImageElement>("img[data-picture]")];
    from.current = img;
    setShown({ items: all.map((x) => ({ kind: "image", web: x.src, caption: x.alt })), at: all.indexOf(img) });
  };
  return (
    <FoldsCtx.Provider value={folds}>
      <OpenCtx value={open}>
        <div ref={box} className="draft-md">
          <WholeCtx value={!cut}>
            <ReasonCtx value={ask}>
              <ReactMarkdown remarkPlugins={REMARK} rehypePlugins={(ask === undefined ? REHYPE : REHYPE_CARD) as never} components={COMPONENTS}>
                {text}
              </ReactMarkdown>
            </ReasonCtx>
          </WholeCtx>
        </div>
      </OpenCtx>
      {shown && (
        <Viewer
          {...shown}
          {...NO_MEDIA}
          go={(at) => setShown({ ...shown, at })}
          close={() => {
            setShown(null);
            from.current?.focus({ preventScroll: true });
          }}
        />
      )}
    </FoldsCtx.Provider>
  );
}
