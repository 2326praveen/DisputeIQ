"""Simulated issuing bank decision engine with hidden acceptance rules.

IMPORTANT: Hidden rules in this module must NEVER be imported by or exposed to the
evidence collector, memory service, LLM prompts, or API responses. Only outcomes,
net INR recovered, and short bank comments are returned externally.
"""

from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal

from app.db.models import Dispute

REPRESENTMENT_FEE_INR = 350
RULE_SHIFT_DATE = datetime(2026, 11, 15, 0, 0, tzinfo=timezone.utc)

ActionType = Literal["fight", "accept"]
OutcomeType = Literal["won", "lost", "accepted"]


@dataclass(frozen=True)
class SimulationResult:
    """Public bank response returned after merchant submits fight/accept."""

    outcome: OutcomeType
    net_recovered_inr: int
    bank_comment: str


@dataclass(frozen=True)
class OracleTruth:
    """Noise-free ground-truth benchmark for Phase 6 offline evaluation only."""

    should_fight: bool
    optimal_evidence: list[str]


def _normalize_dt(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _seeded_rng(dispute_id: str, seed: int) -> random.Random:
    digest = hashlib.sha256(f"{seed}:{dispute_id}".encode("utf-8")).hexdigest()
    return random.Random(int(digest[:16], 16))


def _verified_evidence_set(dispute: Dispute, submitted: list[str]) -> set[str]:
    """Return submitted evidence keys that exist on the dispute and are factually valid."""
    available = set(dispute.available_evidence_keys or [])
    order = dispute.order_record or {}
    tracking = dispute.tracking_record or {}

    verified: set[str] = set()
    for key in submitted:
        if key not in available:
            continue
        if key == "courier_tracking" and tracking.get("delivery_status") == "delivered":
            verified.add(key)
        elif key == "delivery_otp" and tracking.get("delivery_otp_verified") is True:
            verified.add(key)
        elif key == "signed_pod_photo" and tracking.get("signed_pod_photo") is True:
            verified.add(key)
        elif (
            key == "customer_chat_confirmation"
            and tracking.get("customer_chat_confirmed") is True
        ):
            verified.add(key)
        elif key == "qc_dispatch_photos" and tracking.get("qc_dispatch_photos") is True:
            verified.add(key)
        elif key == "return_policy_accepted" and tracking.get("return_policy_accepted") is True:
            verified.add(key)
        elif key == "product_spec_snapshot" and order.get("spec_matched") is True:
            verified.add(key)
        elif key == "customer_chat_log":
            verified.add(key)
        elif key == "3ds_otp_auth" and order.get("3ds_otp_auth") is True:
            verified.add(key)
        elif key == "device_fingerprint_match" and order.get("device_fingerprint_match") is True:
            verified.add(key)
        elif key == "ip_geo_match" and order.get("ip_geo_match") is True:
            verified.add(key)
        elif key == "avs_match" and order.get("avs_match") is True:
            verified.add(key)
        elif key == "prior_customer_history" and int(order.get("prior_undisputed_orders", 0)) >= 1:
            verified.add(key)
        elif key == "gateway_settlement_proof" and order.get("distinct_order_proof") is True:
            verified.add(key)
    return verified


def _evaluate_hidden_rule(
    dispute: Dispute,
    submitted: list[str],
) -> tuple[bool, str]:
    """Evaluate hidden bank rule without noise; returns (won, bank_comment)."""
    verified = _verified_evidence_set(dispute, submitted)
    bank = dispute.bank_name
    cat = dispute.reason_category
    dt = _normalize_dt(dispute.dispute_date)

    if cat == "not_received":
        has_base = {"courier_tracking", "delivery_otp"}.issubset(verified)
        if bank == "DeccanTrust Bank" and dt >= RULE_SHIFT_DATE:
            has_extra = bool({"signed_pod_photo", "customer_chat_confirmation"} & verified)
            if has_base and has_extra:
                return (
                    True,
                    "DeccanTrust Bank: Delivery OTP and signed POD/customer confirmation verified "
                    "under updated Nov 2026 policy.",
                )
            if has_base and not has_extra:
                return (
                    False,
                    "DeccanTrust Bank policy update: Delivery OTP alone is no longer accepted "
                    "without signed POD photo or explicit customer delivery confirmation.",
                )
            return (
                False,
                "DeccanTrust Bank: Missing verified courier tracking, delivery OTP, or signed POD.",
            )

        if has_base:
            return (
                True,
                f"{bank}: Courier tracking and delivery OTP verified. Representment upheld.",
            )
        return (
            False,
            f"{bank}: Missing verified courier delivery tracking or delivery OTP confirmation.",
        )

    if cat == "not_as_described":
        if bank == "SahyadriPay Bank":
            required = {"qc_dispatch_photos", "return_policy_accepted", "customer_chat_log"}
            if required.issubset(verified):
                return (
                    True,
                    "SahyadriPay Bank: QC dispatch photos, accepted return terms, and chat log "
                    "establish item matched listing.",
                )
            return (
                False,
                "SahyadriPay Bank: Require QC dispatch photos, return policy acceptance, and "
                "customer chat log to overturn not-as-described claim.",
            )

        required = {"qc_dispatch_photos", "product_spec_snapshot"}
        if required.issubset(verified):
            return (
                True,
                f"{bank}: Pre-dispatch QC photos and SKU spec snapshot verified.",
            )
        return (
            False,
            f"{bank}: Insufficient item-condition evidence; QC photos and spec snapshot required.",
        )

    if cat == "unauthorized":
        if bank == "KaveriFin Bank":
            required = {"3ds_otp_auth", "avs_match", "prior_customer_history"}
            if required.issubset(verified):
                return (
                    True,
                    "KaveriFin Bank: 3DS OTP, billing AVS, and prior undisputed customer history "
                    "verified.",
                )
            return (
                False,
                "KaveriFin Bank: Strict fraud policy requires 3DS OTP, AVS match, and prior "
                "undisputed order history.",
            )

        if bank == "SahyadriPay Bank":
            required = {"3ds_otp_auth", "device_fingerprint_match", "ip_geo_match"}
            if required.issubset(verified):
                return (
                    True,
                    "SahyadriPay Bank: 3DS OTP, device fingerprint, and IP geolocation verified.",
                )
            return (
                False,
                "SahyadriPay Bank: Missing 3DS OTP, device fingerprint, or IP geolocation match.",
            )

        required = {"3ds_otp_auth", "device_fingerprint_match"}
        if required.issubset(verified):
            return (
                True,
                "DeccanTrust Bank: 3DS OTP authentication and device fingerprint match verified.",
            )
        return (
            False,
            "DeccanTrust Bank: Strong customer authentication (3DS OTP + device match) missing.",
        )

    if cat == "duplicate_charge":
        if "gateway_settlement_proof" in verified:
            return (
                True,
                f"{bank}: Settlement proof confirms two distinct orders; chargeback reversed.",
            )
        return (
            False,
            f"{bank}: Gateway records indicate duplicate billing for a single order.",
        )

    return False, f"{bank}: Unsupported dispute category."


def compute_oracle_truth(dispute: Dispute) -> OracleTruth:
    """Return noise-free optimal action and minimal winning evidence for Phase 6 evaluation."""
    available = list(dispute.available_evidence_keys or [])
    won, _ = _evaluate_hidden_rule(dispute, available)
    if not won:
        return OracleTruth(should_fight=False, optimal_evidence=[])

    # Identify minimal required evidence subset present in available keys.
    verified = _verified_evidence_set(dispute, available)
    bank = dispute.bank_name
    cat = dispute.reason_category
    dt = _normalize_dt(dispute.dispute_date)

    if cat == "not_received":
        optimal = ["courier_tracking", "delivery_otp"]
        if bank == "DeccanTrust Bank" and dt >= RULE_SHIFT_DATE:
            if "signed_pod_photo" in verified:
                optimal.append("signed_pod_photo")
            elif "customer_chat_confirmation" in verified:
                optimal.append("customer_chat_confirmation")
        return OracleTruth(should_fight=True, optimal_evidence=optimal)

    if cat == "not_as_described":
        if bank == "SahyadriPay Bank":
            return OracleTruth(
                should_fight=True,
                optimal_evidence=[
                    "qc_dispatch_photos",
                    "return_policy_accepted",
                    "customer_chat_log",
                ],
            )
        return OracleTruth(
            should_fight=True,
            optimal_evidence=["qc_dispatch_photos", "product_spec_snapshot"],
        )

    if cat == "unauthorized":
        if bank == "KaveriFin Bank":
            return OracleTruth(
                should_fight=True,
                optimal_evidence=["3ds_otp_auth", "avs_match", "prior_customer_history"],
            )
        if bank == "SahyadriPay Bank":
            return OracleTruth(
                should_fight=True,
                optimal_evidence=["3ds_otp_auth", "device_fingerprint_match", "ip_geo_match"],
            )
        return OracleTruth(
            should_fight=True,
            optimal_evidence=["3ds_otp_auth", "device_fingerprint_match"],
        )

    if cat == "duplicate_charge":
        return OracleTruth(should_fight=True, optimal_evidence=["gateway_settlement_proof"])

    return OracleTruth(should_fight=False, optimal_evidence=[])


def simulate_bank_decision(
    dispute: Dispute,
    action: ActionType,
    evidence_submitted: list[str] | None = None,
    *,
    noise_rate: float = 0.05,
    seed: int = 42,
    rng: random.Random | None = None,
) -> SimulationResult:
    """Simulate the issuing bank's ruling for a chargeback submission."""
    if action == "accept":
        return SimulationResult(
            outcome="accepted",
            net_recovered_inr=0,
            bank_comment=(
                f"{dispute.bank_name}: Merchant accepted liability; case closed without "
                f"representment fee."
            ),
        )

    submitted = list(evidence_submitted or [])
    won, comment = _evaluate_hidden_rule(dispute, submitted)

    active_rng = rng or _seeded_rng(dispute.id, seed)
    if noise_rate > 0 and active_rng.random() < noise_rate:
        won = not won
        if won:
            comment = (
                f"{dispute.bank_name}: Representment accepted on issuer manual review."
            )
        else:
            comment = (
                f"{dispute.bank_name}: Representment declined after issuer manual escalation."
            )

    if won:
        return SimulationResult(
            outcome="won",
            net_recovered_inr=dispute.amount_inr,
            bank_comment=comment,
        )

    return SimulationResult(
        outcome="lost",
        net_recovered_inr=-REPRESENTMENT_FEE_INR,
        bank_comment=comment,
    )
