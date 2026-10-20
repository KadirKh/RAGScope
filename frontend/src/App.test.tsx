import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import * as api from "./api";

vi.mock("./api", () => ({
  askQuestion: vi.fn(),
  getEvaluationMetrics: vi.fn(),
  uploadDocument: vi.fn(),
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
  });

  it("renders the question workspace and evaluation metrics", async () => {
    render(<App />);

    expect(screen.getByText("Question answering")).toBeInTheDocument();
    expect(screen.getByText("Add a PDF knowledge source")).toBeInTheDocument();
    expect(await screen.findByText("0.875")).toBeInTheDocument();
  });

  it("shows a validation error for a blank question", async () => {
    render(<App />);

    await screen.findByText("0.875");
    fireEvent.submit(screen.getByRole("button", { name: "Ask" }).closest("form")!);

    expect(screen.getByText("Enter a question before searching.")).toBeInTheDocument();
    expect(mockedApi.askQuestion).not.toHaveBeenCalled();
  });

  it("renders a mocked answer and expandable source citation", async () => {
    mockedApi.askQuestion.mockResolvedValue({
      answer: "RAGScope uses hybrid retrieval. [S1]",
      citations: ["S1"],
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
      ],
    });

    render(<App />);
    fireEvent.change(screen.getByLabelText("Question"), {
      target: { value: "How does retrieval work?" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));

    expect(await screen.findByText("RAGScope uses hybrid retrieval. [S1]")).toBeInTheDocument();
    expect(screen.getByText("guide.pdf")).toBeInTheDocument();
    expect(screen.getByText("page 4")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /guide\.pdf/ }));
    expect(screen.getByText("Hybrid retrieval combines dense and keyword search.")).toBeInTheDocument();
  });

  it("renders an API failure", async () => {
    mockedApi.askQuestion.mockRejectedValue(new Error("Backend unavailable"));

    render(<App />);
    fireEvent.change(screen.getByLabelText("Question"), { target: { value: "Question" } });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));

    await waitFor(() => expect(screen.getByText("Backend unavailable")).toBeInTheDocument());
  });
});
