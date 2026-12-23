"""Validate vector indexing end to end and write the Milestone M4 report.

Run from the Clinical_NLP folder:
    python -m backend.vectorstore.evaluate
Uses the configured embedding model (CNLP_EMBEDDING_MODEL) and throw-away folders, so the real
index in outputs/vector_store/ is not touched. Writes:
    outputs/evaluations/vector_indexing.json
    docs/12_vector_indexing.md
    docs/13_milestone_M4_signoff.md
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
from datetime import date
from pathlib import Path

from backend.agents.embedding_indexing_agent import EmbeddingIndexingAgent
from backend.core.config_loader import load_project_config
from backend.core.file_store import FileStore
from backend.core.paths import DOCS_DIR, PROJECT_ROOT
from backend.core.settings import Settings, get_settings
from backend.ingestion.train_classifier import load_dataset
from backend.planning.doc_generator import md_table
from .embeddings import build_embedder
from .retrieval_eval import gold_retrieval, index_dataset

REQUIRED_META = ("doc_id", "chunk_index", "page_start", "page_end", "section", "document_type",
                 "category_group", "file_name", "embedding_model", "indexed_at")

REOPEN_SCRIPT = """
import json, sys
from backend.vectorstore.chroma_store import ChromaVectorStore
s = ChromaVectorStore(sys.argv[1], sys.argv[2], int(sys.argv[3]), "eval", sys.argv[4])
vec = json.loads(sys.argv[5])
hits = s.search_chunks(vec, 1)
print(json.dumps({"chunks": s.chunks.count(), "documents": s.documents.count(),
                  "top": hits[0].id if hits else None}))
"""


def api_checks(settings: Settings) -> list[tuple]:
    from fastapi.testclient import TestClient
    from backend.api.main import create_app
    tmp = Path(tempfile.mkdtemp(prefix="cnlp_m4_api_"))
    s = settings.model_copy(update={"outputs_dir": tmp / "outputs", "uploads_dir": tmp / "uploads",
                                    "vector_store_dir": tmp / "vectors", "log_level": "WARNING"})
    res = []
    with TestClient(create_app(s)) as c:
        up = c.post("/api/v1/documents/load-dataset").json()
        indexed = sum(bool(r["document"] and r["document"]["indexed"]) for r in up["results"])
        res.append(("Embedding and Indexing Agent", "Upload auto-indexes every document",
                    indexed == up["accepted"] and indexed > 0, f"{indexed}/{up['accepted']} indexed on upload"))
        stats = c.get("/api/v1/index/stats").json()
        did = c.get("/api/v1/documents", params={"document_type": "discharge_summary"}).json()["documents"][0]["doc_id"]
        before = stats["store"]["chunk_count"]
        again = c.post(f"/api/v1/index/documents/{did}", params={"force": True}).json()
        after = c.get("/api/v1/index/stats").json()["store"]["chunk_count"]
        res.append(("Embedding and Indexing Agent", "Re-indexing replaces vectors (no duplicates)",
                    again["status"] == "indexed" and before == after, f"{before} -> {after} chunks"))
        skip = c.post(f"/api/v1/index/documents/{did}").json()
        res.append(("Embedding and Indexing Agent", "Unchanged document is skipped",
                    skip["status"] == "skipped", skip.get("reason", "")))

        h = c.post("/api/v1/search", json={"query": "discharge medications", "top_k": 5,
                                           "document_types": ["discharge_summary"]}).json()
        scores = [x["score"] for x in h["hits"]]
        res.append(("Basic semantic search", "Search API ranks hits and applies filters",
                    bool(h["hits"]) and scores == sorted(scores, reverse=True)
                    and all(x["document_type"] == "discharge_summary" for x in h["hits"]),
                    f"{h['total']} hits, top score {scores[0] if scores else '-'}"))
        p2 = c.post("/api/v1/search", json={"query": "statistical power sample size", "page": 2}).json()
        res.append(("Basic semantic search", "Page filter returns only chunks on that page",
                    p2["total"] > 0 and all(x["page_start"] <= 2 <= x["page_end"] for x in p2["hits"]),
                    f"{p2['total']} hits on page 2"))
        d = c.post("/api/v1/search", json={"query": "radiology lung nodule", "scope": "documents", "top_k": 3}).json()
        res.append(("Basic semantic search", "Document-level search works", d["total"] > 0,
                    ", ".join(x["document_type"] or "" for x in d["hits"])))
        v = c.post("/api/v1/index/validate", json={"k": 5}).json()
        res.append(("Basic semantic search", "Indexed chunks retrievable (/index/validate)",
                    v["passed"] and (v.get("excerpt_recall_at_5") or 0) >= 0.8,
                    f"self@1 {v['exact_self_retrieval_at_1']}, excerpt Recall@5 {v.get('excerpt_recall_at_5')}, "
                    f"mismatches {v['text_mismatches'] + v['metadata_mismatches']}"))
        n_before_delete = c.get("/api/v1/index/stats").json()["store"]["chunk_count"]
        c.delete(f"/api/v1/documents/{did}")
        n_after_delete = c.get("/api/v1/index/stats").json()["store"]["chunk_count"]
        res.append(("ChromaDB integration", "Deleting a document removes its vectors",
                    n_after_delete < n_before_delete, f"{n_before_delete} -> {n_after_delete}"))
        q = c.post("/api/v1/query", json={"question": "What is the impression?",
                                          "document_types": ["imaging_report"]}).json()
        total_after = n_after_delete
    with TestClient(create_app(s)) as c2:                       # restart: same folders, new process state
        st2 = c2.get("/api/v1/index/stats").json()
        h2 = c2.post("/api/v1/search", json={"query": "lab results reference range"}).json()
        res.append(("Persistent vector storage", "Vectors survive an API restart (no re-indexing)",
                    st2["store"]["chunk_count"] == total_after and h2["total"] > 0,
                    f"{st2['store']['chunk_count']} chunks after restart"))
    return res


def main() -> int:
    settings = get_settings()
    cfg = load_project_config(settings.config_dir)
    embedder = build_embedder(settings)
    print(f"Embedding model: {embedder.model_name} ({embedder.provider}, dim {embedder.dim})")
    docs = load_dataset(settings)
    tmp = Path(tempfile.mkdtemp(prefix="cnlp_m4_"))
    store, secs, n_chunks = index_dataset(docs, embedder, tmp, settings.vector_distance)
    expected = sum(len(d.state.chunks) for d in docs)

    # stored content and metadata
    got = store.chunks.get(include=["metadatas", "documents", "embeddings"])
    by_id = {c.chunk_id: c for d in docs for c in d.state.chunks}
    meta_ok = all(all(k in m for k in REQUIRED_META) for m in got["metadatas"])
    text_ok = all(by_id[i].text == t for i, t in zip(got["ids"], got["documents"]))
    dims_ok = all(len(e) == embedder.dim for e in got["embeddings"])
    cfg_ok = (store.chunks.configuration.get("hnsw", {}).get("space") == settings.vector_distance
              and store.chunks.metadata.get("embedding_fingerprint") == embedder.fingerprint)

    # re-open from disk in a separate Python process
    probe_id, probe_vec = got["ids"][0], list(got["embeddings"][0])
    out = subprocess.run([sys.executable, "-c", REOPEN_SCRIPT, str(tmp), embedder.fingerprint, str(embedder.dim),
                          settings.vector_distance, json.dumps([float(x) for x in probe_vec])],
                         capture_output=True, text=True, cwd=PROJECT_ROOT, timeout=300)
    reopen = json.loads(out.stdout.strip().splitlines()[-1]) if out.returncode == 0 else {"error": out.stderr[-300:]}
    files = sorted({p.suffix or p.name for p in tmp.rglob("*") if p.is_file()})

    gold = gold_retrieval(store, embedder, settings.dataset_dir, 5)
    kpi04 = next(k.target for k in cfg.kpis if k.id == "KPI-04")
    semantic = embedder.provider == "sentence_transformers"

    checks = [
        ("Embedding and Indexing Agent", "Sentence Transformers model loaded", semantic,
         f"{embedder.model_name} (dim {embedder.dim})" if semantic else
         f"offline hashing fallback - {getattr(embedder, 'load_error', 'provider set to hashing')}"),
        ("Embedding and Indexing Agent", "Every chunk embedded and stored",
         len(got["ids"]) == expected == n_chunks and dims_ok,
         f"{len(got['ids'])}/{expected} chunks, dim {embedder.dim}, {round(n_chunks / secs, 1)} chunks/s"),
        ("ChromaDB integration", "Collections use the configured distance and record the model",
         cfg_ok, f"{store.chunks.name} ({settings.vector_distance})"),
        ("ChromaDB integration", "Chunk text and metadata stored for every chunk",
         meta_ok and text_ok, ", ".join(REQUIRED_META[:6]) + ", ..."),
        ("ChromaDB integration", "Document metadata collection populated",
         store.documents.count() == len(docs), f"{store.documents.count()} document entries"),
        ("Persistent vector storage", "Index re-opened from disk in a new process",
         reopen.get("chunks") == expected and reopen.get("top") == probe_id,
         f"{reopen.get('chunks')} chunks, files: {', '.join(files)}" if "error" not in reopen else reopen["error"]),
        ("Basic semantic search", f"Gold Q&A in-document Recall@5 >= KPI-04 target {kpi04}",
         gold["in_document_recall_at_5"] >= kpi04,
         f"in-doc R@5 {gold['in_document_recall_at_5']}, R@1 {gold['in_document_recall_at_1']}, "
         f"MRR {gold['in_document_mrr_at_10']}; "
         f"corpus {gold['corpus_recall_at_5']}"),
    ] + api_checks(settings)

    results = {"embedding": embedder.describe(), "chunks": expected, "index_seconds": round(secs, 3),
               "gold_retrieval": gold, "reopen": reopen,
               "checks": [{"deliverable": d, "check": c, "passed": p, "detail": det} for d, c, p, det in checks]}
    FileStore(settings.outputs_dir).save_json(results, "evaluations", "vector_indexing.json")

    report = [f"# Embedding and Vector Indexing\n\n**Generated:** {date.today().isoformat()}\n\n---\n",
              "## Design\n\n```text\nchunks (outputs/chunks/*.jsonl)\n"
              "  -> AG-3.1 Embedding and Indexing Agent\n"
              f"       Sentence Transformers ({embedder.model_name}) -> {embedder.dim}-dim vectors\n"
              "  -> ChromaDB PersistentClient (embedded, files under outputs/vector_store/)\n"
              "       <prefix>_chunks__<model>     vector + chunk text + doc id, pages, section, type, file\n"
              "       <prefix>_documents__<model>  vector of a document card + document metadata\n"
              "  -> semantic search  POST /api/v1/search   (cosine similarity, metadata filters)\n```\n",
              "## Index\n\n" + md_table(["Item", "Value"], [
                  ["Embedding model", f"{embedder.model_name} ({embedder.provider})"],
                  ["Dimensions", embedder.dim], ["Max tokens", embedder.max_tokens or "-"],
                  ["Distance", settings.vector_distance], ["Documents", len(docs)], ["Chunks", expected],
                  ["Chunks per document (avg)", round(expected / len(docs), 1)],
                  ["Indexing time", f"{secs:.2f} s ({round(n_chunks / secs, 1)} chunks/s)"],
                  ["Files on disk", ", ".join(files)]]) + "\n",
              "## Retrieval on gold Q&A\n\n" + md_table(["Scope", "Recall@1", "Recall@5", "MRR@10"], [
                  ["In document (main)", gold["in_document_recall_at_1"], gold["in_document_recall_at_5"],
                   gold["in_document_mrr_at_10"]],
                  ["Whole corpus (lower bound)", gold["corpus_recall_at_1"], gold["corpus_recall_at_5"],
                   gold["corpus_mrr_at_10"]]]) + "\n",
              "Gold questions do not name a patient, so corpus-wide retrieval cannot tell six similar "
              "documents apart; in-document retrieval mirrors `/query` with `doc_ids`. With only "
              f"{round(expected / len(docs), 1)} chunks per document at the default chunk size, in-document "
              "Recall@5 is an easy bar - Recall@1 and MRR are the more telling numbers. For a harder test, "
              "re-run with a smaller `CNLP_CHUNK_SIZE` (e.g. 250).\n"]
    if gold["in_document_misses"]:
        report.append("### In-document misses\n\n" + md_table(["Question", "File", "Expected"],
                      [[m["question"], m["file"], m["expected"]] for m in gold["in_document_misses"][:10]]) + "\n")
    (DOCS_DIR / "12_vector_indexing.md").write_text("\n".join(report), encoding="utf-8")

    ok = all(c[2] for c in checks)
    m4 = [f"# Milestone M4 - Vector Indexing Completed\n\n**Generated:** {date.today().isoformat()}  |  "
          f"**Model:** {embedder.model_name}\n\n---\n",
          f"## Automated checks: **{'READY FOR APPROVAL' if ok else 'BLOCKED'}** "
          f"({sum(c[2] for c in checks)}/{len(checks)} passed)\n",
          md_table(["Deliverable", "Check", "Result", "Detail"],
                   [[d, c, "PASS" if p else "FAIL", det] for d, c, p, det in checks]), "\n## Deliverables\n"]
    for d in ["Embedding and Indexing Agent", "ChromaDB integration", "Persistent vector storage",
              "Basic semantic search"]:
        m4.append(f"- [{'x' if all(c[2] for c in checks if c[0] == d) else ' '}] {d}")
    m4.append("\n## Approval\n\n" + md_table(["Role", "Name", "Decision", "Date"],
                                            [["Project owner", "", "", ""], ["Reviewer", "", "", ""]]))
    (DOCS_DIR / "13_milestone_M4_signoff.md").write_text("\n".join(m4) + "\n", encoding="utf-8")
    for d, c, p, det in checks:
        print(f"[{'PASS' if p else 'FAIL'}] {d}: {c}  {det}")
    print("Wrote docs/12_vector_indexing.md, docs/13_milestone_M4_signoff.md, outputs/evaluations/vector_indexing.json")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
