import { useEffect, useState } from "react";
import { ApiError, api, formatCategory, formatInr } from "../api";
import type { CompareResponse, DisputeSummary, PipelineOutput } from "../types";

interface CompareScreenProps {
  disputes: DisputeSummary[];
  selectedId: string | null;
  accessCode: string;
  onSelectId: (id: string) => void;
  onOpenCase: (id: string) => void;
}

function CompareColumn({
  title,
  badge,
  output,
}: {
  title: string;
  badge: string;
  output: PipelineOutput;
}) {
  const { decision, statistics, memory_context } = output;
  return (
    <div className="compare-col">
      <div className="compare-col-head">
        <h3>{title}</h3>
        <span className="phase-badge">{badge}</span>
      </div>

      {decision.hindsight_degraded && (
        <div className="state-box state-warn">{decision.degraded_reason}</div>
      )}

      <div className="rec-top">
        <span className={`pill pill-${decision.decision}`}>
          {decision.decision.toUpperCase()}
        </span>
        <span className="confidence-pill">
          Confidence: {(decision.confidence * 100).toFixed(0)}%
        </span>
      </div>

      <p className="reasoning">{decision.reasoning}</p>

      <div className="meta-row">
        <strong>Evidence to Include ({decision.evidence_to_include.length}):</strong>
        <div className="chip-wrap">
          {decision.evidence_to_include.length > 0 ? (
            decision.evidence_to_include.map((ev) => (
              <span key={ev} className="tag-chip">
                {ev}
              </span>
            ))
          ) : (
            <span className="muted">None</span>
          )}
        </div>
      </div>

      <div className="meta-row">
        <strong>Cited Cases ({decision.cited_case_ids.length}):</strong>
        <div className="chip-wrap">
          {decision.cited_case_ids.length > 0 ? (
            decision.cited_case_ids.map((cid) => (
              <span key={cid} className="tag-chip tag-cite">
                {cid}
              </span>
            ))
          ) : (
            <span className="muted">None (no memory citations)</span>
          )}
        </div>
      </div>

      {memory_context?.reflection_summary && (
        <div className="reflection-box">
          <strong>Hindsight Reflection:</strong>
          <p>{memory_context.reflection_summary}</p>
        </div>
      )}

      {statistics && (
        <div className="stats-strip">
          <div>
            <span className="small-muted">All-Time</span>
            <strong>
              {statistics.all_time.won}W / {statistics.all_time.lost}L
            </strong>
          </div>
          <div>
            <span className="small-muted">Recent {statistics.recent_window_days}d</span>
            <strong>
              {statistics.recent_window.won}W / {statistics.recent_window.lost}L
            </strong>
          </div>
        </div>
      )}
    </div>
  );
}

export default function CompareScreen({
  disputes,
  selectedId,
  accessCode,
  onSelectId,
  onOpenCase,
}: CompareScreenProps) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<CompareResponse | null>(null);

  const activeId = selectedId ?? disputes[0]?.id ?? "";

  useEffect(() => {
    setResult(null);
    setError(null);
  }, [activeId]);

  async function handleRunCompare() {
    if (!activeId) return;
    setLoading(true);
    setError(null);
    try {
      const data = await api.compare(activeId, accessCode);
      setResult(data);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        setError("Access code required or invalid. Enter the Demo Access Code in the header.");
      } else {
        setError(err instanceof Error ? err.message : "Comparison failed");
      }
    } finally {
      setLoading(false);
    }
  }

  return (
    <section className="panel">
      <div className="panel-header">
        <div>
          <h2>Compare: Memory OFF vs Hindsight ON</h2>
          <p className="muted">
            Same model (<code>openai/gpt-oss-120b</code>), same prompt template, and identical
            current evidence — isolated solely by Hindsight recall, reflection, and DB counts.
          </p>
        </div>
        <div className="toolbar">
          <select
            className="select-input"
            value={activeId}
            onChange={(e) => onSelectId(e.target.value)}
            aria-label="Select dispute to compare"
          >
            {disputes.map((d) => (
              <option key={d.id} value={d.id}>
                {d.id} — {d.bank_name} ({formatCategory(d.reason_category)},{" "}
                {formatInr(d.amount_inr)})
              </option>
            ))}
          </select>
          <button
            type="button"
            className="btn-primary"
            onClick={handleRunCompare}
            disabled={!activeId || loading}
          >
            {loading ? "Running Both..." : "Run Side-by-Side"}
          </button>
          {activeId && (
            <button
              type="button"
              className="btn-secondary"
              onClick={() => onOpenCase(activeId)}
            >
              Open Case
            </button>
          )}
        </div>
      </div>

      {!activeId && (
        <div className="state-box">No disputes available. Use Reset Demo to load disputes.</div>
      )}

      {loading && (
        <div className="state-box">
          Running Memory OFF and Memory ON against Groq &amp; Hindsight...
        </div>
      )}

      {error && <div className="state-box state-error">{error}</div>}

      {!loading && !error && !result && activeId && (
        <div className="state-box">
          Select a dispute (try <strong>DSP-LIVE-001</strong> or <strong>DSP-LIVE-002</strong>{" "}
          for DeccanTrust Bank) and click <strong>Run Side-by-Side</strong>.
        </div>
      )}

      {result && (
        <div className="two-col">
          <CompareColumn
            title="Without Memory"
            badge="Generic Baseline"
            output={result.memory_off}
          />
          <CompareColumn
            title="With Hindsight Memory"
            badge="Grounded & Adaptive"
            output={result.memory_on}
          />
        </div>
      )}
    </section>
  );
}
