"""Deterministic DB-backed statistics service (Step 3 of the decision flow)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Dispute


@dataclass(frozen=True)
class WindowStats:
    """Outcome counts and win rates computed in code for a specific time window."""

    label: str
    total_cases: int
    fights: int
    won: int
    lost: int
    accepted: int
    fight_win_rate: float | None
    net_recovered_inr: int


@dataclass(frozen=True)
class EvidencePatternStats:
    """Outcome breakdown by submitted evidence combination within recent/all-time history."""

    evidence_signature: str
    total_fights: int
    won: int
    lost: int
    win_rate: float


@dataclass(frozen=True)
class CaseStatistics:
    """All-time and recent-window outcome metrics grounded in PostgreSQL records."""

    bank_name: str
    reason_category: str
    recent_window_days: int
    all_time: WindowStats
    recent_window: WindowStats
    recalled_subset: WindowStats
    evidence_patterns_recent: list[EvidencePatternStats]
    verified_recalled_cases: list[dict[str, object]]


def _normalize_dt(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def compute_window_stats(label: str, disputes: list[Dispute]) -> WindowStats:
    """Compute exact win/loss/accepted counts and fight win rate for a list of resolved cases."""
    won = sum(1 for d in disputes if d.outcome == "won")
    lost = sum(1 for d in disputes if d.outcome == "lost")
    accepted = sum(1 for d in disputes if d.outcome == "accepted")
    fights = won + lost
    win_rate = round(won / fights, 4) if fights > 0 else None
    net_recovered = sum(int(d.net_recovered_inr or 0) for d in disputes)
    return WindowStats(
        label=label,
        total_cases=len(disputes),
        fights=fights,
        won=won,
        lost=lost,
        accepted=accepted,
        fight_win_rate=win_rate,
        net_recovered_inr=net_recovered,
    )


def compute_evidence_pattern_breakdown(disputes: list[Dispute]) -> list[EvidencePatternStats]:
    """Group fought disputes by sorted submitted evidence keys to reveal what works."""
    buckets: dict[tuple[str, ...], list[Dispute]] = {}
    for d in disputes:
        if d.outcome not in {"won", "lost"}:
            continue
        sig = tuple(sorted(d.evidence_submitted or []))
        buckets.setdefault(sig, []).append(d)

    results: list[EvidencePatternStats] = []
    for sig, rows in sorted(buckets.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        won = sum(1 for r in rows if r.outcome == "won")
        lost = sum(1 for r in rows if r.outcome == "lost")
        total = won + lost
        results.append(
            EvidencePatternStats(
                evidence_signature=", ".join(sig) if sig else "(no evidence)",
                total_fights=total,
                won=won,
                lost=lost,
                win_rate=round(won / total, 4) if total else 0.0,
            )
        )
    return results


def compute_case_statistics_from_rows(
    *,
    resolved_rows: list[Dispute],
    recalled_case_ids: list[str],
    bank_name: str,
    reason_category: str,
    reference_date: datetime,
    recent_window_days: int = 14,
) -> CaseStatistics:
    """Compute all-time, recent-window, recalled-subset, and evidence-pattern stats in code."""
    ref_utc = _normalize_dt(reference_date)
    cutoff = ref_utc - timedelta(days=recent_window_days)

    matching_bank_cat = [
        d
        for d in resolved_rows
        if d.bank_name == bank_name
        and d.reason_category == reason_category
        and _normalize_dt(d.dispute_date) <= ref_utc
    ]
    recent_rows = [
        d for d in matching_bank_cat if _normalize_dt(d.dispute_date) >= cutoff
    ]

    recalled_id_set = set(recalled_case_ids)
    recalled_rows = [
        d
        for d in resolved_rows
        if d.id in recalled_id_set and _normalize_dt(d.dispute_date) <= ref_utc
    ]
    recalled_rows.sort(key=lambda d: _normalize_dt(d.dispute_date), reverse=True)

    verified_recalled_cases: list[dict[str, object]] = [
        {
            "case_id": d.id,
            "dispute_date": _normalize_dt(d.dispute_date).date().isoformat(),
            "bank_name": d.bank_name,
            "reason_category": d.reason_category,
            "amount_inr": d.amount_inr,
            "evidence_submitted": list(d.evidence_submitted or []),
            "outcome": d.outcome,
            "bank_comment": d.bank_comment or "",
        }
        for d in recalled_rows
    ]

    return CaseStatistics(
        bank_name=bank_name,
        reason_category=reason_category,
        recent_window_days=recent_window_days,
        all_time=compute_window_stats("all_time", matching_bank_cat),
        recent_window=compute_window_stats(f"last_{recent_window_days}_days", recent_rows),
        recalled_subset=compute_window_stats("recalled_cases", recalled_rows),
        evidence_patterns_recent=compute_evidence_pattern_breakdown(recent_rows),
        verified_recalled_cases=verified_recalled_cases,
    )


async def fetch_case_statistics(
    session: AsyncSession,
    *,
    recalled_case_ids: list[str],
    bank_name: str,
    reason_category: str,
    reference_date: datetime,
    dataset_splits: tuple[str, ...] = ("seed_history", "demo_inbox"),
    recent_window_days: int = 14,
) -> CaseStatistics:
    """Load resolved disputes from PostgreSQL and compute exact window statistics."""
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
    return compute_case_statistics_from_rows(
        resolved_rows=rows,
        recalled_case_ids=recalled_case_ids,
        bank_name=bank_name,
        reason_category=reason_category,
        reference_date=reference_date,
        recent_window_days=recent_window_days,
    )
