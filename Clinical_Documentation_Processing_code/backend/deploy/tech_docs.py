"""Technical documentation, generated from the code and configuration so it stays current.

    python -m backend.deploy.tech_docs        # docs/29_technical_documentation.md

Sections that come from code: module map (docstrings), agents (config/agents.yaml), graph (EDGES),
configuration reference (the Settings class + config/pilot.env), KPIs (config/kpis.yaml), stack
(config/tech_stack.yaml), tests (pytest collection), known limitations (config/defects.yaml).
"""
from __future__ import annotations

import ast
import subprocess
import sys
from collections import Counter
from pathlib import Path

import yaml

from backend.core.paths import CONFIG_DIR, DOCS_DIR, PROJECT_ROOT


def _y(name: str) -> dict:
    return yaml.safe_load((CONFIG_DIR / name).read_text(encoding="utf-8"))


def _doc_first_line(path: Path) -> str:
    try:
        doc = ast.get_docstring(ast.parse(path.read_text(encoding="utf-8")))
    except (SyntaxError, UnicodeDecodeError):
        return ""
    return (doc or "").strip().splitlines()[0] if doc else ""


def module_map() -> list[str]:
    rows = ["| package / module | purpose |", "|---|---|"]
    backend = PROJECT_ROOT / "backend"
    for pkg in sorted(p for p in backend.iterdir() if p.is_dir() and (p / "__init__.py").exists()):
        rows.append(f"| **`backend/{pkg.name}/`** | {_doc_first_line(pkg / '__init__.py')} |")
        for mod in sorted(pkg.glob("*.py")):
            if mod.name == "__init__.py":
                continue
            line = _doc_first_line(mod)
            if line:
                rows.append(f"| `{pkg.name}/{mod.name}` | {line.replace('|', '/')} |")
    return rows


def _settings_rows() -> list[str]:
    from backend.core.settings import Settings
    from backend.deploy.configure import read_env
    pilot = read_env(CONFIG_DIR / "pilot.env")
    rows = ["| environment variable | default | pilot value | description |", "|---|---|---|---|"]
    for name, f in Settings.model_fields.items():
        env = "OPENROUTER_API_KEY" if name == "openrouter_api_key" else f"CNLP_{name.upper()}"
        default = f.default
        if isinstance(default, Path):
            try:
                default = default.relative_to(PROJECT_ROOT).as_posix()
            except ValueError:
                default = str(default)
        if name == "openrouter_api_key":
            default = "(empty)"
        default = "" if default is None else str(default).replace("|", "/")
        if len(default) > 40:
            default = default[:40] + "..."
        desc = (f.description or "").replace("|", "/")
        rows.append(f"| `{env}` | `{default}` | {('`' + pilot[env] + '`') if env in pilot else ''} | {desc} |")
    return rows


def _test_counts() -> Counter:
    try:
        out = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider"],
                             cwd=PROJECT_ROOT, capture_output=True, text=True, timeout=300).stdout
    except (OSError, subprocess.TimeoutExpired):
        return Counter()
    c = Counter()
    for line in out.splitlines():
        if "::" in line:
            parts = line.split("::")[0].split("/")
            c["unit" if "unit" in parts else "integration" if "integration" in parts
              else "e2e" if "e2e" in parts else "regression"] += 1
    return c


ARCH = """```mermaid
flowchart LR
    U[Clinician / reviewer<br/>demo page /demo] --> API
    C[Scripts and tools<br/>curl, Python, Postman] --> API
    subgraph APP [Clinical NLP API - one uvicorn process]
      API[FastAPI routers<br/>/api/v1/...] --> SVC[Services<br/>documents, rag, graph,<br/>search, monitoring, evaluation]
      SVC --> G[LangGraph Clinical RAG graph<br/>AG-1 intake - AG-2 extraction - AG-3 retrieval<br/>AG-4 answer - AG-5 validation]
      G --> EMB[Sentence Transformers<br/>all-MiniLM-L6-v2, local]
      SVC --> MON[Monitoring<br/>tokens, cost, latency]
    end
    G -->|HTTPS, chat/completions| OR[(OpenRouter<br/>Llama 3.3 70B Instruct)]
    subgraph ST [Persistent storage - files only, CNLP_STORAGE_DIR]
      UP[uploads/<br/>original files]
      OUT[outputs/<br/>documents JSON, chunks JSONL,<br/>graph runs, LLM calls, metrics, evaluations]
      VS[vector_store/<br/>embedded ChromaDB]
      BK[backups/<br/>zip snapshots]
      MD[models/<br/>classifier, embedding cache]
    end
    SVC --> UP & OUT
    G --> VS
    G --> MD
```"""

STORAGE = [
    ("uploads/<doc_id>.<ext>", "original uploaded file", "binary (PDF/TXT/DOCX)"),
    ("outputs/documents/<doc_id>.json", "document record: metadata, pages, sections, entities, classification", "JSON"),
    ("outputs/chunks/<doc_id>.jsonl", "chunks with character offsets, pages and section", "JSON Lines"),
    ("outputs/graph_runs/<run_id>.json", "every ingest and question: route, timings, answer, citations", "JSON"),
    ("outputs/llm_calls/<date>.jsonl", "every LLM call: model, usage (actual or estimated), latency", "JSON Lines"),
    ("outputs/llm_cache/<hash>.json", "cached LLM answers (same prompt -> no new cost)", "JSON"),
    ("outputs/metrics/requests-<date>.jsonl", "every HTTP request: route, status, milliseconds", "JSON Lines"),
    ("outputs/evaluations/", "evaluation runs + history.jsonl (KPI trend)", "JSON / CSV / JSONL"),
    ("outputs/api.log", "application log", "text"),
    ("outputs/.storage.lock", "which process uses the storage (one server only)", "JSON"),
    ("vector_store/chroma.sqlite3 + segment folders", "embedded ChromaDB: chunk and document vectors", "ChromaDB files"),
    ("vector_store/index_manifest.json", "indexed documents, content hash, embedding model fingerprint", "JSON"),
    ("models/document_classifier.pkl", "TF-IDF + logistic regression classifier", "pickle"),
    ("models/embeddings/", "Sentence Transformers model cache (offline after first download)", "model files"),
    ("backups/backup_<time>.zip", "snapshot of uploads, outputs and vector_store with SHA-256 manifest", "zip"),
]


def render() -> str:
    agents = _y("agents.yaml")
    kpis = _y("kpis.yaml")["kpis"]
    stack = _y("tech_stack.yaml")["tech_stack"]
    defects = _y("defects.yaml")
    from backend.graph.builder import EDGES, NODE_INFO, mermaid
    tests = _test_counts()
    version = (PROJECT_ROOT / "VERSION").read_text(encoding="utf-8").strip()
    md = ["# Technical documentation", "",
          f"Clinical NLP version {version}. Generated by `python -m backend.deploy.tech_docs` from the code and "
          "`config/` - regenerate after changes.", "",
          "## 1. Purpose and scope", "",
          "A multi-agent system that reads clinical documents (clinical reports, lab reports, discharge "
          "summaries, prescriptions, medical histories, trial protocols, case report forms, imaging reports), "
          "extracts sections and entities, indexes them for semantic search, and answers questions with a "
          "large language model - every answer quoted, cited to file, page and sentence, and checked before it is "
          "returned.", "",
          "Pilot constraints by design: **files only** (no database server), **no Docker**, **no security layer** "
          "(run on a trusted machine or network with synthetic or de-identified documents). These are listed "
          "under future enhancements.", "",
          "## 2. Architecture", "", ARCH, "",
          "* **One process.** uvicorn runs the FastAPI app; ChromaDB runs embedded in the same process and "
          "persists to files. A storage lock stops a second server from opening the same storage.",
          "* **Layers.** Router (HTTP, validation) -> service (use case) -> implementation (agents, stores). "
          "Implementations are picked by settings (`CNLP_DOCUMENT_PROCESSOR`, `CNLP_ORCHESTRATOR` ...).",
          "* **External calls.** Only OpenRouter (answers). The embedding model is downloaded once and then "
          "used offline. Without an API key, answers fall back to extractive quotes.", "",
          "## 3. Agents", "", "| id | agent | responsibility | tools |", "|---|---|---|---|"]
    for a in agents["agents"]:
        md.append(f"| {a['id']} | {a['name']} | {' '.join(str(a['responsibility']).split())} | "
                  f"{', '.join(a.get('tools', []))} |")
    md += ["", "## 4. Orchestration: the Clinical RAG graph", "",
           "One LangGraph `StateGraph`, five nodes, shared `TypedDict` state. Uploads enter at `intake` "
           "(ingest mode); questions enter at `retrieval` (query mode).", "",
           "```mermaid", mermaid().strip(), "```", "",
           "| node | agent | does |", "|---|---|---|"]
    md += [f"| `{n}` | {a} | {d} |" for n, (a, d) in NODE_INFO.items()]
    md += ["", "| from | condition | to |", "|---|---|---|"] + [f"| {a} | {c or '(always)'} | {b} |" for a, c, b in EDGES]
    md += ["", "### Question flow", "",
           "1. **Retrieve** (AG-3): the question is expanded with clinical abbreviations (BP <-> blood pressure, "
           "`config/abbreviations.yaml`), embedded, and the top-K chunks are found in ChromaDB "
           "(`CNLP_RAG_TOP_K`, filters by document, type or group).",
           "2. **Check evidence**: weak evidence (similarity below `CNLP_GRAPH_MIN_EVIDENCE` or term coverage "
           "below `CNLP_GRAPH_MIN_TERM_COVERAGE`) triggers one retry with hybrid (semantic + keyword) search.",
           "3. **Answer** (AG-4): a grounded prompt (`config/prompts.yaml`) with numbered sources goes to Llama "
           "3.3 70B via OpenRouter (retries with backoff on 429/5xx/timeouts, extractive fallback).",
           "4. **Validate** (AG-5): every claim must cite a source, numbers must appear in the cited text, "
           "sentences must be supported; a truncated or filtered answer is rejected and regenerated once.",
           "5. **Respond**: answer, references (file, page, heading, exact quote, offsets), confidence and "
           "`review_required` + reason. The run is saved to `graph_runs/`, the LLM call to `llm_calls/`.", "",
           "### Ingestion flow", "",
           "Upload -> type and size checks -> duplicate check (SHA-256) -> text per page (PyMuPDF, pdfplumber "
           "fallback; python-docx) -> cleaning (headers/footers) -> section-aware chunking "
           "(`CNLP_CHUNK_SIZE`/`OVERLAP`) -> classification (rules + TF-IDF/LogReg) -> sections and entities "
           "(medications with negation, lab values, vitals, diagnoses, dates) -> record + chunk files -> "
           "embeddings -> ChromaDB -> manifest.", "",
           "## 5. Code layout", ""] + module_map()
    md += ["", "## 6. Persistent storage", "",
           "All paths are relative to `CNLP_STORAGE_DIR` (pilot: a folder outside the code). Writes are atomic "
           "(temporary file + rename), so a crash never leaves half a record.", "",
           "| path | content | format |", "|---|---|---|"]
    md += [f"| `{p}` | {c} | {f} |" for p, c, f in STORAGE]
    md += ["", "Tools: `python -m backend.deploy.storage status | verify | repair | backup | restore <zip> | "
           "list-backups`; `GET /api/v1/system/storage?verify=true`.", "",
           "## 7. Configuration reference", "",
           "Precedence: environment variables > `.env` > defaults. `.env` is written from `config/pilot.env` by "
           "`python -m backend.deploy.configure`. `GET /api/v1/system/config` shows the effective values "
           "(API key hidden).", ""] + _settings_rows()
    md += ["", "Other configuration files in `config/`:", "",
           "| file | content |", "|---|---|",
           "| `pilot.env` | final pilot settings (template for .env) |",
           "| `project.yaml`, `requirements.yaml`, `use_cases.yaml` | requirements and traceability |",
           "| `agents.yaml`, `document_types.yaml`, `ingestion.yaml`, `embeddings.yaml` | agent and pipeline design |",
           "| `prompts.yaml` | versioned LLM prompts |",
           "| `abbreviations.yaml` | clinical abbreviations and generic question words |",
           "| `pricing.yaml` | LLM prices for cost tracking |",
           "| `kpis.yaml` | KPI definitions and targets |",
           "| `defects.yaml` | defect register and known limitations |",
           "| `demo.yaml` | demonstration scenarios |",
           "| `roadmap.yaml` | future enhancements |",
           "| `optimized.env` | values found by the tuner (not applied automatically) |", "",
           "## 8. Quality: evaluation and KPIs", "",
           "`python -m backend.evaluation.run` scores classification, extraction, retrieval and answers on the "
           "labelled set in `data/evaluation/` and writes the KPI scorecard (`docs/22_evaluation_report.md`).", "",
           "| KPI | name | target | measured as |", "|---|---|---|---|"]
    md += [f"| {k['id']} | {k['name']} | {k['target']} ({k['direction']}) | {k['formula']} |" for k in kpis]
    md += ["", "## 9. Operations", "",
           "| task | how |", "|---|---|",
           "| start / stop | `scripts\\start.bat` or `python -m backend.deploy.serve`; Ctrl+C |",
           "| check the machine | `python -m backend.deploy.preflight [--load-model] [--online]` |",
           "| health | `GET /health` (alive), `GET /health/ready` (folders, vector store, model, LLM key) |",
           "| logs | `<storage>/outputs/api.log`; per request `metrics/requests-<date>.jsonl` |",
           "| cost and usage | `GET /api/v1/monitoring/summary`, `/monitoring/tokens`, `/monitoring/performance` |",
           "| audit of an answer | `GET /api/v1/graph/runs/{run_id}` (route, evidence, prompt version, model) |",
           "| backup / restore | `scripts\\backup.bat`; `python -m backend.deploy.storage restore <zip>` (server stopped) |",
           "| integrity | `python -m backend.deploy.storage verify` / `repair` |",
           "| re-evaluate | `python -m backend.evaluation.run` (real LLM) or `--mock-llm` |",
           "| upgrade | install the new package next to the old one, copy `.env`, same `CNLP_STORAGE_DIR`; "
           "`storage verify` (re-index with `repair` if the embedding model changed) |", "",
           "## 10. Testing", "",
           f"{sum(tests.values())} automated tests (`pytest`), no network needed: "
           + ", ".join(f"{k} {v}" for k, v in sorted(tests.items())) + ".", "",
           "| group | what | command |", "|---|---|---|",
           "| unit | each agent and helper, deployment tools | `pytest -m unit` |",
           "| integration | the API over all 8 document types, QA scenarios, references, LLM failures | "
           "`pytest -m integration` |",
           "| e2e | a real server with `config/pilot.env`: ingest, demo scenarios, gold answers, lock, restart, "
           "backup/restore | `pytest -m e2e` |",
           "| regression | component suites from earlier stages | `pytest -m regression` |", "",
           "## 11. Technology stack", "", "| layer | choice | why |", "|---|---|---|"]
    md += [f"| {t['layer']} | {t['choice']} | {t['reason']} |" for t in stack]
    md += ["", "## 12. Known limitations", ""] + [f"* {x}" for x in defects.get("known_limitations", [])]
    md += ["", "Future work: `docs/32_future_enhancements.md`.", ""]
    return "\n".join(md)


def write_tech_docs(out: Path = DOCS_DIR) -> Path:
    p = out / "29_technical_documentation.md"
    p.write_text(render(), encoding="utf-8")
    return p


def main() -> int:
    print(f"Written: {write_tech_docs()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
