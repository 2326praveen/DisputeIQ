"""SQLAlchemy async ORM models for disputes, decision runs, and rule-shift alerts."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utc_now() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """Declarative base for all DisputeIQ ORM models."""


class Dispute(Base):
    """Simulated chargeback dispute record with evidence payload and outcome tracking."""

    __tablename__ = "disputes"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    dataset_split: Mapped[str] = mapped_column(String(32), index=True)
    seller_id: Mapped[str] = mapped_column(String(64), index=True, default="seller-demo-in")
    order_id: Mapped[str] = mapped_column(String(64), index=True)
    customer_name: Mapped[str] = mapped_column(String(120))
    customer_email: Mapped[str] = mapped_column(String(160))

    bank_name: Mapped[str] = mapped_column(String(64), index=True)
    card_network: Mapped[str] = mapped_column(String(32))
    reason_category: Mapped[str] = mapped_column(String(32), index=True)
    reason_code: Mapped[str] = mapped_column(String(16))

    amount_inr: Mapped[int] = mapped_column(Integer)
    amount_band: Mapped[str] = mapped_column(String(32), index=True)

    dispute_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    response_deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    status: Mapped[str] = mapped_column(String(24), index=True, default="open")

    order_record: Mapped[dict[str, Any]] = mapped_column(JSON)
    tracking_record: Mapped[dict[str, Any]] = mapped_column(JSON)
    customer_chat: Mapped[list[dict[str, str]]] = mapped_column(JSON)
    available_evidence_keys: Mapped[list[str]] = mapped_column(JSON)

    recommended_action: Mapped[str | None] = mapped_column(String(32), nullable=True)
    approved_action: Mapped[str | None] = mapped_column(String(32), nullable=True)
    evidence_submitted: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    evidence_missing: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    draft_response: Mapped[str | None] = mapped_column(Text, nullable=True)
    seller_note: Mapped[str | None] = mapped_column(Text, nullable=True)

    outcome: Mapped[str | None] = mapped_column(String(24), index=True, nullable=True)
    net_recovered_inr: Mapped[int | None] = mapped_column(Integer, nullable=True)
    bank_comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Idempotency guard so recording the same outcome twice never creates duplicate memories.
    hindsight_document_id: Mapped[str | None] = mapped_column(
        String(128), unique=True, nullable=True
    )
    memory_retained_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )


class DecisionRun(Base):
    """Audit log of an agent recommendation run (memory off vs memory on)."""

    __tablename__ = "decision_runs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    dispute_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("disputes.id", ondelete="CASCADE"), index=True
    )
    memory_enabled: Mapped[bool] = mapped_column(Boolean, index=True)
    model_name: Mapped[str] = mapped_column(String(64))
    decision: Mapped[str] = mapped_column(String(32))
    confidence: Mapped[float] = mapped_column()
    reasoning: Mapped[str] = mapped_column(Text)
    cited_case_ids: Mapped[list[str]] = mapped_column(JSON)
    evidence_to_include: Mapped[list[str]] = mapped_column(JSON)
    evidence_to_exclude: Mapped[list[str]] = mapped_column(JSON)
    unknowns: Mapped[list[str]] = mapped_column(JSON)
    hindsight_degraded: Mapped[bool] = mapped_column(Boolean, default=False)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class RuleShiftAlert(Base):
    """Detected bank policy / outcome shift across historical vs recent windows."""

    __tablename__ = "rule_shift_alerts"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    bank_name: Mapped[str] = mapped_column(String(64), index=True)
    reason_category: Mapped[str] = mapped_column(String(32), index=True)
    previous_win_rate: Mapped[float] = mapped_column()
    recent_win_rate: Mapped[float] = mapped_column()
    cause_summary: Mapped[str] = mapped_column(Text)
    evidence_change: Mapped[str] = mapped_column(Text)
    supporting_case_ids: Mapped[list[str]] = mapped_column(JSON)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
