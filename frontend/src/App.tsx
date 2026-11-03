import { useCallback, useEffect, useState } from "react";
import { getDocuments, getEvaluationMetrics, getIndexStatus } from "./api";
import { AppShell, type ShellSection } from "./components/AppShell";
import { DocumentsPage } from "./components/DocumentsPage";
import { EvaluationsPage, OverviewPage, SettingsPage, SystemPage } from "./components/SectionPages";
import { ResearchPage } from "./components/ResearchPage";
import type { Document, EvaluationMetrics, IndexStatus } from "./types";

export default function App() {
  const [documents, setDocuments] = useState<Document[]>([]);
  const [indexStatus, setIndexStatus] = useState<IndexStatus | null>(null);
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
    refreshManagement().catch(() => undefined);
    getEvaluationMetrics()
      .then(setMetrics)
      .catch((reason: unknown) => setMetricsError(reason instanceof Error ? reason.message : "Metrics unavailable."))
      .finally(() => setMetricsLoading(false));
  }, [refreshManagement]);

  return (
    <AppShell activeSection={activeSection} onNavigate={setActiveSection}>
      {activeSection === "Overview" && <OverviewPage documents={documents} indexStatus={indexStatus} onNavigate={setActiveSection} />}
      {activeSection === "Documents" && <DocumentsPage documents={documents} indexStatus={indexStatus} onRefresh={refreshManagement} />}
      {activeSection === "Evaluations" && <EvaluationsPage metrics={metrics} loading={metricsLoading} error={metricsError} />}
      {activeSection === "System" && <SystemPage indexStatus={indexStatus} />}
      {activeSection === "Settings" && <SettingsPage />}
      {activeSection === "Research" && <ResearchPage documents={documents} indexStatus={indexStatus} onNavigate={setActiveSection} />}
    </AppShell>
  );
}
