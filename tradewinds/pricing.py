"""API list prices (USD per million tokens) used to estimate cost per game. Read from each provider's official
pricing page on 2026-12-01; standard tier, short-context rates (every Shipwreck prompt is ~4-6k tokens).
Update this table when prices change; the report shows the date. Cost is an estimate at list price: free tiers,
discounts and batch pricing are not applied."""
from __future__ import annotations

PRICES_AS_OF = "2026-12-01"
SOURCES = {
    "openai": "https://developers.openai.com/api/docs/pricing",
    "gemini": "https://aistudio.google.com/docs/pricing",
    "meta": "https://dev.meta.ai/docs/pricing-rate-limits",
    "anthropic": "https://platform.claude.com/docs/en/about-claude/pricing",
}
# model: (input, output, cache read, cache write)
PRICES = {
    "gpt-6.2-sol": (2.00, 10.00, 0.10, 2.50),            # short context <=272K; cache write = "30m write"
    "gpt-5.4-mini": (0.75, 4.50, 0.075, None),
    "gemini-3.5-flash-lite": (0.30, 2.50, 0.03, None),   # output includes thinking tokens
    "muse-spark-1.3": (1.25, 4.25, 0.15, None),          # standard mode
    "muse-wonder-1.0": (4.00, 20.00, 0.20, None),
    "claude-haiku-5-5": (0.10, 0.50, 0.01, 0.125),       # prompts up to 100k tokens; 5-minute cache write
    "claude-sonnet-5-5": (2.00, 10.00, 0.10, 2.50),      # 5-minute cache write
    "claude-opus-5-5": (4.00, 20.00, 0.20, 5.00),        # cache write assumed at the standard 1.25x input rate
}


def game_cost(model: str, usage: dict | None) -> float | None:
    """Estimated USD for one game from its logged token usage; None if the model has no price entry."""
    p = PRICES.get(model)
    if not p or not usage:
        return None
    inp, out, cread, cwrite = p
    return (usage.get("input_tokens", 0) * inp + usage.get("output_tokens", 0) * out
            + usage.get("cache_read_input_tokens", 0) * cread
            + usage.get("cache_creation_input_tokens", 0) * (cwrite if cwrite is not None else inp)) / 1e6
