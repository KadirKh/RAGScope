import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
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
});
