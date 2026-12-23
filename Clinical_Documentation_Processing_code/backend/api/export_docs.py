"""Write the API documentation and the Milestone M2 check.

Run from the Clinical_NLP folder:
    python -m backend.api.export_docs

Writes:
    docs/openapi.json                    machine-readable API spec
    docs/07_api_reference.md             human-readable endpoint reference
    docs/08_milestone_M2_signoff.md      automated smoke checks for every deliverable
The smoke checks run in-process against temporary folders, so real data is untouched.
"""
from __future__ import annotations

import json
import tempfile
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from backend.api.main import create_app
from backend.core.paths import DOCS_DIR, PROJECT_ROOT
from backend.core.settings import Settings, get_settings
from backend.planning.doc_generator import md_table

METHOD_ORDER = ["get", "post", "put", "patch", "delete"]


# ------------------------------------------------------------------ reference
def _ref_name(schema: dict) -> str:
    if not schema:
        return "-"
    if "$ref" in schema:
        return schema["$ref"].split("/")[-1]
    if schema.get("type") == "array":
        return f"list[{_ref_name(schema.get('items', {}))}]"
    if "anyOf" in schema:
        return " | ".join(_ref_name(s) for s in schema["anyOf"])
    return schema.get("type", "object")


def _schema_fields(name: str, components: dict) -> str:
    s = components.get(name, {})
    req = set(s.get("required", []))
    rows = []
    for field, spec in s.get("properties", {}).items():
        rows.append([f"`{field}`", _ref_name(spec), "yes" if field in req else "no",
                     spec.get("description", "")])
    return md_table(["Field", "Type", "Required", "Description"], rows) if rows else "_No fields_"


def _display_default(v) -> str:
    """Show folder defaults relative to the project, not this machine's absolute path."""
    if isinstance(v, Path):
        try:
            return v.relative_to(PROJECT_ROOT).as_posix()
        except ValueError:
            return str(v)
    return ", ".join(v) if isinstance(v, list) else str(v)


def api_reference(spec: dict, settings: Settings) -> str:
    comps = spec.get("components", {}).get("schemas", {})
    out = [f"# API Reference\n\n**{spec['info']['title']}** v{spec['info']['version']}  |  "
           f"Generated {date.today().isoformat()}\n\n---\n",
           "## Running the API\n\n```powershell\nuvicorn backend.api.main:app --reload\n"
           "# or\npython -m backend.api.main\n```\n\n"
           f"Base URL: `http://{settings.host}:{settings.port}`  |  "
           "Interactive docs: `/docs` (Swagger UI), `/redoc` (ReDoc)\n",
           "## Architecture\n\n```text\nRouter (backend/api/routers)        HTTP, validation, status codes\n"
           "   -> Service (backend/services)       use-case logic, file logging\n"
           "      -> Implementation (backend/implementations)\n"
           "            FileDocumentRepository   files in data/uploads + outputs/documents\n"
           "            AgentPipelineProcessor   Phase 1 orchestrator: AG-1, AG-2\n"
           "            AgentBaselineRAGEngine   Phase 1 agents: AG-3, AG-4, AG-5\n"
           "            KPIBaselineEvaluator     Phase 1 KPI targets\n```\n",
           "## Endpoint summary\n"]
    rows = []
    for path, ops in spec["paths"].items():
        for m in METHOD_ORDER:
            if m in ops:
                rows.append([f"`{m.upper()}`", f"`{path}`", ops[m].get("tags", [""])[0], ops[m].get("summary", "")])
    out.append(md_table(["Method", "Path", "Group", "Summary"], rows) + "\n")

    for tag in [t["name"] for t in spec.get("tags", [])]:
        out.append(f"## {tag}\n")
        for path, ops in spec["paths"].items():
            for m in METHOD_ORDER:
                op = ops.get(m)
                if not op or tag not in op.get("tags", []):
                    continue
                out.append(f"### `{m.upper()} {path}` - {op.get('summary', '')}\n")
                if op.get("description"):
                    out.append(op["description"].strip() + "\n")
                params = [[f"`{p['name']}`", p["in"], _ref_name(p.get("schema", {})),
                           "yes" if p.get("required") else "no", p.get("description", "")]
                          for p in op.get("parameters", [])]
                if params:
                    out.append("**Parameters**\n\n" + md_table(["Name", "In", "Type", "Required", "Description"], params) + "\n")
                body = op.get("requestBody", {}).get("content", {})
                for ctype, c in body.items():
                    name = _ref_name(c.get("schema", {}))
                    out.append(f"**Request body** (`{ctype}`): `{name}`\n\n" + _schema_fields(name, comps) + "\n")
                resp_rows = []
                for code, r in op.get("responses", {}).items():
                    sch = r.get("content", {}).get("application/json", {}).get("schema", {})
                    resp_rows.append([code, r.get("description", ""), f"`{_ref_name(sch)}`"])
                out.append("**Responses**\n\n" + md_table(["Status", "Description", "Body"], resp_rows) + "\n")

    out.append("## Schemas\n")
    for name in sorted(comps):
        if name in ("HTTPValidationError", "ValidationError") or name.startswith("Body_"):
            continue
        out.append(f"### {name}\n\n" + _schema_fields(name, comps) + "\n")

    out.append("## Error format\n\nAll errors return `ErrorResponse`:\n\n```json\n"
               '{"error": "not_found", "detail": "Document \'abc\' not found", "path": "/api/v1/documents/abc"}\n'
               "```\n\n" + md_table(["Status", "error", "When"], [
                   [404, "not_found", "Unknown document, doc_id or evaluation run"],
                   [409, "no_documents", "Query with no processed documents to search"],
                   [422, "validation_error", "Request body or parameters fail schema validation"],
                   [422, "invalid_input", "Unknown KPI id in a scorecard request"]]) + "\n")
    out.append("## Configuration (environment variables)\n\n" + md_table(
        ["Variable", "Default"],
        [[f"`CNLP_{k.upper()}`", f"`{_display_default(f.default)}`"]
         for k, f in Settings.model_fields.items()]) + "\n\nSet them in the shell or in a `.env` file (see `.env.example`).\n")
    return "\n".join(out)


# ------------------------------------------------------------------ M2 checks
def run_checks(samples_dir: Path) -> list[tuple[str, str, bool, str]]:
    """(deliverable, check, passed, detail) for each M2 deliverable."""
    tmp = Path(tempfile.mkdtemp(prefix="cnlp_m2_"))
    s = Settings(outputs_dir=tmp / "outputs", uploads_dir=tmp / "uploads", vector_store_dir=tmp / "vectors",
                 samples_dir=samples_dir, log_level="WARNING")
    res = []

    def add(deliv, check, ok, detail=""):
        res.append((deliv, check, bool(ok), detail))

    with TestClient(create_app(s)) as c:
        r = c.get("/health")
        add("Working FastAPI application", "GET /health returns 200", r.status_code == 200, r.json().get("status"))
        r = c.get("/health/ready")
        add("Working FastAPI application", "GET /health/ready is ready", r.json().get("status") == "ready",
            f"{sum(ch['ok'] for ch in r.json()['checks'])}/{len(r.json()['checks'])} checks ok")

        r = c.post("/api/v1/documents/load-samples")
        add("Document upload API", "Samples load and classify", r.status_code == 201 and r.json()["accepted"] > 0,
            f"{r.json().get('accepted')} accepted")
        r = c.post("/api/v1/documents/upload",
                   files=[("files", ("note.txt", b"Impression: No acute findings.", "text/plain")),
                          ("files", ("bad.exe", b"x", "application/octet-stream"))])
        j = r.json()
        add("Document upload API", "Upload accepts .txt, rejects .exe",
            r.status_code == 201 and j["accepted"] == 1 and j["rejected"] == 1, f"{j['accepted']} accepted, {j['rejected']} rejected")
        r = c.get("/api/v1/documents")
        add("Document upload API", "Documents listed from files", r.json()["total"] >= 2, f"{r.json()['total']} documents")

        r = c.post("/api/v1/query", json={"question": "What is the HbA1c result?"})
        j = r.json()
        add("RAG query API", "Answer with citation", r.status_code == 200 and bool(j["results"]) and bool(j["results"][0]["citations"]),
            j.get("answer", "")[:60])
        r = c.post("/api/v1/query", json={"question": "abc", "doc_ids": ["missing"]})
        add("RAG query API", "Unknown doc_id returns 404", r.status_code == 404, r.json().get("error"))

        r = c.get("/api/v1/evaluation/kpis")
        add("Evaluation API skeleton", "KPI definitions served", r.status_code == 200 and len(r.json()) == 10, f"{len(r.json())} KPIs")
        r = c.post("/api/v1/evaluation/qa", json={"items": [
            {"question": "What is the HbA1c result?", "expected_answer": "7.4"},
            {"question": "What is the impression?", "expected_answer": "9 mm"}]})
        add("Evaluation API skeleton", "QA run scores KPI-05/06/08", r.status_code == 201,
            ", ".join(f"{k}={v}" for k, v in r.json().get("metrics", {}).items() if k.startswith("KPI")))

        spec = c.get("/openapi.json")
        add("API documentation", "OpenAPI spec served", spec.status_code == 200, f"{len(spec.json()['paths'])} paths")
        add("API documentation", "Swagger UI served at /docs", c.get("/docs").status_code == 200)

    pkg = Path(__file__).resolve().parents[1]
    folders = ["api/routers", "services", "implementations", "schemas", "core"]
    add("Modular folder structure", "router -> service -> implementation folders exist",
        all((pkg / f).is_dir() for f in folders), ", ".join(f"backend/{f}" for f in folders))
    return res


def m2_signoff(checks) -> str:
    ok = all(c[2] for c in checks)
    out = ["# Milestone M2 - API Foundation Ready\n",
           f"**Generated:** {date.today().isoformat()}\n\n---\n",
           f"## Automated checks: **{'READY FOR APPROVAL' if ok else 'BLOCKED'}** "
           f"({sum(c[2] for c in checks)}/{len(checks)} passed)\n",
           md_table(["Deliverable", "Check", "Result", "Detail"],
                    [[d, c, "PASS" if p else "FAIL", det] for d, c, p, det in checks]),
           "\n## Deliverables\n"]
    for d in ["Working FastAPI application", "Modular folder structure", "Document upload API",
              "RAG query API", "Evaluation API skeleton", "API documentation"]:
        done = all(c[2] for c in checks if c[0] == d)
        out.append(f"- [{'x' if done else ' '}] {d}")
    out.append("\n## Approval\n\n" + md_table(["Role", "Name", "Decision", "Date"],
                                             [["Project owner", "", "", ""], ["Reviewer", "", "", ""]]))
    return "\n".join(out) + "\n"


def main() -> int:
    settings = get_settings()
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    spec = create_app(settings).openapi()
    (DOCS_DIR / "openapi.json").write_text(json.dumps(spec, indent=2), encoding="utf-8")
    (DOCS_DIR / "07_api_reference.md").write_text(api_reference(spec, settings), encoding="utf-8")
    checks = run_checks(settings.samples_dir)
    (DOCS_DIR / "08_milestone_M2_signoff.md").write_text(m2_signoff(checks), encoding="utf-8")
    for d, c, p, det in checks:
        print(f"[{'PASS' if p else 'FAIL'}] {d}: {c}  {det}")
    print("Wrote docs/openapi.json, docs/07_api_reference.md, docs/08_milestone_M2_signoff.md")
    return 0 if all(c[2] for c in checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
