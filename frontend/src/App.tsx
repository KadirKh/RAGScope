import { useCallback, useEffect, useState } from "react";
import { askQuestion, deleteDocument, getDocuments, getEvaluationMetrics, getIndexStatus, rebuildIndexes } from "./api";
import { DocumentPanel } from "./components/DocumentPanel";
import { EvaluationPanel } from "./components/EvaluationPanel";
import { MarkdownContent } from "./components/MarkdownContent";
import { SourceCard } from "./components/SourceCard";
import { UploadPanel } from "./components/UploadPanel";
import { AppShell, type ShellSection } from "./components/AppShell";
import { DocumentsPage, EvaluationsPage, OverviewPage, SettingsPage, SystemPage } from "./components/SectionPages";
import type { Document, DocumentStatus, EvaluationMetrics, IndexStatus, QAResponse } from "./types";

export default function App() {
  const [question, setQuestion] = useState("");
  const [topK, setTopK] = useState(5);
  const [answer, setAnswer] = useState<QAResponse | null>(null);
  const [document, setDocument] = useState<DocumentStatus | null>(null);
  const [documents, setDocuments] = useState<Document[]>([]);
  const [indexStatus, setIndexStatus] = useState<IndexStatus | null>(null);
  const [managementBusy, setManagementBusy] = useState(false);
  const [managementMessage, setManagementMessage] = useState("");
  const [managementError, setManagementError] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [metrics, setMetrics] = useState<EvaluationMetrics | null>(null);
  const [metricsLoading, setMetricsLoading] = useState(true);
  const [metricsError, setMetricsError] = useState("");
  const [activeSection, setActiveSection] = useState<ShellSection>("Research");

  const refreshManagement = useCallback(async () => {
    const [loadedDocuments, loadedIndexStatus] = await Promise.all([getDocuments(), getIndexStatus()]);
    setDocuments(loadedDocuments);
    setIndexStatus(loadedIndexStatus);
  }, []);

  useEffect(() => {
    refreshManagement().catch(() => {
      setManagementError("Document and retrieval status are unavailable.");
    });
    getEvaluationMetrics()
      .then(setMetrics)
      .catch((reason: unknown) => setMetricsError(reason instanceof Error ? reason.message : "Metrics unavailable."))
      .finally(() => setMetricsLoading(false));
  }, [refreshManagement]);

  function displayError(reason: unknown, fallback: string) {
    if (reason instanceof Error && "status" in reason && typeof reason.status === "number") {
      if (reason.status === 404) return "The requested document or source was not found.";
      if (reason.status === 503) return "The service is temporarily unavailable. Try again shortly.";
      if (reason.status === 422) return reason.message;
    }
    return reason instanceof Error ? reason.message : fallback;
  }

  async function submitQuestion(event: React.FormEvent) {
    event.preventDefault();
    if (!question.trim()) {
      setError("Enter a question before searching.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      setAnswer(await askQuestion(question.trim(), topK));
    } catch (reason: unknown) {
      setAnswer(null);
      setError(displayError(reason, "Question failed."));
    } finally {
      setBusy(false);
    }
  }

  async function handleUpload(uploaded: DocumentStatus) {
    setDocument(uploaded);
    setManagementMessage(`${uploaded.filename} is ready with ${uploaded.chunk_count} chunks.`);
    try {
      await refreshManagement();
    } catch (reason) {
      setManagementError(displayError(reason, "Document status could not be refreshed."));
    }
  }

  async function handleDelete(target: Document) {
    if (!window.confirm(`Delete ${target.filename}? This removes it from retrieval.`)) return;
    setManagementBusy(true);
    setManagementMessage("");
    setManagementError("");
    try {
      await deleteDocument(target.document_id);
      setAnswer(null);
      await refreshManagement();
      setManagementMessage(`${target.filename} was deleted.`);
    } catch (reason) {
      setManagementError(displayError(reason, "Document could not be deleted."));
    } finally {
      setManagementBusy(false);
    }
  }

  async function handleRebuild() {
    setManagementBusy(true);
    setManagementMessage("");
    setManagementError("");
    try {
      const result = await rebuildIndexes();
      await refreshManagement();
      setManagementMessage(`${result.message} ${result.indexed_chunk_count} chunks indexed.`);
    } catch (reason) {
      setManagementError(displayError(reason, "Indexes could not be rebuilt."));
      try { setIndexStatus(await getIndexStatus()); } catch { /* Keep the original operation error. */ }
    } finally {
      setManagementBusy(false);
    }
  }

  const apiMissing = error === "VITE_API_BASE_URL is not configured.";
  return (
    <AppShell activeSection={activeSection} onNavigate={setActiveSection}>
      {activeSection === "Overview" && <OverviewPage documents={documents} indexStatus={indexStatus} onNavigate={setActiveSection} />}
      {activeSection === "Documents" && <DocumentsPage><DocumentPanel documents={documents} indexStatus={indexStatus} busy={managementBusy} message={managementMessage} error={managementError} onDelete={handleDelete} onRebuild={handleRebuild} /></DocumentsPage>}
      {activeSection === "Evaluations" && <EvaluationsPage metrics={metrics} loading={metricsLoading} error={metricsError} />}
      {activeSection === "System" && <SystemPage indexStatus={indexStatus} />}
      {activeSection === "Settings" && <SettingsPage />}
      {activeSection === "Research" && (
      <div className="overflow-hidden">
        <header className="mb-8 flex flex-col justify-between gap-6 sm:mb-10 sm:flex-row sm:items-end">
          <div>
            <p className="text-sm font-bold uppercase tracking-[0.25em] text-violet">RAGScope</p>
            <h1 className="mt-3 max-w-3xl text-4xl font-bold tracking-tight sm:text-6xl">Ask your documents with evidence.</h1>
            <p className="mt-4 max-w-2xl text-base leading-7 text-muted">A transparent workspace for grounded answers, hybrid retrieval, and source-level inspection.</p>
          </div>
          <div className="w-fit rounded-md border border-border bg-surface px-4 py-3 text-sm shadow-card">
            <span className="mr-2 inline-block h-2 w-2 rounded-full bg-success" />
            Hybrid retrieval
          </div>
        </header>

        <div className="grid gap-6 lg:grid-cols-[minmax(280px,0.32fr)_minmax(0,0.68fr)]">
          <div className="space-y-6">
            <UploadPanel onUploaded={handleUpload} />
            {document && (
              <div className="rounded-lg border border-success/20 bg-success/10 p-5 text-sm text-success">
                <p className="font-semibold">{document.filename}</p>
                <p className="mt-1">{document.page_count} pages · {document.chunk_count} indexed chunks · {document.status}</p>
              </div>
            )}
            <DocumentPanel documents={documents} indexStatus={indexStatus} busy={managementBusy} message={managementMessage} error={managementError} onDelete={handleDelete} onRebuild={handleRebuild} />
            <EvaluationPanel result={metrics} loading={metricsLoading} error={metricsError} />
          </div>

          <section className="rounded-lg border border-border bg-surface p-5 shadow-card sm:p-7">
            <div className="flex flex-col items-start justify-between gap-4 sm:flex-row sm:items-center">
              <div>
                <p className="text-xs font-bold uppercase tracking-[0.2em] text-violet">Workspace</p>
                <h2 className="mt-2 text-2xl font-semibold">Question answering</h2>
              </div>
              <label className="text-left text-xs text-muted sm:text-right">
                Sources
                <select className="mt-1 block rounded-md border border-border bg-surface px-2 py-1 text-sm text-ink focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/20" value={topK} onChange={(event) => setTopK(Number(event.target.value))}>
                  {[3, 5, 8, 10].map((value) => <option key={value} value={value}>{value}</option>)}
                </select>
              </label>
            </div>
            <form className="mt-6 flex flex-col gap-3 sm:flex-row" onSubmit={submitQuestion}>
              <input className="min-w-0 flex-1 rounded-md border border-border bg-surface px-4 py-3 text-ink outline-none transition placeholder:text-muted focus:border-accent focus:ring-2 focus:ring-accent/20" value={question} onChange={(event) => setQuestion(event.target.value)} placeholder="What would you like to learn?" aria-label="Question" />
              <button className="rounded-md bg-accent px-5 py-3 font-semibold text-white transition hover:bg-accent-strong focus:outline-none focus:ring-2 focus:ring-accent/30 disabled:cursor-not-allowed disabled:opacity-50" disabled={busy} type="submit">{busy ? "Searching..." : "Ask"}</button>
            </form>
            {apiMissing && <p className="mt-4 rounded-md border border-warning/20 bg-warning/10 p-3 text-sm text-warning">Configure VITE_API_BASE_URL in frontend/.env before using the API.</p>}
            {error && !apiMissing && <p className="mt-4 rounded-md border border-error/20 bg-error/10 p-3 text-sm text-error">{error}</p>}
            {!answer && !error && <div className="mt-12 rounded-md border border-dashed border-border p-8 text-center text-sm text-muted">Upload a PDF, then ask a question to see a grounded answer and its sources.</div>}
            {answer && (
              <div className="mt-8">
                  <div className="rounded-lg bg-surface-subtle p-5 text-base leading-7 text-ink"><MarkdownContent content={answer.answer} /></div>
                <div className="mt-6">
                  <h3 className="mb-3 font-semibold">Retrieved passages <span className="font-normal text-muted">({answer.sources.length})</span></h3>
                  <div className="space-y-3">{answer.sources.map((source) => <SourceCard key={source.source_id} source={source} />)}</div>
                </div>
              </div>
            )}
          </section>
        </div>
      </div>
      )}
    </AppShell>
  );
}
