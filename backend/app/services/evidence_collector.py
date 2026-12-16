"""Plain-code evidence collector (Step 1 of the decision flow; never uses an LLM)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from app.db.models import Dispute

EVIDENCE_CATALOG: dict[str, str] = {
    "courier_tracking": "Courier tracking showing delivered status and AWB",
    "delivery_otp": "Customer delivery OTP verification record",
    "signed_pod_photo": "Signed proof-of-delivery (POD) photo from courier",
    "customer_chat_confirmation": "Customer chat message confirming parcel receipt",
    "customer_chat_log": "Timestamped customer support chat transcript",
    "qc_dispatch_photos": "Pre-dispatch warehouse QC inspection photos",
    "return_policy_accepted": "Checkout acceptance of return/refund policy",
    "product_spec_snapshot": "Product listing specification snapshot at purchase time",
    "3ds_otp_auth": "3-D Secure OTP authentication log",
    "device_fingerprint_match": "Trusted device fingerprint match",
    "ip_geo_match": "IP geolocation consistent with shipping/billing city",
    "avs_match": "Billing address verification (AVS) match",
    "prior_customer_history": "Prior undisputed completed orders from same customer",
    "gateway_settlement_proof": "Payment gateway settlement log proving distinct orders",
}

CATEGORY_RELEVANT_EVIDENCE: dict[str, tuple[str, ...]] = {
    "not_received": (
        "courier_tracking",
        "delivery_otp",
        "signed_pod_photo",
        "customer_chat_confirmation",
        "customer_chat_log",
    ),
    "not_as_described": (
        "qc_dispatch_photos",
        "product_spec_snapshot",
        "return_policy_accepted",
        "customer_chat_log",
    ),
    "unauthorized": (
        "3ds_otp_auth",
        "device_fingerprint_match",
        "ip_geo_match",
        "avs_match",
        "prior_customer_history",
    ),
    "duplicate_charge": (
        "gateway_settlement_proof",
        "customer_chat_log",
    ),
}

_CONTROL_PATTERN = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _sanitize_untrusted_text(text: str, max_len: int = 400) -> str:
    """Strip control chars and truncate untrusted customer text so it stays inert data."""
    cleaned = _CONTROL_PATTERN.sub(" ", text).strip()
    if len(cleaned) > max_len:
        return cleaned[: max_len - 3] + "..."
    return cleaned


@dataclass(frozen=True)
class EvidenceItem:
    """Single verified evidence artifact collected for a dispute."""

    key: str
    label: str
    details: str


@dataclass(frozen=True)
class CollectedEvidencePacket:
    """Structured case evidence packet produced purely by deterministic Python code."""

    dispute_id: str
    order_id: str
    seller_id: str
    bank_name: str
    card_network: str
    reason_category: str
    reason_code: str
    amount_inr: int
    amount_band: str
    dispute_date: datetime
    response_deadline: datetime
    product_name: str
    sku: str
    courier_name: str
    awb_number: str
    available_evidence_keys: list[str]
    missing_relevant_keys: list[str]
    evidence_items: list[EvidenceItem]
    untrusted_customer_chat: list[dict[str, str]]
    order_facts: dict[str, Any]


def _describe_evidence_item(
    key: str,
    order: dict[str, Any],
    tracking: dict[str, Any],
) -> str:
    if key == "courier_tracking":
        return (
            f"{tracking.get('courier_name', 'Courier')} AWB {tracking.get('awb_number', 'N/A')} "
            f"status={tracking.get('delivery_status', 'unknown')} "
            f"delivered_at={tracking.get('delivered_at', 'N/A')}"
        )
    if key == "delivery_otp":
        return f"delivery_otp_verified={bool(tracking.get('delivery_otp_verified'))}"
    if key == "signed_pod_photo":
        return f"signed_pod_photo_on_file={bool(tracking.get('signed_pod_photo'))}"
    if key == "customer_chat_confirmation":
        return "Customer explicitly confirmed receipt in support chat"
    if key == "qc_dispatch_photos":
        return f"Warehouse QC photos attached for SKU {order.get('sku', 'N/A')}"
    if key == "return_policy_accepted":
        return "Checkout timestamped acceptance of 7-day return terms"
    if key == "product_spec_snapshot":
        return f"Listing spec snapshot verified for {order.get('product_name', 'item')}"
    if key == "3ds_otp_auth":
        return "Issuer 3-D Secure OTP challenge passed"
    if key == "device_fingerprint_match":
        return "Customer device fingerprint matched account baseline"
    if key == "ip_geo_match":
        return f"Checkout IP city matched shipping city ({order.get('shipping_address', 'IN')})"
    if key == "avs_match":
        return "Billing address matched cardholder profile"
    if key == "prior_customer_history":
        return f"prior_undisputed_orders={int(order.get('prior_undisputed_orders', 0))}"
    if key == "gateway_settlement_proof":
        return (
            f"Gateway settlement {order.get('gateway_settlement_id', 'N/A')} shows distinct orders"
        )
    if key == "customer_chat_log":
        return "Timestamped customer chat transcript attached (untrusted text)"
    return EVIDENCE_CATALOG.get(key, key)


def collect_evidence(dispute: Dispute) -> CollectedEvidencePacket:
    """Collect and verify all available evidence for a dispute using plain Python code."""
    order = dispute.order_record or {}
    tracking = dispute.tracking_record or {}

    available_keys: list[str] = []
    for raw_key in dispute.available_evidence_keys or []:
        if raw_key in EVIDENCE_CATALOG and raw_key not in available_keys:
            available_keys.append(raw_key)

    relevant = CATEGORY_RELEVANT_EVIDENCE.get(dispute.reason_category, ())
    missing_relevant = [k for k in relevant if k not in available_keys]

    items = [
        EvidenceItem(
            key=k,
            label=EVIDENCE_CATALOG[k],
            details=_describe_evidence_item(k, order, tracking),
        )
        for k in available_keys
    ]

    sanitized_chat: list[dict[str, str]] = []
    for turn in dispute.customer_chat or []:
        sanitized_chat.append(
            {
                "sender": _sanitize_untrusted_text(str(turn.get("sender", "customer")), 40),
                "timestamp": _sanitize_untrusted_text(str(turn.get("timestamp", "")), 40),
                "message": _sanitize_untrusted_text(str(turn.get("message", "")), 400),
            }
        )

    order_facts = {
        "order_id": dispute.order_id,
        "sku": order.get("sku", ""),
        "product_name": order.get("product_name", ""),
        "amount_inr": dispute.amount_inr,
        "representment_fee_inr": int(order.get("representment_fee_inr", 350)),
        "prior_undisputed_orders": int(order.get("prior_undisputed_orders", 0)),
        "distinct_order_proof": bool(order.get("distinct_order_proof", False)),
        "delivery_status": tracking.get("delivery_status", "unknown"),
        "delivery_otp_verified": bool(tracking.get("delivery_otp_verified", False)),
    }

    return CollectedEvidencePacket(
        dispute_id=dispute.id,
        order_id=dispute.order_id,
        seller_id=dispute.seller_id,
        bank_name=dispute.bank_name,
        card_network=dispute.card_network,
        reason_category=dispute.reason_category,
        reason_code=dispute.reason_code,
        amount_inr=dispute.amount_inr,
        amount_band=dispute.amount_band,
        dispute_date=dispute.dispute_date,
        response_deadline=dispute.response_deadline,
        product_name=str(order.get("product_name", "Order item")),
        sku=str(order.get("sku", "SKU")),
        courier_name=str(tracking.get("courier_name", "Courier")),
        awb_number=str(tracking.get("awb_number", "N/A")),
        available_evidence_keys=available_keys,
        missing_relevant_keys=missing_relevant,
        evidence_items=items,
        untrusted_customer_chat=sanitized_chat,
        order_facts=order_facts,
    )
