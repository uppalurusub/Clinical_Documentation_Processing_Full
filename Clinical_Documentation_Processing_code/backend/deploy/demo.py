"""Run the pilot demonstration scenarios (config/demo.yaml) and write the presenter's run-sheet.

    python -m backend.deploy.demo --url http://localhost:8000              # against the running server
    python -m backend.deploy.demo --url http://localhost:8000 --load-dataset
    python -m backend.deploy.demo --in-process                             # no server needed (rehearsal)

Prints every scenario (question, answer, status, sources) and writes:
    <outputs>/demo/<run_id>/transcript.md and results.json
    docs/30_demo_script.md       run-sheet: agenda, scenarios, what to point out, and the latest transcript
"""
from __future__ import annotations

import argparse
import json
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import yaml

from backend.core.paths import CONFIG_DIR, DOCS_DIR

API = "/api/v1"


@contextmanager
def client(url: str | None, settings=None):
    if url:
        import httpx
        with httpx.Client(base_url=url.rstrip("/"), timeout=300) as c:
            yield c
    else:
        from fastapi.testclient import TestClient
        from backend.api.main import create_app
        with TestClient(create_app(settings)) as c:
            yield c


def load_scenarios() -> dict:
    return yaml.safe_load((CONFIG_DIR / "demo.yaml").read_text(encoding="utf-8"))


def run_demo(url: str | None = None, load_dataset: bool = False, settings=None, log=print) -> dict:
    demo = load_scenarios()
    rows = []
    with client(url, settings) as c:
        info = c.get(f"{API}/system/info").json()
        docs = c.get(f"{API}/documents").json()["documents"]
        if load_dataset or not docs:
            log("Loading the demo dataset ...")
            c.post(f"{API}/documents/load-dataset")
            docs = c.get(f"{API}/documents").json()["documents"]
        for sc in demo["scenarios"]:
            body = {"question": sc["question"]}
            doc = None
            if sc.get("document_type"):
                doc = next((d for d in docs if d["document_type"] == sc["document_type"]), None)
                if doc is None:
                    rows.append({**sc, "error": f"no {sc['document_type']} loaded"})
                    continue
                body["doc_ids"] = [doc["doc_id"]]
            t0 = time.perf_counter()
            a = c.post(f"{API}/rag/ask", json=body).json()
            rows.append({**sc, "document": doc["file_name"] if doc else "all documents", "answer": a.get("answer"),
                         "status": a.get("status"), "review_required": a.get("review_required"),
                         "review_reason": a.get("review_reason"), "confidence": a.get("confidence"),
                         "llm": f"{(a.get('llm') or {}).get('provider')}/{(a.get('llm') or {}).get('model')}",
                         "seconds": round(time.perf_counter() - t0, 2),
                         "sources": [{"file": r["file_name"], "page": r["page_start"], "heading": r.get("evidence_heading"),
                                      "quote": r["quote"]} for r in a.get("references", []) if r.get("cited")]})
            r = rows[-1]
            log(f"\n[{sc['id']}] {sc['title']}\n  Q: {sc['question']}  ({r['document']})\n  A: {r['answer']}"
                f"\n  {r['status']} | {len(r['sources'])} source(s) | {r['seconds']} s")
    result = {"run_id": f"demo_{datetime.now(timezone.utc):%Y%m%d%H%M%S}_{uuid.uuid4().hex[:4]}",
              "at": datetime.now(timezone.utc).isoformat(), "server": url or "in-process",
              "version": info.get("version"), "environment": info.get("environment"),
              "embedding": info.get("embedding", {}).get("model"), "llm": (info.get("llm") or {}).get("model"),
              "llm_provider": (info.get("llm") or {}).get("provider"), "documents": len(docs), "scenarios": rows}
    return result


def transcript(r: dict) -> str:
    md = [f"Run `{r['run_id']}` ({r['at'][:16]} UTC) on {r['server']} - version {r['version']}, "
          f"{r['documents']} documents, embeddings `{r['embedding']}`, LLM `{r['llm_provider']}/{r['llm']}`.", ""]
    for s in r["scenarios"]:
        md += [f"#### {s['id']} - {s['title']}", "", f"**Q:** {s['question']}  _({s.get('document', '')})_", ""]
        if s.get("error"):
            md += [f"Skipped: {s['error']}", ""]
            continue
        flag = "needs review" if s["review_required"] else "validated"
        md += [f"**A:** {s['answer']}", "", f"Status: {flag} · confidence {s['confidence']} · {s['seconds']} s", ""]
        md += [f"* {x['file']}, page {x['page']}{' · ' + x['heading'] if x['heading'] else ''}: \"{x['quote']}\""
               for x in s["sources"]] + [""]
    return "\n".join(md)


def run_sheet(r: dict | None) -> str:
    demo = load_scenarios()
    md = ["# Pilot demonstration script", "",
          f"**{demo['title']}** - about {demo['duration_minutes']} minutes.", "",
          "## Before the session", "",
          "1. `scripts\\start.bat` (or `python -m backend.deploy.serve`) - preflight must show no FAIL.",
          "2. Open `http://localhost:8000/demo`. If the document list is empty, click **Load demo dataset** "
          "(about a minute).",
          "3. Rehearse once: `python -m backend.deploy.demo --url http://localhost:8000`.",
          "4. Have `docs/31_final_presentation.md` / the `.pptx` open for the KPI part.", "",
          "## Agenda", "",
          "| minutes | part | show |", "|---|---|---|",
          "| 3 | Problem and approach | presentation slides 1-4 |",
          "| 2 | Upload | drop a PDF on the demo page: classification, entities, chunks, indexing in seconds |",
          "| 10 | Questions | scenarios S1-S8 below |",
          "| 3 | Results | KPI panel on the demo page / presentation KPI slides |",
          "| 2 | Pilot plan and next steps | presentation roadmap slide |", "",
          "## Scenarios", "", "| id | document | question | what to point out |", "|---|---|---|---|"]
    for s in demo["scenarios"]:
        md.append(f"| {s['id']} | {s['document_type'] or 'all'} | {s['question']} | {s['shows']} |")
    md += ["", "## If something goes wrong", "",
           "* **Answers say \"offline\" / extractive:** no OpenRouter key or no credit - answers are still quoted "
           "from the documents; mention the fallback is by design.",
           "* **Slow first answer:** the embedding model loads on first use; ask S1 once before the audience joins.",
           "* **\"Storage is in use\":** another server is running on the same storage - close it.",
           "* **Empty document list after restart:** check `CNLP_STORAGE_DIR` in `.env` points to the same folder.", ""]
    if r:
        md += ["## Rehearsal transcript", "", transcript(r)]
    return "\n".join(md)


def save(r: dict, outputs_dir: Path, write_docs: bool = True) -> Path:
    out = Path(outputs_dir) / "demo" / r["run_id"]
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps(r, indent=2), encoding="utf-8")
    (out / "transcript.md").write_text(f"# Demo transcript\n\n{transcript(r)}", encoding="utf-8")
    if write_docs:
        (DOCS_DIR / "30_demo_script.md").write_text(run_sheet(r), encoding="utf-8")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Run the demonstration scenarios")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--url", help="Running server, e.g. http://localhost:8000")
    g.add_argument("--in-process", action="store_true", help="Start the app inside this process")
    ap.add_argument("--load-dataset", action="store_true", help="Load the demo dataset first")
    a = ap.parse_args()
    from backend.core.settings import get_settings
    s = get_settings()
    r = run_demo(a.url, a.load_dataset, settings=s)
    out = save(r, s.outputs_dir)
    ok = sum(1 for x in r["scenarios"] if not x.get("error"))
    print(f"\n{ok}/{len(r['scenarios'])} scenarios answered -> {out / 'transcript.md'}, docs/30_demo_script.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
