"""Token prices (config/pricing.yaml) and cost calculation."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from backend.core.config_loader import load_yaml

FREE_PROVIDERS = {"extractive"}


class Pricing:
    def __init__(self, config: dict):
        self.currency = config.get("currency", "USD")
        self.as_of = config.get("as_of")
        self.models = config.get("models", {})
        self.default = config.get("default", {"input_per_million": 0, "output_per_million": 0})

    @classmethod
    def load(cls, config_dir: Path) -> "Pricing":
        return cls(load_yaml(Path(config_dir) / "pricing.yaml"))

    def rates(self, model: str) -> dict:
        return self.models.get(model, self.default)

    def estimate(self, model: str, prompt_tokens: int, completion_tokens: int, high: bool = False) -> float:
        r = self.rates(model)
        pin = r.get("high_input_per_million", r["input_per_million"]) if high else r["input_per_million"]
        pout = r.get("high_output_per_million", r["output_per_million"]) if high else r["output_per_million"]
        return (prompt_tokens * pin + completion_tokens * pout) / 1_000_000

    def cost(self, provider: str, model: str, usage: dict, cached: bool = False) -> dict:
        """Cost of one call. Actual (usage.cost from OpenRouter) when available, else estimated.
        Cached calls and the offline answerer cost nothing."""
        p, c = int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0)
        if cached or provider in FREE_PROVIDERS:
            return {"cost": 0.0, "cost_high": 0.0, "basis": "cached" if cached else "free", "billable": False}
        actual: Optional[float] = usage.get("cost")
        if actual is not None:
            return {"cost": float(actual), "cost_high": float(actual), "basis": "actual", "billable": True}
        basis = "estimated_tokens" if usage.get("estimated") else "estimated"      # [D-07]
        return {"cost": self.estimate(model, p, c), "cost_high": self.estimate(model, p, c, high=True),
                "basis": basis, "billable": True}
