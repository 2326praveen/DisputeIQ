"""Dispute listing, inspection, recommendation, and side-by-side compare API routes."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.security import require_demo_access
from app.db.models import Dispute
from app.db.session import get_db_session
from app.services.decision_pipeline import PipelineOutput, run_decision_pipeline
from app.services.evidence_collector import collect_evidence
from app.services.outcome_service import approve_and_record_outcome

router = APIRouter(prefix="/api/disputes", tags=["disputes"])


class RecommendRequest(BaseModel):
    """Request body for running recommendation on a dispute."""

    memory_enabled: bool = True
    scope_id: str = "demo"


class ApproveRequest(BaseModel):
    """Human approval payload (Step 6 & Step 7)."""

    approved_action: Literal["fight", "accept"]
    evidence_submitted: list[str] = []
    edited_draft: str | None = None
    seller_note: str | None = None
    scope_id: str = "demo"


def _serialize_dispute_summary(d: Dispute) -> dict[str, Any]:
    return {
        "id": d.id,
        "dataset_split": d.dataset_split,
        "order_id": d.order_id,
        "customer_name": d.customer_name,
        "bank_name": d.bank_name,
        "card_network": d.card_network,
        "reason_category": d.reason_category,
        "reason_code": d.reason_code,
        "amount_inr": d.amount_inr,
        "amount_band": d.amount_band,
        "dispute_date": d.dispute_date.isoformat(),
        "response_deadline": d.response_deadline.isoformat(),
        "status": d.status,
        "recommended_action": d.recommended_action,
        "approved_action": d.approved_action,
        "outcome": d.outcome,
        "net_recovered_inr": d.net_recovered_inr,
        "bank_comment": d.bank_comment,
    }


def _serialize_pipeline_output(out: PipelineOutput) -> dict[str, Any]:
    return {
        "decision": asdict(out.decision),
        "draft_response": out.draft_response,
        "statistics": asdict(out.statistics) if out.statistics else None,
        "memory_context": asdict(out.memory_context) if out.memory_context else None,
    }


@router.get("")
async def list_disputes(
    dataset_split: str | None = Query(default="demo_inbox"),
    status: str | None = Query(default=None),
    session: AsyncSession = Depends(get_db_session),
) -> list[dict[str, Any]]:
    """List disputes sorted by earliest response deadline and highest INR amount."""
    stmt = select(Dispute)
    if dataset_split:
        stmt = stmt.where(Dispute.dataset_split == dataset_split)
    if status:
        stmt = stmt.where(Dispute.status == status)
    stmt = stmt.order_by(Dispute.response_deadline.asc(), Dispute.amount_inr.desc())
    rows = list((await session.scalars(stmt)).all())
    return [_serialize_dispute_summary(d) for d in rows]


@router.get("/{dispute_id}")
async def get_dispute_detail(
    dispute_id: str,
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Load a dispute and its deterministically collected evidence packet."""
    dispute = await session.get(Dispute, dispute_id)
    if dispute is None:
        raise HTTPException(status_code=404, detail=f"Dispute {dispute_id} not found")

    packet = collect_evidence(dispute)
    return {
        **_serialize_dispute_summary(dispute),
        "evidence_submitted": dispute.evidence_submitted,
        "evidence_missing": dispute.evidence_missing,
        "draft_response": dispute.draft_response,
        "seller_note": dispute.seller_note,
        "resolved_at": dispute.resolved_at.isoformat() if dispute.resolved_at else None,
        "collected_evidence": asdict(packet),
    }


@router.post("/{dispute_id}/recommend", dependencies=[Depends(require_demo_access)])
async def recommend_dispute(
    dispute_id: str,
    body: RecommendRequest,
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Run Steps 1-5 for a dispute with memory ON or OFF."""
    dispute = await session.get(Dispute, dispute_id)
    if dispute is None:
        raise HTTPException(status_code=404, detail=f"Dispute {dispute_id} not found")

    output = await run_decision_pipeline(
        session,
        dispute,
        memory_enabled=body.memory_enabled,
        scope_id=body.scope_id,
    )
    return _serialize_pipeline_output(output)


@router.post("/{dispute_id}/compare", dependencies=[Depends(require_demo_access)])
async def compare_memory_off_vs_on(
    dispute_id: str,
    scope_id: str = Query(default="demo"),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Run memory OFF vs memory ON side-by-side on the exact same dispute and evidence."""
    dispute = await session.get(Dispute, dispute_id)
    if dispute is None:
        raise HTTPException(status_code=404, detail=f"Dispute {dispute_id} not found")

    off_out = await run_decision_pipeline(
        session,
        dispute,
        memory_enabled=False,
        scope_id=scope_id,
    )
    on_out = await run_decision_pipeline(
        session,
        dispute,
        memory_enabled=True,
        scope_id=scope_id,
    )
    return {
        "dispute": _serialize_dispute_summary(dispute),
        "collected_evidence": asdict(on_out.packet),
        "memory_off": _serialize_pipeline_output(off_out),
        "memory_on": _serialize_pipeline_output(on_out),
    }


@router.post("/{dispute_id}/approve", dependencies=[Depends(require_demo_access)])
async def approve_dispute(
    dispute_id: str,
    body: ApproveRequest,
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Record human approval, simulate bank outcome, and retain lesson idempotently."""
    dispute = await session.get(Dispute, dispute_id)
    if dispute is None:
        raise HTTPException(status_code=404, detail=f"Dispute {dispute_id} not found")

    result = await approve_and_record_outcome(
        session,
        dispute,
        approved_action=body.approved_action,
        evidence_submitted=body.evidence_submitted,
        edited_draft=body.edited_draft,
        seller_note=body.seller_note,
        scope_id=body.scope_id,
    )
    return asdict(result)
