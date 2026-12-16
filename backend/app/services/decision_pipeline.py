"""End-to-end Phase 3 decision pipeline (Steps 1 to 5, memory ON or OFF)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import DecisionRun, Dispute
from app.services.decision_agent import DecisionResult, DisputeDecisionAgent
from app.services.evidence_collector import CollectedEvidencePacket, collect_evidence
from app.services.memory_service import HindsightMemoryService, MemoryContext
from app.services.response_drafter import draft_dispute_response
from app.services.statistics_service import CaseStatistics, fetch_case_statistics


@dataclass(frozen=True)
class PipelineOutput:
    """Complete output of running the decision pipeline on a dispute."""

    packet: CollectedEvidencePacket
    memory_context: MemoryContext | None
    statistics: CaseStatistics | None
    decision: DecisionResult
    draft_response: str


async def run_decision_pipeline(
    session: AsyncSession,
    dispute: Dispute,
    *,
    memory_enabled: bool,
    scope_id: str = "demo",
    memory_service: HindsightMemoryService | None = None,
    agent: DisputeDecisionAgent | None = None,
    persist_run: bool = True,
    dataset_splits: tuple[str, ...] = ("seed_history", "demo_inbox"),
) -> PipelineOutput:
    """Execute Steps 1-5: collect evidence, recall memory, compute stats, decide, draft."""
    packet = collect_evidence(dispute)

    memory_ctx: MemoryContext | None = None
    stats: CaseStatistics | None = None

    if memory_enabled:
        mem_svc = memory_service or HindsightMemoryService()
        memory_ctx = await mem_svc.recall_for_dispute(dispute, scope_id=scope_id)
        if memory_ctx.available:
            stats = await fetch_case_statistics(
                session,
                recalled_case_ids=memory_ctx.recalled_case_ids,
                bank_name=dispute.bank_name,
                reason_category=dispute.reason_category,
                reference_date=dispute.dispute_date,
                dataset_splits=dataset_splits,
            )

    decision_agent = agent or DisputeDecisionAgent()
    decision = await decision_agent.recommend(
        packet,
        memory_enabled=memory_enabled,
        memory_ctx=memory_ctx,
        stats=stats,
    )
    draft = draft_dispute_response(packet, decision)

    if persist_run:
        run_row = DecisionRun(
            id=f"RUN-{uuid.uuid4().hex[:12]}",
            dispute_id=dispute.id,
            memory_enabled=memory_enabled,
            model_name=decision.model_name,
            decision=decision.decision,
            confidence=decision.confidence,
            reasoning=decision.reasoning,
            cited_case_ids=decision.cited_case_ids,
            evidence_to_include=decision.evidence_to_include,
            evidence_to_exclude=decision.evidence_to_exclude,
            unknowns=decision.unknowns,
            hindsight_degraded=decision.hindsight_degraded,
            latency_ms=decision.latency_ms,
        )
        session.add(run_row)
        if memory_enabled:
            dispute.recommended_action = decision.decision
            dispute.draft_response = draft
        await session.commit()

    return PipelineOutput(
        packet=packet,
        memory_context=memory_ctx,
        statistics=stats,
        decision=decision,
        draft_response=draft,
    )
