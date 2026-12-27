/* Code in a sentence. A description is written with backticks round whatever is typed exactly as it stands: a
   command, a file's name, a label. `coded` shows each such part as a chip in monospace, with a border and a tinted
   background, that selects as one piece. A command or a value someone would paste has a small button that copies it;
   a single word has none.

   Every description goes through `coded`: a row's hint and its refusal (`setting-row`), a field's hint (`fields`),
   an alert, a dialog's description, and the Engine's own sentences where a page shows them. Markdown someone else
   wrote has its own code (`markdown`), which looks the same. */
import * as React from "react";
import { CheckIcon, CopyIcon } from "lucide-react";
import { cn } from "../lib/utils";

const COPIED_FOR = 1500; // how long the button shows that it copied, in milliseconds

/** Whether code is something to paste: a command, which has a space in it, or a path or a value of some length. */
const pasted = (code: string) => /\s/.test(code.trim()) || (code.length >= 12 && /[/\\=@:~]/.test(code));

/** One piece of code, as a chip. `copy`: whether it has a button that copies it; left out, a command or a value
    has one and a single word has none. */
export function Code({ children, copy, className }: { children: string; copy?: boolean; className?: string }) {
  const [did, setDid] = React.useState<"copied" | "selected" | null>(null);
  const text = React.useRef<HTMLElement>(null);
  React.useEffect(() => {
    if (did === null) return;
    const timer = window.setTimeout(() => setDid(null), COPIED_FOR);
    return () => window.clearTimeout(timer);
  }, [did]);

  async function onCopy() {
    try {
      await navigator.clipboard.writeText(children);
      setDid("copied");
    } catch {
      // No clipboard here, such as a Console not opened over https: it is selected instead, ready to copy by hand.
      if (text.current) window.getSelection()?.selectAllChildren(text.current);
      setDid("selected");
    }
  }

  const says = did === "copied" ? "Copied" : did === "selected" ? "Selected. Copy it yourself" : "Copy";
  return (
    <span data-slot="code"
          className={cn("rounded-sm border border-border bg-muted box-decoration-clone px-1 py-px text-foreground", className)}>
      <code ref={text} className="font-mono text-[0.9em] break-all select-all">{children}</code>
      {(copy ?? pasted(children)) && (
        <button type="button" onClick={onCopy} aria-label={says} title={says}
                className={cn("relative ml-1 inline-flex size-4 items-center justify-center rounded-sm align-[-0.2em] text-muted-foreground outline-none",
                  "after:absolute after:-inset-2 hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50")}>
          {did === "copied" ? <CheckIcon className="size-3 text-ok" aria-hidden /> : <CopyIcon className="size-3" aria-hidden />}
        </button>
      )}
    </span>
  );
}

function parts(text: string, copy?: boolean) {
  const out: React.ReactNode[] = [];
  const code = /`([^`\n]+)`/g;
  let from = 0;
  for (let found = code.exec(text); found; found = code.exec(text)) {
    if (found.index > from) out.push(text.slice(from, found.index));
    out.push(<Code key={found.index} copy={copy}>{found[1]}</Code>);
    from = found.index + found[0].length;
  }
  if (from < text.length) out.push(text.slice(from));
  return out;
}

/** Words with every part in backticks shown as code. Only plain text is looked at: anything else among the words,
    such as a link, is left as it is. `copy` false: no chip has a copy button, for words inside something that is
    pressed as a whole, such as a row that is a link. */
export function coded(said: React.ReactNode, copy?: boolean): React.ReactNode {
  if (typeof said === "string") return said.includes("`") ? parts(said, copy) : said;
  if (!Array.isArray(said)) return said;
  return React.Children.map(said, (part) => (typeof part === "string" && part.includes("`") ? parts(part, copy) : part));
}
