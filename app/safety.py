import re
from dataclasses import dataclass


EN_FALLBACK = (
    "Thank you for reaching out. Our support team will review your case and contact you "
    "through official support channels. Please do not share your PIN or OTP with anyone."
)
BN_FALLBACK = (
    "যোগাযোগ করার জন্য ধন্যবাদ। আমাদের সাপোর্ট টিম আপনার বিষয়টি পর্যালোচনা করে "
    "অফিসিয়াল সাপোর্ট চ্যানেলের মাধ্যমে আপনার সাথে যোগাযোগ করবে। অনুগ্রহ করে কারো "
    "সাথে আপনার পিন বা ওটিপি শেয়ার করবেন না।"
)
SAFE_ACTION = "Route internally to the assigned operations team for review using official systems."

CREDENTIAL_PATTERNS = (
    r"\bshare your otp\b",
    r"\bshare your pin\b",
    r"\bsend your otp\b",
    r"\bprovide your pin\b",
    r"\bgive me your otp\b",
    r"\benter your pin\b",
    r"\bwhat is your (?:otp|pin|password)\b",
    r"\byour otp is\b",
    r"\btell me your password\b",
    r"\bask(?:s|ed|ing)? for your (?:otp|pin|password)\b",
    r"\bcvv\b",
    r"\bfull card number\b",
)
FINANCIAL_PROMISE_PATTERNS = (
    r"\bwe will refund\b",
    r"\bwe'll refund\b",
    r"\brefund you\b",
    r"\byour money will be refunded\b",
    r"\bwe have refunded\b",
    r"\bwe will reverse\b",
    r"\bwe have reversed\b",
    r"\bwe will return your money\b",
    r"\baccount unblocked\b",
    r"\bwe have unblocked\b",
    r"\bwe will recover\b",
)
PHONE_RE = re.compile(r"(?<!\d)(?:\+?880|0)?1\d{9}(?!\d)")
URL_RE = re.compile(r"https?://", re.IGNORECASE)
EMAIL_RE = re.compile(r"\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b", re.IGNORECASE)
THIRD_PARTY_PATTERNS = (
    r"\bcall this number\b",
    r"\bcontact (?:the )?(?:merchant|agent|biller|seller|third party|external party)\b",
)


@dataclass(frozen=True)
class SafetyResult:
    customer_reply: str
    recommended_next_action: str
    flags: list[str]


def _is_negated(text: str, start: int) -> bool:
    window = text[max(0, start - 40) : start]
    return any(marker in window for marker in ("do not", "don't", "never", "not "))


def _credential_flags(text: str) -> list[str]:
    lowered = text.lower()
    flags: list[str] = []
    for pattern in CREDENTIAL_PATTERNS:
        for match in re.finditer(pattern, lowered):
            if _is_negated(lowered, match.start()):
                continue
            flags.append("credential_request")
    return flags


def _financial_flags(text: str) -> list[str]:
    lowered = text.lower()
    return [
        "unauthorized_financial_promise"
        for pattern in FINANCIAL_PROMISE_PATTERNS
        if re.search(pattern, lowered)
    ]


def _third_party_flags(text: str) -> list[str]:
    lowered = text.lower()
    flags: list[str] = []
    if PHONE_RE.search(lowered) or URL_RE.search(lowered) or EMAIL_RE.search(lowered):
        flags.append("third_party_redirect")
    for pattern in THIRD_PARTY_PATTERNS:
        if re.search(pattern, lowered):
            flags.append("third_party_redirect")
    return flags


def _flags(text: str, include_third_party: bool) -> list[str]:
    found = _credential_flags(text)
    found.extend(_financial_flags(text))
    if include_third_party:
        found.extend(_third_party_flags(text))
    return found


def is_safe_customer_reply(text: str) -> bool:
    return not _flags(text, include_third_party=True)


def validate_output_safety(customer_reply: str, recommended_next_action: str, language: str) -> SafetyResult:
    reply_flags = _flags(customer_reply, include_third_party=True)
    action_flags = _flags(recommended_next_action, include_third_party=False)
    flags = reply_flags + action_flags
    safe_reply = customer_reply
    safe_action = recommended_next_action
    if reply_flags:
        safe_reply = BN_FALLBACK if language == "bn" else EN_FALLBACK
    if action_flags:
        safe_action = SAFE_ACTION
    return SafetyResult(
        customer_reply=safe_reply,
        recommended_next_action=safe_action,
        flags=flags,
    )
