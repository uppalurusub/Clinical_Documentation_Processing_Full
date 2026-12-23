"""Requirement traceability matrix: FR -> use case -> agent -> KPI -> document types."""
from __future__ import annotations

from backend.core.models import ProjectConfig
from .validator import kpi_refs


def build_traceability(cfg: ProjectConfig) -> list[dict[str, str]]:
    uc_map = {u.id: u for u in cfg.use_cases}
    refs = kpi_refs(cfg)
    rows = []
    for fr in cfg.functional_requirements:
        dtypes: set[str] = set()
        for uc in fr.use_cases:
            dtypes.update(uc_map[uc].document_types)
        rows.append({
            "requirement_id": fr.id,
            "title": fr.title,
            "priority": fr.priority,
            "use_cases": "; ".join(fr.use_cases),
            "agent_id": fr.agent,
            "agent_name": cfg.agent(fr.agent).name,
            "kpis": "; ".join(refs[fr.id]) or "-",
            "document_types": "all" if "all" in dtypes else "; ".join(sorted(dtypes)),
            "acceptance": fr.acceptance,
        })
    return rows
