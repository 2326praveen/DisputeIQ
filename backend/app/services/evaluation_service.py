"""Reproducible evaluation engine comparing No-Memory LLM, Win-Rate Rule, and Hindsight LLM."""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Literal

from app.config import Settings, get_settings
from app.db.models import Dispute
from app.services.bank_simulator import (
    RULE_SHIFT_DATE,
    compute_oracle_truth,
    simulate_bank_decision,
)
from app.services.decision_agent import DecisionResult, DisputeDecisionAgent
from app.services.evidence_collector import (
    CATEGORY_RELEVANT_EVIDENCE,
    CollectedEvidencePacket,
    collect_evidence,
)
from app.services.memory_service import HindsightMemoryService, MemoryContext
from app.services.statistics_service import compute_case_statistics_from_rows


@dataclass(frozen=True)
class CaseEvalOutcome:
    """Single unseen-case evaluation result for one method."""

    dispute_id: str
    predicted_action: str
    oracle_should_fight: bool
    action_correct: bool
    evidence_exact_match: bool
    evidence_recall: float
    net_recovered_inr: int
    oracle_net_recovered_inr: int


@dataclass(frozen=True)
class MethodEvalSummary:
    """Aggregated evaluation metrics matching Screen 5 schema."""

    method: str
    total_cases: int
    action_accuracy: float
    evidence_exact_match_rate: float
    evidence_recall: float
    net_recovered_inr: int
    oracle_net_recovered_inr: int
    cases_to_adapt_after_shift: int | None
    notes: str


def _normalize_dt(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def simple_win_rate_rule(
    packet: CollectedEvidencePacket,
    history_rows: list[Dispute],
    *,
    win_threshold: float = 0.50,
    recent_window_days: int = 14,
) -> tuple[Literal["fight", "accept"], list[str]]:
    """Baseline rule: fight with category-relevant evidence if recent win rate >= 50%."""
    stats = compute_case_statistics_from_rows(
        resolved_rows=history_rows,
        recalled_case_ids=[],
        bank_name=packet.bank_name,
        reason_category=packet.reason_category,
        reference_date=packet.dispute_date,
        recent_window_days=recent_window_days,
    )
    rate = stats.recent_window.fight_win_rate
    if rate is None:
        rate = stats.all_time.fight_win_rate

    relevant = CATEGORY_RELEVANT_EVIDENCE.get(packet.reason_category, ())
    selected = [k for k in relevant if k in packet.available_evidence_keys]

    if not selected:
        return "accept", []
    if rate is None or rate >= win_threshold:
        return "fight", selected
    return "accept", []


def score_case_prediction(
    dispute: Dispute,
    *,
    predicted_action: str,
    predicted_evidence: list[str],
    noise_rate: float = 0.0,
) -> CaseEvalOutcome:
    """Score action choice, evidence selection, and simulated net INR against oracle truth."""
    oracle = compute_oracle_truth(dispute)
    oracle_action = "fight" if oracle.should_fight else "accept"
    oracle_sim = simulate_bank_decision(
        dispute,
        oracle_action,  # type: ignore[arg-type]
        oracle.optimal_evidence,
        noise_rate=noise_rate,
    )

    clean_action: Literal["fight", "accept"] = (
        "fight" if predicted_action == "fight" else "accept"
    )
    pred_evidence = list(dict.fromkeys(predicted_evidence)) if clean_action == "fight" else []
    sim = simulate_bank_decision(
        dispute,
        clean_action,
        pred_evidence,
        noise_rate=noise_rate,
    )

    action_correct = predicted_action == oracle_action

    oracle_ev_set = set(oracle.optimal_evidence)
    pred_ev_set = set(pred_evidence)
    if not oracle_ev_set and clean_action == "accept":
        ev_exact = True
        ev_recall = 1.0
    elif not oracle_ev_set:
        ev_exact = False
        ev_recall = 0.0
    else:
        ev_exact = pred_ev_set == oracle_ev_set
        ev_recall = len(pred_ev_set & oracle_ev_set) / len(oracle_ev_set)

    return CaseEvalOutcome(
        dispute_id=dispute.id,
        predicted_action=predicted_action,
        oracle_should_fight=oracle.should_fight,
        action_correct=action_correct,
        evidence_exact_match=ev_exact,
        evidence_recall=ev_recall,
        net_recovered_inr=sim.net_recovered_inr,
        oracle_net_recovered_inr=oracle_sim.net_recovered_inr,
    )


def summarize_method_outcomes(
    *,
    method: str,
    outcomes: list[CaseEvalOutcome],
    cases_to_adapt_after_shift: int | None,
    notes: str,
) -> MethodEvalSummary:
    """Aggregate per-case outcomes into summary rates and INR totals."""
    n = len(outcomes)
    if n == 0:
        return MethodEvalSummary(
            method=method,
            total_cases=0,
            action_accuracy=0.0,
            evidence_exact_match_rate=0.0,
            evidence_recall=0.0,
            net_recovered_inr=0,
            oracle_net_recovered_inr=0,
            cases_to_adapt_after_shift=cases_to_adapt_after_shift,
            notes=notes,
        )
    return MethodEvalSummary(
        method=method,
        total_cases=n,
        action_accuracy=round(sum(1 for o in outcomes if o.action_correct) / n, 4),
        evidence_exact_match_rate=round(
            sum(1 for o in outcomes if o.evidence_exact_match) / n, 4
        ),
        evidence_recall=round(sum(o.evidence_recall for o in outcomes) / n, 4),
        net_recovered_inr=sum(o.net_recovered_inr for o in outcomes),
        oracle_net_recovered_inr=sum(o.oracle_net_recovered_inr for o in outcomes),
        cases_to_adapt_after_shift=cases_to_adapt_after_shift,
        notes=notes,
    )


def _make_adaptation_probe_sequence() -> list[Dispute]:
    """Create 6 post-shift DeccanTrust not_received probe cases (separate from unseen_eval)."""
    import random

    from app.services.data_generator import _make_dispute

    rng = random.Random(999)
    probes: list[Dispute] = []
    base = datetime(2026, 11, 16, 10, 0, tzinfo=timezone.utc)
    for i in range(6):
        # Alternate OTP-only (should accept) and OTP+POD (should fight with POD).
        has_pod = i >= 3
        dt = base.replace(day=16 + i)
        probes.append(
            _make_dispute(
                rng,
                dispute_id=f"DSP-PROBE-{i + 1:03d}",
                dataset_split="eval_probe",
                idx=500 + i,
                bank_name="DeccanTrust Bank",
                reason_category="not_received",
                dispute_date=dt,
                amount_inr=6000,
                overrides={
                    "delivery_status": "delivered",
                    "delivery_otp_verified": True,
                    "signed_pod_photo": has_pod,
                    "customer_chat_confirmed": False,
                },
            )
        )
    return probes


async def run_full_evaluation(
    *,
    seed_history: list[Dispute],
    unseen_cases: list[Dispute],
    settings: Settings | None = None,
    memory_service: HindsightMemoryService | None = None,
    agent: DisputeDecisionAgent | None = None,
    pace_seconds: float = 0.0,
    seed: int = 42,
) -> dict[str, Any]:
    """Evaluate 3 methods on unseen cases without retaining test cases into tested memory."""
    cfg = settings or get_settings()
    mem_svc = memory_service or HindsightMemoryService(settings=cfg)
    dec_agent = agent or DisputeDecisionAgent(settings=cfg)

    run_id = uuid.uuid4().hex[:8]
    eval_main_scope = f"eval-main-{run_id}"
    eval_adapt_scope = f"eval-adapt-{run_id}"

    # Stage 1: Seed isolated main eval bank with seed_history ONLY.
    # Unseen test cases are NEVER retained into eval_main_scope.
    hindsight_ready = False
    if mem_svc.is_configured():
        retained = await mem_svc.retain_batch_cases(seed_history, scope_id=eval_main_scope)
        hindsight_ready = retained > 0

    no_mem_outcomes: list[CaseEvalOutcome] = []
    rule_outcomes: list[CaseEvalOutcome] = []
    hindsight_outcomes: list[CaseEvalOutcome] = []

    try:
        for idx, dispute in enumerate(unseen_cases):
            packet = collect_evidence(dispute)

            # Method 1: Simple Win-Rate Rule (no LLM, no Hindsight)
            rule_action, rule_ev = simple_win_rate_rule(packet, seed_history)
            rule_outcomes.append(
                score_case_prediction(
                    dispute,
                    predicted_action=rule_action,
                    predicted_evidence=rule_ev,
                    noise_rate=0.0,
                )
            )

            # Method 2: LLM without Memory
            res_off: DecisionResult = await dec_agent.recommend(
                packet,
                memory_enabled=False,
            )
            no_mem_outcomes.append(
                score_case_prediction(
                    dispute,
                    predicted_action=res_off.decision,
                    predicted_evidence=res_off.evidence_to_include,
                    noise_rate=0.0,
                )
            )
            if pace_seconds > 0:
                await asyncio.sleep(pace_seconds)

            # Method 3: LLM with Hindsight Memory (never retains unseen test cases)
            mem_ctx: MemoryContext | None = None
            stats = None
            if hindsight_ready or not mem_svc.is_configured():
                mem_ctx = await mem_svc.recall_for_dispute(dispute, scope_id=eval_main_scope)
                if mem_ctx.available:
                    stats = compute_case_statistics_from_rows(
                        resolved_rows=seed_history,
                        recalled_case_ids=mem_ctx.recalled_case_ids,
                        bank_name=dispute.bank_name,
                        reason_category=dispute.reason_category,
                        reference_date=dispute.dispute_date,
                    )
            res_on: DecisionResult = await dec_agent.recommend(
                packet,
                memory_enabled=True,
                memory_ctx=mem_ctx,
                stats=stats,
            )
            hindsight_outcomes.append(
                score_case_prediction(
                    dispute,
                    predicted_action=res_on.decision,
                    predicted_evidence=res_on.evidence_to_include,
                    noise_rate=0.0,
                )
            )
            if pace_seconds > 0 and idx < len(unseen_cases) - 1:
                await asyncio.sleep(pace_seconds)

        # Stage 2: Separate disposable adaptation probe (starting from pre-shift history only).
        pre_shift_history = [
            d for d in seed_history if _normalize_dt(d.dispute_date) < RULE_SHIFT_DATE
        ]
        probe_cases = _make_adaptation_probe_sequence()

        # Probe Simple Win-Rate Rule adaptation count
        rule_history = list(pre_shift_history)
        rule_adapt_cases: int | None = None
        for step_idx, probe in enumerate(probe_cases, start=1):
            pkt = collect_evidence(probe)
            act, ev = simple_win_rate_rule(pkt, rule_history)
            oracle = compute_oracle_truth(probe)
            expected_act = "fight" if oracle.should_fight else "accept"
            if step_idx >= 2 and act == expected_act and set(ev) >= set(oracle.optimal_evidence):
                rule_adapt_cases = step_idx - 1
                break
            sim = simulate_bank_decision(probe, act, ev, noise_rate=0.0)
            probe_copy = Dispute(
                id=probe.id,
                dataset_split="eval_probe",
                seller_id=probe.seller_id,
                order_id=probe.order_id,
                customer_name=probe.customer_name,
                customer_email=probe.customer_email,
                bank_name=probe.bank_name,
                card_network=probe.card_network,
                reason_category=probe.reason_category,
                reason_code=probe.reason_code,
                amount_inr=probe.amount_inr,
                amount_band=probe.amount_band,
                dispute_date=probe.dispute_date,
                response_deadline=probe.response_deadline,
                status="resolved",
                order_record=probe.order_record,
                tracking_record=probe.tracking_record,
                customer_chat=probe.customer_chat,
                available_evidence_keys=probe.available_evidence_keys,
                evidence_submitted=ev,
                evidence_missing=[k for k in probe.available_evidence_keys if k not in ev],
                outcome=sim.outcome,
                net_recovered_inr=sim.net_recovered_inr,
                bank_comment=sim.bank_comment,
                seller_note="Adaptation probe outcome.",
            )
            rule_history.append(probe_copy)

        # Probe Hindsight LLM adaptation count in its own isolated scope
        hs_adapt_cases: int | None = None
        if mem_svc.is_configured():
            await mem_svc.retain_batch_cases(pre_shift_history, scope_id=eval_adapt_scope)
            hs_history = list(pre_shift_history)
            for step_idx, probe in enumerate(probe_cases, start=1):
                pkt = collect_evidence(probe)
                m_ctx = await mem_svc.recall_for_dispute(probe, scope_id=eval_adapt_scope)
                st = (
                    compute_case_statistics_from_rows(
                        resolved_rows=hs_history,
                        recalled_case_ids=m_ctx.recalled_case_ids,
                        bank_name=probe.bank_name,
                        reason_category=probe.reason_category,
                        reference_date=probe.dispute_date,
                    )
                    if m_ctx.available
                    else None
                )
                dec = await dec_agent.recommend(
                    pkt,
                    memory_enabled=True,
                    memory_ctx=m_ctx,
                    stats=st,
                )
                oracle = compute_oracle_truth(probe)
                expected_act = "fight" if oracle.should_fight else "accept"
                if (
                    step_idx >= 2
                    and dec.decision == expected_act
                    and set(dec.evidence_to_include) >= set(oracle.optimal_evidence)
                ):
                    hs_adapt_cases = step_idx - 1
                    break
                act_exec: Literal["fight", "accept"] = (
                    "fight" if dec.decision == "fight" else "accept"
                )
                ev_exec = dec.evidence_to_include if act_exec == "fight" else []
                sim = simulate_bank_decision(probe, act_exec, ev_exec, noise_rate=0.0)
                probe_resolved = Dispute(
                    id=probe.id,
                    dataset_split="eval_probe",
                    seller_id=probe.seller_id,
                    order_id=probe.order_id,
                    customer_name=probe.customer_name,
                    customer_email=probe.customer_email,
                    bank_name=probe.bank_name,
                    card_network=probe.card_network,
                    reason_category=probe.reason_category,
                    reason_code=probe.reason_code,
                    amount_inr=probe.amount_inr,
                    amount_band=probe.amount_band,
                    dispute_date=probe.dispute_date,
                    response_deadline=probe.response_deadline,
                    status="resolved",
                    order_record=probe.order_record,
                    tracking_record=probe.tracking_record,
                    customer_chat=probe.customer_chat,
                    available_evidence_keys=probe.available_evidence_keys,
                    evidence_submitted=ev_exec,
                    evidence_missing=[
                        k for k in probe.available_evidence_keys if k not in ev_exec
                    ],
                    outcome=sim.outcome,
                    net_recovered_inr=sim.net_recovered_inr,
                    bank_comment=sim.bank_comment,
                    seller_note="Hindsight adaptation probe outcome.",
                )
                hs_history.append(probe_resolved)
                await mem_svc.retain_resolved_case(
                    probe_resolved, scope_id=eval_adapt_scope, wait_until_ready=True
                )
                if pace_seconds > 0:
                    await asyncio.sleep(pace_seconds)
    finally:
        if mem_svc.is_configured():
            await mem_svc.delete_scope_bank(scope_id=eval_main_scope)
            await mem_svc.delete_scope_bank(scope_id=eval_adapt_scope)

    methods = [
        asdict(
            summarize_method_outcomes(
                method="LLM without Memory",
                outcomes=no_mem_outcomes,
                cases_to_adapt_after_shift=None,
                notes="Stateless Groq openai/gpt-oss-120b with current evidence only.",
            )
        ),
        asdict(
            summarize_method_outcomes(
                method="Simple Win-Rate Rule",
                outcomes=rule_outcomes,
                cases_to_adapt_after_shift=rule_adapt_cases,
                notes=(
                    "Fights if recent window win rate >= 50%; cannot read bank comments to "
                    "add newly required evidence."
                ),
            )
        ),
        asdict(
            summarize_method_outcomes(
                method="LLM with Hindsight",
                outcomes=hindsight_outcomes,
                cases_to_adapt_after_shift=hs_adapt_cases,
                notes=(
                    "Recalls similar cases + bank comments + reflection + all-time/recent "
                    "DB counts; unseen test cases never retained into tested bank."
                ),
            )
        ),
    ]

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "seed": seed,
        "unseen_count": len(unseen_cases),
        "model_name": cfg.groq_model,
        "methods": methods,
        "post_shift_summary": (
            f"Evaluated {len(unseen_cases)} unseen cases across 3 methods without retaining "
            "test cases into the tested memory bank."
        ),
    }
