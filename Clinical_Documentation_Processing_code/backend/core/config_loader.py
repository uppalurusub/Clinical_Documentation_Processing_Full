"""Load config/*.yaml into a single ProjectConfig object."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from .models import (
    KPI, AgentSpec, DocumentType, FunctionalRequirement, NonFunctionalRequirement,
    PhasePlan, ProjectConfig, TechChoice, UseCase,
)
from .paths import CONFIG_DIR


def load_yaml(path: Path) -> dict[str, Any]:
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def load_project_config(config_dir: Path = CONFIG_DIR) -> ProjectConfig:
    proj = load_yaml(config_dir / "project.yaml")
    dtypes = load_yaml(config_dir / "document_types.yaml")
    ucs = load_yaml(config_dir / "use_cases.yaml")
    reqs = load_yaml(config_dir / "requirements.yaml")
    agents = load_yaml(config_dir / "agents.yaml")
    kpis = load_yaml(config_dir / "kpis.yaml")
    stack = load_yaml(config_dir / "tech_stack.yaml")
    plan = load_yaml(config_dir / "plan.yaml")["plan"]

    return ProjectConfig(
        project=proj,
        document_types=[DocumentType(**d) for d in dtypes["document_types"]],
        supported_file_formats=dtypes["supported_file_formats"],
        use_cases=[UseCase(**u) for u in ucs["use_cases"]],
        functional_requirements=[FunctionalRequirement(**r) for r in reqs["functional_requirements"]],
        non_functional_requirements=[NonFunctionalRequirement(**r) for r in reqs["non_functional_requirements"]],
        agents=[AgentSpec(**a) for a in agents["agents"]],
        orchestration=agents.get("orchestration", {}),
        kpis=[KPI(**k) for k in kpis["kpis"]],
        tech_stack=[TechChoice(**t) for t in stack["tech_stack"]],
        plan_start_date=str(plan["start_date"]),
        phases=[PhasePlan(**p) for p in plan["phases"]],
    )
