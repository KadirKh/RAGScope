import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { EvaluationPanel } from "./EvaluationPanel";

describe("EvaluationPanel", () => {
  it("renders loading and unavailable states", () => {
    const { rerender } = render(
      <EvaluationPanel result={null} loading error="" />,
    );
    expect(screen.getByText("Loading saved metrics...")).toBeInTheDocument();

    rerender(
      <EvaluationPanel
        loading={false}
        error=""
        result={{ available: false, message: "No evaluation metrics are available yet.", metrics: {} }}
      />,
    );
    expect(screen.getByText("No evaluation metrics are available yet.")).toBeInTheDocument();
  });

  it("renders an API-backed metric", () => {
    render(
      <EvaluationPanel
        loading={false}
        error=""
        result={{ available: true, message: "Loaded", metrics: { precision: 0.912 } }}
      />,
    );

    expect(screen.getByText("precision")).toBeInTheDocument();
    expect(screen.getByText("0.912")).toBeInTheDocument();
  });
});
