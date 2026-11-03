import { useState } from "react";
import type { Source } from "../types";

type Props = { source: Source };

export function SourceCard({ source }: Props) {
  const [expanded, setExpanded] = useState(false);
  return (
    <article className="rounded-lg border border-border bg-surface p-4 shadow-card">
      <button
        className="flex w-full items-start justify-between gap-4 text-left"
        onClick={() => setExpanded((value) => !value)}
        aria-expanded={expanded}
      >
        <span>
          <span className="mr-2 inline-flex rounded-full bg-violet/10 px-2 py-1 text-xs font-bold text-violet">
            {source.source_id}
          </span>
          <span className="font-semibold text-ink">{source.filename}</span>
          <span className="ml-2 text-sm text-muted">page {source.page_number}</span>
        </span>
        <span className="text-sm text-muted">{expanded ? "Hide" : "View"}</span>
      </button>
      {expanded && (
        <div className="mt-4 border-t border-border pt-3">
          <p className="whitespace-pre-wrap text-sm leading-6 text-muted">{source.text}</p>
          <p className="mt-3 text-xs text-muted">
            Chunk {source.chunk_id} · hybrid score {source.score?.toFixed(4) ?? "n/a"}
          </p>
        </div>
      )}
    </article>
  );
}
