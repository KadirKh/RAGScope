import type { Document, IndexStatus } from "../types";

type Props = {
  documents: Document[];
  indexStatus: IndexStatus | null;
  busy: boolean;
  message: string;
  error: string;
  onDelete: (document: Document) => void;
  onRebuild: () => void;
};

function statusStyle(status: string) {
  return status === "processed" ? "bg-success/10 text-success" : status === "failed" ? "bg-error/10 text-error" : "bg-warning/10 text-warning";
}

export function DocumentPanel({ documents, indexStatus, busy, message, error, onDelete, onRebuild }: Props) {
  return (
    <section className="rounded-lg border border-border bg-surface p-5 shadow-card sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-xs font-bold uppercase tracking-[0.2em] text-accent">Corpus management</p>
          <h2 className="mt-2 text-xl font-semibold text-ink">Documents</h2>
        </div>
        <button className="rounded-md border border-border bg-surface px-3 py-2 text-sm font-semibold text-ink transition hover:border-accent focus:outline-none focus:ring-2 focus:ring-accent/30 disabled:cursor-not-allowed disabled:opacity-50" disabled={busy} onClick={onRebuild} type="button">
          {busy ? "Rebuilding..." : "Rebuild indexes"}
        </button>
      </div>
      {indexStatus && (
        <div className={`mt-4 rounded-md border p-3 text-sm ${indexStatus.ready ? "border-success/20 bg-success/10 text-success" : "border-warning/20 bg-warning/10 text-warning"}`} role="status">
          <p className="font-semibold">{indexStatus.ready ? "Retrieval ready" : "Retrieval unavailable"}</p>
          <p className="mt-1">{indexStatus.indexed_chunk_count} of {indexStatus.persisted_chunk_count} chunks indexed.</p>
          {indexStatus.error && <p className="mt-1">{indexStatus.error}</p>}
        </div>
      )}
      {message && <p className="mt-3 text-sm text-success" role="status">{message}</p>}
      {error && <p className="mt-3 text-sm text-error" role="alert">{error}</p>}
      {!documents.length ? (
        <p className="mt-5 rounded-md bg-surface-subtle p-4 text-sm text-muted">No documents uploaded yet.</p>
      ) : (
        <div className="mt-5 space-y-3">
          {documents.map((document) => (
            <div className="flex flex-col gap-3 rounded-md border border-border p-4 sm:flex-row sm:items-center sm:justify-between" key={document.document_id}>
              <div className="min-w-0">
                <p className="break-words font-semibold text-ink">{document.filename}</p>
                <p className="mt-1 text-sm text-muted">{document.page_count} pages · {document.chunk_count} chunks · {Math.ceil(document.size_bytes / 1024)} KB</p>
                {document.error && <p className="mt-1 text-sm text-error">{document.error}</p>}
              </div>
              <div className="flex shrink-0 items-center gap-3">
                <span className={`rounded-full px-2.5 py-1 text-xs font-semibold ${statusStyle(document.status)}`}>{document.status}</span>
                <button className="rounded-md border border-error/30 px-3 py-2 text-sm font-semibold text-error transition hover:bg-error/10 focus:outline-none focus:ring-2 focus:ring-error/30 disabled:opacity-50" disabled={busy} onClick={() => onDelete(document)} type="button">Delete</button>
              </div>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
