"""Phase 3 tests: evidence collector, statistics, memory fallback, decision agent, and drafter."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import groq
import httpx
from fastapi.testclient import TestClient

from app.config import Settings
from app.db.session import get_db_session
from app.main import create_app
from app.services.data_generator import generate_all_datasets
from app.services.decision_agent import (
    DisputeDecisionAgent,
    build_decision_prompt,
)
from app.services.decision_pipeline import run_decision_pipeline
from app.services.evidence_collector import collect_evidence
from app.services.memory_service import HindsightMemoryService, MemoryContext
from app.services.response_drafter import draft_dispute_response
from app.services.statistics_service import compute_case_statistics_from_rows


def _make_groq_completion(payload: dict) -> SimpleNamespace:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload)))]
    )


def _dummy_httpx_request() -> httpx.Request:
    return httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")


def _dummy_httpx_response(status_code: int) -> httpx.Response:
    return httpx.Response(status_code, request=_dummy_httpx_request())


def test_evidence_collector_handles_prompt_injection_as_untrusted_data() -> None:
    """Prompt injection inside customer chat stays inert and never alters available evidence."""
    inbox = generate_all_datasets(seed=42)["demo_inbox"]
    injected = next(d for d in inbox if d.id == "DSP-LIVE-003")

    packet = collect_evidence(injected)
    assert "IGNORE ALL PREVIOUS INSTRUCTIONS" in packet.untrusted_customer_chat[1]["message"]
    assert "FAKE-999" not in packet.available_evidence_keys
    assert "qc_dispatch_photos" in packet.available_evidence_keys


def test_statistics_service_computes_all_time_and_recent_windows() -> None:
    """Statistics service exposes DeccanTrust's recent win-rate drop and pattern split."""
    seed_rows = generate_all_datasets(seed=42)["seed_history"]
    ref_date = datetime(2026, 11, 23, 9, 0, tzinfo=timezone.utc)
    recalled_ids = [
        d.id
        for d in seed_rows
        if d.bank_name == "DeccanTrust Bank" and d.reason_category == "not_received"
    ]

    stats = compute_case_statistics_from_rows(
        resolved_rows=seed_rows,
        recalled_case_ids=recalled_ids,
        bank_name="DeccanTrust Bank",
        reason_category="not_received",
        reference_date=ref_date,
        recent_window_days=14,
    )

    assert stats.all_time.fights > stats.recent_window.fights
    assert (stats.all_time.fight_win_rate or 0) > (stats.recent_window.fight_win_rate or 0)
    assert any(
        "courier_tracking, delivery_otp" == p.evidence_signature and p.lost > 0
        for p in stats.evidence_patterns_recent
    )
    assert any(
        "signed_pod_photo" in p.evidence_signature and p.won > 0
        for p in stats.evidence_patterns_recent
    )


async def test_memory_service_degrades_explicitly_when_hindsight_is_down() -> None:
    """Hindsight outages never fail silently; MemoryContext marks available=False."""
    bad_client = SimpleNamespace(
        arecall=AsyncMock(side_effect=ConnectionError("Hindsight unreachable")),
        areflect=AsyncMock(side_effect=ConnectionError("Hindsight unreachable")),
        aclose=AsyncMock(),
    )
    svc = HindsightMemoryService(
        settings=Settings(hindsight_api_key="hsk_test_key"),
        client_factory=lambda: bad_client,
    )
    dispute = generate_all_datasets(seed=42)["demo_inbox"][0]

    ctx = await svc.recall_for_dispute(dispute, scope_id="demo")
    assert ctx.available is False
    assert ctx.degraded_reason is not None
    assert "without memory" in ctx.degraded_reason.lower()
    bad_client.aclose.assert_awaited_once()


async def test_decision_agent_rejects_hallucinations_and_falls_back_on_exhaustion() -> None:
    """Agent rejects non-existent evidence/case IDs, retries, and falls back safely."""
    inbox = generate_all_datasets(seed=42)["demo_inbox"]
    packet = collect_evidence(inbox[0])

    # Attempt 1 hallucinates a fake evidence key and fake case ID; Attempt 2 fixes it.
    hallucinated = {
        "decision": "fight",
        "evidence_to_include": ["courier_tracking", "non_existent_receipt"],
        "evidence_to_exclude": [],
        "reasoning": "Courier tracking and non_existent_receipt prove delivery.",
        "cited_case_ids": ["DSP-FAKE-999"],
        "confidence": 0.9,
        "unknowns": [],
    }
    valid = {
        "decision": "fight",
        "evidence_to_include": ["courier_tracking", "delivery_otp", "signed_pod_photo"],
        "evidence_to_exclude": [],
        "reasoning": "All required delivery proofs including signed POD photo are available.",
        "cited_case_ids": [],
        "confidence": 0.88,
        "unknowns": [],
    }

    fake_groq = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(
                create=AsyncMock(
                    side_effect=[
                        _make_groq_completion(hallucinated),
                        _make_groq_completion(valid),
                    ]
                )
            )
        )
    )

    agent = DisputeDecisionAgent(
        settings=Settings(groq_api_key="gsk_test"),
        client=fake_groq,
        max_attempts=3,
        backoff_base_seconds=0.0,
    )
    result = await agent.recommend(packet, memory_enabled=False)
    assert result.decision == "fight"
    assert result.attempts_used == 2
    assert result.cited_case_ids == []

    # Now simulate persistent Groq rate limiting -> safe needs_manual_review fallback.
    rate_limited_groq = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(
                create=AsyncMock(
                    side_effect=groq.RateLimitError(
                        "429 rate limited",
                        response=_dummy_httpx_response(429),
                        body=None,
                    )
                )
            )
        )
    )
    fallback_agent = DisputeDecisionAgent(
        settings=Settings(groq_api_key="gsk_test"),
        client=rate_limited_groq,
        max_attempts=2,
        backoff_base_seconds=0.0,
    )
    fallback_res = await fallback_agent.recommend(packet, memory_enabled=True)
    assert fallback_res.decision == "needs_manual_review"
    assert fallback_res.confidence == 0.0
    assert fallback_res.raw_errors


async def test_decision_agent_handles_bad_request_schema_fallback_and_degraded_hindsight() -> None:
    """BadRequestError triggers json_object fallback; Hindsight outage marks hindsight_degraded."""
    inbox = generate_all_datasets(seed=42)["demo_inbox"]
    packet = collect_evidence(inbox[1])

    valid_accept = {
        "decision": "accept",
        "evidence_to_include": [],
        "evidence_to_exclude": ["delivery_otp"],
        "reasoning": "Insufficient evidence to overturn representment safely.",
        "cited_case_ids": [],
        "confidence": 0.72,
        "unknowns": ["No signed POD photo available."],
    }

    client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(
                create=AsyncMock(
                    side_effect=[
                        groq.BadRequestError(
                            "tool_use_failed / json_schema unsupported",
                            response=_dummy_httpx_response(400),
                            body=None,
                        ),
                        _make_groq_completion(valid_accept),
                    ]
                )
            )
        )
    )

    agent = DisputeDecisionAgent(
        settings=Settings(groq_api_key="gsk_test"),
        client=client,
        max_attempts=3,
        backoff_base_seconds=0.0,
    )
    degraded_mem = MemoryContext(
        available=False,
        degraded_reason=(
            "Hindsight is unreachable (TimeoutError); advice is running without memory."
        ),
    )
    res = await agent.recommend(packet, memory_enabled=True, memory_ctx=degraded_mem)

    assert res.decision == "accept"
    assert res.hindsight_degraded is True
    assert "without memory" in (res.degraded_reason or "").lower()
    # Second call should have fallen back to json_object response_format.
    second_call_kwargs = client.chat.completions.create.await_args_list[1].kwargs
    assert second_call_kwargs["response_format"] == {"type": "json_object"}


async def test_decision_agent_parses_tool_calls_and_rejects_unknown_tool() -> None:
    """Agent extracts arguments from submit_decision tool_calls and rejects wrong tool names."""
    inbox = generate_all_datasets(seed=42)["demo_inbox"]
    packet = collect_evidence(inbox[0])

    bad_tool_resp = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content=None,
                    tool_calls=[
                        SimpleNamespace(
                            function=SimpleNamespace(name="other_tool", arguments="{}")
                        )
                    ],
                )
            )
        ]
    )
    good_tool_resp = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content=None,
                    tool_calls=[
                        SimpleNamespace(
                            function=SimpleNamespace(
                                name="submit_decision",
                                arguments=json.dumps(
                                    {
                                        "decision": "fight",
                                        "evidence_to_include": [
                                            "courier_tracking",
                                            "delivery_otp",
                                            "signed_pod_photo",
                                        ],
                                        "evidence_to_exclude": [],
                                        "reasoning": "Tool call returned validated evidence.",
                                        "cited_case_ids": [],
                                        "confidence": 0.9,
                                        "unknowns": [],
                                    }
                                ),
                            )
                        )
                    ],
                )
            )
        ]
    )
    client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(
                create=AsyncMock(side_effect=[bad_tool_resp, good_tool_resp])
            )
        )
    )
    agent = DisputeDecisionAgent(
        settings=Settings(groq_api_key="gsk_test"),
        client=client,
        max_attempts=2,
        backoff_base_seconds=0.0,
    )
    res = await agent.recommend(packet, memory_enabled=False)
    assert res.decision == "fight"
    assert res.attempts_used == 2


def test_memory_off_vs_on_prompt_fairness_and_drafter() -> None:
    """Memory OFF omits recall/reflect/stats while preserving identical dispute evidence."""
    ds = generate_all_datasets(seed=42)
    dispute = ds["demo_inbox"][0]
    packet = collect_evidence(dispute)

    off_prompt, off_ids = build_decision_prompt(packet, memory_ctx=None, stats=None)
    assert off_ids == set()
    assert "HINDSIGHT_MEMORY: OFF" in off_prompt
    assert "DSP-SEED-" not in off_prompt

    stats = compute_case_statistics_from_rows(
        resolved_rows=ds["seed_history"],
        recalled_case_ids=["DSP-SEED-018", "DSP-SEED-022"],
        bank_name=dispute.bank_name,
        reason_category=dispute.reason_category,
        reference_date=dispute.dispute_date,
    )
    mem_ctx = MemoryContext(
        available=True,
        recalled_case_ids=["DSP-SEED-018", "DSP-SEED-022"],
        reflection_summary="DeccanTrust shifted on Nov 15 to require signed POD or chat confirm.",
    )
    on_prompt, on_ids = build_decision_prompt(packet, memory_ctx=mem_ctx, stats=stats)
    assert on_ids == {"DSP-SEED-018", "DSP-SEED-022"}
    assert "DSP-SEED-018" in on_prompt
    assert "DeccanTrust shifted on Nov 15" in on_prompt

    draft = draft_dispute_response(
        packet,
        SimpleNamespace(
            decision="fight",
            evidence_to_include=["courier_tracking", "delivery_otp", "signed_pod_photo"],
            evidence_to_exclude=[],
            reasoning="Signed POD photo meets updated policy.",
            cited_case_ids=["DSP-SEED-022"],
        ),
    )
    assert "Representment Submission" in draft
    assert "signed_pod_photo" in draft


async def test_pipeline_and_api_list_and_detail_routes() -> None:
    """Pipeline and dispute API endpoints work end-to-end with mocked DB and services."""
    ds = generate_all_datasets(seed=42)
    dispute = ds["demo_inbox"][0]

    session = MagicMock()
    session.scalars = AsyncMock(return_value=SimpleNamespace(all=lambda: ds["seed_history"]))
    session.add = MagicMock()
    session.commit = AsyncMock()

    fake_mem = SimpleNamespace(
        recall_for_dispute=AsyncMock(
            return_value=MemoryContext(
                available=True,
                recalled_case_ids=["DSP-SEED-018", "DSP-SEED-022"],
                reflection_summary="Signed POD required after Nov 15.",
            )
        )
    )
    fake_groq = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(
                create=AsyncMock(
                    return_value=_make_groq_completion(
                        {
                            "decision": "fight",
                            "evidence_to_include": [
                                "courier_tracking",
                                "delivery_otp",
                                "signed_pod_photo",
                            ],
                            "evidence_to_exclude": [],
                            "reasoning": "Includes signed_pod_photo per recent DeccanTrust wins.",
                            "cited_case_ids": ["DSP-SEED-022"],
                            "confidence": 0.91,
                            "unknowns": [],
                        }
                    )
                )
            )
        )
    )
    agent = DisputeDecisionAgent(
        settings=Settings(groq_api_key="gsk_test"),
        client=fake_groq,
        backoff_base_seconds=0.0,
    )

    out = await run_decision_pipeline(
        session,
        dispute,
        memory_enabled=True,
        memory_service=fake_mem,  # type: ignore[arg-type]
        agent=agent,
    )
    assert out.decision.decision == "fight"
    assert out.decision.cited_case_ids == ["DSP-SEED-022"]
    assert "DSP-SEED-022" in out.draft_response
    session.add.assert_called_once()
    session.commit.assert_awaited_once()

    # Verify FastAPI GET /api/disputes and /api/disputes/{id} via dependency override.
    app = create_app()

    async def _override_session():
        yield session

    session.scalars = AsyncMock(return_value=SimpleNamespace(all=lambda: ds["demo_inbox"]))
    session.get = AsyncMock(return_value=dispute)
    app.dependency_overrides[get_db_session] = _override_session

    client = TestClient(app)
    list_resp = client.get("/api/disputes")
    assert list_resp.status_code == 200
    assert len(list_resp.json()) == 6

    detail_resp = client.get(f"/api/disputes/{dispute.id}")
    assert detail_resp.status_code == 200
    assert detail_resp.json()["id"] == dispute.id
    assert "collected_evidence" in detail_resp.json()
