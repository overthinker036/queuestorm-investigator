from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def post_ticket(complaint, history, **overrides):
    payload = {
        "ticket_id": overrides.pop("ticket_id", "TKT-IMPROVE"),
        "complaint": complaint,
        "transaction_history": history,
    }
    payload.update(overrides)
    response = client.post("/analyze-ticket", json=payload)
    assert response.status_code == 200
    return response.json()


def test_comma_grouped_amounts_match_transactions():
    transfer = post_ticket(
        "I sent 5,000 taka to a wrong number.",
        [
            {
                "transaction_id": "TXN-COMMA-5000",
                "timestamp": "2026-04-14T14:08:22Z",
                "type": "transfer",
                "amount": 5000,
                "counterparty": "+8801719876543",
                "status": "completed",
            }
        ],
    )
    settlement = post_ticket(
        "My merchant settlement of 15,000 taka has not arrived.",
        [
            {
                "transaction_id": "TXN-COMMA-15000",
                "timestamp": "2026-04-14T18:00:00Z",
                "type": "settlement",
                "amount": 15000,
                "counterparty": "MERCHANT-SELF",
                "status": "pending",
            }
        ],
        user_type="merchant",
        channel="merchant_portal",
    )

    assert transfer["relevant_transaction_id"] == "TXN-COMMA-5000"
    assert transfer["evidence_verdict"] == "consistent"
    assert settlement["relevant_transaction_id"] == "TXN-COMMA-15000"
    assert settlement["evidence_verdict"] == "consistent"


def test_merchant_settlement_failed_word_does_not_become_payment_failed():
    payload = post_ticket(
        "My merchant settlement failed to arrive in my account.",
        [
            {
                "transaction_id": "TXN-MERCHANT-FAILED",
                "timestamp": "2026-04-14T18:00:00Z",
                "type": "settlement",
                "amount": 15000,
                "counterparty": "MERCHANT-SELF",
                "status": "pending",
            }
        ],
        user_type="merchant",
        channel="merchant_portal",
    )

    assert payload["case_type"] == "merchant_settlement_delay"
    assert payload["department"] == "merchant_operations"


def test_wrong_transfer_phrasings_route_to_dispute_resolution():
    cases = [
        "I sent 9999 to 01812345678 but it was wrong.",
        "I accidentally sent 9999 to 01812345678.",
        "I sent 9999 to the wrong account.",
        "I sent 9999 to 01812345678 by accident.",
    ]
    for complaint in cases:
        payload = post_ticket(
            complaint,
            [
                {
                    "transaction_id": "TXN-WRONG-PHRASE",
                    "timestamp": "2026-04-14T12:00:00Z",
                    "type": "transfer",
                    "amount": 9999,
                    "counterparty": "+8801812345678",
                    "status": "completed",
                }
            ],
        )

        assert payload["case_type"] == "wrong_transfer", complaint
        assert payload["severity"] == "high"
        assert payload["department"] == "dispute_resolution"
        assert payload["human_review_required"] is True


def test_phishing_precision_keeps_non_social_engineering_out_of_fraud_risk():
    fraud_payload = post_ticket(
        "There was a fraud, money gone from my account.",
        [],
        ticket_id="TKT-FRAUD-WORD",
    )
    otp_payload = post_ticket(
        "I am not getting my OTP for login.",
        [],
        ticket_id="TKT-OTP-MISSING",
    )
    phishing_payload = post_ticket(
        "Someone called me saying they are from bKash and asked for my OTP.",
        [],
        ticket_id="TKT-PHISHING-STILL",
    )

    assert fraud_payload["case_type"] != "phishing_or_social_engineering"
    assert otp_payload["case_type"] != "phishing_or_social_engineering"
    assert phishing_payload["case_type"] == "phishing_or_social_engineering"
    assert phishing_payload["department"] == "fraud_risk"


def test_explicit_wrong_transfer_beats_structural_duplicate_detection():
    payload = post_ticket(
        "I sent 850 to the wrong number by mistake.",
        [
            {
                "transaction_id": "TXN-DUP-WRONG-1",
                "timestamp": "2026-04-14T08:15:30Z",
                "type": "transfer",
                "amount": 850,
                "counterparty": "+8801711111111",
                "status": "completed",
            },
            {
                "transaction_id": "TXN-DUP-WRONG-2",
                "timestamp": "2026-04-14T08:15:42Z",
                "type": "transfer",
                "amount": 850,
                "counterparty": "+8801711111111",
                "status": "completed",
            },
        ],
    )

    assert payload["case_type"] == "wrong_transfer"
    assert payload["department"] == "dispute_resolution"


def test_concatenated_bangla_amount_matches_transaction():
    payload = post_ticket(
        "আমি এজেন্টের কাছে ৫০০০টাকা ক্যাশ ইন করেছি কিন্তু ব্যালেন্সে আসেনি।",
        [
            {
                "transaction_id": "TXN-BN-CONCAT",
                "timestamp": "2026-04-14T09:30:00Z",
                "type": "cash_in",
                "amount": 5000,
                "counterparty": "AGENT-318",
                "status": "pending",
            }
        ],
        language="bn",
    )

    assert payload["relevant_transaction_id"] == "TXN-BN-CONCAT"
    assert payload["case_type"] == "agent_cash_in_issue"


def test_banglish_wrong_transfer_and_recipient_issue_coverage():
    wrong_payload = post_ticket(
        "Ami 1200 taka bhul number e pathaisi.",
        [
            {
                "transaction_id": "TXN-BANGLISH-WRONG",
                "timestamp": "2026-04-14T10:00:00Z",
                "type": "transfer",
                "amount": 1200,
                "counterparty": "+8801712001122",
                "status": "completed",
            }
        ],
    )
    recipient_payload = post_ticket(
        "Ami 700 tk pathaisi but receiver pai nai.",
        [
            {
                "transaction_id": "TXN-BANGLISH-RECEIVE",
                "timestamp": "2026-04-14T10:00:00Z",
                "type": "transfer",
                "amount": 700,
                "counterparty": "+8801812001122",
                "status": "completed",
            }
        ],
    )

    assert wrong_payload["case_type"] == "wrong_transfer"
    assert wrong_payload["relevant_transaction_id"] == "TXN-BANGLISH-WRONG"
    assert recipient_payload["case_type"] == "wrong_transfer"
    assert recipient_payload["relevant_transaction_id"] == "TXN-BANGLISH-RECEIVE"
