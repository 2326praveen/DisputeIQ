import { formatCategory, formatInr } from "../api";
import type { DisputeSummary } from "../types";

interface InboxScreenProps {
  disputes: DisputeSummary[];
  datasetSplit: "demo_inbox" | "seed_history";
  onChangeSplit: (split: "demo_inbox" | "seed_history") => void;
  loading: boolean;
  error: string | null;
  onRefresh: () => void;
  onOpenCase: (id: string) => void;
  onOpenCompare: (id: string) => void;
}

export default function InboxScreen({
  disputes,
  datasetSplit,
  onChangeSplit,
  loading,
  error,
  onRefresh,
  onOpenCase,
  onOpenCompare,
}: InboxScreenProps) {
  return (
    <section className="panel">
      <div className="panel-header">
        <div>
          <h2>Dispute Inbox</h2>
          <p className="muted">
            Sorted by earliest response deadline, then highest INR amount at risk.
          </p>
        </div>
        <div className="toolbar">
          <div className="segmented" role="group" aria-label="Dataset filter">
            <button
              type="button"
              className={datasetSplit === "demo_inbox" ? "seg-active" : ""}
              onClick={() => onChangeSplit("demo_inbox")}
            >
              Active Inbox
            </button>
            <button
              type="button"
              className={datasetSplit === "seed_history" ? "seg-active" : ""}
              onClick={() => onChangeSplit("seed_history")}
            >
              Seed History (24)
            </button>
          </div>
          <button type="button" className="btn-secondary" onClick={onRefresh} disabled={loading}>
            {loading ? "Loading..." : "Refresh"}
          </button>
        </div>
      </div>

      {loading && <div className="state-box">Loading disputes from PostgreSQL...</div>}

      {!loading && error && (
        <div className="state-box state-error">
          <strong>Could not load disputes:</strong> {error}
        </div>
      )}

      {!loading && !error && disputes.length === 0 && (
        <div className="state-box">
          No disputes found in this view. Click <strong>Reset Demo</strong> in the top bar to
          load simulated disputes.
        </div>
      )}

      {!loading && !error && disputes.length > 0 && (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Case ID</th>
                <th>Bank &amp; Network</th>
                <th>Reason</th>
                <th>Amount</th>
                <th>Deadline</th>
                <th>Status / Outcome</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {disputes.map((d) => (
                <tr key={d.id}>
                  <td>
                    <div className="case-id">{d.id}</div>
                    <div className="small-muted">{d.customer_name}</div>
                  </td>
                  <td>
                    <div>{d.bank_name}</div>
                    <div className="small-muted">
                      {d.card_network} · Code {d.reason_code}
                    </div>
                  </td>
                  <td>{formatCategory(d.reason_category)}</td>
                  <td className="num">{formatInr(d.amount_inr)}</td>
                  <td>{d.response_deadline.slice(0, 10)}</td>
                  <td>
                    {d.status === "resolved" && d.outcome ? (
                      <span className={`pill pill-${d.outcome}`}>
                        {d.outcome.toUpperCase()}
                        {d.net_recovered_inr !== null
                          ? ` (${formatInr(d.net_recovered_inr)})`
                          : ""}
                      </span>
                    ) : (
                      <span className="pill pill-open">OPEN</span>
                    )}
                  </td>
                  <td>
                    <div className="row-actions">
                      <button
                        type="button"
                        className="btn-primary btn-sm"
                        onClick={() => onOpenCase(d.id)}
                      >
                        Open Case
                      </button>
                      <button
                        type="button"
                        className="btn-secondary btn-sm"
                        onClick={() => onOpenCompare(d.id)}
                      >
                        Compare
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
