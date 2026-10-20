import type { EvaluationMetrics } from "../types";

type Props = { result: EvaluationMetrics | null; loading: boolean; error: string };

export function EvaluationPanel({ result, loading, error }: Props) {
  return (
    <section className="rounded-3xl border border-slate-200 bg-white p-6 shadow-sm">
      <div className="flex items-center justify-between">
        <div>
          <p className="text-xs font-bold uppercase tracking-[0.2em] text-violet">Quality</p>
          <h2 className="mt-2 text-xl font-semibold text-ink">Evaluation snapshot</h2>
        </div>
        <span className="rounded-full bg-slate-100 px-3 py-1 text-xs font-semibold text-slate-500">API-backed</span>
      </div>
      {loading && <p className="mt-6 text-sm text-slate-500">Loading saved metrics...</p>}
      {error && <p className="mt-6 text-sm text-rose-600">{error}</p>}
      {!loading && !error && result && (
        result.available ? (
          <div className="mt-6 grid grid-cols-2 gap-3">
            {Object.entries(result.metrics).map(([name, value]) => (
              <div className="rounded-2xl bg-mist p-4" key={name}>
                <p className="text-xs uppercase tracking-wide text-slate-500">{name}</p>
                <p className="mt-2 text-2xl font-bold text-ink">{value.toFixed(3)}</p>
              </div>
            ))}
          </div>
        ) : (
          <p className="mt-6 rounded-2xl bg-mist p-4 text-sm leading-6 text-slate-600">{result.message}</p>
        )
      )}
    </section>
  );
}
