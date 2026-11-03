import { useState } from "react";
import type { Ref } from "react";
import type { Source } from "../types";

type Props = { source: Source; selected?: boolean; cited?: boolean; onSelect?: () => void; evidenceRef?: Ref<HTMLElement> };

export function SourceCard({ source, selected = false, cited = false, onSelect, evidenceRef }: Props) {
  const [expanded, setExpanded] = useState(false);
  return (
    <article ref={evidenceRef} id={`source-${source.source_id}`} className={`rounded-lg border bg-surface p-4 shadow-card transition-colors ${selected ? "border-accent ring-2 ring-accent/20" : "border-border"}`}>
      <button
        className="flex w-full items-start justify-between gap-4 text-left"
        onClick={() => { setExpanded((value) => !value); onSelect?.(); }}
        aria-expanded={expanded}
      >
        <span>
          <span className="mr-2 inline-flex rounded-full bg-violet/10 px-2 py-1 text-xs font-bold text-violet">
            {source.source_id}
          </span>
          <span className="font-semibold text-ink">{source.filename ?? "Unnamed document"}</span>
          <span className="ml-2 text-sm text-muted">{source.page_number === null ? "page unavailable" : `page ${source.page_number}`}</span>
        </span>
        <span className="flex items-center gap-2 text-sm text-muted">
          {cited && <span className="text-accent">Cited</span>}
          <span>{expanded ? "Hide" : "View"}</span>
        </span>
      </button>
      {expanded && (
        <div className="mt-4 border-t border-border pt-3">
          <p className="whitespace-pre-wrap text-sm leading-6 text-muted">{source.text?.trim() || "No passage text was returned for this source."}</p>
          <p className="mt-3 text-xs text-muted">
            Chunk {source.chunk_id ?? "unavailable"} · Retrieval score {source.score?.toFixed(4) ?? "unavailable"}
          </p>
          {(source.semantic_score !== null || source.bm25_score !== null) && (
            <p className="mt-1 text-xs text-muted">
              Dense score {source.semantic_score?.toFixed(4) ?? "unavailable"} · Keyword score {source.bm25_score?.toFixed(4) ?? "unavailable"}
            </p>
          )}
        </div>
      )}
    </article>
  );
}
