from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from app.schemas import CaseType
from app.text_norm import normalize_counterparty


@dataclass(frozen=True)
class Txn:
    transaction_id: str | None
    timestamp: str | None
    parsed_timestamp: datetime | None
    type: str | None
    amount: float | None
    counterparty: str | None
    normalized_counterparty: str | None
    status: str | None
    index: int


@dataclass(frozen=True)
class DuplicateCandidate:
    first: Txn
    second: Txn


@dataclass(frozen=True)
class ScoreDetails:
    txn: Txn
    base_score: float
    id_match: bool
    phone_match: bool
    amount_match: bool
    type_match: bool
    status_match: bool


@dataclass(frozen=True)
class MatchResult:
    selected: Txn | None
    ambiguous: bool = False
    duplicate: DuplicateCandidate | None = None
    scores: tuple[ScoreDetails, ...] = ()


def _to_str(value: object) -> str | None:
    if value is None or isinstance(value, (dict, list, tuple, set)):
        return None
    text = str(value).strip()
    return text or None


def _coerce_amount(value: object) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _parse_timestamp(value: object) -> datetime | None:
    text = _to_str(value)
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def normalize_transactions(raw_history: Any) -> list[Txn]:
    if not isinstance(raw_history, list):
        return []
    txns: list[Txn] = []
    for index, item in enumerate(raw_history):
        if not isinstance(item, dict):
            continue
        transaction_id = _to_str(item.get("transaction_id"))
        counterparty = _to_str(item.get("counterparty"))
        txns.append(
            Txn(
                transaction_id=transaction_id,
                timestamp=_to_str(item.get("timestamp")),
                parsed_timestamp=_parse_timestamp(item.get("timestamp")),
                type=(_to_str(item.get("type")) or "").lower() or None,
                amount=_coerce_amount(item.get("amount")),
                counterparty=counterparty,
                normalized_counterparty=normalize_counterparty(counterparty),
                status=(_to_str(item.get("status")) or "").lower() or None,
                index=index,
            )
        )
    return txns


def _recency_key(txn: Txn) -> tuple[int, float, int]:
    if txn.parsed_timestamp:
        return (1, txn.parsed_timestamp.timestamp(), txn.index)
    return (0, float(txn.index), txn.index)


def _same_short_window(left: Txn, right: Txn) -> bool:
    if left.parsed_timestamp and right.parsed_timestamp:
        return abs((right.parsed_timestamp - left.parsed_timestamp).total_seconds()) <= 300
    return abs(right.index - left.index) <= 1


def find_structural_duplicate(transactions: list[Txn]) -> DuplicateCandidate | None:
    candidates = [
        txn
        for txn in transactions
        if txn.amount is not None and txn.normalized_counterparty and txn.transaction_id
    ]
    best: DuplicateCandidate | None = None
    for idx, left in enumerate(candidates):
        for right in candidates[idx + 1 :]:
            if left.amount != right.amount:
                continue
            if left.normalized_counterparty != right.normalized_counterparty:
                continue
            if not _same_short_window(left, right):
                continue
            ordered = sorted((left, right), key=_recency_key)
            candidate = DuplicateCandidate(first=ordered[0], second=ordered[1])
            if best is None or _recency_key(candidate.second) > _recency_key(best.second):
                best = candidate
    return best


def _amount_matches(txn: Txn, amounts: set[float]) -> bool:
    if txn.amount is None:
        return False
    return any(abs(txn.amount - amount) < 0.000001 for amount in amounts)


def score_transaction(txn: Txn, normalized) -> ScoreDetails:
    id_match = bool(txn.transaction_id and txn.transaction_id.lower() in normalized.transaction_mentions)
    phone_match = bool(
        txn.normalized_counterparty
        and txn.normalized_counterparty in normalized.phones
    )
    amount_match = _amount_matches(txn, normalized.amounts)
    type_match = bool(normalized.inferred_type and txn.type == normalized.inferred_type)
    text = normalized.normalized
    failed_mentioned = any(token in text for token in ("failed", "ফেল", "ব্যর্থ"))
    not_received_mentioned = any(
        token in text
        for token in (
            "not received",
            "didn't get",
            "did not get",
            "not get",
            "balance e ase ni",
            "আসেনি",
            "পায়নি",
            "পায়নি",
            "pending",
        )
    )
    status_match = bool(
        (failed_mentioned and txn.status == "failed")
        or (not_received_mentioned and txn.status in {"pending", "failed"})
    )
    base_score = 0.0
    if id_match:
        base_score += 5.0
    if phone_match:
        base_score += 4.0
    if amount_match:
        base_score += 3.0
    if type_match:
        base_score += 1.0
    if status_match:
        base_score += 1.0
    return ScoreDetails(
        txn=txn,
        base_score=base_score,
        id_match=id_match,
        phone_match=phone_match,
        amount_match=amount_match,
        type_match=type_match,
        status_match=status_match,
    )


def _is_wrong_transfer_amount_ambiguous(case_type: CaseType, scores: list[ScoreDetails]) -> bool:
    if case_type != CaseType.WRONG_TRANSFER:
        return False
    amount_matches = [score for score in scores if score.amount_match]
    if len(amount_matches) < 2:
        return False
    return not any(score.id_match or score.phone_match for score in amount_matches)


def match_transaction(case_type: CaseType, normalized, transactions: list[Txn], duplicate: DuplicateCandidate | None) -> MatchResult:
    # Phishing/social-engineering is a safety report, not a transaction dispute: never bind it
    # to a transaction id even when an unrelated history entry happens to match.
    if case_type == CaseType.PHISHING_OR_SOCIAL_ENGINEERING:
        return MatchResult(selected=None)
    if not transactions:
        return MatchResult(selected=None)

    scores = [score_transaction(txn, normalized) for txn in transactions]

    if case_type == CaseType.DUPLICATE_PAYMENT and duplicate:
        return MatchResult(selected=duplicate.second, duplicate=duplicate, scores=tuple(scores))

    if _is_wrong_transfer_amount_ambiguous(case_type, scores):
        return MatchResult(selected=None, ambiguous=True, scores=tuple(scores))

    if not scores:
        return MatchResult(selected=None)
    top_score = max(score.base_score for score in scores)
    if top_score < 3.0:
        return MatchResult(selected=None, scores=tuple(scores))

    candidates = [score.txn for score in scores if score.base_score == top_score]
    selected = max(candidates, key=_recency_key)
    if not selected.transaction_id:
        return MatchResult(selected=None, scores=tuple(scores))
    return MatchResult(selected=selected, scores=tuple(scores))
