import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { MarkdownContent } from "./MarkdownContent";

describe("MarkdownContent", () => {
  it("renders safe markdown structure and preserves citation text", () => {
    render(
      <MarkdownContent content={"# Findings\n\n**Important** *context* [S1]\n\n- First item\n- Second item\n\n`IndexFlatIP`"} />,
    );

    expect(screen.getByRole("heading", { name: "Findings", level: 1 })).toBeInTheDocument();
    expect(screen.getByText("Important").tagName).toBe("STRONG");
    expect(screen.getByText("context").tagName).toBe("EM");
    expect(screen.getByText("[S1]")).toBeInTheDocument();
    expect(screen.getByText("First item")).toBeInTheDocument();
    expect(screen.getByText("IndexFlatIP")).toBeInTheDocument();
    expect(document.querySelector("script")).not.toBeInTheDocument();
  });

  it("does not turn unsafe protocols into executable links", () => {
    render(<MarkdownContent content="[unsafe](javascript:alert(1))" />);

    expect(screen.getByText("unsafe").tagName).toBe("SPAN");
    expect(document.querySelector("a")).not.toBeInTheDocument();
  });

  it("makes known grouped citations individually selectable and leaves unknown citations intact", () => {
    const onCitation = vi.fn();
    render(<MarkdownContent content="Evidence [S1, S2, S2] and [S9]." citationIds={["S1", "S2"]} onCitation={onCitation} />);

    expect(screen.getByRole("button", { name: "View source S1" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "View source S2" })).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "View source S2" })).toHaveLength(1);
    expect(screen.getByText("[S9]")).toBeInTheDocument();
    screen.getByRole("button", { name: "View source S2" }).click();
    expect(onCitation).toHaveBeenCalledWith("S2");
  });

  it("preserves malformed citation-like text without creating controls", () => {
    render(<MarkdownContent content="Malformed [S1,] and [S1 S2] markers." citationIds={["S1", "S2"]} onCitation={vi.fn()} />);

    expect(screen.getByText("Malformed [S1,] and [S1 S2] markers.")).toBeInTheDocument();
    expect(screen.queryAllByRole("button")).toHaveLength(0);
  });
});
