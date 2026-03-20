"""Provider pricing database and model equivalence mapping."""

# Pricing per 1M tokens (input/output) in USD
PROVIDER_PRICING = {
    "openai": {
        "gpt-4o": {"input": 2.50, "output": 10.00},
        "gpt-4o-mini": {"input": 0.15, "output": 0.60},
        "gpt-4-turbo": {"input": 10.00, "output": 30.00},
        "gpt-3.5-turbo": {"input": 0.50, "output": 1.50},
        "text-embedding-3-small": {"input": 0.02, "output": 0.0},
        "text-embedding-3-large": {"input": 0.13, "output": 0.0},
    },
    "anthropic": {
        "claude-sonnet-4-5": {"input": 3.00, "output": 15.00},
        "claude-haiku-3.5": {"input": 0.80, "output": 4.00},
        "claude-opus-4": {"input": 15.00, "output": 75.00},
    },
    "google": {
        "gemini-2.0-flash": {"input": 0.10, "output": 0.40},
        "gemini-2.0-flash-lite": {"input": 0.02, "output": 0.10},
        "gemini-1.5-pro": {"input": 1.25, "output": 5.00},
    },
    "cohere": {
        "command-r-plus": {"input": 2.50, "output": 10.00},
        "command-r": {"input": 0.15, "output": 0.60},
        "embed-english-v3.0": {"input": 0.10, "output": 0.0},
    },
    "togetherai": {
        "meta-llama/Llama-3.1-70B-Instruct": {"input": 0.88, "output": 0.88},
        "meta-llama/Llama-3.1-8B-Instruct": {"input": 0.18, "output": 0.18},
        "mistralai/Mixtral-8x7B-Instruct-v0.1": {"input": 0.60, "output": 0.60},
    },
}

# Model equivalence mapping (same capability tier)
MODEL_EQUIVALENCES = {
    "gpt-4o": ["claude-sonnet-4-5", "gemini-1.5-pro", "command-r-plus"],
    "claude-sonnet-4-5": ["gpt-4o", "gemini-1.5-pro", "command-r-plus"],
    "gpt-4o-mini": ["claude-haiku-3.5", "gemini-2.0-flash", "command-r", "meta-llama/Llama-3.1-8B-Instruct"],
    "claude-haiku-3.5": ["gpt-4o-mini", "gemini-2.0-flash", "command-r"],
    "text-embedding-3-small": ["embed-english-v3.0"],
    "text-embedding-3-large": ["embed-english-v3.0"],
}


def get_model_pricing(provider: str, model: str) -> dict | None:
    """Get pricing for a specific model."""
    return PROVIDER_PRICING.get(provider, {}).get(model)


def get_equivalent_models(model: str) -> list[dict]:
    """Get equivalent models with pricing from other providers."""
    equivalents = MODEL_EQUIVALENCES.get(model, [])
    results = []

    for eq_model in equivalents:
        for provider, models in PROVIDER_PRICING.items():
            if eq_model in models:
                results.append({
                    "provider": provider,
                    "model": eq_model,
                    "pricing": models[eq_model],
                })
                break

    return results


def get_all_providers() -> list[str]:
    """Get list of all supported providers."""
    return list(PROVIDER_PRICING.keys())
