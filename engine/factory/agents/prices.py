"""Standard API list prices in USD per million tokens, December 2026.

https://developers.openai.com/api/docs/pricing and individual model pages
https://platform.claude.com/docs/en/about-claude/pricing

Turn totals do not identify individual request lengths, service tiers or cache
lifetimes. Estimate at short-context rates with standard short cache writes.
"""

# Ordinary input, cache read, output. Short cache writes cost 1.25 times ordinary input.
RATES = {
    "gpt-6.3-astra": (8, 0.40, 40),
    "gpt-6.2-astra": (8, 0.40, 40),
    "gpt-6.2-sol": (2, 0.10, 10),
    "gpt-6.1-sol": (2, 0.10, 10),
    "gpt-6.1-terra": (1, 0.05, 5),
    "gpt-6-luna": (0.10, 0.01, 0.50),
    "gpt-6-astra": (10, 1, 50),
    "gpt-6-sol": (2, 0.20, 10),
    "gpt-5.5": (5, 0.50, 30),
    "gpt-5.4": (2.50, 0.25, 15),
    "gpt-5.3-codex": (1.75, 0.175, 14),
    "claude-fable-5-2": (8, 0.20, 40),
    "claude-opus-5-6": (4, 0.20, 20),
    "claude-opus-5-5": (4, 0.20, 20),
    "claude-sonnet-5-6": (2, 0.10, 10),
    "claude-sonnet-5-5": (2, 0.10, 10),
    "claude-haiku-5-5": (0.10, 0.01, 0.50),
    "claude-opus-4-6": (5, 0.50, 25),
    "claude-sonnet-4-6": (3, 0.30, 15),
    "claude-haiku-4-5": (1, 0.10, 5),
}


def estimate(turn, model=None) -> float | None:
    if turn["cost_usd"] is not None or turn["input_tokens"] is None or turn["output_tokens"] is None:
        return None
    rates = RATES.get(turn["model_seen"] or turn["model"] or model)
    if not rates:
        return None
    ordinary, reads, output = rates
    cached = min(turn["cached_tokens"] or 0, turn["input_tokens"])
    fresh = turn["input_tokens"] - cached
    written = min(turn["cache_write_tokens"] or 0, fresh)
    return ((fresh + 0.25 * written) * ordinary + cached * reads + turn["output_tokens"] * output) / 1_000_000
