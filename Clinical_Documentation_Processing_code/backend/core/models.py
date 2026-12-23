"""Typed models for the Phase 1 planning artefacts (built from YAML)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class DocumentType:
    id: str
    name: str
    priority: str
    description: str
    typical_sections: list[str]
    key_entities: list[str]
    keywords: list[str]


@dataclass
class UseCase:
    id: str
    category: str
    title: str
    actor: str
    priority: str
    document_types: list[str]
    flow: str
    output: str


@dataclass
class FunctionalRequirement:
    id: str
    title: str
    description: str
    priority: str
    use_cases: list[str]
    agent: str
    acceptance: str


@dataclass
class NonFunctionalRequirement:
    id: str
    category: str
    text: str


@dataclass
class AgentSpec:
    id: str
    name: str
    class_name: str
    responsibility: str
    inputs: list[str]
    outputs: list[str]
    tools: list[str]


@dataclass
class KPI:
    id: str
    name: str
    formula: str
    target: float
    direction: str          # "higher" or "lower" is better
    unit: str
    measured_from: str

    def is_met(self, value: float) -> bool:
        return value >= self.target if self.direction == "higher" else value <= self.target


@dataclass
class TechChoice:
    layer: str
    choice: str
    reason: str
    phase: int


@dataclass
class PhasePlan:
    phase: int
    week: int
    name: str
    objective: str
    deliverables: list[str]
    milestone: str
    duration_weeks: int = 1


@dataclass
class ProjectConfig:
    """Everything Phase 1 defines, loaded from config/*.yaml."""
    project: dict[str, Any]
    document_types: list[DocumentType]
    supported_file_formats: list[str]
    use_cases: list[UseCase]
    functional_requirements: list[FunctionalRequirement]
    non_functional_requirements: list[NonFunctionalRequirement]
    agents: list[AgentSpec]
    orchestration: dict[str, str]
    kpis: list[KPI]
    tech_stack: list[TechChoice]
    plan_start_date: str
    phases: list[PhasePlan]
    extras: dict[str, Any] = field(default_factory=dict)

    # convenience lookups
    def doc_type(self, type_id: str) -> DocumentType:
        return next(d for d in self.document_types if d.id == type_id)

    def agent(self, agent_id: str) -> AgentSpec:
        return next(a for a in self.agents if a.id == agent_id)
