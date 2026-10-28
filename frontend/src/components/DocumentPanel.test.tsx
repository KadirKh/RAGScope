import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { DocumentPanel } from "./DocumentPanel";

const documentRecord = {
  document_id: "doc-1",
  filename: "guide.pdf",
  status: "processed" as const,
  page_count: 3,
  chunk_count: 8,
  size_bytes: 4096,
  created_at: "2026-10-28T00:00:00Z",
  updated_at: "2026-10-28T00:00:00Z",
  error: null,
};

describe("DocumentPanel", () => {
  it("shows document metadata and confirms management actions", () => {
    const onDelete = vi.fn();
    const onRebuild = vi.fn();
    render(
      <DocumentPanel
        documents={[documentRecord]}
        indexStatus={{ ready: true, dense_status: "ready", bm25_status: "ready", active_generation_id: "gen-1", persisted_chunk_count: 8, indexed_chunk_count: 8, operation_in_progress: false, error: null }}
        busy={false}
        message=""
        error=""
        onDelete={onDelete}
        onRebuild={onRebuild}
      />,
    );

    expect(screen.getByText("guide.pdf")).toBeInTheDocument();
    expect(screen.getByText("8 of 8 chunks indexed.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Rebuild indexes" }));
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    expect(onRebuild).toHaveBeenCalledOnce();
    expect(onDelete).toHaveBeenCalledWith(documentRecord);
  });
});
