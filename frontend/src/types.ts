export type ScreenKey = "inbox" | "case" | "compare" | "timeline" | "evaluation";

export interface HealthStatus {
  status: string;
  service: string;
  environment: string;
  groq_model: string;
  hindsight_configured: boolean;
  groq_configured: boolean;
  simulation_notice: string;
}

export interface DisputeSummary {
  id: string;
  dataset_split: string;
  order_id: string;
  customer_name: string;
  bank_name: string;
  card_network: string;
  reason_category: string;
  reason_code: string;
  amount_inr: number;
  amount_band: string;
  dispute_date: string;
  response_deadline: string;
  status: "open" | "decided" | "resolved";
  recommended_action: string | null;
  approved_action: string | null;
  outcome: "won" | "lost" | "accepted" | null;
  net_recovered_inr: number | null;
  bank_comment: string | null;
}

export interface EvidenceItem {
  key: string;
  label: string;
  details: string;
}

export interface ChatTurn {
  sender: string;
  timestamp: string;
  message: string;
}

export interface CollectedEvidencePacket {
  dispute_id: string;
  order_id: string;
  seller_id: string;
  bank_name: string;
  card_network: string;
  reason_category: string;
  reason_code: string;
  amount_inr: number;
  amount_band: string;
  dispute_date: string;
  response_deadline: string;
  product_name: string;
  sku: string;
  courier_name: string;
  awb_number: string;
  available_evidence_keys: string[];
  missing_relevant_keys: string[];
  evidence_items: EvidenceItem[];
  untrusted_customer_chat: ChatTurn[];
  order_facts: Record<string, unknown>;
}

export interface DisputeDetail extends DisputeSummary {
  evidence_submitted: string[] | null;
  evidence_missing: string[] | null;
  draft_response: string | null;
  seller_note: string | null;
  resolved_at: string | null;
  collected_evidence: CollectedEvidencePacket;
}

export interface DecisionResult {
  decision: "fight" | "accept" | "needs_manual_review";
  evidence_to_include: string[];
  evidence_to_exclude: string[];
  reasoning: string;
  cited_case_ids: string[];
  confidence: number;
  unknowns: string[];
  memory_enabled: boolean;
  hindsight_degraded: boolean;
  degraded_reason: string | null;
  model_name: string;
  attempts_used: number;
  latency_ms: number;
  raw_errors: string[];
}

export interface WindowStats {
  label: string;
  total_cases: number;
  fights: number;
  won: number;
  lost: number;
  accepted: number;
  fight_win_rate: number | null;
  net_recovered_inr: number;
}

export interface EvidencePatternStats {
  evidence_signature: string;
  total_fights: number;
  won: number;
  lost: number;
  win_rate: number;
}

export interface VerifiedRecalledCase {
  case_id: string;
  dispute_date: string;
  bank_name: string;
  reason_category: string;
  amount_inr: number;
  evidence_submitted: string[];
  outcome: string;
  bank_comment: string;
}

export interface CaseStatistics {
  bank_name: string;
  reason_category: string;
  recent_window_days: number;
  all_time: WindowStats;
  recent_window: WindowStats;
  recalled_subset: WindowStats;
  evidence_patterns_recent: EvidencePatternStats[];
  verified_recalled_cases: VerifiedRecalledCase[];
}

export interface MemoryContext {
  available: boolean;
  degraded_reason: string | null;
  recalled_case_ids: string[];
  reflection_summary: string | null;
}

export interface PipelineOutput {
  decision: DecisionResult;
  draft_response: string;
  statistics: CaseStatistics | null;
  memory_context: MemoryContext | null;
}

export interface CompareResponse {
  dispute: DisputeSummary;
  collected_evidence: CollectedEvidencePacket;
  memory_off: PipelineOutput;
  memory_on: PipelineOutput;
}

export interface ApproveResponse {
  dispute_id: string;
  already_recorded: boolean;
  approved_action: string;
  evidence_submitted: string[];
  evidence_missing: string[];
  outcome: string;
  net_recovered_inr: number;
  bank_comment: string;
  memory_retained: boolean;
  hindsight_document_id: string | null;
  hindsight_degraded: boolean;
  degraded_reason: string | null;
}

export interface TimelineCaseEntry {
  case_id: string;
  date: string;
  reason_category: string;
  amount_inr: number;
  recommended_action: string | null;
  approved_action: string | null;
  evidence_submitted: string[];
  outcome: string | null;
  net_recovered_inr: number | null;
  bank_comment: string | null;
  memory_retained: boolean;
}

export interface RuleShiftEntry {
  bank_name: string;
  reason_category: string;
  shift_date: string;
  previous_win_rate: number;
  recent_win_rate: number;
  cause_summary: string;
  evidence_change: string;
  supporting_case_ids: string[];
}

export interface LearningMilestone {
  interaction: number;
  date: string;
  fights: number;
  won: number;
  lost: number;
  accepted: number;
  win_rate: number | null;
  net_recovered_inr: number;
  banks_seen: number;
  categories_seen: number;
  shifts_detected: number;
  insight: string;
}

export interface TimelineResponse {
  banks: Record<string, TimelineCaseEntry[]>;
  milestones?: LearningMilestone[];
  rule_shifts: RuleShiftEntry[];
}

export interface MethodEvalMetrics {
  method: string;
  total_cases: number;
  action_accuracy: number;
  evidence_exact_match_rate: number;
  evidence_recall: number;
  net_recovered_inr: number;
  oracle_net_recovered_inr: number;
  cases_to_adapt_after_shift: number | null;
  notes?: string;
}

export interface EvaluationPayload {
  generated_at: string;
  seed: number;
  unseen_count: number;
  model_name: string;
  methods: MethodEvalMetrics[];
  post_shift_summary?: string;
}

export interface EvaluationApiResponse {
  available: boolean;
  results: EvaluationPayload | null;
  message: string | null;
}

export interface DemoResetResponse {
  status: string;
  seed_summary: Record<string, number>;
  rule_shifts_detected: number;
  hindsight_synced: boolean;
  hindsight_retained_count: number;
  degraded_reason: string | null;
}
