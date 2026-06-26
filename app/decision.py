from __future__ import annotations

from dataclasses import dataclass

from app.matcher import MatchResult, Txn
from app.schemas import CaseType, Department, EvidenceVerdict, Severity


@dataclass(frozen=True)
class Decision:
    evidence_verdict: EvidenceVerdict
    severity: Severity
    department: Department
    human_review_required: bool
    confidence: float
    reason_codes: list[str]


def _field_lower(value: object) -> str:
    return value.strip().lower() if isinstance(value, str) else ""


def _is_established_recipient(match: MatchResult, transactions: list[Txn]) -> bool:
    selected = match.selected
    if not selected or not selected.normalized_counterparty:
        return False
    prior_count = 0
    for txn in transactions:
        if txn is selected:
            continue
        if txn.type != "transfer":
            continue
        if txn.normalized_counterparty == selected.normalized_counterparty:
            prior_count += 1
    return prior_count >= 2


def _evidence(case_type: CaseType, match: MatchResult, transactions: list[Txn]) -> EvidenceVerdict:
    if case_type == CaseType.PHISHING_OR_SOCIAL_ENGINEERING:
        return EvidenceVerdict.INSUFFICIENT_DATA
    if match.ambiguous or not match.selected:
        return EvidenceVerdict.INSUFFICIENT_DATA
    if case_type == CaseType.DUPLICATE_PAYMENT:
        return EvidenceVerdict.CONSISTENT
    if case_type == CaseType.WRONG_TRANSFER and _is_established_recipient(match, transactions):
        return EvidenceVerdict.INCONSISTENT
    return EvidenceVerdict.CONSISTENT


def _department(case_type: CaseType, verdict: EvidenceVerdict, user_type: object) -> Department:
    mapping = {
        CaseType.WRONG_TRANSFER: Department.DISPUTE_RESOLUTION,
        CaseType.PAYMENT_FAILED: Department.PAYMENTS_OPS,
        CaseType.DUPLICATE_PAYMENT: Department.PAYMENTS_OPS,
        CaseType.AGENT_CASH_IN_ISSUE: Department.AGENT_OPERATIONS,
        CaseType.MERCHANT_SETTLEMENT_DELAY: Department.MERCHANT_OPERATIONS,
        CaseType.PHISHING_OR_SOCIAL_ENGINEERING: Department.FRAUD_RISK,
        CaseType.REFUND_REQUEST: Department.CUSTOMER_SUPPORT,
        CaseType.OTHER: Department.CUSTOMER_SUPPORT,
    }
    if case_type == CaseType.REFUND_REQUEST and verdict == EvidenceVerdict.INCONSISTENT:
        return Department.DISPUTE_RESOLUTION
    if case_type == CaseType.OTHER and _field_lower(user_type) == "merchant":
        return Department.MERCHANT_OPERATIONS
    return mapping[case_type]


def _severity(case_type: CaseType, verdict: EvidenceVerdict, match: MatchResult) -> Severity:
    if case_type == CaseType.PHISHING_OR_SOCIAL_ENGINEERING:
        return Severity.CRITICAL
    if case_type in {
        CaseType.WRONG_TRANSFER,
        CaseType.PAYMENT_FAILED,
        CaseType.DUPLICATE_PAYMENT,
        CaseType.AGENT_CASH_IN_ISSUE,
    }:
        base = Severity.HIGH
    elif case_type == CaseType.MERCHANT_SETTLEMENT_DELAY:
        base = Severity.MEDIUM
    else:
        base = Severity.LOW

    if case_type == CaseType.WRONG_TRANSFER and (
        verdict == EvidenceVerdict.INCONSISTENT or match.ambiguous
    ):
        return Severity.MEDIUM
    return base


def _human_review(case_type: CaseType, verdict: EvidenceVerdict, match: MatchResult) -> bool:
    if case_type == CaseType.PHISHING_OR_SOCIAL_ENGINEERING:
        return True
    if verdict == EvidenceVerdict.INCONSISTENT:
        return True
    if case_type in {
        CaseType.WRONG_TRANSFER,
        CaseType.DUPLICATE_PAYMENT,
        CaseType.AGENT_CASH_IN_ISSUE,
    } and match.selected is not None:
        return True
    return False


def _confidence(case_type: CaseType, verdict: EvidenceVerdict, match: MatchResult) -> float:
    if case_type == CaseType.PHISHING_OR_SOCIAL_ENGINEERING:
        return 0.95
    if case_type == CaseType.DUPLICATE_PAYMENT:
        return 0.93
    if verdict == EvidenceVerdict.INCONSISTENT:
        return 0.75
    if match.ambiguous:
        return 0.65
    if not match.selected:
        return 0.60
    if case_type == CaseType.MERCHANT_SETTLEMENT_DELAY:
        return 0.92
    if case_type in {CaseType.WRONG_TRANSFER, CaseType.PAYMENT_FAILED}:
        return 0.90
    if case_type == CaseType.AGENT_CASH_IN_ISSUE:
        return 0.88
    if case_type == CaseType.REFUND_REQUEST:
        return 0.85
    return 0.60


def _reason_codes(case_type: CaseType, verdict: EvidenceVerdict, match: MatchResult) -> list[str]:
    if case_type == CaseType.PHISHING_OR_SOCIAL_ENGINEERING:
        return ["phishing", "critical_escalation"]
    if match.ambiguous:
        return ["ambiguous_match", "needs_clarification"]
    if verdict == EvidenceVerdict.INCONSISTENT:
        return ["established_recipient_pattern", "evidence_inconsistent"]
    if not match.selected:
        return ["vague_complaint", "needs_clarification"]
    if case_type == CaseType.DUPLICATE_PAYMENT:
        return ["duplicate_payment", "biller_verification_required"]
    if case_type == CaseType.PAYMENT_FAILED:
        return ["payment_failed", "potential_balance_deduction"]
    if case_type == CaseType.AGENT_CASH_IN_ISSUE:
        return ["agent_cash_in", "pending_transaction", "agent_ops"]
    if case_type == CaseType.MERCHANT_SETTLEMENT_DELAY:
        return ["merchant_settlement", "pending"]
    if case_type == CaseType.REFUND_REQUEST:
        return ["refund_request", "merchant_policy_dependent"]
    if case_type == CaseType.WRONG_TRANSFER:
        return ["wrong_transfer", "transaction_match"]
    return [case_type.value, "transaction_match"]


def decide(ticket, case_type: CaseType, match: MatchResult, transactions: list[Txn]) -> Decision:
    verdict = _evidence(case_type, match, transactions)
    severity = _severity(case_type, verdict, match)
    return Decision(
        evidence_verdict=verdict,
        severity=severity,
        department=_department(case_type, verdict, ticket.user_type),
        human_review_required=_human_review(case_type, verdict, match),
        confidence=_confidence(case_type, verdict, match),
        reason_codes=_reason_codes(case_type, verdict, match),
    )
