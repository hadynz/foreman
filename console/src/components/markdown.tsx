import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import { cn } from "../lib/utils";

/* The text's headings sit under the page's own, so they start one level down. Links open in a new tab, so the owner
   keeps their place in the Console. */
const components: Components = {
  h1: "h3", h2: "h3", h3: "h4", h4: "h4", h5: "h4", h6: "h4",
  a: ({ node: _node, ...props }) => <a target="_blank" rel="noreferrer" {...props} />,
};

const look = "space-y-2 break-words " +
  "[&_h3]:pt-2 [&_h3]:font-semibold [&_h4]:text-sm [&_h4]:font-semibold " +
  "[&_a]:text-primary [&_a]:underline [&_ul]:list-disc [&_ul]:pl-5 [&_ol]:list-decimal [&_ol]:pl-5 " +
  "[&_blockquote]:border-l-2 [&_blockquote]:border-border [&_blockquote]:pl-3 [&_blockquote]:text-muted-foreground " +
  // Code in a sentence looks as it does in a description (`code`): monospace, a border and a tinted background.
  "[&_code]:rounded-sm [&_code]:border [&_code]:border-border [&_code]:bg-muted [&_code]:px-1 [&_code]:font-mono [&_code]:text-sm " +
  "[&_pre]:overflow-x-auto [&_pre]:rounded-md [&_pre]:border [&_pre]:border-border [&_pre]:bg-muted [&_pre]:p-3 " +
  "[&_pre_code]:border-0 [&_pre_code]:px-0 " +
  "[&_img]:max-w-full [&_hr]:border-border " +
  "[&_table]:block [&_table]:overflow-x-auto [&_table]:text-sm [&_td]:border [&_td]:border-border [&_td]:px-2 [&_td]:py-1 " +
  "[&_th]:border [&_th]:border-border [&_th]:px-2 [&_th]:py-1 [&_th]:text-left";

/** Markdown someone else wrote, such as a change's description. Any HTML in it is shown as text, never run.
    `lines`: a single line break inside a paragraph stays a line break, as in a box someone typed into. */
export function Markdown({ className, lines, children }: { className?: string; lines?: boolean; children: string }) {
  return (
    <div className={cn(look, lines && "[&_p]:whitespace-pre-line", className)}>
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>{children}</ReactMarkdown>
    </div>
  );
}
