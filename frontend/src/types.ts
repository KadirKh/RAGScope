export type Source = {
  source_id: string;
  document_id: string;
  filename: string;
  page_number: number;
  chunk_id: string;
  text: string;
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

export type DocumentStatus = {
  document_id: string;
  filename: string;
  status: "processing" | "processed" | "failed";
  page_count: number;
  chunk_count: number;
  error?: string | null;
};

export type EvaluationMetrics = {
  available: boolean;
  message: string;
  metrics: Record<string, number>;
};
