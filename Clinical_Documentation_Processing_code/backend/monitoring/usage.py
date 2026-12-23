"""Token usage and cost tracking from the LLM call log (outputs/llm_calls/<date>.jsonl).

Every LLM call made by the Answer Generation and Validation Agent is already logged there with its
provider, model, token usage, latency and cache flag. This module reads those files and aggregates
them - no database.
"""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from .pricing import Pricing


class UsageTracker:
    def __init__(self, outputs_dir: Path, pricing: Pricing):
        self.dir = Path(outputs_dir) / "llm_calls"
        self.pricing = pricing

    def calls(self, days: Optional[int] = None) -> list[dict]:
        if not self.dir.exists():
            return []
        since = (datetime.now(timezone.utc) - timedelta(days=days)).date() if days else None
        out = []
        for f in sorted(self.dir.glob("*.jsonl")):
            try:
                if since and date.fromisoformat(f.stem) < since:
                    continue
            except ValueError:
                continue
            for line in f.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                r = json.loads(line)
                u = r.get("usage") or {}
                cost = self.pricing.cost(r.get("provider", ""), r.get("model", ""), u, bool(r.get("cached")))
                out.append({"at": r.get("at"), "day": (r.get("at") or "")[:10], "run_id": r.get("run_id"),
                            "provider": r.get("provider"), "model": r.get("model"), "cached": bool(r.get("cached")),
                            "prompt_tokens": int(u.get("prompt_tokens") or 0),
                            "completion_tokens": int(u.get("completion_tokens") or 0),
                            "latency": float(r.get("latency") or 0.0), "attempts": r.get("attempts", 1),
                            "prompt_version": r.get("prompt_version"), **cost})
        return out

    @staticmethod
    def _sum(rows: list[dict]) -> dict:
        billable = [r for r in rows if r["billable"]]
        cached = [r for r in rows if r["cached"]]
        return {
            "calls": len(rows), "billable_calls": len(billable), "cached_calls": len(cached),
            "prompt_tokens": sum(r["prompt_tokens"] for r in billable),
            "completion_tokens": sum(r["completion_tokens"] for r in billable),
            "total_tokens": sum(r["prompt_tokens"] + r["completion_tokens"] for r in billable),
            "tokens_saved_by_cache": sum(r["prompt_tokens"] + r["completion_tokens"] for r in cached),
            "cost": round(sum(r["cost"] for r in rows), 6),
            "cost_high": round(sum(r["cost_high"] for r in rows), 6),
            "actual_cost_calls": sum(r["basis"] == "actual" for r in rows),
            "estimated_token_calls": sum(r["basis"] == "estimated_tokens" for r in rows),
            "avg_prompt_tokens": round(sum(r["prompt_tokens"] for r in billable) / len(billable), 1) if billable else 0,
            "avg_completion_tokens": round(sum(r["completion_tokens"] for r in billable) / len(billable), 1) if billable else 0,
            "avg_latency": round(sum(r["latency"] for r in billable) / len(billable), 3) if billable else 0,
        }

    def summary(self, days: Optional[int] = None, group_by: Optional[str] = None) -> dict:
        rows = self.calls(days)
        out = {"currency": self.pricing.currency, "prices_as_of": self.pricing.as_of, "days": days,
               "totals": self._sum(rows)}
        if group_by:
            groups = defaultdict(list)
            for r in rows:
                groups[r.get(group_by) or "-"].append(r)
            out["group_by"] = group_by
            out["groups"] = {k: self._sum(v) for k, v in sorted(groups.items())}
        t = out["totals"]
        per_call = t["cost"] / t["billable_calls"] if t["billable_calls"] else 0.0
        out["cost_per_billable_call"] = round(per_call, 8)
        return out

    def projection(self, queries_per_day: int, days: Optional[int] = None) -> dict:
        """Monthly cost for a given volume, from the average cost per answered query so far."""
        s = self.summary(days)["totals"]
        per = s["cost"] / s["billable_calls"] if s["billable_calls"] else 0.0
        per_high = s["cost_high"] / s["billable_calls"] if s["billable_calls"] else 0.0
        return {"queries_per_day": queries_per_day, "avg_cost_per_query": round(per, 8),
                "monthly_cost": round(per * queries_per_day * 30, 4),
                "monthly_cost_high": round(per_high * queries_per_day * 30, 4),
                "based_on_calls": s["billable_calls"], "currency": self.pricing.currency}
