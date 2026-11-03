import { useMemo, useRef, useState } from "react";
import { deleteDocument, getDocument, rebuildIndexes, uploadDocument } from "../api";
import type { Document, DocumentStatus, IndexStatus } from "../types";
import { Badge, Button, Card, Input, LoadingIndicator, SectionHeader } from "./ui";

type Props = {
  documents: Document[];
  indexStatus: IndexStatus | null;
  onRefresh: () => Promise<void>;
};
type Filter = "all" | Document["status"];
type Sort = "newest" | "oldest" | "alphabetical";

export function DocumentsPage({ documents, indexStatus, onRefresh }: Props) {
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<Filter>("all");
  const [sort, setSort] = useState<Sort>("newest");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [selected, setSelected] = useState<Document | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<Document | null>(null);
  const [details, setDetails] = useState<Document | null>(null);
  const [detailsLoading, setDetailsLoading] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const filteredDocuments = useMemo(() => documents
    .filter((document) => document.filename.toLowerCase().includes(query.trim().toLowerCase()))
    .filter((document) => filter === "all" || document.status === filter)
    .sort((left, right) => sort === "alphabetical"
      ? left.filename.localeCompare(right.filename)
      : sort === "oldest"
        ? left.created_at.localeCompare(right.created_at)
        : right.created_at.localeCompare(left.created_at)), [documents, filter, query, sort]);
  const attentionCount = documents.filter((document) => document.status !== "processed").length;
  const clearFilters = () => { setQuery(""); setFilter("all"); setSort("newest"); };
  const hasFilters = Boolean(query) || filter !== "all" || sort !== "newest";

  async function handleUpload(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;
    setMessage("");
    setError("");
    if (file.type !== "application/pdf" && !file.name.toLowerCase().endsWith(".pdf")) {
      setError("Please select a PDF file.");
      event.target.value = "";
      return;
    }
    setBusy(true);
    try {
      const uploaded: DocumentStatus = await uploadDocument(file);
      await onRefresh();
      setMessage(`${uploaded.filename} is ready with ${uploaded.chunk_count} chunks.`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Upload failed.");
    } finally {
      setBusy(false);
      event.target.value = "";
    }
  }

  async function confirmDelete() {
    if (!deleteTarget) return;
    setBusy(true);
    setMessage("");
    setError("");
    try {
      await deleteDocument(deleteTarget.document_id);
      setDeleteTarget(null);
      setSelected(null);
      await onRefresh();
      setMessage(`${deleteTarget.filename} was deleted.`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Document could not be deleted.");
    } finally {
      setBusy(false);
    }
  }

  async function handleDetails(document: Document) {
    setSelected(document);
    setDetails(null);
    setDetailsLoading(true);
    try {
      setDetails(await getDocument(document.document_id));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Document details are unavailable.");
    } finally {
      setDetailsLoading(false);
    }
  }

  async function handleRebuild() {
    setBusy(true);
    setMessage("");
    setError("");
    try {
      const result = await rebuildIndexes();
      await onRefresh();
      setMessage(`${result.message} ${result.indexed_chunk_count} chunks indexed.`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Indexes could not be rebuilt.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <header className="flex flex-col justify-between gap-5 sm:flex-row sm:items-end">
        <SectionHeader eyebrow="Documents" title="Document Library" description="Manage your knowledge sources and retrieval corpus." />
        <><input ref={inputRef} className="sr-only" type="file" accept="application/pdf,.pdf" onChange={handleUpload} disabled={busy} /><Button onClick={() => inputRef.current?.click()} loading={busy}>Upload PDF</Button></>
      </header>
      <DocumentSummary documents={documents} indexStatus={indexStatus} attentionCount={attentionCount} />
      <Card className="p-4 sm:p-5">
        <div className="flex flex-col gap-3 lg:flex-row lg:items-center">
          <Input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search filenames..." aria-label="Search documents" className="lg:max-w-sm" />
          <select className="rounded-md border border-border bg-surface px-3 py-2.5 text-sm text-ink focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/20" value={filter} onChange={(event) => setFilter(event.target.value as Filter)} aria-label="Filter documents by status">
            <option value="all">All statuses</option><option value="processed">Processed</option><option value="processing">Processing</option><option value="failed">Failed</option>
          </select>
          <select className="rounded-md border border-border bg-surface px-3 py-2.5 text-sm text-ink focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/20" value={sort} onChange={(event) => setSort(event.target.value as Sort)} aria-label="Sort documents">
            <option value="newest">Newest first</option><option value="oldest">Oldest first</option><option value="alphabetical">Alphabetical</option>
          </select>
          {hasFilters && <Button variant="quiet" onClick={clearFilters}>Clear filters</Button>}
        </div>
      </Card>
      {message && <p className="rounded-md border border-success/20 bg-success/10 p-3 text-sm text-success" role="status">{message}</p>}
      {error && <p className="rounded-md border border-error/20 bg-error/10 p-3 text-sm text-error" role="alert">{error}</p>}
      <Card className="overflow-hidden">
        {filteredDocuments.length ? <div className="divide-y divide-border">{filteredDocuments.map((document) => <DocumentRow key={document.document_id} document={document} busy={busy} onDetails={handleDetails} onDelete={setDeleteTarget} />)}</div> : <div className="p-10 text-center"><p className="font-semibold">{documents.length ? "No documents match these filters." : "Your library is empty."}</p><p className="mt-2 text-sm text-muted">{documents.length ? "Try clearing or changing the active filters." : "Upload a PDF to create your first knowledge source."}</p>{hasFilters && <Button className="mt-4" variant="secondary" onClick={clearFilters}>Clear filters</Button>}</div>}
      </Card>
      <Card className="flex flex-col justify-between gap-4 p-5 sm:flex-row sm:items-center"><div><p className="font-semibold">Retrieval index</p><p className="mt-1 text-sm text-muted">{indexStatus ? `${indexStatus.indexed_chunk_count} of ${indexStatus.persisted_chunk_count} chunks indexed${indexStatus.active_generation_id ? ` · generation ${indexStatus.active_generation_id.slice(0, 8)}` : ""}.` : "Index status unavailable."}</p></div><div className="flex items-center gap-3"><Badge tone={indexStatus?.ready ? "success" : "warning"}>{indexStatus?.ready ? "Ready" : "Unavailable"}</Badge><Button variant="secondary" onClick={handleRebuild} loading={busy}>Rebuild indexes</Button></div></Card>
      {selected && <DetailsDialog document={details ?? selected} loading={detailsLoading} onClose={() => setSelected(null)} />}
      {deleteTarget && <DeleteDialog document={deleteTarget} busy={busy} onCancel={() => setDeleteTarget(null)} onConfirm={confirmDelete} />}
    </div>
  );
}

function DocumentSummary({ documents, indexStatus, attentionCount }: { documents: Document[]; indexStatus: IndexStatus | null; attentionCount: number }) {
  return <div className="grid gap-4 sm:grid-cols-3"><Summary label="Total documents" value={documents.length} /><Summary label="Persisted chunks" value={indexStatus?.persisted_chunk_count ?? "—"} /><Summary label="Needs attention" value={indexStatus ? attentionCount : "—"} /></div>;
}
function Summary({ label, value }: { label: string; value: string | number }) { return <Card className="p-5"><p className="text-sm text-muted">{label}</p><p className="mt-2 text-2xl font-bold">{value}</p></Card>; }
function DocumentRow({ document, busy, onDetails, onDelete }: { document: Document; busy: boolean; onDetails: (document: Document) => void; onDelete: (document: Document) => void }) {
  const tone = document.status === "processed" ? "success" : document.status === "failed" ? "error" : "warning";
  return <div className="flex flex-col gap-4 p-4 sm:flex-row sm:items-center sm:justify-between sm:px-5"><div className="flex min-w-0 items-start gap-3"><span className="mt-0.5 grid h-9 w-9 shrink-0 place-items-center rounded-md bg-error/10 text-xs font-bold text-error" aria-hidden="true">PDF</span><div className="min-w-0"><p className="truncate font-semibold">{document.filename}</p><p className="mt-1 text-sm text-muted">{formatDate(document.created_at)} · {document.page_count} pages · {document.chunk_count} chunks · {formatBytes(document.size_bytes)}</p>{document.error && <p className="mt-1 text-sm text-error">{document.error}</p>}</div></div><div className="flex items-center gap-2 sm:shrink-0"><Badge tone={tone}>{document.status}</Badge><Button variant="quiet" onClick={() => onDetails(document)} disabled={busy}>Details</Button><Button variant="danger" onClick={() => onDelete(document)} disabled={busy}>Delete</Button></div></div>;
}
function DetailsDialog({ document, loading, onClose }: { document: Document; loading: boolean; onClose: () => void }) {
  return <div className="fixed inset-0 z-50 grid place-items-center bg-slate-950/50 p-4" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}><section className="w-full max-w-lg rounded-lg border border-border bg-surface p-6 shadow-card" role="dialog" aria-modal="true" aria-labelledby="document-details-title"><div className="flex items-start justify-between gap-4"><div><p className="text-sm font-semibold text-accent">Document details</p><h2 id="document-details-title" className="mt-1 text-xl font-semibold">{document.filename}</h2></div><Button variant="quiet" onClick={onClose} aria-label="Close document details">Close</Button></div>{loading ? <div className="mt-6"><LoadingIndicator label="Loading details..." /></div> : <dl className="mt-6 grid grid-cols-2 gap-4 text-sm"><Detail label="Status" value={document.status} /><Detail label="Pages" value={document.page_count} /><Detail label="Chunks" value={document.chunk_count} /><Detail label="File size" value={formatBytes(document.size_bytes)} /><Detail label="Created" value={formatDate(document.created_at)} /><Detail label="Updated" value={formatDate(document.updated_at)} /></dl>}</section></div>;
}
function Detail({ label, value }: { label: string; value: string | number }) { return <div><dt className="text-muted">{label}</dt><dd className="mt-1 font-medium">{value}</dd></div>; }
function DeleteDialog({ document, busy, onCancel, onConfirm }: { document: Document; busy: boolean; onCancel: () => void; onConfirm: () => void }) {
  return <div className="fixed inset-0 z-50 grid place-items-center bg-slate-950/50 p-4" role="presentation"><section className="w-full max-w-md rounded-lg border border-border bg-surface p-6 shadow-card" role="alertdialog" aria-modal="true" aria-labelledby="delete-document-title" aria-describedby="delete-document-description"><h2 id="delete-document-title" className="text-xl font-semibold">Delete document?</h2><p id="delete-document-description" className="mt-3 text-sm text-muted">This will remove <strong className="text-ink">{document.filename}</strong> from the retrieval corpus. This action cannot be undone.</p><div className="mt-6 flex justify-end gap-2"><Button variant="secondary" onClick={onCancel} disabled={busy}>Cancel</Button><Button variant="danger" onClick={onConfirm} loading={busy}>Delete document</Button></div></section></div>;
}
function formatDate(value: string) { const date = new Date(value); return Number.isNaN(date.valueOf()) ? "Date unavailable" : date.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" }); }
function formatBytes(value: number) { return value < 1024 * 1024 ? `${Math.max(1, Math.ceil(value / 1024))} KB` : `${(value / (1024 * 1024)).toFixed(1)} MB`; }
