"""Outcome recording loop (Steps 6 & 7: human approval, simulation, DB update, Hindsight retain)."""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Dispute
from app.services.bank_simulator import simulate_bank_decision
from app.services.change_detector import refresh_rule_shift_alerts
from app.services.memory_service import HindsightMemoryService


@dataclass(frozen=True)
class ApprovalResult:
    """Result returned after a human approves/submits a dispute action."""

    dispute_id: str
    already_recorded: bool
    approved_action: str
    evidence_submitted: list[str]
    evidence_missing: list[str]
    outcome: str
    net_recovered_inr: int
    bank_comment: str
    memory_retained: bool
    hindsight_document_id: str | None
    hindsight_degraded: bool
    degraded_reason: str | None


async def approve_and_record_outcome(
    session: AsyncSession,
    dispute: Dispute,
    *,
    approved_action: Literal["fight", "accept"],
    evidence_submitted: list[str],
    edited_draft: str | None = None,
    seller_note: str | None = None,
    scope_id: str = "demo",
    memory_service: HindsightMemoryService | None = None,
    noise_rate: float = 0.05,
    rng: random.Random | None = None,
) -> ApprovalResult:
    """Apply human approval, simulate ruling, update DB, and retain idempotently in Hindsight."""
    # Idempotency guard: never re-simulate or create duplicate memories on repeat calls.
    if dispute.status == "resolved" and dispute.outcome is not None:
        return ApprovalResult(
            dispute_id=dispute.id,
            already_recorded=True,
            approved_action=dispute.approved_action or approved_action,
            evidence_submitted=list(dispute.evidence_submitted or []),
            evidence_missing=list(dispute.evidence_missing or []),
            outcome=dispute.outcome,
            net_recovered_inr=int(dispute.net_recovered_inr or 0),
            bank_comment=dispute.bank_comment or "",
            memory_retained=False,
            hindsight_document_id=dispute.hindsight_document_id,
            hindsight_degraded=False,
            degraded_reason=None,
        )

    available_set = set(dispute.available_evidence_keys or [])
    clean_submitted = [k for k in dict.fromkeys(evidence_submitted) if k in available_set]
    missing_evidence = [
        k for k in (dispute.available_evidence_keys or []) if k not in clean_submitted
    ]
    if approved_action == "accept":
        clean_submitted = []
        missing_evidence = list(dispute.available_evidence_keys or [])

    sim = simulate_bank_decision(
        dispute,
        approved_action,
        clean_submitted,
        noise_rate=noise_rate,
        rng=rng,
    )

    now = datetime.now(timezone.utc)
    dispute.approved_action = approved_action
    dispute.evidence_submitted = clean_submitted
    dispute.evidence_missing = missing_evidence
    if edited_draft is not None:
        dispute.draft_response = edited_draft
    if seller_note is not None:
        dispute.seller_note = seller_note
    elif not dispute.seller_note:
        dispute.seller_note = (
            f"Human approved {approved_action} with "
            f"{', '.join(clean_submitted) if clean_submitted else 'no evidence'}."
        )

    dispute.status = "resolved"
    dispute.outcome = sim.outcome
    dispute.net_recovered_inr = sim.net_recovered_inr
    dispute.bank_comment = sim.bank_comment
    dispute.resolved_at = now

    mem_svc = memory_service or HindsightMemoryService()
    retain_outcome = await mem_svc.retain_resolved_case(
        dispute,
        scope_id=scope_id,
        wait_until_ready=True,
    )

    if retain_outcome.retained and retain_outcome.document_id:
        dispute.hindsight_document_id = retain_outcome.document_id
        dispute.memory_retained_at = now

    await session.commit()
    await refresh_rule_shift_alerts(session)

    return ApprovalResult(
        dispute_id=dispute.id,
        already_recorded=False,
        approved_action=approved_action,
        evidence_submitted=clean_submitted,
        evidence_missing=missing_evidence,
        outcome=sim.outcome,
        net_recovered_inr=sim.net_recovered_inr,
        bank_comment=sim.bank_comment,
        memory_retained=retain_outcome.retained,
        hindsight_document_id=dispute.hindsight_document_id,
        hindsight_degraded=not retain_outcome.retained,
        degraded_reason=retain_outcome.error if not retain_outcome.retained else None,
    )
