"""Score measured metrics against the KPI targets defined in Phase 1.

Later phases write a metrics JSON such as outputs/metrics_phase2.json:
    {"KPI-01": 0.99, "KPI-02": 0.87}
and call evaluate_kpis() to get a pass/fail scorecard.
"""
from __future__ import annotations

from backend.core.models import ProjectConfig


def evaluate_kpis(cfg: ProjectConfig, measured: dict[str, float]) -> list[dict]:
    rows = []
    for k in cfg.kpis:
        value = measured.get(k.id)
        if value is None:
            status = "not measured"
        else:
            status = "met" if k.is_met(float(value)) else "not met"
        rows.append({
            "kpi_id": k.id,
            "name": k.name,
            "target": k.target,
            "direction": k.direction,
            "unit": k.unit,
            "measured": value,
            "status": status,
        })
    return rows


def kpi_summary(rows: list[dict]) -> dict[str, int]:
    out = {"met": 0, "not met": 0, "not measured": 0}
    for r in rows:
        out[r["status"]] += 1
    return out
