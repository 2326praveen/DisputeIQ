"""Grounded dispute response drafter for human review and approval."""

from __future__ import annotations

from app.services.decision_agent import DecisionResult
from app.services.evidence_collector import CollectedEvidencePacket


def draft_dispute_response(
    packet: CollectedEvidencePacket,
    decision: DecisionResult,
) -> str:
    """Produce an editable merchant response grounded solely in collected evidence."""
    item_map = {item.key: item for item in packet.evidence_items}

    if decision.decision == "needs_manual_review":
        unknowns = "\n".join(f"- {u}" for u in decision.unknowns) or "- Manual check requested."
        return (
            f"[MANUAL REVIEW REQUIRED — SIMULATED CASE {packet.dispute_id}]\n"
            f"Bank: {packet.bank_name} | Category: {packet.reason_category} "
            f"(Code {packet.reason_code}) | Amount: INR {packet.amount_inr:,}\n\n"
            f"Reason automated review paused:\n{unknowns}\n\n"
            "Reviewer Action: Inspect the collected evidence items below and select "
            "Fight or Accept before submitting."
        )

    if decision.decision == "accept":
        return (
            f"Subject: Chargeback Acceptance Notice — Case {packet.dispute_id} "
            f"(Order {packet.order_id})\n"
            f"Issuing Bank: {packet.bank_name} ({packet.card_network} {packet.reason_code})\n"
            f"Disputed Amount: INR {packet.amount_inr:,}\n\n"
            "Merchant Decision: ACCEPT LIABILITY\n"
            f"Rationale: {decision.reasoning}\n\n"
            "Note: Accepting liability avoids the simulated INR "
            f"{packet.order_facts.get('representment_fee_inr', 350)} representment fee "
            "where winning evidence is absent or historically rejected."
        )

    evidence_bullets: list[str] = []
    for key in decision.evidence_to_include:
        item = item_map.get(key)
        if item is not None:
            evidence_bullets.append(f"- [{item.key}] {item.label}: {item.details}")
    if not evidence_bullets:
        evidence_bullets.append("- (No verified evidence items selected; review before sending.)")

    citations = (
        f"\nInternal Precedent Notes (not sent to bank): {', '.join(decision.cited_case_ids)}"
        if decision.cited_case_ids
        else ""
    )

    return (
        f"Subject: Representment Submission — Case {packet.dispute_id} "
        f"(Order {packet.order_id})\n"
        f"To: Chargeback Operations, {packet.bank_name}\n"
        f"Network / Reason Code: {packet.card_network} {packet.reason_code} "
        f"({packet.reason_category})\n"
        f"Disputed Amount: INR {packet.amount_inr:,} | Product: {packet.product_name} "
        f"({packet.sku})\n\n"
        "Dear Dispute Resolution Team,\n\n"
        f"We contest chargeback {packet.dispute_id} for Order {packet.order_id} "
        f"(INR {packet.amount_inr:,}). The verified transaction and fulfillment records "
        "attached below establish that the order was legitimately authorized and fulfilled:\n\n"
        "Submitted Verified Evidence:\n"
        + "\n".join(evidence_bullets)
        + f"\n\nSummary Argument:\n{decision.reasoning}\n"
        + f"{citations}\n\n"
        "[Simulated draft for human approval — nothing is transmitted to any real bank.]"
    )
