"""Phase 4 tests: end-to-end outcome loop, idempotency, rule-shift detection, and access gate."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from fastapi.testclient import TestClient

from app.api.security import rate_limiter
from app.config import Settings, get_settings
from app.db.session import get_db_session
from app.main import create_app
from app.services.change_detector import compute_learning_milestones, detect_rule_shifts_from_rows
from app.services.data_generator import generate_all_datasets
from app.services.decision_agent import DisputeDecisionAgent
from app.services.decision_pipeline import run_decision_pipeline
from app.services.memory_service import HindsightMemoryService, MemoryContext
from app.services.outcome_service import approve_and_record_outcome


def _make_fake_session(seed_rows: list) -> MagicMock:
    session = MagicMock()
    session.scalars = AsyncMock(return_value=SimpleNamespace(all=lambda: seed_rows))
    session.execute = AsyncMock()
    session.add = MagicMock()
    session.commit = AsyncMock()
    return session


async def test_end_to_end_new_dispute_to_retained_outcome_and_idempotency() -> None:
    """E2E: new dispute -> decision -> human approval -> DB update -> Hindsight retain (once)."""
    ds = generate_all_datasets(seed=42)
    seed_rows = ds["seed_history"]
    dispute = ds["demo_inbox"][0]  # DSP-LIVE-001 (DeccanTrust Bank, has signed_pod_photo)
    session = _make_fake_session(seed_rows)

    fake_hindsight_client = SimpleNamespace(
        acreate_bank=AsyncMock(),
        aretain=AsyncMock(
            return_value=SimpleNamespace(success=True, operation_id=None, operation_ids=[])
        ),
        arecall=AsyncMock(
            return_value=SimpleNamespace(
                results=[
                    SimpleNamespace(
                        metadata={"case_id": "DSP-SEED-022"},
                        text="Resolved DSP-SEED-022 won with signed_pod_photo",
                        type="world",
                        occurred_start="2026-11-20",
                    )
                ]
            )
        ),
        areflect=AsyncMock(
            return_value=SimpleNamespace(
                text="DeccanTrust Bank began requiring signed_pod_photo on Nov 15."
            )
        ),
        aclose=AsyncMock(),
    )
    mem_svc = HindsightMemoryService(
        settings=Settings(hindsight_api_key="hsk_test_key"),
        client_factory=lambda: fake_hindsight_client,
    )

    fake_groq = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(
                create=AsyncMock(
                    return_value=SimpleNamespace(
                        choices=[
                            SimpleNamespace(
                                message=SimpleNamespace(
                                    content=json.dumps(
                                        {
                                            "decision": "fight",
                                            "evidence_to_include": [
                                                "courier_tracking",
                                                "delivery_otp",
                                                "signed_pod_photo",
                                            ],
                                            "evidence_to_exclude": [],
                                            "reasoning": (
                                                "DSP-SEED-022 won after Nov 15 by adding "
                                                "signed_pod_photo."
                                            ),
                                            "cited_case_ids": ["DSP-SEED-022"],
                                            "confidence": 0.93,
                                            "unknowns": [],
                                        }
                                    )
                                )
                            )
                        ]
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

    # Step 1-5: Recommendation with Memory ON
    pipeline_out = await run_decision_pipeline(
        session,
        dispute,
        memory_enabled=True,
        scope_id="demo",
        memory_service=mem_svc,
        agent=agent,
    )
    assert pipeline_out.decision.decision == "fight"
    assert "signed_pod_photo" in pipeline_out.decision.evidence_to_include

    # Step 6-7: Human edits draft and approves -> simulates bank outcome -> retains in Hindsight
    edited_draft = pipeline_out.draft_response + "\nReviewed by merchant."
    approval = await approve_and_record_outcome(
        session,
        dispute,
        approved_action="fight",
        evidence_submitted=pipeline_out.decision.evidence_to_include,
        edited_draft=edited_draft,
        seller_note="Included signed POD per DeccanTrust update.",
        scope_id="demo",
        memory_service=mem_svc,
        noise_rate=0.0,
    )
    assert approval.already_recorded is False
    assert approval.outcome == "won"
    assert approval.net_recovered_inr == dispute.amount_inr
    assert approval.memory_retained is True
    assert approval.hindsight_document_id == f"demo:{dispute.id}"
    assert dispute.status == "resolved"
    assert dispute.draft_response == edited_draft
    fake_hindsight_client.aretain.assert_awaited_once()

    retain_kwargs = fake_hindsight_client.aretain.await_args.kwargs
    assert retain_kwargs["document_id"] == f"demo:{dispute.id}"
    assert "timestamp" in retain_kwargs
    assert "seller:seller-demo-in" in retain_kwargs["tags"]
    assert "DeccanTrust Bank" in retain_kwargs["content"]
    assert "signed_pod_photo" in retain_kwargs["content"]
    assert "Included signed POD per DeccanTrust update." in retain_kwargs["content"]

    # Recording the same outcome twice MUST NOT create duplicate memories.
    duplicate = await approve_and_record_outcome(
        session,
        dispute,
        approved_action="fight",
        evidence_submitted=pipeline_out.decision.evidence_to_include,
        scope_id="demo",
        memory_service=mem_svc,
        noise_rate=0.0,
    )
    assert duplicate.already_recorded is True
    assert duplicate.memory_retained is False
    fake_hindsight_client.aretain.assert_awaited_once()


def test_change_detector_finds_deccantrust_policy_shift() -> None:
    """Change detector identifies DeccanTrust's Nov 15 drop and winning evidence change."""
    seed_rows = generate_all_datasets(seed=42)["seed_history"]
    shifts = detect_rule_shifts_from_rows(seed_rows)

    deccan = [
        s
        for s in shifts
        if s.bank_name == "DeccanTrust Bank" and s.reason_category == "not_received"
    ]
    assert len(deccan) == 1
    shift = deccan[0]
    assert shift.previous_win_rate == 1.0
    assert shift.recent_win_rate < 0.5
    assert "policy update" in shift.cause_summary.lower()
    assert "signed_pod_photo" in shift.evidence_change

    milestones = compute_learning_milestones(seed_rows)
    assert [m["interaction"] for m in milestones] == [1, 5, 20]
    assert milestones[0]["banks_seen"] == 1
    assert milestones[1]["banks_seen"] == 3
    assert milestones[2]["shifts_detected"] >= 1


def test_access_code_and_rate_limit_protect_live_routes(monkeypatch) -> None:
    """Credit-consuming routes reject missing/bad access code and enforce rate limit."""
    get_settings.cache_clear()
    rate_limiter.reset()
    monkeypatch.setenv("DEMO_ACCESS_CODE", "secret-demo-code")
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "2")

    ds = generate_all_datasets(seed=42)
    dispute = ds["demo_inbox"][0]
    session = _make_fake_session(ds["seed_history"])
    session.get = AsyncMock(return_value=dispute)

    app = create_app()

    async def _override_session():
        yield session

    app.dependency_overrides[get_db_session] = _override_session
    client = TestClient(app)

    # Timeline GET is open and returns banks + rule shifts.
    tl = client.get("/api/timeline")
    assert tl.status_code == 200
    assert "DeccanTrust Bank" in tl.json()["banks"]
    assert len(tl.json()["rule_shifts"]) >= 1

    # Missing access code -> 401
    r_missing = client.post(
        f"/api/disputes/{dispute.id}/recommend",
        json={"memory_enabled": False},
    )
    assert r_missing.status_code == 401

    # Wrong access code -> 401
    r_wrong = client.post(
        f"/api/disputes/{dispute.id}/recommend",
        headers={"X-Access-Code": "wrong"},
        json={"memory_enabled": False},
    )
    assert r_wrong.status_code == 401

    # Valid access code passes up to RATE_LIMIT_PER_MINUTE=2, then 3rd returns 429.
    monkeypatch.setattr(
        "app.services.memory_service.HindsightMemoryService.recall_for_dispute",
        AsyncMock(return_value=MemoryContext(available=False, degraded_reason="mocked")),
    )
    for _ in range(2):
        ok_resp = client.post(
            f"/api/disputes/{dispute.id}/recommend",
            headers={"X-Access-Code": "secret-demo-code"},
            json={"memory_enabled": False},
        )
        assert ok_resp.status_code == 200

    limited = client.post(
        f"/api/disputes/{dispute.id}/recommend",
        headers={"X-Access-Code": "secret-demo-code"},
        json={"memory_enabled": False},
    )
    assert limited.status_code == 429
    assert "Retry-After" in limited.headers
    get_settings.cache_clear()
    rate_limiter.reset()
