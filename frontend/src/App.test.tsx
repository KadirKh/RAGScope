import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import * as api from "./api";

vi.mock("./api", () => ({
  askQuestion: vi.fn(),
  getDocuments: vi.fn(),
  getIndexStatus: vi.fn(),
  getEvaluationMetrics: vi.fn(),
  getHealth: vi.fn(),
  getReady: vi.fn(),
  uploadDocument: vi.fn(),
}));

vi.mock("./components/AuthContext", () => ({
  AuthProvider: ({ children }: { children: ReactNode }) => children,
  useAuth: () => ({
    user: {
      user_id: "00000000-0000-4000-8000-000000000001",
      email: "test@example.com",
      created_at: "2026-01-01T00:00:00Z",
    },
    loading: false,
    authenticate: vi.fn(),
    logout: vi.fn(),
  }),
}));

const mockedApi = vi.mocked(api);

describe("App", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockedApi.getEvaluationMetrics.mockResolvedValue({
      available: true,
      message: "Metrics loaded",
      metrics: { recall: 0.875 },
    });
    mockedApi.getDocuments.mockResolvedValue([]);
    mockedApi.getIndexStatus.mockResolvedValue({
      ready: true,
      dense_status: "ready",
      bm25_status: "ready",
      active_generation_id: "generation",
      persisted_chunk_count: 0,
      indexed_chunk_count: 0,
      operation_in_progress: false,
      error: null,
    });
  });

  it("renders the research workspace", async () => {
    render(<App />);

    expect(screen.getByRole("heading", { name: "Research" })).toBeInTheDocument();
    expect(screen.getByText("Ask your documents")).toBeInTheDocument();
    expect(await screen.findByText("Add documents to begin researching")).toBeInTheDocument();
  });

  it("navigates to the API-backed overview", async () => {
    mockedApi.getDocuments.mockResolvedValue([{
      document_id: "doc-1",
      filename: "research.pdf",
      status: "processed",
      page_count: 2,
      chunk_count: 4,
      size_bytes: 1024,
      created_at: "2026-01-01",
      updated_at: "2026-01-01",
    }]);
    mockedApi.getIndexStatus.mockResolvedValue({
      ready: true,
      dense_status: "ready",
      bm25_status: "ready",
      active_generation_id: "generation",
      persisted_chunk_count: 4,
      indexed_chunk_count: 4,
      operation_in_progress: false,
      error: null,
    });
    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "Overview" }));
    expect(await screen.findByText("Your research workspace")).toBeInTheDocument();
    expect(screen.getByText("research.pdf")).toBeInTheDocument();
    expect(screen.getByText("Knowledge base")).toBeInTheDocument();
  });

  it("navigates between sections without losing the active state", async () => {
    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "Documents" }));
    expect(await screen.findByRole("heading", { name: "Document Library" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Documents", current: "page" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Research" }));
    expect(await screen.findByRole("heading", { name: "Research" })).toBeInTheDocument();
  });

  it("shows a validation error for a blank question", async () => {
    render(<App />);

    fireEvent.submit(screen.getByRole("button", { name: "Ask" }).closest("form")!);

    expect(screen.getByText("Enter a question before searching.")).toBeInTheDocument();
    expect(mockedApi.askQuestion).not.toHaveBeenCalled();
  });

  it("navigates citations to the matching evidence and expands the source", async () => {
    mockedApi.askQuestion.mockResolvedValue({
      answer: "RAGScope uses hybrid retrieval. [S1, S2] and [S9].",
      citations: ["S1", "S2"],
      sources: [
        {
          source_id: "S1",
          document_id: "doc-1",
          filename: "guide.pdf",
          page_number: 4,
          chunk_id: "doc-1-p4-c0",
          text: "Hybrid retrieval combines dense and keyword search.",
          score: 0.03,
          semantic_rank: 1,
          bm25_rank: 1,
          semantic_score: 0.9,
          bm25_score: 1.2,
        },
        {
          source_id: "S2",
          document_id: "doc-1",
          filename: "methods.pdf",
          page_number: 8,
          chunk_id: "doc-1-p8-c0",
          text: "The methods section describes the retrieval pipeline.",
          score: 0.02,
          semantic_rank: 2,
          bm25_rank: 2,
          semantic_score: 0.8,
          bm25_score: 1.1,
        },
        {
          source_id: "S2",
          document_id: "doc-1",
          filename: "methods-duplicate.pdf",
          page_number: 99,
          chunk_id: "duplicate",
          text: "This duplicate source identifier should not create another card.",
          score: 0.99,
          semantic_rank: 9,
          bm25_rank: 9,
          semantic_score: 0.1,
          bm25_score: 0.1,
        },
      ],
    });
    const scrollIntoView = vi.fn();
    HTMLElement.prototype.scrollIntoView = scrollIntoView;

    render(<App />);
    fireEvent.change(screen.getByLabelText("Question"), {
      target: { value: "How does retrieval work?" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));

    expect(await screen.findByRole("button", { name: "View source S1" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "View source S2" })).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: /methods\.pdf/ })).toHaveLength(1);
    expect(screen.getByText("2 retrieved")).toBeInTheDocument();
    expect(screen.getByText("1 document")).toBeInTheDocument();
    expect(screen.getByText("guide.pdf")).toBeInTheDocument();
    expect(screen.getByText("page 4")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "View source S2" }));
    expect(scrollIntoView).toHaveBeenCalledWith({ behavior: "smooth", block: "center" });
    expect(screen.getByRole("button", { name: /methods\.pdf/ }).closest("article")).toHaveClass("border-accent");
    fireEvent.click(screen.getByRole("button", { name: /methods\.pdf/ }));
    expect(screen.getByText("The methods section describes the retrieval pipeline.")).toBeInTheDocument();
    expect(screen.getByText("[S9]")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "View source S9" })).not.toBeInTheDocument();
  });

  it("renders an API failure", async () => {
    mockedApi.askQuestion.mockRejectedValue(new Error("Backend unavailable"));

    render(<App />);
    fireEvent.change(screen.getByLabelText("Question"), { target: { value: "Question" } });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));

    await waitFor(() => expect(screen.getByText("Backend unavailable")).toBeInTheDocument());
  });

  it("explains when an answer has no cited or retrieved evidence", async () => {
    mockedApi.askQuestion.mockResolvedValue({
      answer: "There is not enough evidence to answer this question.",
      citations: [],
      sources: [],
    });

    render(<App />);
    fireEvent.change(screen.getByLabelText("Question"), { target: { value: "Unsupported question" } });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));

    expect(await screen.findByText(/No source citations were returned/)).toBeInTheDocument();
    expect(screen.getByText(/No supporting evidence was returned/)).toBeInTheDocument();
    expect(screen.getByText("0 retrieved")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /View source/ })).not.toBeInTheDocument();
  });
});
