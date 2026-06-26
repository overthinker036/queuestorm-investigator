from fastapi.testclient import TestClient

from app.main import app
from app.schemas import CaseType, Department, EvidenceVerdict, Severity


client = TestClient(app)


def test_health_and_root():
    assert client.get("/health").status_code == 200
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/").json() == {"status": "ok"}


def test_valid_request_returns_required_schema_fields_and_enums():
    response = client.post(
        "/analyze-ticket",
        json={
            "ticket_id": "TKT-OK",
            "complaint": "I paid 500 taka and the payment failed but balance deducted.",
            "transaction_history": [
                {
                    "transaction_id": "TXN-OK1",
                    "timestamp": "2026-04-14T10:00:00Z",
                    "type": "payment",
                    "amount": 500,
                    "counterparty": "MERCHANT-1",
                    "status": "failed",
                }
            ],
        },
    )

    assert response.status_code == 200
    payload = response.json()
    required = {
        "ticket_id",
        "relevant_transaction_id",
        "evidence_verdict",
        "case_type",
        "severity",
        "department",
        "agent_summary",
        "recommended_next_action",
        "customer_reply",
        "human_review_required",
        "confidence",
        "reason_codes",
    }
    assert required.issubset(payload.keys())
    assert payload["evidence_verdict"] in {item.value for item in EvidenceVerdict}
    assert payload["case_type"] in {item.value for item in CaseType}
    assert payload["severity"] in {item.value for item in Severity}
    assert payload["department"] in {item.value for item in Department}


def test_missing_required_fields_return_400():
    assert client.post("/analyze-ticket", json={"ticket_id": "TKT"}).status_code == 400
    assert client.post("/analyze-ticket", json={"complaint": "hello"}).status_code == 400


def test_invalid_json_and_non_object_body_return_400():
    response = client.post(
        "/analyze-ticket",
        content="{not json",
        headers={"content-type": "application/json"},
    )

    assert response.status_code == 400
    assert response.json() == {"error": "invalid request body"}
    assert client.post("/analyze-ticket", json=[]).status_code == 400


def test_empty_complaint_returns_422():
    response = client.post(
        "/analyze-ticket",
        json={"ticket_id": "TKT-EMPTY", "complaint": "   "},
    )

    assert response.status_code == 422
    assert response.json() == {"error": "complaint must not be empty"}


def test_optional_fields_with_odd_values_do_not_400():
    response = client.post(
        "/analyze-ticket",
        json={
            "ticket_id": "TKT-ODD",
            "complaint": "Something is wrong with my money.",
            "language": 123,
            "channel": {"unexpected": True},
            "user_type": ["customer"],
            "transaction_history": "not-a-list",
            "metadata": "not-an-object",
            "ignored": "field",
        },
    )

    assert response.status_code == 200
