import { useEffect, useState } from "react";
import { askQuestion, getEvaluationMetrics } from "./api";
import { EvaluationPanel } from "./components/EvaluationPanel";
import { SourceCard } from "./components/SourceCard";
import { UploadPanel } from "./components/UploadPanel";
import type { DocumentStatus, EvaluationMetrics, QAResponse } from "./types";

export default function App() {
  const [question, setQuestion] = useState("");
  const [topK, setTopK] = useState(5);
  const [answer, setAnswer] = useState<QAResponse | null>(null);
  const [document, setDocument] = useState<DocumentStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [metrics, setMetrics] = useState<EvaluationMetrics | null>(null);
  const [metricsLoading, setMetricsLoading] = useState(true);
  const [metricsError, setMetricsError] = useState("");

  useEffect(() => {
    getEvaluationMetrics()
      .then(setMetrics)
      .catch((reason: unknown) => setMetricsError(reason instanceof Error ? reason.message : "Metrics unavailable."))
      .finally(() => setMetricsLoading(false));
  }, []);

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
      setError(reason instanceof Error ? reason.message : "Question failed.");
    } finally {
      setBusy(false);
    }
  }

  const apiMissing = error === "VITE_API_BASE_URL is not configured.";
  return (
    <main className="min-h-screen bg-mist text-ink">
      <div className="mx-auto max-w-7xl px-5 py-8 sm:px-8 lg:py-12">
        <header className="mb-10 flex flex-col justify-between gap-6 sm:flex-row sm:items-end">
          <div>
            <p className="text-sm font-bold uppercase tracking-[0.25em] text-violet">RAGScope</p>
            <h1 className="mt-3 max-w-3xl text-4xl font-bold tracking-tight sm:text-6xl">Ask your documents with evidence.</h1>
            <p className="mt-4 max-w-2xl text-base leading-7 text-slate-600">A transparent workspace for grounded answers, hybrid retrieval, and source-level inspection.</p>
          </div>
          <div className="rounded-2xl border border-slate-200 bg-white px-4 py-3 text-sm shadow-sm">
            <span className="mr-2 inline-block h-2 w-2 rounded-full bg-emerald-400" />
            Hybrid retrieval
          </div>
        </header>

        <div className="grid gap-6 lg:grid-cols-[0.8fr_1.2fr]">
          <div className="space-y-6">
            <UploadPanel onUploaded={setDocument} />
            {document && (
              <div className="rounded-3xl border border-emerald-100 bg-emerald-50 p-5 text-sm text-emerald-900">
                <p className="font-semibold">{document.filename}</p>
                <p className="mt-1">{document.page_count} pages · {document.chunk_count} indexed chunks · {document.status}</p>
              </div>
            )}
            <EvaluationPanel result={metrics} loading={metricsLoading} error={metricsError} />
          </div>

          <section className="rounded-3xl border border-slate-200 bg-white p-5 shadow-sm sm:p-7">
            <div className="flex items-center justify-between gap-4">
              <div>
                <p className="text-xs font-bold uppercase tracking-[0.2em] text-violet">Workspace</p>
                <h2 className="mt-2 text-2xl font-semibold">Question answering</h2>
              </div>
              <label className="text-right text-xs text-slate-500">
                Sources
                <select className="mt-1 block rounded-lg border border-slate-200 px-2 py-1 text-sm text-ink" value={topK} onChange={(event) => setTopK(Number(event.target.value))}>
                  {[3, 5, 8, 10].map((value) => <option key={value} value={value}>{value}</option>)}
                </select>
              </label>
            </div>
            <form className="mt-6 flex flex-col gap-3 sm:flex-row" onSubmit={submitQuestion}>
              <input className="min-w-0 flex-1 rounded-2xl border border-slate-200 bg-mist px-4 py-3 outline-none transition focus:border-violet focus:ring-2 focus:ring-violet/20" value={question} onChange={(event) => setQuestion(event.target.value)} placeholder="What would you like to learn?" aria-label="Question" />
              <button className="rounded-2xl bg-violet px-5 py-3 font-semibold text-white transition hover:bg-indigo-600 disabled:cursor-not-allowed disabled:opacity-50" disabled={busy} type="submit">{busy ? "Searching..." : "Ask"}</button>
            </form>
            {apiMissing && <p className="mt-4 rounded-xl bg-amber-50 p-3 text-sm text-amber-800">Configure VITE_API_BASE_URL in frontend/.env before using the API.</p>}
            {error && !apiMissing && <p className="mt-4 rounded-xl bg-rose-50 p-3 text-sm text-rose-700">{error}</p>}
            {!answer && !error && <div className="mt-12 rounded-2xl border border-dashed border-slate-200 p-8 text-center text-sm text-slate-500">Upload a PDF, then ask a question to see a grounded answer and its sources.</div>}
            {answer && (
              <div className="mt-8">
                <div className="rounded-2xl bg-ink p-5 text-base leading-7 text-white">{answer.answer}</div>
                <div className="mt-6">
                  <h3 className="mb-3 font-semibold">Retrieved passages <span className="font-normal text-slate-400">({answer.sources.length})</span></h3>
                  <div className="space-y-3">{answer.sources.map((source) => <SourceCard key={source.source_id} source={source} />)}</div>
                </div>
              </div>
            )}
          </section>
        </div>
      </div>
    </main>
  );
}
