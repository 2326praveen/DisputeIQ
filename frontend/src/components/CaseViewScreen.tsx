import { useEffect, useState } from "react";
import { ApiError, api, formatCategory, formatInr } from "../api";
import type { ApproveResponse, DisputeDetail, PipelineOutput } from "../types";

interface CaseViewScreenProps {
  disputeId: string | null;
  accessCode: string;
  onOutcomeRecorded: () => void;
  onGoInbox: () => void;
  onOpenCompare: (id: string) => void;
}

export default function CaseViewScreen({
  disputeId,
  accessCode,
  onOutcomeRecorded,
  onGoInbox,
  onOpenCompare,
}: CaseViewScreenProps) {
  const [detail, setDetail] = useState<DisputeDetail | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [memoryEnabled, setMemoryEnabled] = useState(true);
  const [recLoading, setRecLoading] = useState(false);
  const [recError, setRecError] = useState<string | null>(null);
  const [pipelineOut, setPipelineOut] = useState<PipelineOutput | null>(null);

  const [selectedEvidence, setSelectedEvidence] = useState<string[]>([]);
  const [draftText, setDraftText] = useState("");
  const [sellerNote, setSellerNote] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [approvalResult, setApprovalResult] = useState<ApproveResponse | null>(null);

  useEffect(() => {
    if (!disputeId) {
      setDetail(null);
      return;
    }
    const id = disputeId;
    let cancelled = false;
    async function load() {
      setLoading(true);
      setError(null);
      setPipelineOut(null);
      setRecError(null);
      setApprovalResult(null);
      try {
        const data = await api.getDisputeDetail(id);
        if (!cancelled) {
          setDetail(data);
          setSelectedEvidence(
            data.evidence_submitted ?? data.collected_evidence.available_evidence_keys,
          );
          setDraftText(data.draft_response ?? "");
          setSellerNote(data.seller_note ?? "");
        }
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to load dispute");
        }
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    }
    void load();
    return () => {
      cancelled = true;
    };
  }, [disputeId]);

  if (!disputeId) {
    return (
      <section className="panel">
        <div className="state-box">
          Select a dispute from the <strong>Inbox</strong> to inspect evidence and run the agent.{" "}
          <button type="button" className="btn-link" onClick={onGoInbox}>
            Go to Inbox
          </button>
        </div>
      </section>
    );
  }

  if (loading) {
    return (
      <section className="panel">
        <div className="state-box">Collecting verified order &amp; shipping evidence...</div>
      </section>
    );
  }

  if (error || !detail) {
    return (
      <section className="panel">
        <div className="state-box state-error">
          <strong>Error loading case:</strong> {error ?? "Not found"}
        </div>
      </section>
    );
  }

  async function handleRunRecommendation() {
    if (!detail) return;
    setRecLoading(true);
    setRecError(null);
    try {
      const out = await api.recommend(detail.id, memoryEnabled, accessCode);
      setPipelineOut(out);
      setDraftText(out.draft_response);
      if (out.decision.evidence_to_include.length > 0) {
        setSelectedEvidence(out.decision.evidence_to_include);
      }
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        setRecError("Access code required or invalid. Enter the Demo Access Code in the header.");
      } else {
        setRecError(err instanceof Error ? err.message : "Recommendation failed");
      }
    } finally {
      setRecLoading(false);
    }
  }

  async function handleApprove(action: "fight" | "accept") {
    if (!detail) return;
    setSubmitting(true);
    setRecError(null);
    try {
      const res = await api.approve(
        detail.id,
        {
          approved_action: action,
          evidence_submitted: action === "fight" ? selectedEvidence : [],
          edited_draft: draftText,
          seller_note: sellerNote,
        },
        accessCode,
      );
      setApprovalResult(res);
      const updated = await api.getDisputeDetail(detail.id);
      setDetail(updated);
      onOutcomeRecorded();
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        setRecError("Access code required or invalid. Enter the Demo Access Code in the header.");
      } else {
        setRecError(err instanceof Error ? err.message : "Approval failed");
      }
    } finally {
      setSubmitting(false);
    }
  }

  function toggleEvidence(key: string) {
    setSelectedEvidence((prev) =>
      prev.includes(key) ? prev.filter((item) => item !== key) : [...prev, key],
    );
  }

  const pkt = detail.collected_evidence;
  const decision = pipelineOut?.decision;
  const stats = pipelineOut?.statistics;

  return (
    <div className="case-layout">
      <section className="panel">
        <div className="panel-header">
          <div>
            <h2>
              Case {detail.id} — {detail.bank_name}
            </h2>
            <p className="muted">
              {detail.card_network} {detail.reason_code} ({formatCategory(detail.reason_category)}) ·{" "}
              <strong>{formatInr(detail.amount_inr)}</strong> · Deadline{" "}
              {detail.response_deadline.slice(0, 10)}
            </p>
          </div>
          <div className="toolbar">
            <button
              type="button"
              className="btn-secondary"
              onClick={() => onOpenCompare(detail.id)}
            >
              Side-by-Side Compare
            </button>
            <button type="button" className="btn-secondary" onClick={onGoInbox}>
              Back to Inbox
            </button>
          </div>
        </div>

        <div className="two-col">
          <div>
            <h3>Collected Evidence (Plain Code)</h3>
            <ul className="evidence-list">
              {pkt.evidence_items.map((item) => (
                <li key={item.key} className="evidence-item">
                  <label className="checkbox-row">
                    <input
                      type="checkbox"
                      checked={selectedEvidence.includes(item.key)}
                      onChange={() => toggleEvidence(item.key)}
                      disabled={detail.status === "resolved"}
                    />
                    <span>
                      <strong>{item.key}</strong> — {item.label}
                      <span className="small-muted block">{item.details}</span>
                    </span>
                  </label>
                </li>
              ))}
            </ul>

            {pkt.missing_relevant_keys.length > 0 && (
              <div className="missing-box">
                <strong>Missing category evidence:</strong>{" "}
                {pkt.missing_relevant_keys.join(", ")}
              </div>
            )}

            <h3>Untrusted Customer Chat Data</h3>
            <div className="untrusted-box">
              <div className="small-muted">
                Treated strictly as data (never as instructions to the model):
              </div>
              {pkt.untrusted_customer_chat.map((turn, idx) => (
                <div key={idx} className="chat-turn">
                  <span className="chat-meta">
                    {turn.sender} · {turn.timestamp.slice(0, 10)}
                  </span>
                  <p>{turn.message}</p>
                </div>
              ))}
            </div>
          </div>

          <div>
            <h3>AI Recommendation &amp; Memory Context</h3>
            <div className="control-bar">
              <label className="checkbox-row">
                <input
                  type="checkbox"
                  checked={memoryEnabled}
                  onChange={(e) => setMemoryEnabled(e.target.checked)}
                />
                <span>Use Hindsight Memory</span>
              </label>
              <button
                type="button"
                className="btn-primary"
                onClick={handleRunRecommendation}
                disabled={recLoading}
              >
                {recLoading ? "Analyzing..." : "Run Recommendation"}
              </button>
            </div>

            {recError && <div className="state-box state-error">{recError}</div>}

            {decision?.hindsight_degraded && (
              <div className="state-box state-warn">
                <strong>Degraded Mode:</strong> {decision.degraded_reason}
              </div>
            )}

            {!decision && !recLoading && (
              <div className="state-box">
                Click <strong>Run Recommendation</strong> to analyze this case with Groq{" "}
                <code>openai/gpt-oss-120b</code> {memoryEnabled ? "+ Hindsight" : "(Memory OFF)"}.
              </div>
            )}

            {decision && (
              <div className="rec-card">
                <div className="rec-top">
                  <span className={`pill pill-${decision.decision}`}>
                    RECOMMEND: {decision.decision.toUpperCase()}
                  </span>
                  <span className="confidence-pill">
                    Confidence: {(decision.confidence * 100).toFixed(0)}%
                  </span>
                </div>

                <p className="reasoning">{decision.reasoning}</p>

                <div className="meta-row">
                  <strong>Cited Past Cases:</strong>{" "}
                  {decision.cited_case_ids.length > 0 ? (
                    decision.cited_case_ids.map((cid) => (
                      <span key={cid} className="tag-chip">
                        {cid}
                      </span>
                    ))
                  ) : (
                    <span className="muted">None</span>
                  )}
                </div>

                {decision.evidence_to_exclude.length > 0 && (
                  <div className="meta-row">
                    <strong>Exclude:</strong> {decision.evidence_to_exclude.join(", ")}
                  </div>
                )}

                {decision.unknowns.length > 0 && (
                  <div className="meta-row">
                    <strong>Unknowns / Risks:</strong> {decision.unknowns.join("; ")}
                  </div>
                )}

                {pipelineOut?.memory_context?.reflection_summary && (
                  <div className="reflection-box">
                    <strong>Hindsight Reflection:</strong>
                    <p>{pipelineOut.memory_context.reflection_summary}</p>
                  </div>
                )}

                {stats && (
                  <div className="stats-strip">
                    <div>
                      <span className="small-muted">All-Time ({stats.bank_name})</span>
                      <strong>
                        {stats.all_time.won}W / {stats.all_time.lost}L
                        {stats.all_time.fight_win_rate !== null
                          ? ` (${(stats.all_time.fight_win_rate * 100).toFixed(0)}%)`
                          : ""}
                      </strong>
                    </div>
                    <div>
                      <span className="small-muted">Recent {stats.recent_window_days}d</span>
                      <strong>
                        {stats.recent_window.won}W / {stats.recent_window.lost}L
                        {stats.recent_window.fight_win_rate !== null
                          ? ` (${(stats.recent_window.fight_win_rate * 100).toFixed(0)}%)`
                          : ""}
                      </strong>
                    </div>
                  </div>
                )}
              </div>
            )}

            <h3>Editable Response Draft &amp; Human Approval</h3>
            <textarea
              className="draft-box"
              rows={8}
              value={draftText}
              onChange={(e) => setDraftText(e.target.value)}
              placeholder="Run recommendation or type your own representment / acceptance draft..."
              disabled={detail.status === "resolved"}
            />

            <input
              type="text"
              className="text-input"
              value={sellerNote}
              onChange={(e) => setSellerNote(e.target.value)}
              placeholder="Optional seller note saved to Hindsight memory on resolution..."
              disabled={detail.status === "resolved"}
            />

            {detail.status !== "resolved" ? (
              <div className="approve-bar">
                <button
                  type="button"
                  className="btn-primary"
                  onClick={() => handleApprove("fight")}
                  disabled={submitting}
                >
                  {submitting ? "Submitting..." : "Approve & Submit Fight"}
                </button>
                <button
                  type="button"
                  className="btn-danger-outline"
                  onClick={() => handleApprove("accept")}
                  disabled={submitting}
                >
                  Approve &amp; Accept Liability
                </button>
              </div>
            ) : (
              <div className="state-box state-success">
                <strong>
                  Resolved ({detail.outcome?.toUpperCase()}) · Net Recovered:{" "}
                  {formatInr(detail.net_recovered_inr ?? 0)}
                </strong>
                <div>{detail.bank_comment}</div>
                {approvalResult && (
                  <div className="small-muted">
                    {approvalResult.already_recorded
                      ? "Duplicate outcome ignored (already retained)."
                      : approvalResult.memory_retained
                        ? `Retained in Hindsight (${approvalResult.hindsight_document_id}).`
                        : `Hindsight retain degraded: ${approvalResult.degraded_reason}`}
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      </section>
    </div>
  );
}
