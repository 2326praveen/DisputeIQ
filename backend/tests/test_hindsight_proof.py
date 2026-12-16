"""Mocked tests for the Phase 1 Hindsight retain/recall/reflect proof script."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

SCRIPT_PATH = Path(__file__).resolve().parents[2] / "scripts" / "verify_hindsight.py"
SPEC = importlib.util.spec_from_file_location("verify_hindsight", SCRIPT_PATH)
assert SPEC is not None and SPEC.loader is not None
verify_hindsight = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = verify_hindsight
SPEC.loader.exec_module(verify_hindsight)


class FakeOperationsApi:
    """In-memory stub for Hindsight OperationsApi status polling."""

    def __init__(self, statuses: list[str], error_message: str | None = None) -> None:
        self._statuses = list(statuses)
        self._error_message = error_message
        self.calls: list[tuple[str, str]] = []

    async def get_operation_status(self, bank_id: str, operation_id: str) -> SimpleNamespace:
        self.calls.append((bank_id, operation_id))
        status = self._statuses.pop(0) if len(self._statuses) > 1 else self._statuses[0]
        return SimpleNamespace(
            operation_id=operation_id,
            status=status,
            error_message=self._error_message,
        )


def _build_mock_client(statuses: list[str] | None = None, error_message: str | None = None):
    ops = FakeOperationsApi(statuses or ["completed"], error_message=error_message)
    client = SimpleNamespace(
        operations=ops,
        acreate_bank=AsyncMock(return_value=SimpleNamespace(bank_id="test-bank")),
        aretain=AsyncMock(
            return_value=SimpleNamespace(
                success=True,
                var_async=True,
                operation_id="op-123",
                operation_ids=[],
            )
        ),
        arecall=AsyncMock(
            side_effect=[
                SimpleNamespace(results=[SimpleNamespace(text="AxisNova OTP policy changed")]),
                SimpleNamespace(results=[]),
            ]
        ),
        areflect=AsyncMock(
            return_value=SimpleNamespace(text="AxisNova began requiring chat confirmation in Nov.")
        ),
        adelete_bank=AsyncMock(return_value=SimpleNamespace(success=True)),
    )
    return client


async def test_hindsight_proof_waits_for_async_operation_and_isolates_tags() -> None:
    """Proof script polls pending operations, checks tag isolation, and cleans up."""
    client = _build_mock_client(statuses=["pending", "in_progress", "completed"])

    summary = await verify_hindsight.run_hindsight_proof(
        client,
        bank_prefix="test",
        poll_interval_seconds=0.0,
    )

    assert summary.retained_count == 2
    assert summary.recalled_count == 1
    assert summary.isolated_other_tag_count == 0
    assert "AxisNova" in summary.reflection_text
    assert client.aretain.await_count == 2
    assert client.arecall.await_count == 2
    assert len(client.operations.calls) >= 3
    client.adelete_bank.assert_awaited_once()


async def test_hindsight_proof_raises_on_failed_operation_and_still_cleans_up() -> None:
    """Failed retain operation raises RuntimeError and still deletes the temporary bank."""
    client = _build_mock_client(statuses=["failed"], error_message="ingestion error")

    with pytest.raises(RuntimeError, match="ingestion error"):
        await verify_hindsight.run_hindsight_proof(
            client,
            bank_prefix="test",
            poll_interval_seconds=0.0,
        )

    client.adelete_bank.assert_awaited_once()
