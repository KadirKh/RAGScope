import type { ReactNode } from "react";

type Props = { content: string; citationIds?: string[]; onCitation?: (citationId: string) => void };

function inlineMarkdown(value: string, citationIds: Set<string>, onCitation?: (citationId: string) => void): ReactNode[] {
  const parts = value.split(/(`[^`]+`|\*\*[^*]+\*\*|\*[^*]+\*|\[[^\]]+\]\([^)]*\)|\[(?:S\d+(?:,\s*S\d+)*)\])/g);
  return parts.map((part, index) => {
    if (part.startsWith("`") && part.endsWith("`")) {
      return <code className="rounded bg-accent/10 px-1.5 py-0.5 text-[0.9em] text-accent" key={index}>{part.slice(1, -1)}</code>;
    }
    if (part.startsWith("**") && part.endsWith("**")) {
      return <strong key={index}>{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith("*") && part.endsWith("*")) {
      return <em key={index}>{part.slice(1, -1)}</em>;
    }
    const citation = part.match(/^\[((?:S\d+)(?:,\s*S\d+)*)\]$/);
    if (citation) {
      const ids = [...new Set(citation[1].split(",").map((id) => id.trim()))];
      return (
        <span className="mx-0.5 inline-flex gap-0.5" key={index}>
          {ids.map((id) => citationIds.has(id)
            ? <button className="rounded bg-accent/10 px-1.5 py-0.5 text-xs font-semibold text-accent underline decoration-accent/40 underline-offset-2 hover:bg-accent/20 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40" type="button" onClick={() => onCitation?.(id)} key={id} aria-label={`View source ${id}`}>{`[${id}]`}</button>
            : <span key={id}>{`[${id}]`}</span>)}
        </span>
      );
    }
    const link = part.match(/^\[([^\]]+)\]\(([^)]+)\)$/);
    if (link) {
      try {
        const url = new URL(link[2], window.location.origin);
        if (url.protocol === "http:" || url.protocol === "https:") {
          return <a className="font-semibold text-accent underline underline-offset-2" href={url.toString()} key={index} rel="noreferrer" target="_blank">{link[1]}</a>;
        }
      } catch {
        return <span key={index}>{link[1]}</span>;
      }
      return <span key={index}>{link[1]}</span>;
    }
    return <span key={index}>{part}</span>;
  });
}

export function MarkdownContent({ content, citationIds = [], onCitation }: Props) {
  const citationSet = new Set(citationIds);
  const lines = content.split(/\r?\n/);
  const blocks: ReactNode[] = [];
  let listItems: string[] = [];
  let codeLines: string[] = [];

  const flushList = () => {
    if (listItems.length) {
      blocks.push(<ul className="my-3 list-disc space-y-1 pl-6" key={`list-${blocks.length}`}>{listItems.map((item, index) => <li key={index}>{inlineMarkdown(item, citationSet, onCitation)}</li>)}</ul>);
      listItems = [];
    }
  };
  const flushCode = () => {
    if (codeLines.length) {
      blocks.push(<pre className="my-3 max-w-full overflow-x-auto rounded-xl bg-slate-950 p-4 text-sm text-slate-100" key={`code-${blocks.length}`}><code>{codeLines.join("\n")}</code></pre>);
      codeLines = [];
    }
  };

  lines.forEach((line) => {
    if (line.trim().startsWith("```")) {
      flushList();
      if (codeLines.length) flushCode();
      else codeLines.push("");
      return;
    }
    if (codeLines.length) {
      codeLines.push(line);
      return;
    }
    const list = line.match(/^\s*[-*]\s+(.+)$/);
    if (list) {
      listItems.push(list[1]);
      return;
    }
    flushList();
    const heading = line.match(/^(#{1,3})\s+(.+)$/);
    if (heading) {
      const level = heading[1].length;
      const className = level === 1 ? "mt-5 text-2xl font-bold" : level === 2 ? "mt-4 text-xl font-bold" : "mt-3 text-lg font-semibold";
      blocks.push(
        level === 1
          ? <h1 className={className} key={`heading-${blocks.length}`}>{inlineMarkdown(heading[2], citationSet, onCitation)}</h1>
          : level === 2
            ? <h2 className={className} key={`heading-${blocks.length}`}>{inlineMarkdown(heading[2], citationSet, onCitation)}</h2>
            : <h3 className={className} key={`heading-${blocks.length}`}>{inlineMarkdown(heading[2], citationSet, onCitation)}</h3>,
      );
    } else if (line.trim()) {
      blocks.push(<p className="my-3" key={`paragraph-${blocks.length}`}>{inlineMarkdown(line, citationSet, onCitation)}</p>);
    }
  });
  flushList();
  flushCode();

  return <div className="break-words">{blocks}</div>;
}
