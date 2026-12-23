"""API documentation for the pilot: every endpoint from the OpenAPI spec plus live request/response examples.

    python -m backend.deploy.api_docs

The examples are recorded from a real in-process run (temporary folders, the synthetic dataset and a
simulated OpenRouter), so they always match the current code. Writes:
    docs/openapi.json              machine-readable spec (import into Postman / Swagger tools)
    docs/28_api_documentation.md   guide + endpoint reference + examples
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

from backend.core.paths import DOCS_DIR
from backend.core.settings import Settings

MODEL = "meta-llama/llama-3.3-70b-instruct"


def _trim(v, depth=0):
    if isinstance(v, dict):
        return {k: _trim(x, depth + 1) for k, x in list(v.items())[:25]}
    if isinstance(v, list):
        out = [_trim(x, depth + 1) for x in v[:2]]
        return out + ([f"... {len(v) - 2} more"] if len(v) > 2 else [])
    if isinstance(v, str) and len(v) > 160:
        return v[:160] + "..."
    if isinstance(v, float):
        return round(v, 4)
    return v


def _schema_name(ref: dict | None) -> str:
    if not ref:
        return ""
    if "$ref" in ref:
        return ref["$ref"].split("/")[-1]
    if ref.get("type") == "array" and "items" in ref:
        return f"list[{_schema_name(ref['items'])}]"
    return ref.get("type", "")


def record_examples() -> tuple[dict, list[dict]]:
    """Run the main endpoints once and keep request + response."""
    from backend.api.main import create_app
    from backend.dataset.generate_dataset import generate
    from backend.llm.mock_openrouter import MockOpenRouter
    from backend.llm.openrouter import OpenRouterClient

    tmp = Path(tempfile.mkdtemp(prefix="cnlp_apidocs_"))
    generate(tmp / "dataset", per_type=1, seed=31)
    s = Settings(_env_file=None, storage_dir=tmp / "storage", dataset_dir=tmp / "dataset", embedding_provider="hashing",
                 log_level="WARNING", openrouter_api_key="example-key", llm_cache=False, environment="pilot",
                 classifier_model_path=tmp / "none.pkl")
    ex: list[dict] = []
    with TestClient(create_app(s)) as c:
        c.app.state.container.graph.deps.answerer.llm = OpenRouterClient(
            "example-key", MODEL, transport=MockOpenRouter().transport(), sleep=lambda x: None)

        def call(method, path, title, body=None, files=None, params=None, keep=True):
            r = c.request(method, path, json=body, files=files, params=params)
            if keep:
                ex.append({"title": title, "method": method, "path": path, "params": params, "body": body,
                           "file": files[0][1][0] if files else None, "status": r.status_code,
                           "response": _trim(r.json())})
            return r.json()

        call("GET", "/health", "Liveness")
        pdf = next((tmp / "dataset" / "lab_report").glob("*.pdf"))
        up = call("POST", "/api/v1/documents/upload", "Upload a PDF",
                  files=[("files", (pdf.name, pdf.read_bytes(), "application/pdf"))])
        c.post("/api/v1/documents/load-dataset")
        doc_id = up["results"][0]["document"]["doc_id"]
        call("GET", "/api/v1/documents", "List documents")
        call("GET", f"/api/v1/documents/{doc_id}", "One document with entities")
        call("GET", f"/api/v1/documents/{doc_id}/chunks", "Chunks of a document", params={"limit": 2})
        call("POST", "/api/v1/search", "Semantic search", body={"query": "creatinine reference range", "top_k": 3})
        call("POST", "/api/v1/rag/ask", "Ask a question (RAG + LLM)",
             body={"question": "What is the Creatinine result?", "doc_ids": [doc_id]})
        call("POST", "/api/v1/rag/ask", "Question the documents cannot answer",
             body={"question": "What is the patient's blood type?", "doc_ids": [doc_id]})
        call("GET", "/api/v1/monitoring/summary", "Monitoring summary")
        call("GET", "/api/v1/system/info", "System information")
        call("GET", "/api/v1/system/storage", "Storage health", params={"verify": "true"})
        call("GET", "/api/v1/evaluation/kpis", "KPI definitions")
        spec = c.get("/openapi.json").json()
    return spec, ex


def render(spec: dict, examples: list[dict]) -> str:
    md = ["# API documentation", "",
          f"**{spec['info']['title']}** version {spec['info']['version']} - REST/JSON over HTTP, no authentication "
          "(controlled pilot on a trusted machine or network). Base URL: `http://localhost:8000`.", "",
          "* Interactive docs (try requests in the browser): `http://localhost:8000/docs` (Swagger UI), "
          "`/redoc`.",
          "* Machine-readable spec: `docs/openapi.json` (import into Postman, Insomnia or code generators).",
          "* Demo page: `http://localhost:8000/demo`.", "",
          "## Conventions", "",
          "* All business endpoints are under `/api/v1`. Health checks are at `/health` and `/health/ready`.",
          "* Errors have one shape: `{\"error\": \"<code>\", \"detail\": ..., \"path\": \"...\"}` with HTTP 404 "
          "(not found), 409 (conflict, e.g. document not indexed), 413 (file too large), 415 (file type), "
          "422 (invalid request), 502 (LLM provider error when no fallback), 503 (not ready).",
          "* Every response carries `X-Process-Time-ms`; every request is logged to "
          "`<storage>/outputs/metrics/requests-<date>.jsonl`.",
          "* Answers (`/rag/ask`) always include `references` (file, page, section, exact quote and character "
          "offsets) and `review_required` with a `review_reason`.", "",
          "## Quick start", "", "Upload a document and ask a question:", "",
          "```bash",
          "curl -F \"files=@lab_report.pdf\" http://localhost:8000/api/v1/documents/upload",
          "curl -X POST http://localhost:8000/api/v1/rag/ask -H \"Content-Type: application/json\" \\",
          "     -d '{\"question\": \"What is the Creatinine result?\"}'",
          "```", "", "Windows PowerShell:", "",
          "```powershell",
          "curl.exe -F \"files=@lab_report.pdf\" http://localhost:8000/api/v1/documents/upload",
          "Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/v1/rag/ask `",
          "  -ContentType 'application/json' -Body '{\"question\": \"What is the Creatinine result?\"}'",
          "```", "", "Python:", "",
          "```python",
          "import httpx",
          "api = httpx.Client(base_url=\"http://localhost:8000/api/v1\", timeout=120)",
          "with open(\"lab_report.pdf\", \"rb\") as f:",
          "    doc = api.post(\"/documents/upload\", files={\"files\": (\"lab_report.pdf\", f, \"application/pdf\")}).json()",
          "doc_id = doc[\"results\"][0][\"document\"][\"doc_id\"]",
          "a = api.post(\"/rag/ask\", json={\"question\": \"What is the Creatinine result?\", \"doc_ids\": [doc_id]}).json()",
          "print(a[\"answer\"], a[\"review_required\"], [(r[\"file_name\"], r[\"page_start\"]) for r in a[\"references\"]])",
          "```", "", "## Endpoints", ""]
    tags = {t["name"]: t.get("description", "") for t in spec.get("tags", [])}
    by_tag: dict[str, list] = {}
    for path, ops in spec["paths"].items():
        for method, op in ops.items():
            by_tag.setdefault((op.get("tags") or ["Other"])[0], []).append((method.upper(), path, op))
    for tag in list(tags) + [t for t in by_tag if t not in tags]:
        if tag not in by_tag:
            continue
        md += [f"### {tag}", "", tags.get(tag, ""), "", "| method | path | summary | request | response |",
               "|---|---|---|---|---|"]
        for method, path, op in by_tag[tag]:
            params = ", ".join(f"`{p['name']}`" + ("*" if p.get("required") else "")
                               for p in op.get("parameters", []))
            body = op.get("requestBody", {}).get("content", {})
            req = ""
            if "application/json" in body:
                req = f"JSON `{_schema_name(body['application/json'].get('schema'))}`"
            elif "multipart/form-data" in body:
                req = "multipart files"
            req = "; ".join(x for x in (params, req) if x)
            ok = next((c for c in op.get("responses", {}) if c.startswith("2")), "")
            rs = op.get("responses", {}).get(ok, {}).get("content", {}).get("application/json", {}).get("schema")
            md.append(f"| {method} | `{path}` | {op.get('summary', '')} | {req} | {ok} {_schema_name(rs)} |")
        md.append("")
    md += ["`*` = required parameter.", "", "## Request and response schemas", ""]
    for name, sch in sorted(spec.get("components", {}).get("schemas", {}).items()):
        if name.startswith(("HTTPValidationError", "ValidationError", "Body_")):
            continue
        props = sch.get("properties", {})
        if not props:
            continue
        req = set(sch.get("required", []))
        md += [f"#### {name}", "", "| field | type | required | description |", "|---|---|---|---|"]
        for f, p in props.items():
            t = p.get("type") or _schema_name(p) or " / ".join(_schema_name(x) or x.get("type", "") for x in p.get("anyOf", []))
            md.append(f"| `{f}` | {t} | {'yes' if f in req else ''} | {(p.get('description') or '').replace('|', '/')} |")
        md.append("")
    md += ["## Examples (recorded from a real run)", "",
           "Recorded in-process with the synthetic dataset and a simulated OpenRouter; long lists are cut to two "
           "items.", ""]
    for e in examples:
        q = f"?{'&'.join(f'{k}={v}' for k, v in e['params'].items())}" if e["params"] else ""
        md += [f"### {e['title']}", "", f"`{e['method']} {e['path']}{q}` -> HTTP {e['status']}", ""]
        if e["body"]:
            md += ["Request:", "", "```json", json.dumps(e["body"], indent=2), "```", ""]
        if e["file"]:
            md += [f"Request: multipart form, field `files` = `{e['file']}`", ""]
        md += ["Response:", "", "```json", json.dumps(e["response"], indent=2, default=str)[:4000], "```", ""]
    return "\n".join(md)


def write_api_docs(out: Path = DOCS_DIR) -> Path:
    spec, ex = record_examples()
    out.mkdir(parents=True, exist_ok=True)
    (out / "openapi.json").write_text(json.dumps(spec, indent=2), encoding="utf-8")
    p = out / "28_api_documentation.md"
    p.write_text(render(spec, ex), encoding="utf-8")
    return p


def main() -> int:
    p = write_api_docs()
    print(f"Written: {p} and docs/openapi.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
