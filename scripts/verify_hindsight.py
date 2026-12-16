"""Phase 1 proof script: Hindsight retain -> readiness check -> recall -> reflect.

Run:
    backend\\.venv\\Scripts\\python.exe scripts/verify_hindsight.py
    # or inside activated venv:
    python scripts/verify_hindsight.py
"""

from __future__ import annotations

import asyncio
import os
import ssl
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from hindsight_client import Hindsight

TERMINAL_SUCCESS_STATUSES = {"completed", "succeeded", "done"}
TERMINAL_FAILURE_STATUSES = {"failed", "cancelled", "error"}


@dataclass
class ProofSummary:
    """Structured output returned by the Hindsight proof run."""

    bank_id: str
    retained_count: int
    recalled_count: int
    isolated_other_tag_count: int
    reflection_text: str


async def wait_for_operations(
    client: Hindsight,
    bank_id: str,
    operation_ids: list[str],
    poll_interval_seconds: float = 1.0,
    timeout_seconds: float = 45.0,
) -> None:
    """Poll Hindsight operation status until all retain jobs complete."""
    if not operation_ids:
        return

    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout_seconds

    for op_id in operation_ids:
        while True:
            status_resp = await client.operations.get_operation_status(
                bank_id=bank_id,
                operation_id=op_id,
            )
            status = (status_resp.status or "").lower()
            if status in TERMINAL_SUCCESS_STATUSES:
                break
            if status in TERMINAL_FAILURE_STATUSES:
                raise RuntimeError(
                    f"Hindsight operation {op_id} failed with status={status!r}: "
                    f"{status_resp.error_message}"
                )
            if loop.time() >= deadline:
                raise TimeoutError(
                    f"Timed out waiting for Hindsight operation {op_id} (last status={status!r})"
                )
            await asyncio.sleep(poll_interval_seconds)


def _extract_operation_ids(retain_response: Any) -> list[str]:
    """Collect any operation IDs returned by aretain."""
    op_ids: list[str] = []
    single_id = getattr(retain_response, "operation_id", None)
    if single_id:
        op_ids.append(single_id)
    many_ids = getattr(retain_response, "operation_ids", None) or []
    for item in many_ids:
        if item and item not in op_ids:
            op_ids.append(item)
    return op_ids


async def run_hindsight_proof(
    client: Hindsight,
    bank_prefix: str = "disputeiq",
    poll_interval_seconds: float = 1.0,
) -> ProofSummary:
    """Execute end-to-end retain -> wait -> recall -> tag isolation -> reflect -> cleanup."""
    bank_id = f"{bank_prefix}-phase1-{uuid.uuid4().hex[:8]}"
    proof_tags = ["seller:demo", "phase1-proof"]

    await client.acreate_bank(
        bank_id=bank_id,
        name="DisputeIQ Phase 1 Proof",
        mission=(
            "Verify timestamped chargeback outcome retention, strict tag isolation, "
            "and reflection."
        ),
    )

    try:
        r1 = await client.aretain(
            bank_id=bank_id,
            document_id="proof-case-001",
            content=(
                "Resolved chargeback proof-case-001 (Not Received) at AxisNova Bank on 2026-10-01. "
                "Amount band: 2000-5000 INR. Submitted courier tracking + delivery OTP. "
                "Outcome: WON. Bank comment: Delivery OTP verified."
            ),
            timestamp="2026-10-01T10:00:00Z",
            context="chargeback_outcome",
            metadata={"case_id": "proof-case-001", "bank": "AxisNova", "outcome": "won"},
            tags=proof_tags,
            retain_async=False,
        )
        await wait_for_operations(
            client,
            bank_id,
            _extract_operation_ids(r1),
            poll_interval_seconds=poll_interval_seconds,
        )

        r2 = await client.aretain(
            bank_id=bank_id,
            document_id="proof-case-002",
            content=(
                "Resolved chargeback proof-case-002 (Not Received) at AxisNova Bank on 2026-11-15. "
                "Amount band: 2000-5000 INR. Submitted courier tracking + delivery OTP, "
                "missing signed customer chat confirmation. "
                "Outcome: LOST. Bank comment: New AxisNova policy requires customer chat "
                "confirmation."
            ),
            timestamp="2026-11-15T10:00:00Z",
            context="chargeback_outcome",
            metadata={"case_id": "proof-case-002", "bank": "AxisNova", "outcome": "lost"},
            tags=proof_tags,
            retain_async=False,
        )
        await wait_for_operations(
            client,
            bank_id,
            _extract_operation_ids(r2),
            poll_interval_seconds=poll_interval_seconds,
        )

        recall_match = await client.arecall(
            bank_id=bank_id,
            query="AxisNova Bank Not Received delivery OTP outcome",
            tags=proof_tags,
            tags_match="all_strict",
        )
        recall_isolated = await client.arecall(
            bank_id=bank_id,
            query="AxisNova Bank Not Received delivery OTP outcome",
            tags=["seller:other-session", "phase1-proof"],
            tags_match="all_strict",
        )

        reflection = await client.areflect(
            bank_id=bank_id,
            query="What changed at AxisNova Bank between October and November 2026?",
            tags=proof_tags,
            tags_match="all_strict",
        )

        return ProofSummary(
            bank_id=bank_id,
            retained_count=2,
            recalled_count=len(recall_match.results),
            isolated_other_tag_count=len(recall_isolated.results),
            reflection_text=(reflection.text or "").strip(),
        )
    finally:
        await client.adelete_bank(bank_id=bank_id)


def configure_windows_ssl_compat() -> None:
    """Allow Windows enterprise/TLS proxy CAs lacking Basic Constraints: critical on Python 3.13+.

    Certificate chain and hostname verification against the OS trust store remain enabled.
    """
    strict_flag = getattr(ssl, "VERIFY_X509_STRICT", 0)
    if sys.platform != "win32" or not strict_flag:
        return

    import aiohttp.connector

    verified_ctx = getattr(aiohttp.connector, "_SSL_CONTEXT_VERIFIED", None)
    if verified_ctx is not None:
        verified_ctx.verify_flags &= ~strict_flag

    orig_create = ssl.create_default_context

    def _create_default_context(*args: Any, **kwargs: Any) -> ssl.SSLContext:
        ctx = orig_create(*args, **kwargs)
        ctx.verify_flags &= ~strict_flag
        return ctx

    ssl.create_default_context = _create_default_context  # type: ignore[assignment]


async def _main() -> int:
    configure_windows_ssl_compat()
    repo_root = Path(__file__).resolve().parents[1]
    load_dotenv(repo_root / ".env")

    api_key = os.getenv("HINDSIGHT_API_KEY", "").strip()
    base_url = os.getenv("HINDSIGHT_BASE_URL", "https://api.hindsight.vectorize.io").strip()
    bank_prefix = os.getenv("HINDSIGHT_BANK_PREFIX", "disputeiq").strip()

    if not api_key or api_key.startswith("your_"):
        print(
            "HINDSIGHT_API_KEY is not configured.\n"
            "1. Sign up at https://ui.hindsight.vectorize.io\n"
            "2. Open Billing and redeem promo code MEMHACK1218 for $50 credits\n"
            "3. Create an API key and set HINDSIGHT_API_KEY in .env (copied from .env.example)",
            file=sys.stderr,
        )
        return 1

    client = Hindsight(base_url=base_url, api_key=api_key)
    try:
        summary = await run_hindsight_proof(client, bank_prefix=bank_prefix)
    finally:
        await client.aclose()

    print(f"Hindsight proof bank:      {summary.bank_id} (cleaned up)")
    print(f"Retained cases:            {summary.retained_count}")
    print(f"Recalled memories (match): {summary.recalled_count}")
    print(f"Recalled (other tag):      {summary.isolated_other_tag_count}")
    print(f"Reflect summary:\n{summary.reflection_text}")

    if summary.recalled_count < 1:
        print("ERROR: Expected at least 1 recalled memory.", file=sys.stderr)
        return 1
    if summary.isolated_other_tag_count != 0:
        print("ERROR: Tag isolation failed; unexpected cross-tag recall.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_main()))
