import type { ReactNode } from "react";

function inlineMarkdown(value: string): ReactNode[] {
  const parts = value.split(/(`[^`]+`|\*\*[^*]+\*\*|\*[^*]+\*|\[[^\]]+\]\([^)]*\))/g);
  return parts.map((part, index) => {
    if (part.startsWith("`") && part.endsWith("`")) {
      return <code className="rounded bg-slate-100 px-1.5 py-0.5 text-[0.9em] text-violet" key={index}>{part.slice(1, -1)}</code>;
    }
    if (part.startsWith("**") && part.endsWith("**")) {
      return <strong key={index}>{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith("*") && part.endsWith("*")) {
      return <em key={index}>{part.slice(1, -1)}</em>;
    }
    const link = part.match(/^\[([^\]]+)\]\(([^)]+)\)$/);
    if (link) {
      try {
        const url = new URL(link[2], window.location.origin);
        if (url.protocol === "http:" || url.protocol === "https:") {
          return <a className="font-semibold text-violet underline underline-offset-2" href={url.toString()} key={index} rel="noreferrer" target="_blank">{link[1]}</a>;
        }
      } catch {
        return <span key={index}>{link[1]}</span>;
      }
      return <span key={index}>{link[1]}</span>;
    }
    return <span key={index}>{part}</span>;
  });
}

export function MarkdownContent({ content }: { content: string }) {
  const lines = content.split(/\r?\n/);
  const blocks: ReactNode[] = [];
  let listItems: string[] = [];
  let codeLines: string[] = [];

  const flushList = () => {
    if (listItems.length) {
      blocks.push(<ul className="my-3 list-disc space-y-1 pl-6" key={`list-${blocks.length}`}>{listItems.map((item, index) => <li key={index}>{inlineMarkdown(item)}</li>)}</ul>);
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
          ? <h1 className={className} key={`heading-${blocks.length}`}>{inlineMarkdown(heading[2])}</h1>
          : level === 2
            ? <h2 className={className} key={`heading-${blocks.length}`}>{inlineMarkdown(heading[2])}</h2>
            : <h3 className={className} key={`heading-${blocks.length}`}>{inlineMarkdown(heading[2])}</h3>,
      );
    } else if (line.trim()) {
      blocks.push(<p className="my-3" key={`paragraph-${blocks.length}`}>{inlineMarkdown(line)}</p>);
    }
  });
  flushList();
  flushCode();

  return <div className="break-words">{blocks}</div>;
}
