"""Tests for deterministic dispute dataset generation and PostgreSQL schema DDL."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

from app.db.init_db import seed_database
from app.db.models import Base, DecisionRun, Dispute, RuleShiftAlert
from app.db.session import normalize_async_database_url, prepare_async_engine_args
from app.services.data_generator import BANKS, REASON_CODES, generate_all_datasets


def test_dataset_counts_categories_banks_and_reproducibility() -> None:
    """Fixed seed produces reproducible 24 seed, 6 inbox, and 36 unseen cases."""
    ds1 = generate_all_datasets(seed=42)
    ds2 = generate_all_datasets(seed=42)

    assert 20 <= len(ds1["seed_history"]) <= 30
    assert len(ds1["demo_inbox"]) == 6
    assert len(ds1["unseen_eval"]) >= 30

    # Reproducibility check across two independent runs with the same seed.
    assert [d.id for d in ds1["seed_history"]] == [d.id for d in ds2["seed_history"]]
    assert [d.outcome for d in ds1["seed_history"]] == [d.outcome for d in ds2["seed_history"]]
    assert [d.amount_inr for d in ds1["unseen_eval"]] == [
        d.amount_inr for d in ds2["unseen_eval"]
    ]

    all_disputes = ds1["seed_history"] + ds1["demo_inbox"] + ds1["unseen_eval"]
    assert len({d.id for d in all_disputes}) == len(all_disputes)

    # Verify all 3 banks, all 4 categories, and valid card network reason codes are present.
    assert {d.bank_name for d in ds1["seed_history"]} == set(BANKS)
    assert {d.reason_category for d in ds1["seed_history"]} == set(REASON_CODES.keys())
    for d in all_disputes:
        assert d.reason_code == REASON_CODES[d.reason_category][d.card_network]
        assert d.order_record["currency"] == "INR"


def test_seed_history_contains_deccantrust_rule_shift_outcomes() -> None:
    """Seed history includes both pre-shift wins and post-shift OTP-only losses at DeccanTrust."""
    seed_rows = generate_all_datasets(seed=42)["seed_history"]
    dt_not_received = [
        d
        for d in seed_rows
        if d.bank_name == "DeccanTrust Bank" and d.reason_category == "not_received"
    ]
    outcomes = {d.outcome for d in dt_not_received}
    assert "won" in outcomes
    assert "lost" in outcomes
    assert any(
        d.outcome == "lost" and "policy update" in (d.bank_comment or "").lower()
        for d in dt_not_received
    )


def test_postgresql_ddl_compiles_for_all_tables() -> None:
    """All ORM tables compile cleanly against the PostgreSQL dialect."""
    assert set(Base.metadata.tables.keys()) == {"disputes", "decision_runs", "rule_shift_alerts"}
    for model in (Dispute, DecisionRun, RuleShiftAlert):
        ddl = str(CreateTable(model.__table__).compile(dialect=postgresql.dialect()))
        assert "CREATE TABLE" in ddl


def test_normalize_async_database_url() -> None:
    """Postgres URLs normalize to postgresql+asyncpg://."""
    assert (
        normalize_async_database_url("postgres://user:pw@host/db")
        == "postgresql+asyncpg://user:pw@host/db"
    )
    assert (
        normalize_async_database_url("postgresql://user:pw@host/db")
        == "postgresql+asyncpg://user:pw@host/db"
    )
    assert (
        normalize_async_database_url("postgresql+asyncpg://user:pw@host/db")
        == "postgresql+asyncpg://user:pw@host/db"
    )
    neon_url, connect_args = prepare_async_engine_args(
        "postgresql://user:pw@ep-cool.neon.tech/neondb?sslmode=require&channel_binding=require"
    )
    assert neon_url == "postgresql+asyncpg://user:pw@ep-cool.neon.tech/neondb"
    assert connect_args == {"ssl": "require"}


async def test_seed_database_inserts_and_skips_when_already_seeded() -> None:
    """seed_database inserts 66 rows on empty DB and skips when already populated."""
    empty_session = MagicMock()
    empty_session.scalar = AsyncMock(return_value=None)
    empty_session.add_all = MagicMock()
    empty_session.commit = AsyncMock()

    res_fresh = await seed_database(empty_session, seed=42, reset=False)
    assert res_fresh == {
        "seed_history": 24,
        "demo_inbox": 6,
        "unseen_eval": 36,
        "inserted": 66,
    }
    empty_session.add_all.assert_called_once()
    assert len(empty_session.add_all.call_args[0][0]) == 66

    populated_session = MagicMock()
    populated_session.scalar = AsyncMock(return_value="DSP-SEED-001")
    populated_session.add_all = MagicMock()
    res_skip = await seed_database(populated_session, seed=42, reset=False)
    assert res_skip == {"inserted": 0, "skipped": 1}
    populated_session.add_all.assert_not_called()

