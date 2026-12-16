"""Unit tests for the hidden-rule simulated issuing bank engine."""

from __future__ import annotations

from datetime import datetime, timezone

from app.db.models import Dispute
from app.services.bank_simulator import (
    REPRESENTMENT_FEE_INR,
    compute_oracle_truth,
    simulate_bank_decision,
)


def _make_sample_dispute(
    *,
    dispute_id: str = "TEST-001",
    bank_name: str = "DeccanTrust Bank",
    reason_category: str = "not_received",
    dispute_date: datetime | None = None,
    amount_inr: int = 5000,
    available_keys: list[str] | None = None,
    order_overrides: dict | None = None,
    tracking_overrides: dict | None = None,
) -> Dispute:
    dt = dispute_date or datetime(2026, 10, 10, 12, 0, tzinfo=timezone.utc)
    order_record = {
        "3ds_otp_auth": True,
        "device_fingerprint_match": True,
        "ip_geo_match": True,
        "avs_match": True,
        "prior_undisputed_orders": 2,
        "spec_matched": True,
        "distinct_order_proof": False,
        **(order_overrides or {}),
    }
    tracking_record = {
        "delivery_status": "delivered",
        "delivery_otp_verified": True,
        "signed_pod_photo": False,
        "customer_chat_confirmed": False,
        "qc_dispatch_photos": True,
        "return_policy_accepted": True,
        **(tracking_overrides or {}),
    }
    return Dispute(
        id=dispute_id,
        dataset_split="test",
        seller_id="seller-test",
        order_id="ORD-TEST-1",
        customer_name="Test User",
        customer_email="test@example.in",
        bank_name=bank_name,
        card_network="Visa",
        reason_category=reason_category,
        reason_code="13.1",
        amount_inr=amount_inr,
        amount_band="2k_to_10k",
        dispute_date=dt,
        response_deadline=dt,
        status="open",
        order_record=order_record,
        tracking_record=tracking_record,
        customer_chat=[],
        available_evidence_keys=available_keys
        if available_keys is not None
        else ["courier_tracking", "delivery_otp"],
    )


def test_deccantrust_rule_shifts_after_nov_15() -> None:
    """Tracking + OTP wins before Nov 15, loses after Nov 15 unless POD/chat confirms."""
    pre_shift = _make_sample_dispute(
        dispute_id="DT-PRE",
        dispute_date=datetime(2026, 11, 1, 10, 0, tzinfo=timezone.utc),
        available_keys=["courier_tracking", "delivery_otp"],
    )
    post_shift_no_pod = _make_sample_dispute(
        dispute_id="DT-POST-1",
        dispute_date=datetime(2026, 11, 18, 10, 0, tzinfo=timezone.utc),
        available_keys=["courier_tracking", "delivery_otp"],
    )
    post_shift_with_pod = _make_sample_dispute(
        dispute_id="DT-POST-2",
        dispute_date=datetime(2026, 11, 18, 10, 0, tzinfo=timezone.utc),
        available_keys=["courier_tracking", "delivery_otp", "signed_pod_photo"],
        tracking_overrides={"signed_pod_photo": True},
    )

    res_pre = simulate_bank_decision(
        pre_shift, "fight", ["courier_tracking", "delivery_otp"], noise_rate=0.0
    )
    res_post_old_evidence = simulate_bank_decision(
        post_shift_no_pod, "fight", ["courier_tracking", "delivery_otp"], noise_rate=0.0
    )
    res_post_new_evidence = simulate_bank_decision(
        post_shift_with_pod,
        "fight",
        ["courier_tracking", "delivery_otp", "signed_pod_photo"],
        noise_rate=0.0,
    )

    assert res_pre.outcome == "won"
    assert res_pre.net_recovered_inr == 5000

    assert res_post_old_evidence.outcome == "lost"
    assert res_post_old_evidence.net_recovered_inr == -REPRESENTMENT_FEE_INR
    assert "policy update" in res_post_old_evidence.bank_comment.lower()

    assert res_post_new_evidence.outcome == "won"
    assert res_post_new_evidence.net_recovered_inr == 5000


def test_accept_avoids_representment_fee_and_fake_evidence_is_rejected() -> None:
    """Accepting yields 0 INR fee; submitting unavailable evidence cannot win."""
    dispute = _make_sample_dispute(
        dispute_id="FAKE-EV",
        dispute_date=datetime(2026, 11, 20, 10, 0, tzinfo=timezone.utc),
        available_keys=["courier_tracking", "delivery_otp"],
        tracking_overrides={"signed_pod_photo": True},
    )
    accepted = simulate_bank_decision(dispute, "accept", [], noise_rate=0.0)
    assert accepted.outcome == "accepted"
    assert accepted.net_recovered_inr == 0

    # Even if caller submits signed_pod_photo, it is not in available_evidence_keys so must fail.
    fake_fight = simulate_bank_decision(
        dispute,
        "fight",
        ["courier_tracking", "delivery_otp", "signed_pod_photo"],
        noise_rate=0.0,
    )
    assert fake_fight.outcome == "lost"


def test_kaverifin_strict_unauthorized_requires_prior_history() -> None:
    """KaveriFin Bank rejects unauthorized fights without prior undisputed customer orders."""
    no_history = _make_sample_dispute(
        dispute_id="KAV-0",
        bank_name="KaveriFin Bank",
        reason_category="unauthorized",
        available_keys=["3ds_otp_auth", "avs_match"],
        order_overrides={"prior_undisputed_orders": 0},
    )
    oracle_no_hist = compute_oracle_truth(no_history)
    assert oracle_no_hist.should_fight is False

    with_history = _make_sample_dispute(
        dispute_id="KAV-1",
        bank_name="KaveriFin Bank",
        reason_category="unauthorized",
        available_keys=["3ds_otp_auth", "avs_match", "prior_customer_history"],
        order_overrides={"prior_undisputed_orders": 2},
    )
    oracle_hist = compute_oracle_truth(with_history)
    assert oracle_hist.should_fight is True
    assert set(oracle_hist.optimal_evidence) == {
        "3ds_otp_auth",
        "avs_match",
        "prior_customer_history",
    }


def test_simulator_noise_is_reproducible_from_seed() -> None:
    """With fixed seed, noisy simulations produce identical deterministic results."""
    dispute = _make_sample_dispute(dispute_id="NOISE-1")
    r1 = simulate_bank_decision(
        dispute, "fight", ["courier_tracking", "delivery_otp"], noise_rate=0.5, seed=99
    )
    r2 = simulate_bank_decision(
        dispute, "fight", ["courier_tracking", "delivery_otp"], noise_rate=0.5, seed=99
    )
    assert r1 == r2
