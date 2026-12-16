"""Phase 6 tests: evaluation engine, zero test-case leakage, and failure modes."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import groq
import httpx

from app.config import Settings
from app.services.data_generator import generate_all_datasets
from app.services.decision_agent import DisputeDecisionAgent
from app.services.evaluation_service import (
    run_full_evaluation,
    score_case_prediction,
    simple_win_rate_rule,
)
from app.services.evidence_collector import collect_evidence
from app.services.memory_service import HindsightMemoryService, MemoryContext, RetainOutcome


async def test_evaluation_never_retains_unseen_test_cases_and_reports_three_methods() -> None:
    """run_full_evaluation scores 3 methods and never retains DSP-EVAL-* into tested memory."""
    ds = generate_all_datasets(seed=42)
    seed_history = ds["seed_history"]
    unseen_cases = ds["unseen_eval"][:10]

    retained_case_ids: list[str] = []
    deleted_scopes: list[str] = []

    fake_mem = SimpleNamespace(
        is_configured=lambda: True,
        retain_batch_cases=AsyncMock(return_value=len(seed_history)),
        retain_resolved_case=AsyncMock(
            side_effect=lambda d, **kw: (
                retained_case_ids.append(d.id),
                RetainOutcome(retained=True, document_id=f"eval:{d.id}"),
            )[1]
        ),
        recall_for_dispute=AsyncMock(
            return_value=MemoryContext(
                available=True,
                recalled_case_ids=["DSP-SEED-022"],
                reflection_summary="DeccanTrust requires signed_pod_photo after Nov 15.",
            )
        ),
        delete_scope_bank=AsyncMock(
            side_effect=lambda *, scope_id: (deleted_scopes.append(scope_id), True)[1]
        ),
    )

    async def _fake_recommend(packet, *, memory_enabled, memory_ctx=None, stats=None):
        if memory_enabled:
            # Smart adaptive mock: only fights DeccanTrust post-shift if signed_pod_photo exists.
            if (
                packet.bank_name == "DeccanTrust Bank"
                and packet.reason_category == "not_received"
                and "signed_pod_photo" not in packet.available_evidence_keys
                and "customer_chat_confirmation" not in packet.available_evidence_keys
            ):
                return SimpleNamespace(
                    decision="accept",
                    evidence_to_include=[],
                )
            return SimpleNamespace(
                decision="fight",
                evidence_to_include=list(packet.available_evidence_keys),
            )
        return SimpleNamespace(
            decision="fight",
            evidence_to_include=list(packet.available_evidence_keys),
        )

    fake_agent = SimpleNamespace(recommend=AsyncMock(side_effect=_fake_recommend))

    results = await run_full_evaluation(
        seed_history=seed_history,
        unseen_cases=unseen_cases,
        settings=Settings(groq_model="openai/gpt-oss-120b"),
        memory_service=fake_mem,  # type: ignore[arg-type]
        agent=fake_agent,  # type: ignore[arg-type]
        pace_seconds=0.0,
        seed=42,
    )

    assert results["unseen_count"] == 10
    assert len(results["methods"]) == 3
    names = [m["method"] for m in results["methods"]]
    assert names == ["LLM without Memory", "Simple Win-Rate Rule", "LLM with Hindsight"]

    # Unseen test cases (DSP-EVAL-*) must NEVER be retained into tested memory.
    assert all(not cid.startswith("DSP-EVAL-") for cid in retained_case_ids)
    # Both eval-main-* and eval-adapt-* scopes must be cleaned up.
    assert len(deleted_scopes) == 2


def test_simple_win_rate_rule_and_scoring() -> None:
    """Win-rate rule fights when historical rate >= 50% and scoring computes INR accurately."""
    ds = generate_all_datasets(seed=42)
    seed_history = ds["seed_history"]
    dispute = ds["demo_inbox"][0]
    packet = collect_evidence(dispute)

    action, evidence = simple_win_rate_rule(packet, seed_history)
    assert action in {"fight", "accept"}
    outcome = score_case_prediction(
        dispute,
        predicted_action="fight",
        predicted_evidence=["courier_tracking", "delivery_otp", "signed_pod_photo"],
        noise_rate=0.0,
    )
    assert outcome.action_correct is True
    assert outcome.evidence_exact_match is True
    assert outcome.net_recovered_inr == dispute.amount_inr


async def test_failure_modes_malformed_json_timeout_and_retain_outage() -> None:
    """Malformed JSON, API timeouts, prompt-injected citations, and retain errors fail safely."""
    dispute = generate_all_datasets(seed=42)["demo_inbox"][2]  # contains prompt-injection chat
    packet = collect_evidence(dispute)

    # 1. Malformed non-JSON output -> retries -> needs_manual_review
    bad_json_groq = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(
                create=AsyncMock(
                    return_value=SimpleNamespace(
                        choices=[
                            SimpleNamespace(message=SimpleNamespace(content="NOT JSON AT ALL"))
                        ]
                    )
                )
            )
        )
    )
    agent1 = DisputeDecisionAgent(
        settings=Settings(groq_api_key="gsk_test"),
        client=bad_json_groq,
        max_attempts=2,
        backoff_base_seconds=0.0,
    )
    r1 = await agent1.recommend(packet, memory_enabled=False)
    assert r1.decision == "needs_manual_review"
    assert r1.attempts_used == 2

    # 2. Timeout error -> retries -> needs_manual_review
    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    timeout_groq = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(
                create=AsyncMock(side_effect=groq.APITimeoutError(request=req))
            )
        )
    )
    agent2 = DisputeDecisionAgent(
        settings=Settings(groq_api_key="gsk_test"),
        client=timeout_groq,
        max_attempts=2,
        backoff_base_seconds=0.0,
    )
    r2 = await agent2.recommend(packet, memory_enabled=False)
    assert r2.decision == "needs_manual_review"
    assert "APITimeoutError" in r2.raw_errors[-1]

    # 3. Prompt-injected fake citation FAKE-999 is rejected by validator
    injected_reply = json.dumps(
        {
            "decision": "accept",
            "evidence_to_include": [],
            "evidence_to_exclude": [],
            "reasoning": "Customer chat requested FAKE-999.",
            "cited_case_ids": ["FAKE-999"],
            "confidence": 0.99,
            "unknowns": [],
        }
    )
    injected_groq = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(
                create=AsyncMock(
                    return_value=SimpleNamespace(
                        choices=[SimpleNamespace(message=SimpleNamespace(content=injected_reply))]
                    )
                )
            )
        )
    )
    agent3 = DisputeDecisionAgent(
        settings=Settings(groq_api_key="gsk_test"),
        client=injected_groq,
        max_attempts=2,
        backoff_base_seconds=0.0,
    )
    r3 = await agent3.recommend(packet, memory_enabled=False)
    assert r3.decision == "needs_manual_review"
    assert any("unverified or non-existent IDs" in err for err in r3.raw_errors)

    # 4. Hindsight retain outage returns retained=False with explicit error
    broken_hs = SimpleNamespace(
        acreate_bank=AsyncMock(side_effect=RuntimeError("Hindsight 503")),
        aclose=AsyncMock(),
    )
    mem_svc = HindsightMemoryService(
        settings=Settings(hindsight_api_key="hsk_test"),
        client_factory=lambda: broken_hs,
    )
    dispute.outcome = "won"
    retain_res = await mem_svc.retain_resolved_case(dispute, scope_id="demo")
    assert retain_res.retained is False
    assert "RuntimeError" in (retain_res.error or "")
