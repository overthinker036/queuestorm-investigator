# QueueStorm Investigator Runbook

## Local Run

```bash
python3.11 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Health check:

```bash
curl -s http://127.0.0.1:8000/health
```

Expected:

```json
{"status":"ok"}
```

Analyze a ticket:

```bash
curl -s http://127.0.0.1:8000/analyze-ticket \
  -H 'Content-Type: application/json' \
  -d '{
    "ticket_id": "TKT-003",
    "complaint": "I tried to pay 1200 taka for my mobile recharge but the app showed failed. But my balance was deducted!",
    "transaction_history": [
      {
        "transaction_id": "TXN-9301",
        "timestamp": "2026-04-14T16:00:00Z",
        "type": "payment",
        "amount": 1200,
        "counterparty": "MERCHANT-MOBILE-OP",
        "status": "failed"
      }
    ]
  }'
```

Run tests:

```bash
pytest
```

## Docker

```bash
docker build -t queuestorm-investigator .
docker run --rm -p 8000:8000 --env-file .env.example queuestorm-investigator
```

Health check:

```bash
curl -s http://127.0.0.1:8000/health
```

## Environment Variables

- `PORT`: server port, default `8000`.
- `ENABLE_LLM`: default `false`; keep disabled for preliminary deployment.
- `LLM_API_KEY`: optional; unused when LLM is disabled.
- `LLM_MODEL`: optional model name for a future summary-only LLM hook.

## Deployment Guidance

The judge harness expects `GET /health` to return `{"status":"ok"}` within 60 seconds of service start and `POST /analyze-ticket` to respond within 30 seconds. This service is CPU-trivial and should respond well below those limits.

Use an always-on host when possible: Railway, Fly.io, Koyeb, a small VM/EC2, or Render paid. Avoid sleeping free tiers during judging. If a sleeping tier is unavoidable, configure an external keep-alive ping every 5-10 minutes across the judging window.

Bind to `0.0.0.0` and honor the injected `PORT`:

```bash
uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --workers 2
```

Submit the live URL plus the repository. A Docker image is optional but useful for redeployment.
