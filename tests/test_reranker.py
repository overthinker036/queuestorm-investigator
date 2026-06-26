"""Targeted tests for the transaction reranker (app/matcher.py).

Two layers:
  * Unit  - drive score_transaction / match_transaction / find_structural_duplicate directly.
  * E2E   - drive the same ranking through POST /analyze-ticket.

All timestamps here are timezone-aware (…Z) on purpose.
"""

from fastapi.testclient import TestClient

from app.main import app
from app.matcher import (
    find_structural_duplicate,
    match_transaction,
    normalize_transactions,
    score_transaction,
)
from app.schemas import CaseType
from app.text_norm import normalize_complaint


client = TestClient(app)


class _Ticket:
    """Minimal stand-in for AnalyzeRequest (normalize_complaint only reads these)."""

    def __init__(self, complaint, language=None):
        self.complaint = complaint
        self.language = language


def _norm(complaint, raw_history, language=None):
    txns = normalize_transactions(raw_history)
    normalized = normalize_complaint(_Ticket(complaint, language), txns)
    return normalized, txns


def _txn(tid, amount, cp, ttype="transfer", status="completed", ts="2026-04-14T14:00:00Z"):
    return {
        "transaction_id": tid,
        "timestamp": ts,
        "type": ttype,
        "amount": amount,
        "counterparty": cp,
        "status": status,
    }


# --------------------------------------------------------------------------- #
# Unit: scoring weights
# --------------------------------------------------------------------------- #
def test_amount_only_scores_three_points():
    normalized, txns = _norm("the amount was 5000", [_txn("TXN-1", 5000, "+8801700000001")])
    score = score_transaction(txns[0], normalized)
    assert score.amount_match is True
    assert score.id_match is False and score.phone_match is False
    assert score.base_score == 3.0


def test_phone_match_scores_four_points():
    normalized, txns = _norm(
        "I called 01700000009 about this", [_txn("TXN-1", 10, "+8801700000009")]
    )
    score = score_transaction(txns[0], normalized)
    assert score.phone_match is True
    assert score.base_score == 4.0


def test_explicit_id_mention_scores_five_points():
    normalized, txns = _norm("please check TXN-1", [_txn("TXN-1", 10, "+8801700000001")])
    score = score_transaction(txns[0], normalized)
    assert score.id_match is True
    assert score.base_score == 5.0


# --------------------------------------------------------------------------- #
# Unit: selection precedence id > phone > amount
# --------------------------------------------------------------------------- #
def test_selection_precedence_id_beats_phone_beats_amount():
    history = [
        _txn("TXN-AAA", 111, "+8801700000001"),  # matched by id
        _txn("TXN-BBB", 222, "+8801700000002"),  # matched by phone
        _txn("TXN-CCC", 333, "+8801700000003"),  # matched by amount
    ]
    normalized, txns = _norm(
        "regarding TXN-AAA, I called 01700000002 and the amount was 333", history
    )
    result = match_transaction(CaseType.OTHER, normalized, txns, duplicate=None)
    assert result.selected is not None
    assert result.selected.transaction_id == "TXN-AAA"  # id (5) > phone (4) > amount (3)


# --------------------------------------------------------------------------- #
# Unit: threshold (type/status alone is not enough)
# --------------------------------------------------------------------------- #
def test_below_threshold_returns_no_selection():
    # "transfer" gives type_match (+1) only -> 1.0 < 3.0 -> no hard signal.
    normalized, txns = _norm("I have an issue with my transfer", [_txn("TXN-1", 9999, "+8801700000001")])
    result = match_transaction(CaseType.OTHER, normalized, txns, duplicate=None)
    assert result.selected is None


# --------------------------------------------------------------------------- #
# Unit: recency is the tiebreaker when base scores tie
# --------------------------------------------------------------------------- #
def test_recency_breaks_a_score_tie():
    history = [
        _txn("TXN-OLD", 500, "MERCHANT-1", "payment", "failed", "2026-04-14T10:00:00Z"),
        _txn("TXN-NEW", 500, "MERCHANT-1", "payment", "failed", "2026-04-14T11:00:00Z"),
    ]
    normalized, txns = _norm("my 500 payment failed", history)
    s0, s1 = (score_transaction(t, normalized) for t in txns)
    assert s0.base_score == s1.base_score  # genuine tie
    result = match_transaction(CaseType.PAYMENT_FAILED, normalized, txns, duplicate=None)
    assert result.selected.transaction_id == "TXN-NEW"  # later timestamp wins


# --------------------------------------------------------------------------- #
# Unit: wrong-transfer amount ambiguity -> no guess
# --------------------------------------------------------------------------- #
def test_wrong_transfer_amount_ambiguity_returns_ambiguous():
    history = [
        _txn("TXN-1", 1000, "+8801700000001"),
        _txn("TXN-2", 1000, "+8801700000002"),
    ]
    normalized, txns = _norm("I sent 1000 to the wrong number", history)
    result = match_transaction(CaseType.WRONG_TRANSFER, normalized, txns, duplicate=None)
    assert result.ambiguous is True
    assert result.selected is None


# --------------------------------------------------------------------------- #
# Unit: duplicate override bypasses scoring and picks the later txn
# --------------------------------------------------------------------------- #
def test_duplicate_override_selects_later_transaction():
    history = [
        _txn("TXN-1", 850, "BILLER-DESCO", "payment", "completed", "2026-04-14T08:15:30Z"),
        _txn("TXN-2", 850, "BILLER-DESCO", "payment", "completed", "2026-04-14T08:15:42Z"),
    ]
    normalized, txns = _norm("charged twice", history)
    dup = find_structural_duplicate(txns)
    assert dup is not None
    result = match_transaction(CaseType.DUPLICATE_PAYMENT, normalized, txns, duplicate=dup)
    assert result.duplicate is not None
    assert result.selected.transaction_id == "TXN-2"  # the later / suspected duplicate


# --------------------------------------------------------------------------- #
# Unit: a selected transaction always carries a real id (never invented)
# --------------------------------------------------------------------------- #
def test_selection_without_id_is_dropped_to_null():
    normalized, txns = _norm("the amount was 5000", [_txn(None, 5000, "+8801700000001")])
    result = match_transaction(CaseType.OTHER, normalized, txns, duplicate=None)
    assert result.selected is None


# --------------------------------------------------------------------------- #
# E2E: the same ranking through the HTTP API
# --------------------------------------------------------------------------- #
def _post(complaint, history, **extra):
    body = {"ticket_id": "TKT-RR", "complaint": complaint, "transaction_history": history}
    body.update(extra)
    return client.post("/analyze-ticket", json=body)


def test_e2e_id_mention_beats_amount_match():
    history = [
        _txn("TXN-PICK", 700, "+8801700000001"),
        _txn("TXN-AMOUNT", 999, "+8801700000002"),
    ]
    resp = _post("issue with TXN-PICK, the amount 999 looks off", history)
    assert resp.status_code == 200
    assert resp.json()["relevant_transaction_id"] == "TXN-PICK"


def test_e2e_phone_match_beats_amount_match():
    history = [
        _txn("TXN-PHONE", 100, "+8801799999999"),
        _txn("TXN-AMOUNT", 4321, "+8801700000002"),
    ]
    resp = _post("I sent money to 01799999999 by mistake, amount around 4321", history)
    assert resp.status_code == 200
    assert resp.json()["relevant_transaction_id"] == "TXN-PHONE"


def test_e2e_recency_tiebreak_picks_latest():
    history = [
        _txn("TXN-OLD", 1200, "MERCHANT-1", "payment", "failed", "2026-04-14T10:00:00Z"),
        _txn("TXN-NEW", 1200, "MERCHANT-1", "payment", "failed", "2026-04-14T12:00:00Z"),
    ]
    resp = _post("my 1200 mobile recharge failed but balance deducted", history)
    assert resp.status_code == 200
    assert resp.json()["relevant_transaction_id"] == "TXN-NEW"


def test_e2e_below_threshold_returns_null_and_insufficient():
    resp = _post("I have a general question about my transfer", [_txn("TXN-1", 9999, "+8801700000001")])
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["relevant_transaction_id"] is None
    assert payload["evidence_verdict"] == "insufficient_data"


def test_e2e_selected_id_always_exists_in_history():
    history = [_txn("TXN-1", 500, "MERCHANT-1", "payment", "failed")]
    resp = _post("paid 500 and it failed but balance deducted", history)
    assert resp.status_code == 200
    selected = resp.json()["relevant_transaction_id"]
    assert selected is None or selected in {t["transaction_id"] for t in history}
