"""Database initialization, deterministic seeding, and Hindsight seed sync helpers."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Base, DecisionRun, Dispute, RuleShiftAlert
from app.db.session import get_engine, get_session_factory
from app.services.change_detector import refresh_rule_shift_alerts
from app.services.data_generator import DEFAULT_SEED, generate_all_datasets
from app.services.memory_service import HindsightMemoryService

logger = logging.getLogger(__name__)
_background_sync_task: asyncio.Task[Any] | None = None


async def create_tables() -> None:
    """Create database tables if they do not exist yet."""
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def seed_database(
    session: AsyncSession,
    *,
    seed: int = DEFAULT_SEED,
    reset: bool = False,
) -> dict[str, int]:
    """Populate PostgreSQL with reproducible seed_history, demo_inbox, and unseen_eval rows."""
    if reset:
        await session.execute(delete(DecisionRun))
        await session.execute(delete(RuleShiftAlert))
        await session.execute(delete(Dispute))
        await session.commit()
    else:
        existing = await session.scalar(select(Dispute.id).limit(1))
        if existing is not None:
            return {"inserted": 0, "skipped": 1}

    datasets = generate_all_datasets(seed=seed)
    rows = datasets["seed_history"] + datasets["demo_inbox"] + datasets["unseen_eval"]
    session.add_all(rows)
    await session.commit()

    return {
        "seed_history": len(datasets["seed_history"]),
        "demo_inbox": len(datasets["demo_inbox"]),
        "unseen_eval": len(datasets["unseen_eval"]),
        "inserted": len(rows),
    }


async def sync_seed_history_to_hindsight(
    session: AsyncSession,
    *,
    scope_id: str = "demo",
    reset_bank: bool = False,
    memory_service: HindsightMemoryService | None = None,
) -> dict[str, Any]:
    """Ensure all seed_history rows are retained in Hindsight without duplicating work."""
    mem_svc = memory_service or HindsightMemoryService()
    if not mem_svc.is_configured():
        return {
            "hindsight_synced": False,
            "retained_count": 0,
            "total_seed": 0,
            "degraded_reason": "HINDSIGHT_API_KEY is not configured; skipped Hindsight sync.",
        }

    stmt = (
        select(Dispute)
        .where(Dispute.dataset_split == "seed_history")
        .order_by(Dispute.dispute_date.asc())
    )
    seed_rows = list((await session.scalars(stmt)).all())

    if reset_bank:
        await mem_svc.delete_scope_bank(scope_id=scope_id)
        pending_rows = seed_rows
    else:
        pending_rows = [r for r in seed_rows if r.hindsight_document_id is None]

    if not pending_rows:
        return {
            "hindsight_synced": True,
            "retained_count": len(seed_rows),
            "total_seed": len(seed_rows),
            "degraded_reason": None,
        }

    retained_now = 0
    now = datetime.now(timezone.utc)
    for row in pending_rows:
        outcome = await mem_svc.retain_resolved_case(row, scope_id=scope_id, wait_until_ready=True)
        if outcome.retained and outcome.document_id:
            row.hindsight_document_id = outcome.document_id
            row.memory_retained_at = now
            retained_now += 1
    await session.commit()

    already_retained = len(seed_rows) - len(pending_rows)
    total_synced = already_retained + retained_now
    all_ok = total_synced == len(seed_rows)
    return {
        "hindsight_synced": all_ok,
        "retained_count": total_synced,
        "total_seed": len(seed_rows),
        "degraded_reason": (
            None
            if all_ok
            else f"Retained {total_synced}/{len(seed_rows)} seed cases to Hindsight."
        ),
    }


async def _run_startup_hindsight_sync() -> None:
    try:
        factory = get_session_factory()
        async with factory() as session:
            res = await sync_seed_history_to_hindsight(session, scope_id="demo", reset_bank=False)
            logger.info("Startup Hindsight sync summary: %s", res)
    except Exception as exc:
        logger.warning("Startup Hindsight sync failed (%s: %s)", type(exc).__name__, exc)


async def ensure_seeded(
    seed: int = DEFAULT_SEED,
    *,
    sync_hindsight_async: bool = True,
) -> dict[str, int]:
    """Ensure tables exist, seed Postgres, refresh alerts, and schedule Hindsight sync."""
    global _background_sync_task
    await create_tables()
    factory = get_session_factory()
    async with factory() as session:
        summary = await seed_database(session, seed=seed, reset=False)
        await refresh_rule_shift_alerts(session)

    if sync_hindsight_async:
        mem_svc = HindsightMemoryService()
        if mem_svc.is_configured():
            _background_sync_task = asyncio.create_task(_run_startup_hindsight_sync())
    return summary
