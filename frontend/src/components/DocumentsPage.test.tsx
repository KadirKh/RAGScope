import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { DocumentsPage } from "./DocumentsPage";
import * as api from "../api";

vi.mock("../api", () => ({
  deleteDocument: vi.fn(),
  getDocument: vi.fn(),
  rebuildIndexes: vi.fn(),
  uploadDocument: vi.fn(),
}));

const mockedApi = vi.mocked(api);
const documents = [
  { document_id: "a", filename: "Alpha.pdf", status: "processed" as const, page_count: 2, chunk_count: 4, size_bytes: 2048, created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z" },
  { document_id: "b", filename: "Beta.pdf", status: "failed" as const, page_count: 1, chunk_count: 0, size_bytes: 512, created_at: "2026-02-01T00:00:00Z", updated_at: "2026-02-01T00:00:00Z", error: "Stored PDF is missing" },
];
const indexStatus = { ready: true, dense_status: "ready", bm25_status: "ready", active_generation_id: "generation", persisted_chunk_count: 4, indexed_chunk_count: 4, operation_in_progress: false, error: null };

describe("DocumentsPage", () => {
  beforeEach(() => vi.clearAllMocks());

  it("searches and filters the document list", () => {
    render(<DocumentsPage documents={documents} indexStatus={indexStatus} onRefresh={vi.fn()} />);
    expect(screen.getByText("Alpha.pdf")).toBeInTheDocument();
    expect(screen.getByText("Beta.pdf")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Search documents"), { target: { value: "alpha" } });
    expect(screen.getByText("Alpha.pdf")).toBeInTheDocument();
    expect(screen.queryByText("Beta.pdf")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Clear filters" }));
    fireEvent.change(screen.getByLabelText("Filter documents by status"), { target: { value: "failed" } });
    expect(screen.getByText("Beta.pdf")).toBeInTheDocument();
    expect(screen.queryByText("Alpha.pdf")).not.toBeInTheDocument();
  });

  it("shows details from the document detail endpoint", async () => {
    mockedApi.getDocument.mockResolvedValue(documents[0]);
    render(<DocumentsPage documents={documents} indexStatus={indexStatus} onRefresh={vi.fn()} />);
    fireEvent.click(screen.getAllByRole("button", { name: "Details" })[0]);
    expect(await screen.findByRole("dialog", { name: "Alpha.pdf" })).toBeInTheDocument();
    expect(within(screen.getByRole("dialog", { name: "Alpha.pdf" })).getByText("2")).toBeInTheDocument();
  });

  it("requires confirmation before deleting and refreshes after success", async () => {
    mockedApi.deleteDocument.mockResolvedValue({ status: "deleted", document_id: "a", generation_id: "next" });
    const onRefresh = vi.fn().mockResolvedValue(undefined);
    render(<DocumentsPage documents={documents} indexStatus={indexStatus} onRefresh={onRefresh} />);
    fireEvent.click(screen.getAllByRole("button", { name: "Delete" })[0]);
    expect(screen.getByRole("alertdialog")).toHaveTextContent("Beta.pdf");
    fireEvent.click(screen.getByRole("button", { name: "Delete document" }));
    await waitFor(() => expect(mockedApi.deleteDocument).toHaveBeenCalledWith("b"));
    expect(onRefresh).toHaveBeenCalled();
    expect(screen.getByText("Beta.pdf was deleted.")).toBeInTheDocument();
  });

  it("handles upload and rebuild actions", async () => {
    mockedApi.uploadDocument.mockResolvedValue({ document_id: "c", filename: "New.pdf", status: "processed", page_count: 1, chunk_count: 2 });
    mockedApi.rebuildIndexes.mockResolvedValue({ status: "ready", message: "Rebuilt.", generation_id: "next", indexed_chunk_count: 6 });
    const onRefresh = vi.fn().mockResolvedValue(undefined);
    render(<DocumentsPage documents={[]} indexStatus={indexStatus} onRefresh={onRefresh} />);
    const input = document.querySelector('input[type="file"]') as HTMLInputElement;
    const file = new File(["pdf"], "New.pdf", { type: "application/pdf" });
    fireEvent.change(input, { target: { files: [file] } });
    await waitFor(() => expect(mockedApi.uploadDocument).toHaveBeenCalled());
    fireEvent.click(screen.getByRole("button", { name: "Rebuild indexes" }));
    await waitFor(() => expect(mockedApi.rebuildIndexes).toHaveBeenCalled());
  });
});
