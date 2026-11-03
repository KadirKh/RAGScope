import type { ReactNode } from "react";
import { useEffect, useState } from "react";
import { getHealth, getReady } from "../api";
import type { Document, EvaluationMetrics, HealthStatus, IndexStatus, ReadyStatus } from "../types";
import { Badge, Button, Card, LoadingIndicator, SectionHeader } from "./ui";

type Navigate = (section: "Overview" | "Research" | "Documents" | "Evaluations" | "System" | "Settings") => void;

export function OverviewPage({ documents, indexStatus, onNavigate }: { documents: Document[]; indexStatus: IndexStatus | null; onNavigate: Navigate }) {
  const processed = documents.filter((document) => document.status === "processed").length;
  const attention = documents.filter((document) => document.status === "failed" || document.status === "processing").length;
  return (
    <div className="space-y-8">
      <header className="flex flex-col justify-between gap-5 rounded-lg border border-border bg-surface p-6 shadow-card sm:flex-row sm:items-end sm:p-8">
        <div><p className="text-sm font-semibold uppercase tracking-[0.16em] text-accent">Overview</p><h1 className="mt-2 text-3xl font-bold tracking-tight sm:text-4xl">Your research workspace</h1><p className="mt-3 max-w-2xl text-muted">Explore your documents, ask grounded questions, and inspect the evidence behind every answer.</p></div>
        <div className="flex flex-wrap gap-2"><Button onClick={() => onNavigate("Research")}>Start researching</Button><Button variant="secondary" onClick={() => onNavigate("Documents")}>Add documents</Button></div>
      </header>
      <div className="grid gap-5 sm:grid-cols-3">
        <SummaryCard label="Knowledge base" value={documents.length} detail="documents" />
        <SummaryCard label="Indexed chunks" value={indexStatus?.indexed_chunk_count ?? "—"} detail={indexStatus ? `of ${indexStatus.persisted_chunk_count} persisted` : "status loading"} />
        <SummaryCard label="Processed" value={processed} detail={attention ? `${attention} requiring attention` : "all documents ready"} />
      </div>
      <div className="grid gap-5 lg:grid-cols-[1.2fr_0.8fr]">
        <Card className="p-6"><SectionHeader title="Recent documents" description="Your latest knowledge sources." action={<Button variant="quiet" onClick={() => onNavigate("Documents")}>View all</Button>} /><div className="mt-5 space-y-3">{documents.length ? documents.slice(0, 5).map((document) => <div className="flex items-center justify-between gap-4 border-b border-border py-3 last:border-0" key={document.document_id}><div className="min-w-0"><p className="truncate font-semibold">{document.filename}</p><p className="text-sm text-muted">{document.page_count} pages · {document.chunk_count} chunks</p></div><Badge tone={document.status === "processed" ? "success" : document.status === "failed" ? "error" : "warning"}>{document.status}</Badge></div>) : <p className="py-5 text-sm text-muted">No documents uploaded yet.</p>}</div></Card>
        <Card className="p-6"><SectionHeader title="System health" description="Current retrieval readiness." /><div className="mt-5 space-y-3"><HealthRow label="Retrieval" ready={indexStatus?.ready ?? false} detail={indexStatus ? (indexStatus.ready ? "Ready to answer questions" : "Unavailable") : "Loading"} /><HealthRow label="Index operation" ready={!indexStatus?.operation_in_progress} detail={indexStatus?.operation_in_progress ? "In progress" : "Idle"} /></div><Button className="mt-5" variant="secondary" onClick={() => onNavigate("System")}>View system status</Button></Card>
      </div>
      <Card className="p-6"><SectionHeader title="Continue working" /><div className="mt-4 flex flex-wrap gap-2"><Button variant="secondary" onClick={() => onNavigate("Research")}>Ask a question</Button><Button variant="secondary" onClick={() => onNavigate("Documents")}>Manage documents</Button><Button variant="secondary" onClick={() => onNavigate("Evaluations")}>Review evaluations</Button></div></Card>
    </div>
  );
}

function SummaryCard({ label, value, detail }: { label: string; value: string | number; detail: string }) { return <Card className="p-5"><p className="text-sm text-muted">{label}</p><p className="mt-2 text-3xl font-bold">{value}</p><p className="mt-1 text-sm text-muted">{detail}</p></Card>; }
function HealthRow({ label, ready, detail }: { label: string; ready: boolean; detail: string }) { return <div className="flex items-center justify-between gap-3 rounded-md bg-surface-subtle p-3"><span className="font-medium">{label}</span><span className="flex items-center gap-2 text-sm text-muted"><span className={`h-2 w-2 rounded-full ${ready ? "bg-success" : "bg-warning"}`} />{detail}</span></div>; }

export function SystemPage({ indexStatus }: { indexStatus: IndexStatus | null }) {
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [ready, setReady] = useState<ReadyStatus | null>(null);
  const [error, setError] = useState("");
  useEffect(() => { Promise.all([getHealth(), getReady()]).then(([loadedHealth, loadedReady]) => { setHealth(loadedHealth); setReady(loadedReady); }).catch(() => setError("System status is unavailable.")); }, []);
  return <div className="space-y-6"><SectionHeader eyebrow="System" title="System status" description="Operational health for the application and retrieval services." />{error && <p className="rounded-md border border-error/20 bg-error/10 p-3 text-error" role="alert">{error}</p>}{!error && !ready && <LoadingIndicator label="Checking system status..." />}<div className="grid gap-5 md:grid-cols-3"><StatusCard label="Backend" value={health?.status ?? "Loading"} /><StatusCard label="Readiness" value={ready?.status ?? "Loading"} /><StatusCard label="Retrieval" value={indexStatus?.ready ? "Ready" : "Unavailable"} /></div>{ready && <Card className="p-6"><SectionHeader title="Readiness details" /><div className="mt-5 grid gap-3 sm:grid-cols-2"><HealthRow label="Database" ready={ready.database_ready} detail={ready.database_ready ? "Available" : "Unavailable"} /><HealthRow label="Generation configuration" ready={ready.generation_configured} detail={ready.generation_configured ? "Configured" : "Not configured"} /><HealthRow label="Startup" ready={ready.startup_complete} detail={ready.startup_complete ? "Complete" : "In progress"} /><HealthRow label="Dense and keyword indexes" ready={ready.retrieval_ready} detail={ready.retrieval_ready ? "Ready" : "Unavailable"} /></div></Card>}</div>;
}
function StatusCard({ label, value }: { label: string; value: string }) { return <Card className="p-5"><p className="text-sm text-muted">{label}</p><p className="mt-2 text-xl font-semibold">{value}</p></Card>; }

export function SettingsPage() { return <div className="space-y-6"><SectionHeader eyebrow="Settings" title="Workspace settings" description="Preferences available in this frontend." /><Card className="p-6"><SectionHeader title="Appearance" description="Use the theme control in the top navigation to switch between light and dark themes." /><p className="mt-5 text-sm text-muted">Your theme preference is stored locally in this browser. Backend credentials and provider secrets are never exposed here.</p></Card></div>; }
export function DocumentsPage({ children }: { children: ReactNode }) { return <div className="space-y-6"><SectionHeader eyebrow="Documents" title="Document library" description="Manage the documents available to retrieval." />{children}</div>; }
export function EvaluationsPage({ metrics, loading, error }: { metrics: EvaluationMetrics | null; loading: boolean; error: string }) { return <div className="space-y-6"><SectionHeader eyebrow="Evaluations" title="Evaluation snapshot" description="Saved retrieval and answer-quality metrics." />{loading ? <LoadingIndicator label="Loading evaluation metrics..." /> : error ? <p className="text-error" role="alert">{error}</p> : <Card className="p-6"><div className="grid gap-4 sm:grid-cols-3">{metrics?.available ? Object.entries(metrics.metrics).map(([name, value]) => <SummaryCard key={name} label={name} value={value.toFixed(3)} detail="saved metric" />) : <p className="text-sm text-muted">{metrics?.message ?? "No evaluation metrics are available."}</p>}</div></Card>}</div>; }
