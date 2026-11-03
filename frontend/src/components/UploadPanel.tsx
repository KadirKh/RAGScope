import { useState } from "react";
import { uploadDocument } from "../api";
import type { DocumentStatus } from "../types";

type Props = { onUploaded: (document: DocumentStatus) => void };

export function UploadPanel({ onUploaded }: Props) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  async function handleChange(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;
    if (file.type !== "application/pdf" && !file.name.toLowerCase().endsWith(".pdf")) {
      setMessage("Please select a PDF file.");
      return;
    }
    setBusy(true);
    setMessage("Processing document...");
    try {
      const document = await uploadDocument(file);
      onUploaded(document);
      setMessage(`${document.filename} is ready with ${document.chunk_count} chunks.`);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Upload failed.");
    } finally {
      setBusy(false);
      event.target.value = "";
    }
  }

  return (
    <section className="rounded-lg border border-border bg-surface p-6 text-ink shadow-card">
      <div className="flex items-start justify-between gap-4">
        <div>
          <p className="text-xs font-bold uppercase tracking-[0.2em] text-accent">Corpus</p>
          <h2 className="mt-2 text-xl font-semibold">Add a PDF knowledge source</h2>
          <p className="mt-2 text-sm text-muted">Pages are chunked and indexed for hybrid retrieval.</p>
        </div>
        <span className="rounded-full bg-surface-subtle px-3 py-1 text-xs text-muted">
          {busy ? "Processing" : "PDF only"}
        </span>
      </div>
      <label className="mt-6 flex cursor-pointer items-center justify-center rounded-md border border-dashed border-border px-4 py-7 text-sm font-semibold text-muted transition hover:border-accent hover:bg-accent/10 focus-within:ring-2 focus-within:ring-accent/30">
        <input className="sr-only" type="file" accept="application/pdf,.pdf" onChange={handleChange} disabled={busy} />
        {busy ? "Extracting and indexing..." : "Choose a PDF to upload"}
      </label>
      {message && <p className="mt-3 text-sm text-muted">{message}</p>}
    </section>
  );
}
