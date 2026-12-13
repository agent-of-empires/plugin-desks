import ReactMarkdown, { type Components } from "react-markdown";
import remarkBreaks from "remark-breaks";
import remarkGfm from "remark-gfm";

// A click on a link would navigate the sandboxed frame, which the dashboard then removes, and
// images cannot load: render both inert, keeping the target visible as a tooltip.
const components: Components = {
  a: ({ href, children }) => (
    <span className="md-link" title={href}>
      {children}
    </span>
  ),
  img: ({ alt, src }) => <span title={src}>[{alt || "image"}]</span>,
};

/** A draft body as GitHub will render it: GFM, with single newlines as breaks. */
export function Markdown({ text }: { text: string }) {
  return (
    <div className="draft-md">
      <ReactMarkdown
        remarkPlugins={[remarkGfm, remarkBreaks]}
        components={components}
      >
        {text}
      </ReactMarkdown>
    </div>
  );
}
