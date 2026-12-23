"""Checks that the Phase 1 requirement set is complete and consistent.

Errors block milestone M1; warnings are shown for review.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

from backend.core.models import ProjectConfig

KPI_REF = re.compile(r"KPI-\d{2}")
VALID_PRIORITIES = {"Must", "Should", "Could", "Won't"}


@dataclass
class ValidationReport:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    stats: dict[str, int] = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        return not self.errors


def _dupes(ids: list[str]) -> list[str]:
    return [i for i, n in Counter(ids).items() if n > 1]


def kpi_refs(cfg: ProjectConfig) -> dict[str, list[str]]:
    """Map requirement id -> KPI ids mentioned in its acceptance/text."""
    refs = {fr.id: KPI_REF.findall(fr.acceptance) for fr in cfg.functional_requirements}
    refs.update({nfr.id: KPI_REF.findall(nfr.text) for nfr in cfg.non_functional_requirements})
    return refs


def validate(cfg: ProjectConfig) -> ValidationReport:
    r = ValidationReport()
    type_ids = {d.id for d in cfg.document_types}
    uc_ids = {u.id for u in cfg.use_cases}
    agent_ids = {a.id for a in cfg.agents}
    kpi_ids = {k.id for k in cfg.kpis}

    # 1. Unique ids
    for label, ids in [
        ("document type", [d.id for d in cfg.document_types]),
        ("use case", [u.id for u in cfg.use_cases]),
        ("functional requirement", [f.id for f in cfg.functional_requirements]),
        ("agent", [a.id for a in cfg.agents]),
        ("KPI", [k.id for k in cfg.kpis]),
    ]:
        for d in _dupes(ids):
            r.errors.append(f"Duplicate {label} id: {d}")

    # 2. Scope rules from the brief
    if len(cfg.document_types) != 8:
        r.errors.append(f"Expected 8 document types, found {len(cfg.document_types)}")
    if len(cfg.agents) != 5:
        r.errors.append(f"Expected 5 agents, found {len(cfg.agents)}")
    if cfg.project["project"].get("storage_mode") != "files_only":
        r.errors.append("storage_mode must be 'files_only' (no database)")

    # 3. Use cases reference real document types
    for uc in cfg.use_cases:
        for t in uc.document_types:
            if t != "all" and t not in type_ids:
                r.errors.append(f"{uc.id} references unknown document type '{t}'")
        if uc.priority not in VALID_PRIORITIES:
            r.errors.append(f"{uc.id} has invalid priority '{uc.priority}'")
    for cat in ("ingestion", "question_answering"):
        if not any(u.category == cat for u in cfg.use_cases):
            r.errors.append(f"No use cases defined for category '{cat}'")

    # 4. Requirements trace to use cases, agents and KPIs
    refs = kpi_refs(cfg)
    for fr in cfg.functional_requirements:
        if fr.agent not in agent_ids:
            r.errors.append(f"{fr.id} assigned to unknown agent '{fr.agent}'")
        for uc in fr.use_cases:
            if uc not in uc_ids:
                r.errors.append(f"{fr.id} references unknown use case '{uc}'")
        if fr.priority not in VALID_PRIORITIES:
            r.errors.append(f"{fr.id} has invalid priority '{fr.priority}'")
        for k in refs[fr.id]:
            if k not in kpi_ids:
                r.errors.append(f"{fr.id} references unknown KPI '{k}'")
        if not fr.acceptance.strip():
            r.errors.append(f"{fr.id} has no acceptance criterion")

    # 5. Coverage checks
    covered_ucs = {uc for fr in cfg.functional_requirements for uc in fr.use_cases}
    for uc in uc_ids - covered_ucs:
        r.errors.append(f"Use case {uc} is not covered by any functional requirement")
    for ag in agent_ids - {fr.agent for fr in cfg.functional_requirements}:
        r.errors.append(f"Agent {ag} has no functional requirement")
    for dt in cfg.document_types:
        if not any("all" in u.document_types or dt.id in u.document_types for u in cfg.use_cases):
            r.errors.append(f"Document type {dt.id} has no use case")

    referenced_kpis = {k for ks in refs.values() for k in ks}
    for k in sorted(kpi_ids - referenced_kpis):
        r.warnings.append(f"{k} is not referenced by any requirement (tracked at project level)")

    # 6. KPI sanity
    for k in cfg.kpis:
        if k.direction not in ("higher", "lower"):
            r.errors.append(f"{k.id} direction must be 'higher' or 'lower'")
        if k.unit == "ratio" and not 0 <= float(k.target) <= 1:
            r.errors.append(f"{k.id} ratio target must be between 0 and 1")

    r.stats = {
        "document_types": len(cfg.document_types),
        "use_cases": len(cfg.use_cases),
        "functional_requirements": len(cfg.functional_requirements),
        "non_functional_requirements": len(cfg.non_functional_requirements),
        "agents": len(cfg.agents),
        "kpis": len(cfg.kpis),
    }
    return r
