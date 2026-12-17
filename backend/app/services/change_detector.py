"""Detect bank rule shifts across historical vs recent outcomes (never sees hidden rules)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Dispute, RuleShiftAlert


@dataclass(frozen=True)
class DetectedShift:
    """Detected win-rate drop & evidence-requirement change for a bank/category."""

    bank_name: str
    reason_category: str
    shift_date: str
    previous_win_rate: float
    recent_win_rate: float
    cause_summary: str
    evidence_change: str
    supporting_case_ids: list[str]


def _normalize_dt(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def detect_rule_shifts_from_rows(
    resolved_rows: list[Dispute],
    *,
    min_prior_fights: int = 3,
    min_recent_fights: int = 2,
    drop_threshold: float = 0.30,
) -> list[DetectedShift]:
    """Scan chronological fought cases per (bank, category) for sustained win-rate drops."""
    grouped: dict[tuple[str, str], list[Dispute]] = {}
    for d in resolved_rows:
        if d.outcome not in {"won", "lost"}:
            continue
        grouped.setdefault((d.bank_name, d.reason_category), []).append(d)

    shifts: list[DetectedShift] = []
    for (bank_name, reason_cat), rows in sorted(grouped.items()):
        rows.sort(key=lambda r: _normalize_dt(r.dispute_date))
        if len(rows) < min_prior_fights + min_recent_fights:
            continue

        best_split_idx: int | None = None
        best_drop = 0.0
        best_prev_rate = 0.0
        best_recent_rate = 0.0

        for split_idx in range(min_prior_fights, len(rows) - min_recent_fights + 1):
            prior = rows[:split_idx]
            recent = rows[split_idx:]
            prev_rate = sum(1 for r in prior if r.outcome == "won") / len(prior)
            # Check old-pattern losses inside the recent slice so post-shift adaptations still show
            # why the old approach stopped working.
            prior_sigs = {
                tuple(sorted(r.evidence_submitted or []))
                for r in prior
                if r.outcome == "won"
            }
            recent_old_pattern = [
                r for r in recent if tuple(sorted(r.evidence_submitted or [])) in prior_sigs
            ]
            eval_recent = (
                recent_old_pattern if len(recent_old_pattern) >= min_recent_fights else recent
            )
            recent_rate = sum(1 for r in eval_recent if r.outcome == "won") / len(eval_recent)
            drop = prev_rate - recent_rate
            if prev_rate >= 0.70 and drop >= drop_threshold and drop > best_drop:
                best_drop = drop
                best_split_idx = split_idx
                best_prev_rate = prev_rate
                best_recent_rate = recent_rate

        if best_split_idx is None:
            continue

        prior = rows[:best_split_idx]
        recent = rows[best_split_idx:]
        losing_recent = [r for r in recent if r.outcome == "lost"]
        winning_recent = [r for r in recent if r.outcome == "won"]

        old_evidence = sorted(
            {k for r in prior if r.outcome == "won" for k in (r.evidence_submitted or [])}
        )
        new_evidence = sorted(
            {
                k
                for r in winning_recent
                for k in (r.evidence_submitted or [])
                if k not in old_evidence
            }
        )
        sample_comments = list(
            dict.fromkeys((r.bank_comment or "").strip() for r in losing_recent if r.bank_comment)
        )
        cause_summary = (
            sample_comments[0]
            if sample_comments
            else (
                f"Fight win rate for {bank_name} ({reason_cat}) dropped from "
                f"{best_prev_rate * 100:.0f}% to {best_recent_rate * 100:.0f}%."
            )
        )
        if new_evidence:
            evidence_change = (
                f"Old winning evidence [{', '.join(old_evidence)}] started losing; "
                f"adding [{', '.join(new_evidence)}] restored wins."
            )
        else:
            evidence_change = (
                f"Previously winning evidence [{', '.join(old_evidence)}] started losing "
                f"in recent cases."
            )

        shift_dt = _normalize_dt((losing_recent[0] if losing_recent else recent[0]).dispute_date)
        supporting_ids = [r.id for r in (losing_recent + winning_recent)]

        shifts.append(
            DetectedShift(
                bank_name=bank_name,
                reason_category=reason_cat,
                shift_date=shift_dt.date().isoformat(),
                previous_win_rate=round(best_prev_rate, 4),
                recent_win_rate=round(best_recent_rate, 4),
                cause_summary=cause_summary,
                evidence_change=evidence_change,
                supporting_case_ids=supporting_ids,
            )
        )

    return shifts


async def refresh_rule_shift_alerts(
    session: AsyncSession,
    *,
    dataset_splits: tuple[str, ...] = ("seed_history", "demo_inbox"),
) -> list[DetectedShift]:
    """Recompute rule-shift alerts from resolved disputes and persist them in PostgreSQL."""
    stmt = (
        select(Dispute)
        .where(
            Dispute.status == "resolved",
            Dispute.outcome.is_not(None),
            Dispute.dataset_split.in_(dataset_splits),
        )
        .order_by(Dispute.dispute_date.asc())
    )
    rows = list((await session.scalars(stmt)).all())
    detected = detect_rule_shifts_from_rows(rows)

    await session.execute(delete(RuleShiftAlert))
    for item in detected:
        session.add(
            RuleShiftAlert(
                id=f"SHIFT-{uuid.uuid4().hex[:10]}",
                bank_name=item.bank_name,
                reason_category=item.reason_category,
                previous_win_rate=item.previous_win_rate,
                recent_win_rate=item.recent_win_rate,
                cause_summary=item.cause_summary,
                evidence_change=item.evidence_change,
                supporting_case_ids=item.supporting_case_ids,
            )
        )
    await session.commit()
    return detected


def compute_learning_milestones(
    resolved_rows: list[Dispute],
    checkpoints: tuple[int, ...] = (1, 5, 20),
) -> list[dict[str, object]]:
    """Compute cumulative learning milestones at interactions 1, 5, and 20 from real rows."""
    ordered = sorted(resolved_rows, key=lambda r: _normalize_dt(r.dispute_date))
    milestones: list[dict[str, object]] = []
    for k in checkpoints:
        if len(ordered) < k:
            continue
        subset = ordered[:k]
        fights = sum(1 for r in subset if r.outcome in {"won", "lost"})
        won = sum(1 for r in subset if r.outcome == "won")
        lost = sum(1 for r in subset if r.outcome == "lost")
        accepted = sum(1 for r in subset if r.outcome == "accepted")
        net_inr = sum(int(r.net_recovered_inr or 0) for r in subset)
        banks_seen = len({r.bank_name for r in subset})
        categories_seen = len({r.reason_category for r in subset})
        shifts_at_k = detect_rule_shifts_from_rows(subset)
        if shifts_at_k:
            summary = (
                f"Detected {shifts_at_k[0].bank_name} policy shift "
                f"({shifts_at_k[0].evidence_change})"
            )
        elif banks_seen >= 3:
            summary = (
                f"Built cross-bank precedents across {banks_seen} banks and "
                f"{categories_seen} dispute categories."
            )
        else:
            first = subset[-1]
            summary = (
                f"Initial baseline from {first.bank_name} ({first.reason_category}): "
                f"outcome={first.outcome}."
            )

        milestones.append(
            {
                "interaction": k,
                "date": _normalize_dt(subset[-1].dispute_date).date().isoformat(),
                "fights": fights,
                "won": won,
                "lost": lost,
                "accepted": accepted,
                "win_rate": round(won / fights, 4) if fights else None,
                "net_recovered_inr": net_inr,
                "banks_seen": banks_seen,
                "categories_seen": categories_seen,
                "shifts_detected": len(shifts_at_k),
                "insight": summary,
            }
        )
    return milestones


async def get_learning_timeline(
    session: AsyncSession,
    *,
    dataset_splits: tuple[str, ...] = ("seed_history", "demo_inbox"),
) -> dict[str, object]:
    """Return chronological outcomes grouped by bank, milestones, and rule-shift alerts."""
    stmt = (
        select(Dispute)
        .where(
            Dispute.status == "resolved",
            Dispute.outcome.is_not(None),
            Dispute.dataset_split.in_(dataset_splits),
        )
        .order_by(Dispute.dispute_date.asc())
    )
    rows = list((await session.scalars(stmt)).all())
    shifts = detect_rule_shifts_from_rows(rows)
    milestones = compute_learning_milestones(rows)

    by_bank: dict[str, list[dict[str, object]]] = {}
    for d in rows:
        dt = _normalize_dt(d.dispute_date)
        by_bank.setdefault(d.bank_name, []).append(
            {
                "case_id": d.id,
                "date": dt.date().isoformat(),
                "reason_category": d.reason_category,
                "amount_inr": d.amount_inr,
                "recommended_action": d.recommended_action,
                "approved_action": d.approved_action,
                "evidence_submitted": list(d.evidence_submitted or []),
                "outcome": d.outcome,
                "net_recovered_inr": d.net_recovered_inr,
                "bank_comment": d.bank_comment,
                "memory_retained": d.hindsight_document_id is not None,
            }
        )

    return {
        "banks": by_bank,
        "milestones": milestones,
        "rule_shifts": [
            {
                "bank_name": s.bank_name,
                "reason_category": s.reason_category,
                "shift_date": s.shift_date,
                "previous_win_rate": s.previous_win_rate,
                "recent_win_rate": s.recent_win_rate,
                "cause_summary": s.cause_summary,
                "evidence_change": s.evidence_change,
                "supporting_case_ids": s.supporting_case_ids,
            }
            for s in shifts
        ],
    }
