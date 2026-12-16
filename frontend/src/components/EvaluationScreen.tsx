import { useEffect, useState } from "react";
import { api, formatInr } from "../api";
import type { EvaluationApiResponse } from "../types";

export default function EvaluationScreen() {
  const [data, setData] = useState<EvaluationApiResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function loadEval() {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getEvaluation();
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load evaluation metrics");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadEval();
  }, []);

  return (
    <section className="panel">
      <div className="panel-header">
        <div>
          <h2>Measured Evaluation (Unseen Cases)</h2>
          <p className="muted">
            Compares LLM without Memory, a simple Win-Rate Rule, and LLM with Hindsight Memory on
            unseen simulated disputes (test cases are never retained into the tested memory).
          </p>
        </div>
        <button type="button" className="btn-secondary" onClick={loadEval} disabled={loading}>
          {loading ? "Loading..." : "Refresh Results"}
        </button>
      </div>

      {loading && <div className="state-box">Checking for measured evaluation artifact...</div>}

      {!loading && error && (
        <div className="state-box state-error">
          <strong>Error loading evaluation:</strong> {error}
        </div>
      )}

      {!loading && !error && data && !data.available && (
        <div className="state-box">
          <strong>No measured evaluation results yet.</strong>
          <p>{data.message}</p>
          <code>backend\.venv\Scripts\python.exe scripts/run_evaluation.py</code>
        </div>
      )}

      {!loading && !error && data && data.available && data.results && (
        <>
          <div className="stats-strip eval-meta">
            <div>
              <span className="small-muted">Generated At</span>
              <strong>{data.results.generated_at.slice(0, 19).replace("T", " ")} UTC</strong>
            </div>
            <div>
              <span className="small-muted">Unseen Cases</span>
              <strong>{data.results.unseen_count}</strong>
            </div>
            <div>
              <span className="small-muted">Seed</span>
              <strong>{data.results.seed}</strong>
            </div>
            <div>
              <span className="small-muted">LLM Model</span>
              <strong>{data.results.model_name}</strong>
            </div>
          </div>

          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Method</th>
                  <th>Fight/Accept Accuracy</th>
                  <th>Evidence Exact Match</th>
                  <th>Evidence Recall</th>
                  <th>Net Simulated INR</th>
                  <th>Cases to Adapt</th>
                </tr>
              </thead>
              <tbody>
                {data.results.methods.map((m) => (
                  <tr key={m.method}>
                    <td>
                      <strong>{m.method}</strong>
                      {m.notes && <div className="small-muted">{m.notes}</div>}
                    </td>
                    <td className="num">{(m.action_accuracy * 100).toFixed(1)}%</td>
                    <td className="num">{(m.evidence_exact_match_rate * 100).toFixed(1)}%</td>
                    <td className="num">{(m.evidence_recall * 100).toFixed(1)}%</td>
                    <td className="num">
                      {formatInr(m.net_recovered_inr)}{" "}
                      <span className="small-muted">
                        / {formatInr(m.oracle_net_recovered_inr)} oracle
                      </span>
                    </td>
                    <td className="num">
                      {m.cases_to_adapt_after_shift !== null
                        ? `${m.cases_to_adapt_after_shift} cases`
                        : "Does not adapt"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {data.results.post_shift_summary && (
            <div className="reflection-box">
              <strong>Post-Shift Observation:</strong>
              <p>{data.results.post_shift_summary}</p>
            </div>
          )}
        </>
      )}
    </section>
  );
}
