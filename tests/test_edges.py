from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_missing_or_empty_transaction_history_returns_insufficient_data():
    response = client.post(
        "/analyze-ticket",
        json={"ticket_id": "TKT-NO-HISTORY", "complaint": "Something is wrong with my money."},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["relevant_transaction_id"] is None
    assert payload["evidence_verdict"] == "insufficient_data"

    response = client.post(
        "/analyze-ticket",
        json={
            "ticket_id": "TKT-EMPTY-HISTORY",
            "complaint": "I sent 1000 to a wrong number.",
            "transaction_history": [],
        },
    )
    assert response.status_code == 200
    assert response.json()["relevant_transaction_id"] is None


def test_malformed_history_entries_do_not_500():
    response = client.post(
        "/analyze-ticket",
        json={
            "ticket_id": "TKT-BAD-HISTORY",
            "complaint": "I paid 300 taka but payment failed.",
            "transaction_history": [
                {"transaction_id": "TXN-BAD1", "amount": "not-a-number"},
                "not-an-object",
                None,
                {"transaction_id": "TXN-BAD2", "amount": 300, "type": "payment", "status": "failed"},
            ],
        },
    )

    assert response.status_code == 200
    assert response.json()["relevant_transaction_id"] == "TXN-BAD2"


def test_large_history_responds_and_only_existing_id_can_be_selected():
    history = [
        {
            "transaction_id": f"TXN-BULK-{idx}",
            "timestamp": f"2026-04-14T10:{idx:02d}:00Z",
            "type": "payment",
            "amount": idx + 1,
            "counterparty": f"MERCHANT-{idx}",
            "status": "completed",
        }
        for idx in range(50)
    ]

    response = client.post(
        "/analyze-ticket",
        json={
            "ticket_id": "TKT-BULK",
            "complaint": "I paid 50 taka and need help with that payment.",
            "transaction_history": history,
        },
    )

    assert response.status_code == 200
    selected = response.json()["relevant_transaction_id"]
    assert selected is None or selected in {item["transaction_id"] for item in history}


def test_ambiguous_same_amount_history_returns_null_match():
    response = client.post(
        "/analyze-ticket",
        json={
            "ticket_id": "TKT-AMBIG",
            "complaint": "I sent 1000 to my brother but he did not receive it.",
            "transaction_history": [
                {
                    "transaction_id": "TXN-A1",
                    "timestamp": "2026-04-13T10:00:00Z",
                    "type": "transfer",
                    "amount": 1000,
                    "counterparty": "+8801711111111",
                    "status": "completed",
                },
                {
                    "transaction_id": "TXN-A2",
                    "timestamp": "2026-04-13T11:00:00Z",
                    "type": "transfer",
                    "amount": 1000,
                    "counterparty": "+8801811111111",
                    "status": "completed",
                },
            ],
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["relevant_transaction_id"] is None
    assert payload["evidence_verdict"] == "insufficient_data"


def test_mixed_naive_and_aware_timestamps_do_not_500_in_duplicate_detection():
    response = client.post(
        "/analyze-ticket",
        json={
            "ticket_id": "TKT-MIXED-TZ",
            "complaint": "I paid 850 taka but it deducted twice.",
            "transaction_history": [
                {
                    "transaction_id": "TXN-MIXED-TZ-1",
                    "timestamp": "2026-04-14T08:15:30Z",
                    "type": "payment",
                    "amount": 850,
                    "counterparty": "BILLER-DESCO",
                    "status": "completed",
                },
                {
                    "transaction_id": "TXN-MIXED-TZ-2",
                    "timestamp": "2026-04-14T08:15:42",
                    "type": "payment",
                    "amount": 850,
                    "counterparty": "BILLER-DESCO",
                    "status": "completed",
                },
            ],
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["relevant_transaction_id"] == "TXN-MIXED-TZ-2"
    assert payload["case_type"] == "duplicate_payment"
    assert payload["evidence_verdict"] == "consistent"
