"""Generate the five Phase 1 deliverables (+ M1 sign-off) as Markdown from config/*.yaml.

YAML is the single source of truth: edit config, re-run, and docs stay in sync.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

from backend.core.models import ProjectConfig
from backend.core.paths import DOCS_DIR
from .project_planner import mermaid_gantt, schedule
from .traceability import build_traceability
from .validator import ValidationReport


# ---------------------------------------------------------------- helpers
def md_table(headers: list[str], rows: list[list]) -> str:
    def cell(v) -> str:
        if isinstance(v, (list, tuple)):
            v = ", ".join(map(str, v))
        return str(v).replace("|", "\\|").replace("\n", " ")
    out = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    out += ["| " + " | ".join(cell(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def header(cfg: ProjectConfig, title: str) -> str:
    p = cfg.project["project"]
    return (f"# {title}\n\n"
            f"**Project:** {p['name']} ({p['code']})  \n"
            f"**Phase:** {p['phase']}  \n"
            f"**Version:** {p['version']}  |  **Owner:** {p['owner']}  |  "
            f"**Generated:** {date.today().isoformat()}\n\n---\n")


def bullets(items) -> str:
    return "\n".join(f"- {i}" for i in items)


# ---------------------------------------------------------------- 1. BRD
def business_requirements(cfg: ProjectConfig) -> str:
    pj = cfg.project
    s = [header(cfg, "Business Requirement Document")]
    s.append("## 1. Problem Statement\n\n" + pj["problem_statement"].strip() + "\n")
    s.append("## 2. Clinical Document Processing Challenges\n\n" + md_table(
        ["ID", "Challenge", "Detail"],
        [[c["id"], c["title"], c["detail"]] for c in pj["challenges"]]))
    s.append("\n## 3. Business Objectives\n\n" + md_table(
        ["ID", "Objective"], [[o["id"], o["text"]] for o in pj["objectives"]]))
    s.append("\n## 4. Supported Document Types\n\n" + md_table(
        ["Type", "Priority", "Description", "Key entities"],
        [[d.name, d.priority, d.description, d.key_entities] for d in cfg.document_types]))
    s.append(f"\nSupported file formats: {', '.join(cfg.supported_file_formats)}\n")
    s.append("## 5. Scope\n\n### In scope\n" + bullets(pj["scope"]["in_scope"]) +
             "\n\n### Out of scope\n" + bullets(pj["scope"]["out_of_scope"]) + "\n")
    s.append("## 6. Stakeholders\n\n" + md_table(
        ["Role", "Interest"], [[x["role"], x["interest"]] for x in pj["stakeholders"]]))
    s.append("\n## 7. Assumptions\n\n" + bullets(pj["assumptions"]))
    s.append("\n\n## 8. Constraints\n\n" + bullets(pj["constraints"]))
    s.append("\n\n## 9. Success Criteria and KPIs\n\n" + md_table(
        ["ID", "KPI", "Formula", "Target", "Better", "Measured from"],
        [[k.id, k.name, k.formula, k.target, k.direction, k.measured_from] for k in cfg.kpis]))
    return "\n".join(s) + "\n"


# ---------------------------------------------------------------- 2. FRs
def functional_requirements(cfg: ProjectConfig) -> str:
    s = [header(cfg, "Functional Requirements")]
    for cat, title in [("ingestion", "Document Ingestion Use Cases"),
                       ("question_answering", "Question-Answering Use Cases")]:
        s.append(f"## {title}\n\n" + md_table(
            ["ID", "Title", "Actor", "Priority", "Document types", "Flow", "Output"],
            [[u.id, u.title, u.actor, u.priority, u.document_types, u.flow, u.output]
             for u in cfg.use_cases if u.category == cat]) + "\n")
    s.append("## Functional Requirements\n\n" + md_table(
        ["ID", "Title", "Description", "Priority", "Use cases", "Agent", "Acceptance criterion"],
        [[f.id, f.title, f.description, f.priority, f.use_cases, f.agent, f.acceptance]
         for f in cfg.functional_requirements]) + "\n")
    s.append("## Non-Functional Requirements\n\n" + md_table(
        ["ID", "Category", "Requirement"],
        [[n.id, n.category, n.text] for n in cfg.non_functional_requirements]) + "\n")
    trace = build_traceability(cfg)
    s.append("## Traceability Matrix\n\n" + md_table(
        ["Requirement", "Use cases", "Agent", "KPIs", "Document types"],
        [[t["requirement_id"], t["use_cases"], t["agent_name"], t["kpis"], t["document_types"]]
         for t in trace]) + "\n")
    s.append("Priorities use MoSCoW: Must / Should / Could / Won't.\n")
    return "\n".join(s)


# ---------------------------------------------------------------- 3. HLA
def high_level_architecture(cfg: ProjectConfig) -> str:
    s = [header(cfg, "High-Level Architecture")]
    s.append("## 1. Architecture Overview\n\n"
             "A file-based pipeline of five specialised agents sharing one state object. "
             "Documents are read from `data/inbox/`, processed by the agents in order, and every "
             "intermediate and final result is written to `outputs/` as JSON/CSV. "
             "No database or container infrastructure is used.\n")
    s.append("```mermaid\nflowchart LR\n"
             "    IN[(data/inbox<br/>TXT / PDF / DOCX)] --> A1\n"
             "    subgraph Agents[Five-Agent Pipeline]\n"
             "        A1[AG-1 Intake &<br/>Classification] --> A2[AG-2 Section &<br/>Entity Extraction]\n"
             "        A2 --> A3[AG-3 Retrieval]\n"
             "        Q([Reviewer question]) --> A3\n"
             "        A3 --> A4[AG-4 Question<br/>Answering]\n"
             "        A4 --> A5[AG-5 Validation<br/>& Review]\n"
             "        A5 -. low confidence .-> HR{{Human review flag}}\n"
             "    end\n"
             "    A2 --> F1[(outputs/documents/*.json<br/>text, type, sections, entities)]\n"
             "    A3 --> F3[(outputs/index/*<br/>from Phase 3)]\n"
             "    A5 --> F4[(outputs/answers/*.json)]\n"
             "```\n")
    s.append("## 2. Five-Agent Architecture\n\n" + md_table(
        ["ID", "Agent", "Responsibility", "Inputs", "Outputs", "Tools (baseline -> advanced)"],
        [[a.id, a.name, a.responsibility, a.inputs, a.outputs, a.tools] for a in cfg.agents]) + "\n")
    s.append("## 3. Orchestration\n\n" + bullets(
        [f"**{k.replace('_', ' ')}**: {v}" for k, v in cfg.orchestration.items()]) + "\n")
    s.append("## 4. Two Main Flows\n\n"
             "**Ingestion flow (offline):** AG-1 -> AG-2 -> AG-3 builds document records, "
             "entities and the retrieval index.\n\n"
             "**Question flow (on request):** question -> AG-3 retrieve -> AG-4 answer with "
             "citations -> AG-5 validate -> answer JSON with `review_required`.\n")
    s.append("## 5. Folder Layout\n\n```text\n"
             "Clinical_NLP/\n"
             "|-- config/            YAML: requirements, agents, KPIs, plan (source of truth)\n"
             "|-- docs/              Generated Phase 1 deliverables (Markdown)\n"
             "|-- data/\n"
             "|   |-- samples/       Synthetic sample documents\n"
             "|   `-- inbox/         Files to process\n"
             "|-- outputs/           All run outputs (JSON / CSV / index files)\n"
             "|-- backend/\n"
             "|   |-- core/          Paths, config loader, models, file store\n"
             "|   |-- planning/      Validator, traceability, KPI evaluator, doc generator\n"
             "|   |-- agents/        Agent contracts, five agents, orchestrator\n"
             "|   `-- run_phase1.py  Phase 1 command-line entry point\n"
             "`-- tests/             pytest suite\n```\n")
    return "\n".join(s)


# ---------------------------------------------------------------- 4. TDD
def technical_design(cfg: ProjectConfig) -> str:
    s = [header(cfg, "Technical Design Document")]
    s.append("## 1. Technology Stack\n\n" + md_table(
        ["Layer", "Choice", "Reason", "Phase"],
        [[t.layer, t.choice, t.reason, t.phase] for t in cfg.tech_stack]) + "\n")
    s.append("## 2. Module Design\n\n" + md_table(
        ["Module", "Purpose"],
        [["backend/core/paths.py", "All folder paths, created on demand"],
         ["backend/core/config_loader.py", "Loads config/*.yaml into typed dataclasses"],
         ["backend/core/models.py", "Dataclasses: DocumentType, UseCase, FR, AgentSpec, KPI, ..."],
         ["backend/core/file_store.py", "JSON/CSV/Markdown persistence under outputs/"],
         ["backend/planning/validator.py", "Completeness and consistency checks for M1"],
         ["backend/planning/traceability.py", "FR -> use case -> agent -> KPI matrix"],
         ["backend/planning/kpi_evaluator.py", "Scores measured metrics against KPI targets"],
         ["backend/planning/project_planner.py", "Dated schedule and Mermaid Gantt"],
         ["backend/planning/doc_generator.py", "Renders the Phase 1 documents"],
         ["backend/agents/contracts.py", "Shared DocumentState and BaseAgent interface"],
         ["backend/agents/*_agent.py", "One class per agent (baseline logic in Phase 1)"],
         ["backend/agents/orchestrator.py", "Sequential runner; replaced by LangGraph in Phase 4"]]) + "\n")
    s.append("## 3. Shared State Contract\n\n"
             "All agents read and write one `DocumentState` dataclass "
             "(this maps 1:1 to the LangGraph state in Phase 4).\n\n" + md_table(
        ["Field", "Type", "Written by"],
        [["doc_id, file_path, raw_text", "str", "AG-1"],
         ["document_type, type_confidence", "str, float", "AG-1"],
         ["sections", "list[Section]", "AG-2"],
         ["entities", "list[Entity]", "AG-2"],
         ["question", "str | None", "caller"],
         ["retrieved_chunks", "list[Chunk]", "AG-3"],
         ["answer, citations", "str, list[Citation]", "AG-4"],
         ["confidence, review_required, review_reason", "float, bool, str", "AG-5"],
         ["trace", "list[dict] (agent, seconds, notes)", "every agent"]]) + "\n")
    s.append("## 4. Agent Interface\n\n```python\nclass BaseAgent(ABC):\n"
             "    agent_id: str\n    name: str\n\n"
             "    def __call__(self, state: DocumentState) -> DocumentState:\n"
             "        # times the step and appends to state.trace\n"
             "        ...\n\n    @abstractmethod\n"
             "    def run(self, state: DocumentState) -> DocumentState: ...\n```\n")
    s.append("## 5. File Storage Design\n\n" + md_table(
        ["Path", "Format", "Content"],
        [["outputs/documents/<doc_id>.json", "JSON", "Text, type, sections, entities"],
         ["outputs/answers/<doc_id>_<n>.json", "JSON", "Question, answer, citations, review flag"],
         ["outputs/index/", "FAISS/TF-IDF files", "Retrieval index (Phase 3)"],
         ["outputs/phase1/traceability_matrix.csv", "CSV", "Requirement traceability"],
         ["outputs/phase1/validation_report.json", "JSON", "M1 validation result"],
         ["outputs/phase1/project_schedule.json", "JSON", "Dated plan"],
         ["outputs/phase1/kpi_scorecard_template.csv", "CSV", "KPI scorecard used in later phases"]]) + "\n")
    s.append("## 6. Error Handling and Logging\n\n" + bullets([
        "Unreadable files are skipped and logged with a reason; the run continues (KPI-01).",
        "Every agent step appends {agent, seconds, notes} to `state.trace` for timing (KPI-08).",
        "Python `logging` writes to console and `outputs/run.log`.",
    ]) + "\n")
    s.append("\n## 7. Testing Strategy\n\n" + bullets([
        "Config validation tests: ids unique, references resolve, coverage complete.",
        "Agent unit tests on synthetic samples, one per agent.",
        "End-to-end smoke test: sample file -> validated answer JSON.",
        "KPI evaluation tests for 'higher' and 'lower is better' targets.",
    ]) + "\n")
    return "\n".join(s)


# ---------------------------------------------------------------- 5. Plan
def project_plan(cfg: ProjectConfig) -> str:
    rows = schedule(cfg)
    s = [header(cfg, "Initial Project Plan")]
    s.append("## 1. Schedule\n\n" + md_table(
        ["Phase", "Week", "Dates", "Name", "Objective", "Milestone"],
        [[r["phase"], r["week"], f"{r['start']} to {r['end']}", r["name"], r["objective"], r["milestone"]]
         for r in rows]) + "\n")
    s.append("## 2. Timeline\n\n" + mermaid_gantt(rows) + "\n")
    s.append("## 3. Deliverables by Phase\n\n" + "\n".join(
        f"**Phase {r['phase']} - {r['name']}**\n{bullets(r['deliverables'])}\n" for r in rows))
    s.append("## 4. Phase 1 Activities (Week 1)\n\n" + md_table(
        ["#", "Activity", "Output"],
        [[1, "Identify clinical document processing challenges", "BRD section 2"],
         [2, "Identify supported document types", "config/document_types.yaml, BRD section 4"],
         [3, "Define ingestion and question-answering use cases", "config/use_cases.yaml"],
         [4, "Define the five-agent architecture", "config/agents.yaml, HLA"],
         [5, "Select the technology stack", "config/tech_stack.yaml, TDD"],
         [6, "Define initial success criteria and KPIs", "config/kpis.yaml, BRD section 9"]]) + "\n")
    s.append("## 5. Risks\n\n" + md_table(
        ["ID", "Risk", "Impact", "Mitigation"],
        [[r["id"], r["risk"], r["impact"], r["mitigation"]] for r in cfg.project["risks"]]) + "\n")
    return "\n".join(s)


# ---------------------------------------------------------------- M1
def m1_signoff(cfg: ProjectConfig, report: ValidationReport, out_dir: Path = DOCS_DIR) -> str:
    s = [header(cfg, "Milestone M1 - Requirements Approval")]
    status = "READY FOR APPROVAL" if report.passed else "BLOCKED - fix errors below"
    s.append(f"## Automated validation: **{status}**\n")
    s.append(md_table(["Item", "Count"], [[k.replace("_", " "), v] for k, v in report.stats.items()]))
    if report.errors:
        s.append("\n### Errors\n" + bullets(report.errors))
    if report.warnings:
        s.append("\n### Warnings\n" + bullets(report.warnings))
    s.append("\n## Deliverable checklist\n")
    for f in ["01_business_requirements.md", "02_functional_requirements.md",
              "03_high_level_architecture.md", "04_technical_design.md", "05_project_plan.md"]:
        exists = (out_dir / f).exists()
        s.append(f"- [{'x' if exists else ' '}] {f}")
    s.append("\n## Approval\n\n" + md_table(
        ["Role", "Name", "Decision", "Date"],
        [["Project owner", cfg.project["project"]["owner"], "", ""],
         ["Clinical reviewer (SME)", "", "", ""]]))
    return "\n".join(s) + "\n"


# ---------------------------------------------------------------- runner
def generate_all_docs(cfg: ProjectConfig, report: ValidationReport, out_dir: Path = DOCS_DIR) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    docs = {
        "01_business_requirements.md": business_requirements(cfg),
        "02_functional_requirements.md": functional_requirements(cfg),
        "03_high_level_architecture.md": high_level_architecture(cfg),
        "04_technical_design.md": technical_design(cfg),
        "05_project_plan.md": project_plan(cfg),
    }
    written = []
    for name, text in docs.items():
        p = out_dir / name
        p.write_text(text, encoding="utf-8")
        written.append(p)
    p = out_dir / "06_milestone_M1_signoff.md"     # last, so the checklist sees the others
    p.write_text(m1_signoff(cfg, report, out_dir), encoding="utf-8")
    written.append(p)
    return written
