import type {
  Document,
  DocumentStatus,
  EvaluationMetrics,
  IndexRebuildResponse,
  IndexStatus,
  QAResponse,
} from "./types";
import type { HealthStatus, ReadyStatus } from "./types";
import { getAccessToken, notifyUnauthorized } from "./auth";

const configuredApiBaseUrl = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim();
const defaultApiBaseUrl = import.meta.env.PROD ? undefined : "http://localhost:8000";

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export function getApiBaseUrl(): string {
  const value = configuredApiBaseUrl || defaultApiBaseUrl;
  if (!value) {
    throw new ApiError("VITE_API_BASE_URL must be configured for production builds.", 0);
  }
  let parsed: URL;
  try {
    parsed = new URL(value);
  } catch {
    throw new ApiError("VITE_API_BASE_URL must be a valid HTTP(S) URL.", 0);
  }
  if (!["http:", "https:"].includes(parsed.protocol) || parsed.username || parsed.password) {
    throw new ApiError("VITE_API_BASE_URL must be a valid HTTP(S) URL.", 0);
  }
  return value.replace(/\/+$/, "");
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const headers = new Headers(options?.headers);
  const token = getAccessToken();
  if (token) headers.set("Authorization", "Bearer " + token);
  const response = await fetch(`${getApiBaseUrl()}${path}`, { ...options, headers });
  const payload = (await response.json().catch(() => ({}))) as { detail?: string };
  if (!response.ok) {
    if (response.status === 401) notifyUnauthorized();
    const message = response.status >= 500
      ? response.status === 503
        ? "The service is temporarily unavailable. Try again shortly."
        : "The API request failed."
      : payload.detail ?? "The API request failed.";
    throw new ApiError(message, response.status);
  }

  return payload as T;
}

export function register(email: string, password: string) {
  return request<{ user_id: string; email: string; created_at: string }>("/api/auth/register", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ email, password }),
  });
}

export function login(email: string, password: string) {
  return request<{ access_token: string; user: import("./types").User }>("/api/auth/login", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ email, password }),
  });
}

export function getCurrentUser() {
  return request<import("./types").User>("/api/auth/me");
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

export function getDocument(documentId: string): Promise<Document> {
  return request<Document>(`/documents/${encodeURIComponent(documentId)}`);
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

export function getHealth(): Promise<HealthStatus> {
  return request<HealthStatus>("/health");
}

export function getReady(): Promise<ReadyStatus> {
  return request<ReadyStatus>("/ready");
}
