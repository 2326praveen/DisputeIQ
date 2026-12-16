"""Hindsight memory service — the ONLY module in DisputeIQ that talks to Hindsight."""

from __future__ import annotations

import asyncio
import logging
import re
import ssl
import sys
from dataclasses import dataclass, field
from datetime import timezone
from typing import Any

from hindsight_client import Hindsight

from app.config import Settings, get_settings
from app.db.models import Dispute

logger = logging.getLogger(__name__)

_CASE_ID_RE = re.compile(r"\b(DSP-(?:SEED|LIVE|EVAL)-\d+)\b")
_TERMINAL_SUCCESS = {"completed", "succeeded", "done"}
_TERMINAL_FAILURE = {"failed", "cancelled", "error"}
_SSL_PATCHED = False


def _ensure_windows_ssl_compat() -> None:
    """Clear Python 3.13+ VERIFY_X509_STRICT on Windows while keeping OS-store TLS verification."""
    global _SSL_PATCHED
    if _SSL_PATCHED or sys.platform != "win32":
        return
    strict_flag = getattr(ssl, "VERIFY_X509_STRICT", 0)
    if not strict_flag:
        _SSL_PATCHED = True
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
    _SSL_PATCHED = True


@dataclass(frozen=True)
class RecalledMemoryItem:
    """Single memory snippet recalled from Hindsight."""

    case_id: str | None
    text: str
    memory_type: str | None = None
    occurred_at: str | None = None


@dataclass(frozen=True)
class MemoryContext:
    """Result of Hindsight recall + reflect, with explicit degraded status when unreachable."""

    available: bool
    degraded_reason: str | None = None
    recalled_cases: list[RecalledMemoryItem] = field(default_factory=list)
    recalled_case_ids: list[str] = field(default_factory=list)
    reflection_summary: str | None = None


@dataclass(frozen=True)
class RetainOutcome:
    """Outcome of retaining a resolved dispute into Hindsight."""

    retained: bool
    document_id: str | None = None
    error: str | None = None


def build_bank_id(scope_id: str, prefix: str = "disputeiq") -> str:
    """Build a Hindsight bank ID isolating sellers, demo sessions, and eval runs."""
    safe = re.sub(r"[^a-zA-Z0-9_-]+", "-", scope_id).strip("-")
    return f"{prefix}-{safe}"


def build_scope_tags(seller_id: str, scope_id: str) -> list[str]:
    """Build strict isolation tags for Hindsight retain/recall/reflect."""
    return [f"seller:{seller_id}", f"scope:{scope_id}"]


def format_case_memory_text(dispute: Dispute) -> str:
    """Format a resolved dispute into a structured, timestamped memory text for Hindsight."""
    submitted = ", ".join(dispute.evidence_submitted or []) or "none"
    missing = ", ".join(dispute.evidence_missing or []) or "none"
    dt = dispute.dispute_date
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    date_str = dt.astimezone(timezone.utc).date().isoformat()
    outcome = (dispute.outcome or "unknown").upper()
    note = dispute.seller_note or "No additional seller note."
    comment = dispute.bank_comment or "No bank comment recorded."

    return (
        f"Resolved chargeback {dispute.id} on {date_str}: "
        f"bank={dispute.bank_name}, reason_category={dispute.reason_category} "
        f"(code {dispute.reason_code}), amount_band={dispute.amount_band} "
        f"(INR {dispute.amount_inr}). "
        f"Evidence sent: [{submitted}]. Evidence missing: [{missing}]. "
        f"Outcome: {outcome}. Bank comment: {comment} Seller note: {note}"
    )


def _extract_case_id(result: Any) -> str | None:
    metadata = getattr(result, "metadata", None) or {}
    if isinstance(metadata, dict):
        cid = metadata.get("case_id")
        if isinstance(cid, str) and cid:
            return cid
    text = getattr(result, "text", "") or ""
    match = _CASE_ID_RE.search(text)
    if match:
        return match.group(1)
    return None


def _extract_operation_ids(retain_response: Any) -> list[str]:
    op_ids: list[str] = []
    single_id = getattr(retain_response, "operation_id", None)
    if single_id:
        op_ids.append(single_id)
    many_ids = getattr(retain_response, "operation_ids", None) or []
    for item in many_ids:
        if item and item not in op_ids:
            op_ids.append(item)
    return op_ids


class HindsightMemoryService:
    """Wrapper around hindsight-client enforcing async readiness, isolation, and safe fallback."""

    def __init__(
        self,
        settings: Settings | None = None,
        client_factory: Any = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._client_factory = client_factory
        self._ensured_banks: set[str] = set()

    def is_configured(self) -> bool:
        """Return True if a non-placeholder Hindsight API key is present."""
        key = (self._settings.hindsight_api_key or "").strip()
        return bool(key and not key.startswith("your_"))

    def _create_client(self) -> Hindsight:
        if self._client_factory is not None:
            return self._client_factory()
        _ensure_windows_ssl_compat()
        return Hindsight(
            base_url=self._settings.hindsight_base_url,
            api_key=self._settings.hindsight_api_key,
            timeout=30.0,
        )

    async def _ensure_bank(self, client: Hindsight, bank_id: str) -> None:
        if bank_id in self._ensured_banks:
            return
        await client.acreate_bank(
            bank_id=bank_id,
            name=f"DisputeIQ {bank_id}",
            mission=(
                "Track chargeback outcomes by issuing bank, reason category, evidence submitted, "
                "missing evidence, and bank policy shifts over time."
            ),
        )
        self._ensured_banks.add(bank_id)

    async def _wait_for_operations(
        self,
        client: Hindsight,
        bank_id: str,
        operation_ids: list[str],
        poll_interval_seconds: float = 0.75,
        timeout_seconds: float = 45.0,
    ) -> None:
        if not operation_ids:
            return
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout_seconds
        for op_id in operation_ids:
            while True:
                resp = await client.operations.get_operation_status(
                    bank_id=bank_id,
                    operation_id=op_id,
                )
                status = (resp.status or "").lower()
                if status in _TERMINAL_SUCCESS:
                    break
                if status in _TERMINAL_FAILURE:
                    raise RuntimeError(
                        f"Hindsight operation {op_id} failed ({status}): {resp.error_message}"
                    )
                if loop.time() >= deadline:
                    raise TimeoutError(
                        f"Timed out waiting for Hindsight operation {op_id} (status={status})"
                    )
                await asyncio.sleep(poll_interval_seconds)

    async def retain_resolved_case(
        self,
        dispute: Dispute,
        *,
        scope_id: str = "demo",
        wait_until_ready: bool = True,
    ) -> RetainOutcome:
        """Retain a single resolved dispute in Hindsight and wait until searchable."""
        if not self.is_configured():
            return RetainOutcome(
                retained=False,
                error="HINDSIGHT_API_KEY is not configured.",
            )

        bank_id = build_bank_id(scope_id, prefix=self._settings.hindsight_bank_prefix)
        tags = build_scope_tags(dispute.seller_id, scope_id)
        document_id = f"{scope_id}:{dispute.id}"
        dt = dispute.dispute_date
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)

        client = self._create_client()
        try:
            await self._ensure_bank(client, bank_id)
            resp = await client.aretain(
                bank_id=bank_id,
                document_id=document_id,
                content=format_case_memory_text(dispute),
                timestamp=dt.astimezone(timezone.utc).isoformat(),
                context="chargeback_outcome",
                metadata={
                    "case_id": dispute.id,
                    "bank_name": dispute.bank_name,
                    "reason_category": dispute.reason_category,
                    "amount_band": dispute.amount_band,
                    "outcome": dispute.outcome or "unknown",
                },
                tags=tags,
                retain_async=False,
            )
            if wait_until_ready:
                await self._wait_for_operations(
                    client,
                    bank_id,
                    _extract_operation_ids(resp),
                )
            return RetainOutcome(retained=True, document_id=document_id)
        except Exception as exc:
            logger.warning("Hindsight retain failed for %s: %s", dispute.id, exc)
            return RetainOutcome(
                retained=False,
                document_id=None,
                error=f"{type(exc).__name__}: {exc}",
            )
        finally:
            await client.aclose()

    async def retain_batch_cases(
        self,
        disputes: list[Dispute],
        *,
        scope_id: str = "demo",
    ) -> int:
        """Seed multiple resolved disputes sequentially/cleanly and wait for readiness."""
        retained = 0
        for dispute in disputes:
            if dispute.outcome is None:
                continue
            res = await self.retain_resolved_case(dispute, scope_id=scope_id, wait_until_ready=True)
            if res.retained:
                retained += 1
        return retained

    async def recall_for_dispute(
        self,
        dispute: Dispute,
        *,
        scope_id: str = "demo",
    ) -> MemoryContext:
        """Recall similar past cases and reflect on bank-level patterns for this dispute."""
        if not self.is_configured():
            return MemoryContext(
                available=False,
                degraded_reason=(
                    "Hindsight API key not configured; advice is running without memory."
                ),
            )

        bank_id = build_bank_id(scope_id, prefix=self._settings.hindsight_bank_prefix)
        tags = build_scope_tags(dispute.seller_id, scope_id)
        evidence_list = ", ".join(dispute.available_evidence_keys or []) or "none"

        recall_query = (
            f"Resolved {dispute.reason_category} chargebacks at {dispute.bank_name} "
            f"(amount band {dispute.amount_band}). Available evidence: {evidence_list}. "
            f"Which evidence won or lost recently?"
        )
        reflect_query = (
            f"Across past {dispute.reason_category} chargebacks at {dispute.bank_name}, "
            f"what evidence wins, what loses, and did {dispute.bank_name}'s requirements "
            f"change over time?"
        )

        client = self._create_client()
        try:
            recall_resp, reflect_resp = await asyncio.gather(
                client.arecall(
                    bank_id=bank_id,
                    query=recall_query,
                    tags=tags,
                    tags_match="all_strict",
                    max_tokens=2048,
                ),
                client.areflect(
                    bank_id=bank_id,
                    query=reflect_query,
                    tags=tags,
                    tags_match="all_strict",
                    budget="low",
                ),
            )

            items: list[RecalledMemoryItem] = []
            seen_ids: list[str] = []
            for raw in getattr(recall_resp, "results", []) or []:
                cid = _extract_case_id(raw)
                occurred = getattr(raw, "occurred_start", None)
                items.append(
                    RecalledMemoryItem(
                        case_id=cid,
                        text=getattr(raw, "text", "") or "",
                        memory_type=getattr(raw, "type", None),
                        occurred_at=str(occurred) if occurred else None,
                    )
                )
                if cid and cid not in seen_ids:
                    seen_ids.append(cid)

            reflection_text = (getattr(reflect_resp, "text", None) or "").strip() or None
            return MemoryContext(
                available=True,
                recalled_cases=items,
                recalled_case_ids=seen_ids,
                reflection_summary=reflection_text,
            )
        except Exception as exc:
            logger.warning("Hindsight recall/reflect failed for %s: %s", dispute.id, exc)
            return MemoryContext(
                available=False,
                degraded_reason=(
                    f"Hindsight is unreachable ({type(exc).__name__}); "
                    f"advice is running without memory."
                ),
            )
        finally:
            await client.aclose()

    async def delete_scope_bank(self, *, scope_id: str) -> bool:
        """Delete an isolated Hindsight bank (used for demo reset or eval cleanup)."""
        if not self.is_configured():
            return False
        bank_id = build_bank_id(scope_id, prefix=self._settings.hindsight_bank_prefix)
        client = self._create_client()
        try:
            await client.adelete_bank(bank_id=bank_id)
            self._ensured_banks.discard(bank_id)
            return True
        except Exception as exc:
            logger.warning("Failed to delete Hindsight bank %s: %s", bank_id, exc)
            return False
        finally:
            await client.aclose()
