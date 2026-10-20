import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { SourceCard } from "./SourceCard";

const source = {
  source_id: "S2",
  document_id: "doc",
  filename: "research.pdf",
  page_number: 7,
  chunk_id: "doc-p7-c0",
  text: "Evidence from the research document.",
  score: 0.01,
  semantic_rank: 2,
  bm25_rank: 1,
  semantic_score: 0.8,
  bm25_score: 2,
};

describe("SourceCard", () => {
  it("expands and collapses the retrieved passage", () => {
    render(<SourceCard source={source} />);

    const toggle = screen.getByRole("button", { name: /research\.pdf/ });
    expect(screen.queryByText(source.text)).not.toBeInTheDocument();
    fireEvent.click(toggle);
    expect(screen.getByText(source.text)).toBeInTheDocument();
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    fireEvent.click(toggle);
    expect(screen.queryByText(source.text)).not.toBeInTheDocument();
  });
});
