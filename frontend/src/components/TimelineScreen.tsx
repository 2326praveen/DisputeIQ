import { useEffect, useState } from "react";
import { api, formatCategory, formatInr } from "../api";
import type { TimelineResponse } from "../types";

export default function TimelineScreen() {
  const [data, setData] = useState<TimelineResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function loadTimeline() {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getTimeline();
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load timeline");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadTimeline();
  }, []);

  return (
    <section className="panel">
      <div className="panel-header">
        <div>
          <h2>Learning Timeline &amp; Policy Shifts</h2>
          <p className="muted">
            Chronological outcomes by issuing bank showing where advice changed and the observed
            cause.
          </p>
        </div>
        <button type="button" className="btn-secondary" onClick={loadTimeline} disabled={loading}>
          {loading ? "Refreshing..." : "Refresh Timeline"}
        </button>
      </div>

      {loading && <div className="state-box">Loading bank outcome timeline...</div>}

      {!loading && error && (
        <div className="state-box state-error">
          <strong>Error loading timeline:</strong> {error}
        </div>
      )}

      {!loading && !error && data && (
        <>
          {data.milestones && data.milestones.length > 0 && (
            <>
              <h3>Learning Progression (Interactions 1 → 5 → 20)</h3>
              <div className="milestone-grid">
                {data.milestones.map((m) => (
                  <div key={m.interaction} className="milestone-card">
                    <div className="shift-head">
                      <strong>Interaction {m.interaction}</strong>
                      <span className="phase-badge">{m.date}</span>
                    </div>
                    <div className="shift-rates">
                      {m.won}/{m.fights} fights won
                      {m.win_rate !== null ? ` (${(m.win_rate * 100).toFixed(0)}%)` : ""} ·{" "}
                      {formatInr(m.net_recovered_inr)}
                    </div>
                    <div className="small-muted">
                      Banks: {m.banks_seen} · Categories: {m.categories_seen} · Shifts detected:{" "}
                      {m.shifts_detected}
                    </div>
                    <p>{m.insight}</p>
                  </div>
                ))}
              </div>
            </>
          )}

          <h3>Detected Rule / Advice Shifts</h3>
          {data.rule_shifts.length === 0 ? (
            <div className="state-box">No significant bank policy shifts detected yet.</div>
          ) : (
            <div className="shift-grid">
              {data.rule_shifts.map((shift) => (
                <div
                  key={`${shift.bank_name}-${shift.reason_category}`}
                  className="shift-card"
                >
                  <div className="shift-head">
                    <strong>
                      {shift.bank_name} — {formatCategory(shift.reason_category)}
                    </strong>
                    <span className="pill pill-lost">Shift around {shift.shift_date}</span>
                  </div>
                  <div className="shift-rates">
                    Prior Win Rate: <strong>{(shift.previous_win_rate * 100).toFixed(0)}%</strong> →
                    Recent Old-Pattern Rate:{" "}
                    <strong>{(shift.recent_win_rate * 100).toFixed(0)}%</strong>
                  </div>
                  <p>
                    <strong>Observed Cause:</strong> {shift.cause_summary}
                  </p>
                  <p>
                    <strong>Adaptation:</strong> {shift.evidence_change}
                  </p>
                  <div className="small-muted">
                    Supporting cases: {shift.supporting_case_ids.join(", ")}
                  </div>
                </div>
              ))}
            </div>
          )}

          <h3>Outcomes by Bank</h3>
          {Object.keys(data.banks).length === 0 ? (
            <div className="state-box">No resolved outcomes recorded yet.</div>
          ) : (
            <div className="bank-sections">
              {Object.entries(data.banks).map(([bankName, entries]) => (
                <div key={bankName} className="bank-block">
                  <h4>
                    {bankName} ({entries.length} resolved)
                  </h4>
                  <div className="table-wrap">
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>Date</th>
                          <th>Case ID</th>
                          <th>Category</th>
                          <th>Evidence Sent</th>
                          <th>Outcome</th>
                          <th>Net INR</th>
                          <th>Bank Comment</th>
                        </tr>
                      </thead>
                      <tbody>
                        {entries.map((row) => (
                          <tr key={row.case_id}>
                            <td>{row.date}</td>
                            <td className="case-id">{row.case_id}</td>
                            <td>{formatCategory(row.reason_category)}</td>
                            <td>
                              {row.evidence_submitted.length > 0
                                ? row.evidence_submitted.join(", ")
                                : "None (accepted)"}
                            </td>
                            <td>
                              <span className={`pill pill-${row.outcome ?? "open"}`}>
                                {(row.outcome ?? "open").toUpperCase()}
                              </span>
                            </td>
                            <td className="num">{formatInr(row.net_recovered_inr ?? 0)}</td>
                            <td className="small-muted">{row.bank_comment ?? "—"}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              ))}
            </div>
          )}
        </>
      )}
    </section>
  );
}
