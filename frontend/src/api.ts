import type {
  Document,
  DocumentStatus,
  EvaluationMetrics,
  IndexRebuildResponse,
  IndexStatus,
  QAResponse,
} from "./types";

const apiBaseUrl = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, "");

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

function requireBaseUrl(): string {
  if (!apiBaseUrl) {
    throw new ApiError("VITE_API_BASE_URL is not configured.", 0);
  }
  return apiBaseUrl;
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`${requireBaseUrl()}${path}`, options);
  const payload = (await response.json().catch(() => ({}))) as { detail?: string };
  if (!response.ok) {
    throw new ApiError(payload.detail ?? "The API request failed.", response.status);
  }
  return payload as T;
}

export function askQuestion(question: string, topK: number): Promise<QAResponse> {
  return request<QAResponse>("/qa", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, top_k: topK }),
  });
}

export function uploadDocument(file: File): Promise<DocumentStatus> {
  const form = new FormData();
  form.append("file", file);
  return request<DocumentStatus>("/documents/upload", { method: "POST", body: form });
}

export function getEvaluationMetrics(): Promise<EvaluationMetrics> {
  return request<EvaluationMetrics>("/evaluation/metrics");
}

export function getDocuments(): Promise<Document[]> {
  return request<Document[]>("/documents");
}

export function deleteDocument(documentId: string): Promise<{ status: string; document_id: string; generation_id: string }> {
  return request(`/documents/${encodeURIComponent(documentId)}`, { method: "DELETE" });
}

export function rebuildIndexes(): Promise<IndexRebuildResponse> {
  return request<IndexRebuildResponse>("/indexes/rebuild", { method: "POST" });
}

export function getIndexStatus(): Promise<IndexStatus> {
  return request<IndexStatus>("/indexes/status");
}
