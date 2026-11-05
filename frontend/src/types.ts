export type Source = {
  source_id: string;
  document_id: string;
  filename: string | null;
  page_number: number | null;
  chunk_id: string | null;
  text: string | null;
  score: number | null;
  semantic_rank: number | null;
  bm25_rank: number | null;
  semantic_score: number | null;
  bm25_score: number | null;
};

export type QAResponse = {
  answer: string;
  citations: string[];
  sources: Source[];
};

export type User = {
  user_id: string;
  email: string;
  created_at: string;
};

export type DocumentStatus = {
  document_id: string;
  filename: string;
  status: "processing" | "processed" | "failed";
  page_count: number;
  chunk_count: number;
  error?: string | null;
};

export type Document = {
  document_id: string;
  filename: string;
  status: "processing" | "processed" | "failed" | "deleted";
  page_count: number;
  chunk_count: number;
  size_bytes: number;
  created_at: string;
  updated_at: string;
  error?: string | null;
};

export type IndexStatus = {
  ready: boolean;
  dense_status: string;
  bm25_status: string;
  active_generation_id: string | null;
  persisted_chunk_count: number;
  indexed_chunk_count: number;
  operation_in_progress: boolean;
  error: string | null;
};

export type IndexRebuildResponse = {
  status: string;
  message: string;
  generation_id: string | null;
  indexed_chunk_count: number;
};

export type EvaluationMetrics = {
  available: boolean;
  message: string;
  metrics: Record<string, number>;
};

export type HealthStatus = { status: string; service: string };

export type ReadyStatus = {
  status: string;
  service: string;
  startup_complete: boolean;
  database_ready: boolean;
  retrieval_ready: boolean;
  generation_configured: boolean;
  generation_error_category: string | null;
};
