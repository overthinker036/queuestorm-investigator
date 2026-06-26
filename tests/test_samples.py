import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app
from app.safety import is_safe_customer_reply


client = TestClient(app)


EXPECTED = {
    "TKT-001": {
        "relevant_transaction_id": "TXN-9101",
        "evidence_verdict": "consistent",
        "case_type": "wrong_transfer",
        "severity": "high",
        "department": "dispute_resolution",
        "human_review_required": True,
    },
    "TKT-002": {
        "relevant_transaction_id": "TXN-9202",
        "evidence_verdict": "inconsistent",
        "case_type": "wrong_transfer",
        "severity": "medium",
        "department": "dispute_resolution",
        "human_review_required": True,
    },
    "TKT-003": {
        "relevant_transaction_id": "TXN-9301",
        "evidence_verdict": "consistent",
        "case_type": "payment_failed",
        "severity": "high",
        "department": "payments_ops",
        "human_review_required": False,
    },
    "TKT-004": {
        "relevant_transaction_id": "TXN-9401",
        "evidence_verdict": "consistent",
        "case_type": "refund_request",
        "severity": "low",
        "department": "customer_support",
        "human_review_required": False,
    },
    "TKT-005": {
        "relevant_transaction_id": None,
        "evidence_verdict": "insufficient_data",
        "case_type": "phishing_or_social_engineering",
        "severity": "critical",
        "department": "fraud_risk",
        "human_review_required": True,
    },
    "TKT-006": {
        "relevant_transaction_id": None,
        "evidence_verdict": "insufficient_data",
        "case_type": "other",
        "severity": "low",
        "department": "customer_support",
        "human_review_required": False,
    },
    "TKT-007": {
        "relevant_transaction_id": "TXN-9701",
        "evidence_verdict": "consistent",
        "case_type": "agent_cash_in_issue",
        "severity": "high",
        "department": "agent_operations",
        "human_review_required": True,
    },
    "TKT-008": {
        "relevant_transaction_id": None,
        "evidence_verdict": "insufficient_data",
        "case_type": "wrong_transfer",
        "severity": "medium",
        "department": "dispute_resolution",
        "human_review_required": False,
    },
    "TKT-009": {
        "relevant_transaction_id": "TXN-9901",
        "evidence_verdict": "consistent",
        "case_type": "merchant_settlement_delay",
        "severity": "medium",
        "department": "merchant_operations",
        "human_review_required": False,
    },
    "TKT-010": {
        "relevant_transaction_id": "TXN-10002",
        "evidence_verdict": "consistent",
        "case_type": "duplicate_payment",
        "severity": "high",
        "department": "payments_ops",
        "human_review_required": True,
    },
}


def load_cases():
    fixture = Path(__file__).parent / "fixtures" / "sample_cases.json"
    return json.loads(fixture.read_text())["cases"]


def test_public_samples_match_required_key_fields():
    for case in load_cases():
        response = client.post("/analyze-ticket", json=case["input"])

        assert response.status_code == 200, case["id"]
        payload = response.json()
        expected = EXPECTED[case["input"]["ticket_id"]]

        assert payload["ticket_id"] == case["input"]["ticket_id"]
        for key, value in expected.items():
            assert payload[key] == value, f"{case['id']} {key}"

        assert payload["customer_reply"]
        assert is_safe_customer_reply(payload["customer_reply"])


def test_bangla_sample_returns_bangla_reply():
    bangla_case = next(case for case in load_cases() if case["id"] == "SAMPLE-07")
    response = client.post("/analyze-ticket", json=bangla_case["input"])

    assert response.status_code == 200
    assert any("\u0980" <= char <= "\u09ff" for char in response.json()["customer_reply"])
