"""Compare candidate embedding models on the sample dataset and recommend one.

Run from the Clinical_NLP folder (needs internet the first time each model is downloaded):
    python -m backend.vectorstore.select_model
    python -m backend.vectorstore.select_model --models sentence-transformers/all-MiniLM-L6-v2 BAAI/bge-small-en-v1.5

Candidates come from config/embeddings.yaml. For each model it indexes every dataset chunk into a
throw-away ChromaDB folder and scores retrieval on qa_gold.json (Recall@1, Recall@5, MRR@10),
plus indexing speed. Writes:
    outputs/evaluations/embedding_model_selection.json
    docs/11_embedding_model_selection.md
Set the winner with CNLP_EMBEDDING_MODEL (and its prefixes) in .env.
"""
from __future__ import annotations

import argparse
import time
from datetime import date

from backend.core.config_loader import load_yaml
from backend.core.file_store import FileStore
from backend.core.paths import DOCS_DIR
from backend.core.settings import get_settings
from backend.ingestion.train_classifier import load_dataset
from backend.planning.doc_generator import md_table
from .embeddings import build_embedder
from .retrieval_eval import evaluate_embedder


def main() -> None:
    ap = argparse.ArgumentParser(description="Benchmark embedding models on the sample dataset")
    ap.add_argument("--models", nargs="*", help="Model ids to test (default: all candidates)")
    ap.add_argument("--k", type=int, default=5)
    args = ap.parse_args()

    settings = get_settings()
    spec = load_yaml(settings.config_dir / "embeddings.yaml")
    candidates = [c for c in spec["candidates"] if not args.models or c["id"] in args.models]
    strict = settings.model_copy(update={"embedding_fallback": False})
    docs = load_dataset(settings)
    print(f"Dataset: {len(docs)} documents, {sum(len(d.state.chunks) for d in docs)} chunks")

    rows = []
    for c in candidates:
        t0 = time.perf_counter()
        try:
            emb = build_embedder(strict, model=c["id"], query_prefix=c.get("query_prefix") or "",
                                 document_prefix=c.get("document_prefix") or "")
        except Exception as exc:
            rows.append({"id": c["id"], "available": False, "reason": str(exc).splitlines()[0][:200], **c})
            print(f"  {c['id']}: unavailable ({str(exc).splitlines()[0][:80]})")
            continue
        load_s = round(time.perf_counter() - t0, 2)
        res = evaluate_embedder(settings, emb, docs, args.k)
        rows.append({"id": c["id"], "available": True, "load_seconds": load_s, **c, **res})
        print(f"  {c['id']}: in-doc Recall@{args.k}={res[f'in_document_recall_at_{args.k}']} "
              f"corpus Recall@{args.k}={res[f'corpus_recall_at_{args.k}']} "
              f"{res['chunks_per_second']} chunks/s")

    real = [r for r in rows if r["available"] and r["id"] != "hashing"]
    best = max(real, key=lambda r: (r[f"in_document_recall_at_{args.k}"], r[f"corpus_recall_at_{args.k}"],
                                    r["in_document_mrr_at_10"], r["chunks_per_second"] or 0)) if real else None
    FileStore(settings.outputs_dir).save_json({"k": args.k, "results": rows, "recommended": best and best["id"]},
                                              "evaluations", "embedding_model_selection.json")

    table = md_table(
        ["Model", "Dim", "Domain", f"In-doc Recall@{args.k}", "In-doc MRR@10", f"Corpus Recall@{args.k}",
         f"Corpus doc hit@{args.k}", "Chunks/s", "Status"],
        [[r["id"], r.get("dim"), r.get("domain"),
          r.get(f"in_document_recall_at_{args.k}", "-"), r.get("in_document_mrr_at_10", "-"),
          r.get(f"corpus_recall_at_{args.k}", "-"), r.get(f"corpus_document_hit_at_{args.k}", "-"),
          r.get("chunks_per_second", "-"),
          "ok" if r["available"] else f"unavailable: {r['reason'][:60]}"] for r in rows])
    rec = (f"**Recommended: `{best['id']}`** (highest in-document Recall@{args.k}, then corpus Recall, "
           "then MRR, then speed).\n\n"
           f"```env\nCNLP_EMBEDDING_MODEL={best['id']}\nCNLP_EMBEDDING_QUERY_PREFIX={best.get('query_prefix') or ''}\n"
           f"CNLP_EMBEDDING_DOCUMENT_PREFIX={best.get('document_prefix') or ''}\n```\n"
           "Then rebuild the index: `POST /api/v1/index/rebuild` with `{\"reset\": true}`.\n"
           if best else
           "**No Sentence Transformers model could be loaded here** (no internet access to download models). "
           "Run this script on a machine that can reach Hugging Face; models are cached in "
           "`models/embeddings/` and work offline afterwards.\n")
    doc = [f"# Embedding Model Selection\n\n**Generated:** {date.today().isoformat()}\n\n---\n",
           "## Criteria\n\n" + "\n".join(f"- {c}" for c in spec["selection_criteria"]) + "\n",
           f"## Candidates\n\n" + md_table(["Model", "Dim", "Max tokens", "Approx. size (MB)", "Why"],
                                          [[c["id"], c["dim"], c["max_tokens"], c["approx_size_mb"], c["why"]]
                                           for c in spec["candidates"]]) + "\n",
           f"## Results on the sample dataset ({len(docs)} documents, gold Q&A from qa_gold.json)\n\n" + table + "\n",
           "A hit is a chunk from the question's document that contains the expected answer. *In-doc*: search "
           "filtered to that document (as `/query` with `doc_ids`). *Corpus*: search over every chunk - the gold "
           "questions do not name a patient, so with 6 similar documents per type this is a lower bound. "
           "The dataset is synthetic; confirm on real de-identified documents.\n",
           "## Decision\n\n" + rec,
           f"Default in `config/embeddings.yaml`: `{spec['default']}` - fast on CPU and small. "
           "Prefer a biomedical model (PubMedBERT-based) if it wins on your own documents.\n"]
    (DOCS_DIR / "11_embedding_model_selection.md").write_text("\n".join(doc), encoding="utf-8")
    print("Wrote docs/11_embedding_model_selection.md and outputs/evaluations/embedding_model_selection.json")


if __name__ == "__main__":
    main()
