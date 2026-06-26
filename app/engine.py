from app.classifier import classify
from app.decision import decide
from app.llm import maybe_rephrase_agent_summary
from app.matcher import match_transaction, normalize_transactions
from app.replies import render_response
from app.text_norm import normalize_complaint


def analyze(ticket):
    transactions = normalize_transactions(ticket.transaction_history)
    normalized = normalize_complaint(ticket, transactions)
    classification = classify(ticket, normalized, transactions)
    match = match_transaction(
        classification.case_type,
        normalized,
        transactions,
        classification.duplicate,
    )
    decision = decide(ticket, classification.case_type, match, transactions)
    response = render_response(ticket, normalized, classification.case_type, decision, match)
    response.agent_summary = maybe_rephrase_agent_summary(response.agent_summary)
    return response
