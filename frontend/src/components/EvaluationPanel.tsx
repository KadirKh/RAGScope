import type { EvaluationMetrics } from "../types";

type Props = { result: EvaluationMetrics | null; loading: boolean; error: string };

export function EvaluationPanel({ result, loading, error }: Props) {
  return (
    <section className="rounded-lg border border-border bg-surface p-6 shadow-card">
      <div className="flex items-center justify-between">
        <div>
          <p className="text-xs font-bold uppercase tracking-[0.2em] text-accent">Quality</p>
          <h2 className="mt-2 text-xl font-semibold text-ink">Evaluation snapshot</h2>
        </div>
        <span className="rounded-full bg-surface-subtle px-3 py-1 text-xs font-semibold text-muted">API-backed</span>
      </div>
      {loading && <p className="mt-6 text-sm text-muted">Loading saved metrics...</p>}
      {error && <p className="mt-6 text-sm text-error">{error}</p>}
      {!loading && !error && result && (
        result.available ? (
          <div className="mt-6 grid grid-cols-2 gap-3">
            {Object.entries(result.metrics).map(([name, value]) => (
              <div className="rounded-md bg-surface-subtle p-4" key={name}>
                <p className="text-xs uppercase tracking-wide text-muted">{name}</p>
                <p className="mt-2 text-2xl font-bold text-ink">{value.toFixed(3)}</p>
              </div>
            ))}
          </div>
        ) : (
          <p className="mt-6 rounded-md bg-surface-subtle p-4 text-sm leading-6 text-muted">{result.message}</p>
        )
      )}
    </section>
  );
}
