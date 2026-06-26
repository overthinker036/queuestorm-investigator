import os


def maybe_rephrase_agent_summary(summary: str) -> str:
    """Optional hook, disabled by default. Safety-critical fields never call this."""
    enabled = os.getenv("ENABLE_LLM", "false").strip().lower() == "true"
    if not enabled or not os.getenv("LLM_API_KEY"):
        return summary
    return summary
