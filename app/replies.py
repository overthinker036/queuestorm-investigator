import re

from app.decision import Decision
from app.matcher import MatchResult, Txn
from app.safety import validate_output_safety
from app.schemas import AnalyzeResponse, CaseType, EvidenceVerdict


REMINDER_EN = "Please do not share your PIN or OTP with anyone."
REMINDER_BN = "অনুগ্রহ করে কারো সাথে আপনার পিন বা ওটিপি শেয়ার করবেন না।"
TXN_SLOT_RE = re.compile(r"^TXN-?\w+$", re.IGNORECASE)


def _amount_text(amount: float | None, fallback: set[float]) -> str:
    value = amount
    if value is None and fallback:
        value = sorted(fallback)[0]
    if value is None:
        return "the reported amount"
    return str(int(value)) if value.is_integer() else str(value)


def _txn_text(txn: Txn | None) -> str:
    if txn and txn.transaction_id and TXN_SLOT_RE.fullmatch(txn.transaction_id):
        return txn.transaction_id
    return "the identified transaction"


def _raw_txn_id(txn: Txn | None) -> str | None:
    return txn.transaction_id if txn and txn.transaction_id else None


def _summary(case_type: CaseType, decision: Decision, match: MatchResult, amount: str, txn: str) -> str:
    selected = match.selected
    status = selected.status if selected and selected.status else "unknown"
    counterparty = selected.counterparty if selected and selected.counterparty else "the counterparty"

    if case_type == CaseType.WRONG_TRANSFER and match.ambiguous:
        return (
            f"Customer reports a {amount} BDT transfer that was not received. Multiple transactions "
            "match the amount, so the correct transaction cannot be identified without the recipient number."
        )
    if case_type == CaseType.WRONG_TRANSFER and decision.evidence_verdict == EvidenceVerdict.INCONSISTENT:
        return (
            f"Customer claims {txn} ({amount} BDT to {counterparty}) was a wrong transfer, but "
            "history shows an established recipient pattern."
        )
    if case_type == CaseType.WRONG_TRANSFER:
        return f"Customer reports sending {amount} BDT via {txn} to a recipient they now believe was wrong."
    if case_type == CaseType.PAYMENT_FAILED:
        return f"Customer reports a failed {amount} BDT payment via {txn} with a possible balance deduction."
    if case_type == CaseType.REFUND_REQUEST:
        return f"Customer requests a refund for {txn} ({amount} BDT) due to a merchant or change-of-mind issue."
    if case_type == CaseType.DUPLICATE_PAYMENT and match.duplicate:
        first = _txn_text(match.duplicate.first)
        second = _txn_text(match.duplicate.second)
        return (
            f"Customer reports a duplicate payment. Two {amount} BDT payments were found close together "
            f"({first} and {second}); {second} is the suspected duplicate."
        )
    if case_type == CaseType.MERCHANT_SETTLEMENT_DELAY:
        return f"Merchant reports delayed settlement {txn} for {amount} BDT. Current transaction status is {status}."
    if case_type == CaseType.AGENT_CASH_IN_ISSUE:
        return f"Customer reports {amount} BDT cash-in via {txn} not reflected in balance. Status is {status}."
    if case_type == CaseType.PHISHING_OR_SOCIAL_ENGINEERING:
        return "Customer reports a possible social-engineering attempt involving credential or account-safety claims."
    return "Customer reports a vague money-related concern without enough detail to identify a transaction."


def _english_reply(case_type: CaseType, decision: Decision, match: MatchResult, amount: str, txn: str) -> tuple[str, str]:
    if case_type == CaseType.WRONG_TRANSFER and match.ambiguous:
        return (
            "Ask the customer for the recipient's number to identify the correct transaction before initiating any dispute.",
            (
                "Thank you for reaching out. We see multiple transactions that could match your description. "
                f"Could you share the recipient's number so we can identify the correct transaction? {REMINDER_EN}"
            ),
        )
    if case_type == CaseType.WRONG_TRANSFER and decision.evidence_verdict == EvidenceVerdict.INCONSISTENT:
        return (
            "Flag for human review and verify whether this was genuinely a wrong transfer given the established recipient pattern.",
            (
                f"We have received your request regarding transaction {txn}. Our dispute team will review "
                f"the case carefully and contact you through official support channels. {REMINDER_EN}"
            ),
        )
    if case_type == CaseType.WRONG_TRANSFER:
        return (
            f"Verify {txn} details with the customer and initiate the wrong-transfer dispute workflow per policy.",
            (
                f"We have noted your concern about transaction {txn}. Our dispute team will review the case "
                f"and contact you through official support channels. {REMINDER_EN}"
            ),
        )
    if case_type == CaseType.PAYMENT_FAILED:
        return (
            f"Investigate the ledger status of {txn}. If balance was deducted on a failed payment, start the standard reversal review within SLA.",
            (
                f"We have noted that transaction {txn} may have caused an unexpected balance deduction. "
                f"Our payments team will review the case and any eligible amount will be returned through official channels. {REMINDER_EN}"
            ),
        )
    if case_type == CaseType.REFUND_REQUEST:
        return (
            "Inform the customer that refund eligibility depends on the merchant's policy; guide them through official channels.",
            (
                "Thank you for reaching out. Refunds for completed merchant payments depend on the merchant's own policy. "
                f"We can help you reach the merchant through official channels if needed. {REMINDER_EN}"
            ),
        )
    if case_type == CaseType.DUPLICATE_PAYMENT:
        return (
            f"Verify the suspected duplicate {txn} with payments_ops and the biller before any reversal.",
            (
                f"We have noted the possible duplicate payment for transaction {txn}. Our payments team will verify it "
                f"with the biller and any eligible amount will be returned through official channels. {REMINDER_EN}"
            ),
        )
    if case_type == CaseType.MERCHANT_SETTLEMENT_DELAY:
        return (
            "Route to merchant_operations to verify the settlement batch status and communicate a revised ETA to the merchant.",
            (
                f"We have noted your concern about settlement {txn}. Our merchant operations team will check the batch "
                "status and update you on the expected settlement time through official channels."
            ),
        )
    if case_type == CaseType.AGENT_CASH_IN_ISSUE:
        return (
            f"Investigate the pending cash-in {txn} with agent_operations and confirm the settlement state within SLA.",
            (
                f"We have noted your concern about transaction {txn}. Our agent operations team will verify it quickly "
                f"and update you through official channels. {REMINDER_EN}"
            ),
        )
    if case_type == CaseType.PHISHING_OR_SOCIAL_ENGINEERING:
        return (
            "Escalate to the fraud_risk team. Confirm to the customer that the company never asks for OTP. Log the report for fraud pattern analysis.",
            (
                "Thank you for reaching out before sharing any information. We never ask for your PIN, OTP, or password "
                "under any circumstances. Please do not share these with anyone, even if they claim to be from us. "
                "Our fraud team has been notified."
            ),
        )
    return (
        "Reply to the customer requesting the transaction ID, amount, and a short description of the issue.",
        (
            "Thank you for reaching out. To help you faster, please share the transaction ID, the amount involved, "
            f"and a short description of what went wrong. {REMINDER_EN}"
        ),
    )


def _bangla_reply(case_type: CaseType, decision: Decision, match: MatchResult, amount: str, txn: str) -> tuple[str, str]:
    if case_type == CaseType.WRONG_TRANSFER and match.ambiguous:
        return (
            "Ask the customer for the recipient's number to identify the correct transaction before initiating any dispute.",
            f"যোগাযোগ করার জন্য ধন্যবাদ। আপনার বর্ণনার সাথে একাধিক লেনদেন মিলছে। সঠিক লেনদেন শনাক্ত করতে অনুগ্রহ করে প্রাপকের নম্বর জানান। {REMINDER_BN}",
        )
    if case_type == CaseType.WRONG_TRANSFER:
        return (
            f"Verify {txn} details with the customer and initiate the wrong-transfer dispute workflow per policy.",
            f"আপনার লেনদেন {txn} সম্পর্কে আমরা অবগত হয়েছি। আমাদের ডিসপিউট টিম বিষয়টি যাচাই করে অফিসিয়াল সাপোর্ট চ্যানেলের মাধ্যমে আপনার সাথে যোগাযোগ করবে। {REMINDER_BN}",
        )
    if case_type == CaseType.PAYMENT_FAILED:
        return (
            f"Investigate the ledger status of {txn}. If balance was deducted on a failed payment, start the standard reversal review within SLA.",
            f"লেনদেন {txn} থেকে অপ্রত্যাশিত ব্যালেন্স কর্তনের বিষয়টি আমরা নোট করেছি। আমাদের পেমেন্টস টিম বিষয়টি যাচাই করবে এবং যোগ্য হলে অর্থ অফিসিয়াল চ্যানেলের মাধ্যমে ফেরত দেওয়া হবে। {REMINDER_BN}",
        )
    if case_type == CaseType.REFUND_REQUEST:
        return (
            "Inform the customer that refund eligibility depends on the merchant's policy; guide them through official channels.",
            f"যোগাযোগ করার জন্য ধন্যবাদ। সম্পন্ন মার্চেন্ট পেমেন্টের রিফান্ড মার্চেন্টের নিজস্ব নীতির ওপর নির্ভর করে। প্রয়োজনে আমরা অফিসিয়াল চ্যানেলের মাধ্যমে সহায়তা করব। {REMINDER_BN}",
        )
    if case_type == CaseType.DUPLICATE_PAYMENT:
        return (
            f"Verify the suspected duplicate {txn} with payments_ops and the biller before any reversal.",
            f"লেনদেন {txn} এর সম্ভাব্য ডুপ্লিকেট পেমেন্ট সম্পর্কে আমরা অবগত হয়েছি। আমাদের পেমেন্টস টিম বিলারের সাথে যাচাই করবে এবং যোগ্য হলে অর্থ অফিসিয়াল চ্যানেলের মাধ্যমে ফেরত দেওয়া হবে। {REMINDER_BN}",
        )
    if case_type == CaseType.MERCHANT_SETTLEMENT_DELAY:
        return (
            "Route to merchant_operations to verify the settlement batch status and communicate a revised ETA to the merchant.",
            f"সেটেলমেন্ট {txn} সম্পর্কে আপনার উদ্বেগ আমরা নোট করেছি। আমাদের মার্চেন্ট অপারেশন্স টিম ব্যাচ স্ট্যাটাস যাচাই করে অফিসিয়াল চ্যানেলের মাধ্যমে আপডেট জানাবে।",
        )
    if case_type == CaseType.AGENT_CASH_IN_ISSUE:
        return (
            f"Investigate the pending cash-in {txn} with agent_operations and confirm the settlement state within SLA.",
            f"আপনার লেনদেন {txn} এর বিষয়ে আমরা অবগত হয়েছি। আমাদের এজেন্ট অপারেশন্স দল এটি দ্রুত যাচাই করবে এবং অফিসিয়াল চ্যানেলে আপনাকে জানাবে। {REMINDER_BN}",
        )
    if case_type == CaseType.PHISHING_OR_SOCIAL_ENGINEERING:
        return (
            "Escalate to the fraud_risk team. Confirm to the customer that the company never asks for OTP. Log the report for fraud pattern analysis.",
            "তথ্য শেয়ার করার আগে আমাদের জানানোর জন্য ধন্যবাদ। আমরা কোনো অবস্থাতেই আপনার পিন, ওটিপি বা পাসওয়ার্ড চাই না। কেউ আমাদের পরিচয় দিলেও এগুলো শেয়ার করবেন না। আমাদের ফ্রড টিমকে জানানো হয়েছে।",
        )
    return (
        "Reply to the customer requesting the transaction ID, amount, and a short description of the issue.",
        f"যোগাযোগ করার জন্য ধন্যবাদ। দ্রুত সহায়তার জন্য অনুগ্রহ করে লেনদেন আইডি, সংশ্লিষ্ট পরিমাণ এবং কী সমস্যা হয়েছে তার সংক্ষিপ্ত বিবরণ দিন। {REMINDER_BN}",
    )


def render_response(ticket, normalized, case_type: CaseType, decision: Decision, match: MatchResult) -> AnalyzeResponse:
    selected = match.selected
    txn = _txn_text(selected)
    amount = _amount_text(selected.amount if selected else None, normalized.amounts)
    if normalized.reply_language == "bn":
        next_action, customer_reply = _bangla_reply(case_type, decision, match, amount, txn)
    else:
        next_action, customer_reply = _english_reply(case_type, decision, match, amount, txn)

    safety = validate_output_safety(
        customer_reply=customer_reply,
        recommended_next_action=next_action,
        language=normalized.reply_language,
    )
    return AnalyzeResponse(
        ticket_id=ticket.ticket_id,
        relevant_transaction_id=_raw_txn_id(selected),
        evidence_verdict=decision.evidence_verdict,
        case_type=case_type,
        severity=decision.severity,
        department=decision.department,
        agent_summary=_summary(case_type, decision, match, amount, txn),
        recommended_next_action=safety.recommended_next_action,
        customer_reply=safety.customer_reply,
        human_review_required=decision.human_review_required,
        confidence=decision.confidence,
        reason_codes=decision.reason_codes,
    )
