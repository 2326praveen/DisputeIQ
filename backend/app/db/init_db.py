"""Database initialization and deterministic demo seeding helpers."""

from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Base, DecisionRun, Dispute, RuleShiftAlert
from app.db.session import get_engine, get_session_factory
from app.services.data_generator import DEFAULT_SEED, generate_all_datasets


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


async def ensure_seeded(seed: int = DEFAULT_SEED) -> dict[str, int]:
    """Ensure tables exist and initial seed data is loaded."""
    await create_tables()
    factory = get_session_factory()
    async with factory() as session:
        return await seed_database(session, seed=seed, reset=False)
