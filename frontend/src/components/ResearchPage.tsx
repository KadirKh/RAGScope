import { useMemo, useRef, useState } from "react";
import { askQuestion } from "../api";
import type { Document, IndexStatus, QAResponse } from "../types";
import { MarkdownContent } from "./MarkdownContent";
import { SourceCard } from "./SourceCard";
import { Badge, Button, Card, LoadingIndicator, SectionHeader } from "./ui";

type Props = { documents: Document[]; indexStatus: IndexStatus | null; onNavigate: (section: "Documents") => void };
type EvidenceGroup = { documentId: string; filename: string; sources: QAResponse["sources"] };
type EvidenceModel = { sources: QAResponse["sources"]; citedIds: Set<string>; groups: EvidenceGroup[] };

export function ResearchPage({ documents, indexStatus, onNavigate }: Props) {
  const [question, setQuestion] = useState("");
  const [topK, setTopK] = useState(5);
  const [answer, setAnswer] = useState<QAResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [selectedSource, setSelectedSource] = useState<string | null>(null);
  const [history, setHistory] = useState<string[]>([]);
  const composerRef = useRef<HTMLTextAreaElement>(null);
  const sourceRefs = useRef(new Map<string, HTMLElement>());
  const evidence = useMemo(() => {
    if (!answer) return { sources: [], citedIds: new Set<string>(), groups: [] } satisfies EvidenceModel;
    const sourceMap = new Map<string, QAResponse["sources"][number]>();
    answer.sources.forEach((source) => {
      if (!sourceMap.has(source.source_id)) sourceMap.set(source.source_id, source);
    });
    const sources = [...sourceMap.values()];
    const sourceIds = new Set(sources.map((source) => source.source_id));
    const citedIds = new Set(answer.citations.filter((citation) => sourceIds.has(citation)));
    const groups = [...new Map(sources.map((source) => [
      source.document_id,
      {
        documentId: source.document_id,
        filename: source.filename ?? "Unnamed document",
        sources: sources.filter((candidate) => candidate.document_id === source.document_id),
      },
    ])).values()];
    return { sources, citedIds, groups };
  }, [answer]);
  const retrievalUnavailable = indexStatus !== null && !indexStatus.ready;

  function displayError(reason: unknown) {
    if (reason instanceof Error && "status" in reason && typeof reason.status === "number") {
      if (reason.status === 503) return "Retrieval or generation is temporarily unavailable. Try again shortly.";
      if (reason.status === 422) return reason.message;
    }
    return reason instanceof Error ? reason.message : "Question failed.";
  }
  async function submitQuestion(event: React.FormEvent) {
    event.preventDefault();
    if (busy || !question.trim()) {
      if (!question.trim()) setError("Enter a question before searching.");
      return;
    }
    setBusy(true);
    setError("");
    setSelectedSource(null);
    const submitted = question.trim();
    setHistory((previous) => previous.includes(submitted) ? previous : [submitted, ...previous].slice(0, 10));
    try { setAnswer(await askQuestion(submitted, topK)); } catch (reason) { setAnswer(null); setError(displayError(reason)); } finally { setBusy(false); }
  }
  function handleComposerKeyDown(event: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); event.currentTarget.form?.requestSubmit(); }
  }
  function navigateToSource(sourceId: string) {
    setSelectedSource(sourceId);
    sourceRefs.current.get(sourceId)?.scrollIntoView({ behavior: "smooth", block: "center" });
  }
  return (
    <div className="space-y-7">
      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <SectionHeader eyebrow="Research" title="Research" description="Ask questions across your documents and inspect the evidence behind every answer." />
        <div className="flex items-center gap-2">{indexStatus && <Badge tone={indexStatus.ready ? "success" : "warning"}>{indexStatus.ready ? "Retrieval ready" : "Retrieval unavailable"}</Badge>}{!documents.length && <Button variant="secondary" onClick={() => onNavigate("Documents")}>Open Document Library</Button>}</div>
      </header>
      <Card className="p-5 sm:p-7">
        <SectionHeader title="Ask your documents" description="Use Shift+Enter for a new line." />
        {retrievalUnavailable && <p className="mt-4 rounded-md border border-warning/20 bg-warning/10 p-3 text-sm text-warning" role="status">Research cannot proceed until retrieval is ready. Check the System status or rebuild the indexes.</p>}
        <form className="mt-5" onSubmit={submitQuestion}>
          <textarea ref={composerRef} className="min-h-32 w-full resize-y rounded-md border border-border bg-surface-subtle p-4 text-base text-ink outline-none placeholder:text-muted focus:border-accent focus:ring-2 focus:ring-accent/20" value={question} onChange={(event) => setQuestion(event.target.value)} onKeyDown={handleComposerKeyDown} placeholder="What would you like to learn from your documents?" aria-label="Question" disabled={busy} />
          <div className="mt-3 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between"><label className="text-sm text-muted">Maximum sources<select className="ml-2 rounded-md border border-border bg-surface px-2 py-1 text-ink focus:border-accent focus:outline-none" value={topK} onChange={(event) => setTopK(Number(event.target.value))} disabled={busy}>{[3, 5, 8, 10].map((value) => <option key={value} value={value}>{value}</option>)}</select></label><Button type="submit" loading={busy} disabled={retrievalUnavailable || !question.trim()}>{busy ? "Researching..." : "Ask"}</Button></div>
        </form>
        {error && <p className="mt-4 rounded-md border border-error/20 bg-error/10 p-3 text-sm text-error" role="alert">{error}</p>}
        {history.length > 0 && <div className="mt-5 border-t border-border pt-4"><p className="text-xs font-semibold uppercase tracking-wide text-muted">Recent questions</p><div className="mt-2 flex flex-wrap gap-2">{history.map((item) => <button key={item} type="button" className="max-w-full truncate rounded-full bg-surface-subtle px-3 py-1.5 text-left text-sm text-muted hover:text-accent" onClick={() => { setQuestion(item); composerRef.current?.focus(); }}>{item}</button>)}</div></div>}
      </Card>
      {!answer && !busy && !error && <Card className="p-8 text-center"><h2 className="text-lg font-semibold">{documents.length ? "Your answer will appear here" : "Add documents to begin researching"}</h2><p className="mx-auto mt-2 max-w-xl text-sm text-muted">{documents.length ? "Ask a focused question and RAGScope will return an answer with inspectable evidence." : "Upload a PDF in the Document Library, then return here to ask grounded questions."}</p>{!documents.length && <Button className="mt-5" onClick={() => onNavigate("Documents")}>Go to Document Library</Button>}</Card>}
      {busy && <Card className="p-8 text-center"><LoadingIndicator label="Searching documents and generating an answer..." /></Card>}
      {answer && <AnswerPanel answer={answer} evidence={evidence} selectedSource={selectedSource} onCitation={navigateToSource} sourceRefs={sourceRefs} />}
    </div>
  );
}

function AnswerPanel({ answer, evidence, selectedSource, onCitation, sourceRefs }: { answer: QAResponse; evidence: EvidenceModel; selectedSource: string | null; onCitation: (id: string) => void; sourceRefs: React.MutableRefObject<Map<string, HTMLElement>> }) {
  const hasCitations = evidence.citedIds.size > 0;
  return <div className="space-y-5"><Card className="p-5 sm:p-8"><SectionHeader eyebrow="Answer" title="Grounded response" /><div className="prose-like mt-5 max-w-4xl text-base leading-7"><MarkdownContent content={answer.answer} citationIds={[...evidence.citedIds]} onCitation={onCitation} /></div>{!hasCitations && <p className="mt-5 rounded-md border border-warning/20 bg-warning/10 p-3 text-sm text-warning">No source citations were returned for this answer. Review it as unsupported unless the response clearly states that evidence was insufficient.</p>}</Card><section aria-labelledby="evidence-heading"><div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between"><div><p className="text-xs font-semibold uppercase tracking-[0.16em] text-accent">Evidence</p><h2 id="evidence-heading" className="mt-1 text-xl font-semibold">Sources</h2></div><div className="text-sm text-muted"><span>{evidence.sources.length} retrieved</span><span className="mx-2">·</span><span>{evidence.groups.length} {evidence.groups.length === 1 ? "document" : "documents"}</span></div></div>{evidence.sources.length ? <div className="space-y-5">{evidence.groups.map((group) => <div key={group.documentId} className="space-y-3"><h3 className="text-sm font-semibold text-ink">{group.filename}</h3>{group.sources.map((source) => <SourceCard key={source.source_id} source={source} cited={evidence.citedIds.has(source.source_id)} selected={source.source_id === selectedSource} onSelect={() => onCitation(source.source_id)} evidenceRef={(element) => { if (element) sourceRefs.current.set(source.source_id, element); else sourceRefs.current.delete(source.source_id); }} />)}</div>)}</div> : <Card className="p-6 text-sm text-muted">No supporting evidence was returned for this question. The answer may be an abstention or may require a more specific question.</Card>}</section></div>;
}
