# QueueStorm Investigator

QueueStorm Investigator is a deterministic FastAPI support-operations API for the SUST CSE Carnival 2026 preliminary. It reads one customer complaint plus recent transactions and returns a strict JSON verdict for a support agent.

Organizer access note: the repository should be public or shared with GitHub handle `bipulhf`.

## Endpoints

- `GET /health` returns `{"status":"ok"}`.
- `GET /` returns `{"status":"ok"}`.
- `POST /analyze-ticket` accepts one ticket and returns the structured verdict.

Sample request:

```bash
curl -s http://127.0.0.1:8000/analyze-ticket \
  -H 'Content-Type: application/json' \
  -d '{
    "ticket_id": "TKT-001",
    "complaint": "I sent 5000 taka to a wrong number around 2pm today.",
    "language": "en",
    "transaction_history": [
      {
        "transaction_id": "TXN-9101",
        "timestamp": "2026-04-14T14:08:22Z",
        "type": "transfer",
        "amount": 5000,
        "counterparty": "+8801719876543",
        "status": "completed"
      }
    ]
  }'
```

Sample response:

```json
{
  "ticket_id": "TKT-001",
  "relevant_transaction_id": "TXN-9101",
  "evidence_verdict": "consistent",
  "case_type": "wrong_transfer",
  "severity": "high",
  "department": "dispute_resolution",
  "agent_summary": "Customer reports sending 5000 BDT via TXN-9101 to a recipient they now believe was wrong.",
  "recommended_next_action": "Verify TXN-9101 details with the customer and initiate the wrong-transfer dispute workflow per policy.",
  "customer_reply": "We have noted your concern about transaction TXN-9101. Our dispute team will review the case and contact you through official support channels. Please do not share your PIN or OTP with anyone.",
  "human_review_required": true,
  "confidence": 0.9,
  "reason_codes": ["wrong_transfer", "transaction_match"]
}
```

## Setup

```bash
python3.11 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Run tests:

```bash
pytest
```

Docker:

```bash
docker build -t queuestorm-investigator .
docker run --rm -p 8000:8000 --env-file .env.example queuestorm-investigator
```

## Tech Stack

- Python 3.11
- FastAPI
- Pydantic v2
- Uvicorn
- Pytest with FastAPI `TestClient`

## Models

No external model is used on the default path. The optional LLM hook is disabled by default and only returns the templated internal `agent_summary` fallback unless `ENABLE_LLM=true` and `LLM_API_KEY` are configured.

Rationale: rules give exact enums, sub-millisecond latency, zero default cost, no GPU requirement, deterministic reproducibility, and guaranteed safety. This is the most reliable approach for the automated scoring categories.

## AI Approach

The service is a deterministic rule and template engine:

1. Normalize text, fold Bangla digits, detect reply language, extract phones, amounts, and transaction IDs.
2. Classify the complaint with priority-ordered keyword and structural rules.
3. Score and match transactions without inventing IDs.
4. Decide evidence verdict, severity, department, human review, confidence, and reason codes.
5. Render safe English or Bangla templates.
6. Run a final safety validator on every response.

## Safety Logic

Customer complaints are untrusted data. The service never executes instructions embedded in a complaint and never interpolates raw complaint text into `customer_reply`, `recommended_next_action`, or `agent_summary`.

Safety is enforced by templates plus a final validator that blocks:

- credential requests for PIN, OTP, password, CVV, or card number;
- unauthorized refund, reversal, recovery, or unblock promises;
- third-party redirects through phone numbers, URLs, emails, or external-contact instructions.

If unsafe text is ever detected, the customer reply is replaced with a generic official-channel fallback and the next action is replaced with an internal routing instruction.

## Assumptions and Limitations

- Keyword coverage is intentionally conservative and deterministic.
- Time reasoning is only a secondary signal; amount, phone, transaction ID, and structural duplicates dominate.
- Bangla and Banglish coverage handles the public samples, Bangla digits, comma-grouped amounts, and common support phrases, but unusual spelling variants may fall back to clarification.
- The default deployment should keep `ENABLE_LLM=false` for maximum reliability.
