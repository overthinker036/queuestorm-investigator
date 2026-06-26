"""Round-3 polish fixes: reply-language on symbols, phishing id, agent-cash-in phrasing."""

from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def _post(complaint, history=None, **extra):
    body = {"ticket_id": "TKT-PL", "complaint": complaint}
    if history is not None:
        body["transaction_history"] = history
    body.update(extra)
    return client.post("/analyze-ticket", json=body)


def _has_bangla(text):
    return any("অ" <= ch <= "হ" for ch in text)


def _txn(tid, amount, cp, ttype="transfer", status="completed", ts="2026-04-14T14:00:00Z"):
    return {
        "transaction_id": tid,
        "timestamp": ts,
        "type": ttype,
        "amount": amount,
        "counterparty": cp,
        "status": status,
    }


# 1) Taka sign / Bangla numerals must NOT force a Bangla reply for an English complaint.
def test_taka_sign_in_english_complaint_stays_english():
    resp = _post(
        "I sent 5000 ৳ to a wrong number",
        [_txn("TXN-1", 5000, "+8801719876543")],
    )
    assert resp.status_code == 200
    assert not _has_bangla(resp.json()["customer_reply"])


def test_bangla_numerals_only_in_english_complaint_stays_english():
    resp = _post(
        "I sent ২০০০ taka to the wrong number",
        [_txn("TXN-1", 2000, "+8801719876543")],
    )
    assert resp.status_code == 200
    assert not _has_bangla(resp.json()["customer_reply"])


# Real Bangla letters still trigger a Bangla reply (regression guard).
def test_real_bangla_letters_still_get_bangla_reply():
    resp = _post(
        "আমি ভুল নম্বরে ৫০০০ টাকা পাঠিয়েছি",
        [_txn("TXN-1", 5000, "+8801719876543")],
    )
    assert resp.status_code == 200
    assert _has_bangla(resp.json()["customer_reply"])


# 2) Phishing must never bind to a transaction id, even if history has a matching amount.
def test_phishing_has_null_relevant_transaction_id_even_with_matching_history():
    resp = _post(
        "Someone called from bKash and asked for my OTP. My 5000 payment also happened today.",
        [_txn("TXN-1", 5000, "MERCHANT-1", "payment", "completed")],
    )
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["case_type"] == "phishing_or_social_engineering"
    assert payload["relevant_transaction_id"] is None
    assert payload["evidence_verdict"] == "insufficient_data"


# 3) "agent didn't give me cash in" -> agent_cash_in_issue.
def test_agent_didnt_give_cash_in_is_agent_case():
    resp = _post(
        "The agent didn't give me cash in of 2000, it is not credited to my balance",
        [_txn("TXN-1", 2000, "AGENT-1", "cash_in", "pending")],
    )
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["case_type"] == "agent_cash_in_issue"
    assert payload["department"] == "agent_operations"
    assert payload["relevant_transaction_id"] == "TXN-1"
