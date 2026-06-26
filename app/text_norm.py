import re
from dataclasses import dataclass
from typing import Iterable


BANGLA_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
PHONE_RE = re.compile(r"(?<!\d)(?:\+?880|0)?1\d{9}(?!\d)")
TXN_RE = re.compile(r"\bTXN-?\w+\b", re.IGNORECASE)
NUMBER_RE = re.compile(r"(?<![\w-])\d+(?:\.\d+)?(?![\w-])")


@dataclass(frozen=True)
class NormalizedComplaint:
    original: str
    normalized: str
    reply_language: str
    phones: set[str]
    amounts: set[float]
    transaction_mentions: set[str]
    inferred_type: str | None


def fold_bangla_digits(value: str) -> str:
    return value.translate(BANGLA_DIGITS)


def contains_bangla(value: str) -> bool:
    # Detect Bangla by actual letters only. Exclude Bangla digits (\u09e6-\u09ef, U+09E6-09EF) and
    # symbols such as the taka sign (\u09f3, U+09F3), so an otherwise-English complaint that
    # merely uses \u09f3 or Bangla numerals does not receive a Bangla reply.
    for char in value:
        if "\u0985" <= char <= "\u09b9" or "\u09dc" <= char <= "\u09df" or char == "\u09ce":
            return True
    return False


def detect_reply_language(language_hint: object, complaint: str) -> str:
    if isinstance(language_hint, str):
        hint = language_hint.strip().lower()
        if hint == "bn":
            return "bn"
        if hint in {"en", "mixed"}:
            return "en"
    return "bn" if contains_bangla(complaint) else "en"


def normalize_phone(value: object) -> str | None:
    if value is None:
        return None
    digits = re.sub(r"\D", "", str(value))
    if digits.startswith("880"):
        digits = digits[3:]
    if digits.startswith("0"):
        digits = digits[1:]
    if re.fullmatch(r"1\d{9}", digits):
        return digits
    return None


def normalize_counterparty(value: object) -> str | None:
    if value is None:
        return None
    phone = normalize_phone(value)
    if phone:
        return phone
    text = str(value).strip()
    return text.lower() if text else None


def _extract_phones(text: str) -> tuple[set[str], str]:
    phones: set[str] = set()
    for match in PHONE_RE.finditer(text):
        normalized = normalize_phone(match.group(0))
        if normalized:
            phones.add(normalized)
    without_phones = PHONE_RE.sub(" ", text)
    return phones, without_phones


def _extract_amounts(text_without_phones: str) -> set[float]:
    text = re.sub(r"(?<=\d),(?=\d)", "", text_without_phones)
    text = re.sub(r"(?<=\d)(?=[\u0980-\u09ff])", " ", text)
    text = TXN_RE.sub(" ", text)
    amounts: set[float] = set()
    for match in NUMBER_RE.finditer(text):
        raw = match.group(0)
        digits_only = raw.replace(".", "")
        if len(digits_only) >= 10:
            continue
        try:
            amounts.add(float(raw))
        except ValueError:
            continue
    return amounts


def _extract_txn_mentions(text: str, history_ids: Iterable[str]) -> set[str]:
    known = {item.lower(): item for item in history_ids if item}
    mentions: set[str] = set()
    for match in TXN_RE.finditer(text):
        found = known.get(match.group(0).lower())
        if found:
            mentions.add(found.lower())
    return mentions


def infer_transaction_type(normalized: str) -> str | None:
    if any(token in normalized for token in ("cash in", "cash-in", "cashin", "ক্যাশ ইন", "ক্যাশইন")):
        return "cash_in"
    if any(token in normalized for token in ("settlement", "settle", "সেটেলমেন্ট")):
        return "settlement"
    if any(token in normalized for token in ("cash out", "cash-out", "withdraw", "উত্তোলন")):
        return "cash_out"
    if any(
        token in normalized
        for token in ("recharge", "bill", "pay", "paid", "payment", "merchant", "মার্চেন্ট", "বিল")
    ):
        return "payment"
    if any(
        token in normalized
        for token in ("sent", "send", "transfer", "pathaisi", "pathaise", "ট্রান্সফার", "পাঠিয়", "পাঠিয়")
    ):
        return "transfer"
    return None


def normalize_complaint(ticket, transactions) -> NormalizedComplaint:
    original = ticket.complaint
    folded = fold_bangla_digits(original)
    normalized = re.sub(r"\s+", " ", folded.lower()).strip()
    phones, without_phones = _extract_phones(normalized)
    history_ids = [txn.transaction_id for txn in transactions if txn.transaction_id]
    return NormalizedComplaint(
        original=original,
        normalized=normalized,
        reply_language=detect_reply_language(ticket.language, original),
        phones=phones,
        amounts=_extract_amounts(without_phones),
        transaction_mentions=_extract_txn_mentions(normalized, history_ids),
        inferred_type=infer_transaction_type(normalized),
    )
