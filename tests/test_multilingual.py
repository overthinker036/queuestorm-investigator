from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def has_bangla(text):
    return any("\u0980" <= char <= "\u09ff" for char in text)


def test_bangla_digits_are_folded_and_auto_reply_language_is_bangla():
    response = client.post(
        "/analyze-ticket",
        json={
            "ticket_id": "TKT-BN-DIGITS",
            "complaint": "আমি এজেন্টের কাছে ২০০০ টাকা ক্যাশ ইন করেছি কিন্তু ব্যালেন্সে আসেনি।",
            "transaction_history": [
                {
                    "transaction_id": "TXN-BN1",
                    "timestamp": "2026-04-14T09:30:00Z",
                    "type": "cash_in",
                    "amount": 2000,
                    "counterparty": "AGENT-318",
                    "status": "pending",
                }
            ],
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["relevant_transaction_id"] == "TXN-BN1"
    assert has_bangla(payload["customer_reply"])


def test_language_hint_bn_forces_bangla_reply():
    response = client.post(
        "/analyze-ticket",
        json={
            "ticket_id": "TKT-BN-HINT",
            "language": "bn",
            "complaint": "I sent 5000 taka to a wrong number.",
            "transaction_history": [
                {
                    "transaction_id": "TXN-BN2",
                    "timestamp": "2026-04-14T14:08:22Z",
                    "type": "transfer",
                    "amount": 5000,
                    "counterparty": "+8801719876543",
                    "status": "completed",
                }
            ],
        },
    )

    assert response.status_code == 200
    assert has_bangla(response.json()["customer_reply"])
