from __future__ import annotations

from dataclasses import dataclass

from app.matcher import DuplicateCandidate, Txn, find_structural_duplicate
from app.schemas import CaseType


@dataclass(frozen=True)
class Classification:
    case_type: CaseType
    duplicate: DuplicateCandidate | None = None


def _field_lower(value: object) -> str:
    return value.strip().lower() if isinstance(value, str) else ""


def _has_any(text: str, keywords: tuple[str, ...]) -> bool:
    return any(keyword in text for keyword in keywords)


def _is_phishing(text: str) -> bool:
    contact_context = _has_any(
        text,
        (
            "call",
            "called",
            "caller",
            "sms",
            "message",
            "link",
            "someone",
            "unknown",
            "suspicious",
            "from bkash",
            "from company",
            "বিকাশ থেকে কল",
            "কল",
            "মেসেজ",
            "লিংক",
            "কোড চাইছে",
        ),
    )
    credential_request = (
        ("ask" in text or "asked" in text or "asking" in text or "চাইছে" in text)
        and _has_any(text, ("otp", "pin", "password", "verification code", "ওটিপি", "পিন", "পাসওয়ার্ড"))
    )
    explicit_social_engineering = _has_any(
        text,
        (
            "suspicious call",
            "unknown call",
            "suspicious sms",
            "from bkash",
            "from company",
            "account will be blocked",
            "verify your account",
            "you won",
            "claim your prize",
            "claim your cashback",
            "suspicious link",
            "ভেরিফিকেশন",
            "বিকাশ থেকে কল",
            "একাউন্ট ব্লক",
            "কোড চাইছে",
        ),
    )
    contextual_fraud = contact_context and _has_any(
        text,
        ("scam", "fraud", "phishing", "প্রতারণা", "প্রতারক", "ওটিপি", "পাসওয়ার্ড"),
    )
    return credential_request or explicit_social_engineering or contextual_fraud


def _is_payment_failed(text: str) -> bool:
    return _has_any(
        text,
        (
            "payment failed",
            "transaction failed",
            "app showed failed",
            "failed",
            "but balance deducted",
            "balance was deducted",
            "money cut",
            "deducted but failed",
            "ব্যর্থ",
            "ফেল",
            "টাকা কেটেছে কিন্তু হয়নি",
        ),
    )


def _is_agent_cash_in(text: str) -> bool:
    mentions_agent = _has_any(text, ("agent", "এজেন্ট"))
    mentions_cash_in = _has_any(text, ("cash in", "cash-in", "cashin", "ক্যাশ ইন", "ক্যাশইন"))
    mentions_not_received = _has_any(
        text,
        (
            "not received",
            "didn't receive",
            "did not receive",
            "didn't give",
            "did not give",
            "haven't received",
            "have not received",
            "not reflected",
            "not credited",
            "not added",
            "balance e ase ni",
            "টাকা আসেনি",
            "আসেনি",
            "দেখছি না",
        ),
    )
    return mentions_agent and mentions_cash_in and mentions_not_received


def _is_wrong_transfer(text: str) -> bool:
    send_context = _has_any(
        text,
        (
            "sent",
            "send",
            "transfer",
            "pathaisi",
            "pathaise",
            "পাঠ",
        ),
    )
    explicit_wrong = _has_any(
        text,
        (
            "wrong number",
            "wrong person",
            "wrong account",
            "by mistake",
            "by accident",
            "accidentally",
            "sent to wrong",
            "mistakenly sent",
            "wrong recipient",
            "meant for",
            "meant to send",
            "supposed to go to",
            "it was wrong",
            "bhul",
            "vul",
            "ভুল নম্বরে",
            "ভুল মানুষ",
            "ভুল করে",
        ),
    )
    wrong_with_send_context = send_context and _has_any(text, ("wrong", "ভুল", "bhul", "vul"))
    sent_not_received = send_context and _has_any(
        text,
        (
            "didn't receive",
            "did not receive",
            "didn't get",
            "did not get",
            "not received",
            "not get it",
            "pai nai",
            "paini",
            "pay nai",
            "পায়নি",
            "পায়নি",
            "হাতে পায়নি",
            "হাতে পায়নি",
        ),
    )
    return explicit_wrong or wrong_with_send_context or sent_not_received


def _has_duplicate_wording(text: str) -> bool:
    return _has_any(
        text,
        (
            "twice",
            "two times",
            "double",
            "duplicate",
            "charged again",
            "deducted twice",
            "দুইবার",
            "দুবার",
            "দুটো",
        ),
    )


def classify(ticket, normalized, transactions: list[Txn]) -> Classification:
    text = normalized.normalized
    duplicate = find_structural_duplicate(transactions)
    is_wrong_transfer = _is_wrong_transfer(text)
    is_agent_cash_in = _is_agent_cash_in(text)
    is_merchant_settlement = (
        _field_lower(ticket.user_type) == "merchant"
        or _field_lower(ticket.channel) == "merchant_portal"
        or _has_any(text, ("settlement", "settle", "sales not settled", "payout", "সেটেলমেন্ট"))
    )
    has_duplicate_wording = _has_duplicate_wording(text)

    if _is_phishing(text):
        return Classification(CaseType.PHISHING_OR_SOCIAL_ENGINEERING)

    if has_duplicate_wording:
        return Classification(CaseType.DUPLICATE_PAYMENT, duplicate)

    if is_agent_cash_in:
        return Classification(CaseType.AGENT_CASH_IN_ISSUE)

    if is_merchant_settlement:
        return Classification(CaseType.MERCHANT_SETTLEMENT_DELAY)

    if is_wrong_transfer:
        return Classification(CaseType.WRONG_TRANSFER)

    if duplicate:
        return Classification(CaseType.DUPLICATE_PAYMENT, duplicate)

    if _is_payment_failed(text):
        return Classification(CaseType.PAYMENT_FAILED)

    if _has_any(
        text,
        (
            "refund",
            "want my money back",
            "changed my mind",
            "don't want it",
            "dont want it",
            "return my money",
            "ফেরত চাই",
            "রিফান্ড",
        ),
    ):
        return Classification(CaseType.REFUND_REQUEST)

    return Classification(CaseType.OTHER)
