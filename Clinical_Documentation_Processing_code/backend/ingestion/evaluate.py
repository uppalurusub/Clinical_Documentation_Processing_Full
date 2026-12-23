"""Evaluate the document processing pipeline and write the Milestone M3 report.

Run from the Clinical_NLP folder:
    python -m backend.dataset.generate_dataset      # once
    python -m backend.ingestion.evaluate            # trains the ML model too, unless --no-train

Writes:
    outputs/evaluations/document_processing.json        all metrics
    outputs/evaluations/classification_confusion.csv    confusion matrix (hybrid)
    docs/09_document_processing.md                      design + results
    docs/10_milestone_M3_signoff.md                     automated checks per deliverable
"""
from __future__ import annotations

import argparse
import json
import statistics
import tempfile
from collections import Counter
from datetime import date
from pathlib import Path

import pymupdf

from backend.core.config_loader import load_project_config
from backend.core.file_store import FileStore
from backend.core.paths import DOCS_DIR
from backend.core.settings import Settings, get_settings
from backend.planning.doc_generator import md_table
from .chunker import Chunker, ChunkingConfig
from .classifier import MLClassifier, RuleBasedClassifier, _distribution
from .config import load_ingestion_config
from .sections import detect_sections
from .train_classifier import DatasetDoc, load_dataset, train_and_save

BANNER_TEXT = "synthetic general hospital"


# ------------------------------------------------------------------ classification
def _metrics(y_true: list[str], y_pred: list[str], labels: list[str]) -> dict:
    from sklearn.metrics import accuracy_score, f1_score, precision_recall_fscore_support
    p, r, f, s = precision_recall_fscore_support(y_true, y_pred, labels=labels, zero_division=0)
    return {"accuracy": round(accuracy_score(y_true, y_pred), 4),
            "macro_f1": round(f1_score(y_true, y_pred, labels=labels, average="macro", zero_division=0), 4),
            "per_class": {l: {"precision": round(p[i], 4), "recall": round(r[i], 4), "f1": round(f[i], 4),
                              "support": int(s[i])} for i, l in enumerate(labels)}}


def strip_structure(text: str) -> str:
    """Stress test input: drop the title zone and every heading line ("Findings:", "PLAN").
    Only body text remains, so the classifier cannot lean on layout cues."""
    lines = [l for l in text.splitlines() if l.strip()][3:]
    return "\n".join(l for l in lines if not l.rstrip().endswith(":") and not (l.isupper() and len(l) < 60))


def evaluate_classification(docs: list[DatasetDoc], ml_weight: float, rules=None, seed: int = 42) -> dict:
    """Rules on every doc; ML and hybrid with out-of-fold predictions (no train/test leakage)."""
    from sklearn.model_selection import StratifiedKFold
    labels = sorted({d.label for d in docs})
    y = [d.label for d in docs]
    texts = [d.state.raw_text for d in docs]
    rules_pred = [d.state.document_type for d in docs]

    folds = min(5, min(Counter(y).values()))
    ml_pred, hy_pred = [None] * len(docs), [None] * len(docs)
    stripped = [strip_structure(t) for t in texts]
    st_rules = [rules.classify(t) for t in stripped] if rules else []
    st_ml, st_hy = [None] * len(docs), [None] * len(docs)
    for train_idx, test_idx in StratifiedKFold(folds, shuffle=True, random_state=seed).split(texts, y):
        model = MLClassifier.train([texts[i] for i in train_idx], [y[i] for i in train_idx], seed)
        for i in test_idx:
            proba = model.predict_proba(texts[i])
            ml_pred[i] = max(proba, key=proba.get)
            rd = _distribution(docs[i].state.classification["scores"])
            comb = {t: (1 - ml_weight) * rd.get(t, 0) + ml_weight * proba.get(t, 0) for t in labels}
            hy_pred[i] = max(comb, key=comb.get)
            if rules:                                           # same held-out doc, structure removed
                sp = model.predict_proba(stripped[i])
                st_ml[i] = max(sp, key=sp.get)
                srd = _distribution(st_rules[i].scores)
                sc = {t: (1 - ml_weight) * srd.get(t, 0) + ml_weight * sp.get(t, 0) for t in labels}
                st_hy[i] = max(sc, key=sc.get)

    untitled = [i for i, d in enumerate(docs) if not d.has_title]
    out = {"labels": labels, "n_documents": len(docs), "cv_folds": folds}
    for name, pred in (("rules", rules_pred), ("ml", ml_pred), ("hybrid", hy_pred)):
        m = _metrics(y, pred, labels)
        m["untitled_accuracy"] = round(sum(pred[i] == y[i] for i in untitled) / len(untitled), 4) if untitled else None
        m["errors"] = [{"file": docs[i].file, "true": y[i], "pred": pred[i]} for i in range(len(docs)) if pred[i] != y[i]]
        out[name] = m
    if rules:
        acc = lambda pred: round(sum(p == t for p, t in zip(pred, y)) / len(y), 4)
        out["stress_no_titles_or_headings"] = {
            "rules": acc([r.document_type for r in st_rules]), "ml": acc(st_ml), "hybrid": acc(st_hy),
            "rules_unknown": sum(r.document_type == "unknown" for r in st_rules)}
    from sklearn.metrics import confusion_matrix
    out["confusion_hybrid"] = confusion_matrix(y, hy_pred, labels=labels).tolist()
    return out


# ------------------------------------------------------------------ extraction, cleaning, chunks
def evaluate_extraction(docs: list[DatasetDoc]) -> dict:
    multi = [d for d in docs if d.pages_expected > 1]
    return {
        "methods": dict(Counter(d.state.metadata.get("extraction_method") for d in docs)),
        "page_count_match": sum(d.state.metadata.get("page_count") == d.pages_expected for d in docs),
        "documents": len(docs),
        "multi_page_documents": len(multi),
        "banner_removed": sum(BANNER_TEXT not in d.state.raw_text.lower() for d in docs),
        "page_footer_removed": sum("page 1 of" not in d.state.raw_text.lower() for d in docs),
        "pages_without_text": sum(len(d.state.metadata.get("pages_without_text", [])) for d in docs),
        "chars_before": sum(d.state.metadata["cleaning"]["chars_before"] for d in docs),
        "chars_after": sum(d.state.metadata["cleaning"]["chars_after"] for d in docs),
        "errors": [d.file for d in docs if d.state.errors],
    }


def check_chunk_integrity(docs: list[DatasetDoc]) -> dict:
    """Every chunk: unique id prefixed by doc id, exact text at its offsets, valid page refs."""
    total = bad_text = bad_pages = bad_ids = 0
    for d in docs:
        st, n_pages = d.state, len(d.state.pages)
        ids = [c.chunk_id for c in st.chunks]
        bad_ids += len(ids) - len(set(ids)) + sum(not i.startswith(st.doc_id + "::") for i in ids)
        for c in st.chunks:
            total += 1
            bad_text += st.raw_text[c.char_start:c.char_end] != c.text
            ok_pages = 1 <= c.page_start <= c.page_end <= n_pages
            # the page a chunk starts on must really contain that offset
            p = st.pages[c.page_start - 1] if ok_pages else None
            ok_pages = ok_pages and p.char_start <= c.char_start <= p.char_end + 2
            bad_pages += not ok_pages
    cross = sum(c.page_end > c.page_start for d in docs for c in d.state.chunks)
    return {"chunks": total, "text_offset_mismatches": bad_text, "invalid_page_refs": bad_pages,
            "id_problems": bad_ids, "chunks_spanning_pages": cross}


def chunking_sweep(docs: list[DatasetDoc], extraction_agent) -> list[dict]:
    """Same documents, different chunk settings: shows chunk size/overlap are configurable."""
    rows = []
    for size, overlap, unit in [(400, 0, "chars"), (400, 80, "chars"), (800, 120, "chars"),
                                (1200, 200, "chars"), (120, 20, "words"), (250, 50, "words")]:
        chunker = Chunker(ChunkingConfig(size, overlap, unit, True))
        sizes, n, covered, total = [], 0, 0, 0
        for d in docs:
            st = d.state
            sections = detect_sections(st.raw_text, extraction_agent)
            chunks = chunker.chunk(st.doc_id, st.raw_text, st.pages, sections, st.document_type)
            n += len(chunks)
            sizes += [c.n_chars if unit == "chars" else c.n_words for c in chunks]
            mask = bytearray(len(st.raw_text))
            for c in chunks:
                mask[c.char_start:c.char_end] = b"\x01" * (c.char_end - c.char_start)
            non_ws = [i for i, ch in enumerate(st.raw_text) if not ch.isspace()]
            covered += sum(mask[i] for i in non_ws)
            total += len(non_ws)
        rows.append({"unit": unit, "size": size, "overlap": overlap, "chunks": n,
                     "avg_size": round(statistics.mean(sizes), 1), "max_size": max(sizes),
                     "text_coverage": round(covered / total, 4)})
    return rows


# ------------------------------------------------------------------ API-level checks
def api_checks(settings: Settings) -> list[tuple[str, str, bool, str]]:
    from fastapi.testclient import TestClient
    from backend.api.main import create_app
    tmp = Path(tempfile.mkdtemp(prefix="cnlp_m3_"))
    s = settings.model_copy(update={"outputs_dir": tmp / "outputs", "uploads_dir": tmp / "uploads",
                                    "vector_store_dir": tmp / "vectors",
                                    "log_level": "WARNING"})
    ds = Path(settings.dataset_dir)
    sample = next(ds.glob("clinical_trial_protocol/*.pdf"))
    enc = pymupdf.open()
    enc.new_page().insert_text((72, 72), "Locked")
    locked = enc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="u", owner_pw="o")
    res = []
    with TestClient(create_app(s)) as c:
        r = c.post("/api/v1/documents/upload", files=[
            ("files", (sample.name, sample.read_bytes(), "application/pdf")),
            ("files", ("copy.pdf", sample.read_bytes(), "application/pdf")),
            ("files", ("fake.pdf", b"not a pdf", "application/pdf")),
            ("files", ("locked.pdf", locked, "application/pdf"))]).json()
        by = {x["file_name"]: x for x in r["results"]}
        res.append(("PDF processing implementation", "Valid PDF accepted and processed with PyMuPDF",
                    by[sample.name]["accepted"] and by[sample.name]["document"]["extraction_method"] == "pymupdf",
                    f"{by[sample.name]['document']['num_pages']} pages, {by[sample.name]['document']['num_chunks']} chunks"))
        res.append(("PDF processing implementation", "Duplicate detected by checksum",
                    by["copy.pdf"]["duplicate_of"] == by[sample.name]["document"]["doc_id"], "duplicate_of set"))
        res.append(("PDF processing implementation", "Fake and password-protected PDFs rejected",
                    not by["fake.pdf"]["accepted"] and not by["locked.pdf"]["accepted"],
                    f"{by['fake.pdf']['reason']}; {by['locked.pdf']['reason']}"))
        did = by[sample.name]["document"]["doc_id"]
        ch = c.get(f"/api/v1/documents/{did}/chunks").json()
        res.append(("Text Extraction and Chunking Agent", "Chunks API returns doc id + page refs",
                    all(x["chunk_id"].startswith(did) and x["page_start"] >= 1 for x in ch["chunks"]),
                    f"{ch['total']} chunks"))
        rc = c.post(f"/api/v1/documents/{did}/rechunk", json={"chunk_size": 300, "chunk_overlap": 50}).json()
        res.append(("Text Extraction and Chunking Agent", "Re-chunk with new size/overlap",
                    rc.get("num_chunks", 0) > ch["total"] and rc["max_size"] <= 300,
                    f"{ch['total']} -> {rc.get('num_chunks')} chunks, max {rc.get('max_size')} chars"))
        q = c.post("/api/v1/query", json={"question": "What is the primary endpoint?"}).json()
        cit = q["results"][0]["citations"][0] if q.get("results") else {}
        res.append(("Text Extraction and Chunking Agent", "Query citations carry page numbers",
                    bool(cit.get("page_start")), f"page {cit.get('page_start')}"))
        cl = c.post("/api/v1/documents/classify",
                    json={"text": "RADIOLOGY REPORT\nExam: CT chest\nFindings: no effusion.\nImpression: normal study."}).json()
        res.append(("Document Classification Agent", "Classify endpoint returns type + evidence",
                    cl["document_type"] == "imaging_report" and bool(cl["evidence"]),
                    f"{cl['document_type']} ({cl['confidence']}, {cl['method']})"))
        cats = c.get("/api/v1/documents/categories").json()
        res.append(("Document Classification Agent", "8 types mapped to category groups",
                    sorted(t for g in cats for t in g["document_types"]).__len__() == 8, f"{len(cats)} groups"))
    return res


# ------------------------------------------------------------------ reports
def write_reports(results: dict, checks: list, out_dir: Path) -> None:
    cls, ext, integ = results["classification"], results["extraction"], results["chunk_integrity"]
    kpi_target = results["kpi_02_target"]
    labels = cls["labels"]
    doc = [f"# Document Processing - Classification, Extraction and Chunking\n\n**Generated:** {date.today().isoformat()}\n\n---\n",
           "## Pipeline\n\n```text\nPDF / DOCX / TXT\n"
           "  -> AG-1.1 Text Extraction and Chunking Agent\n"
           "       PyMuPDF page text -> cleaning (headers/footers, page numbers, hyphenation, unicode)\n"
           "       -> page map -> structural sections -> chunks (size, overlap, unit configurable)\n"
           "  -> AG-1.2 Document Classification Agent\n"
           "       rules (title, section headers, keywords, regex) + TF-IDF/logistic regression -> hybrid\n"
           "       -> document type, confidence, category group, evidence\n"
           "  -> AG-2 Section & Entity Extraction Agent (Phase 1)\n"
           "outputs/documents/<doc_id>.json   outputs/chunks/<doc_id>.jsonl\n```\n",
           "## Dataset\n\n" + md_table(["Item", "Value"], [
               ["Documents", cls["n_documents"]], ["Document types", len(labels)],
               ["Multi-page documents", ext["multi_page_documents"]],
               ["Untitled documents", results["untitled_count"]],
               ["Source", "data/dataset/ (synthetic, generated by backend/dataset/generate_dataset.py)"]]) + "\n",
           f"## Classification ({cls['cv_folds']}-fold cross-validation for ML and hybrid)\n\n" + md_table(
               ["Method", "Accuracy", "Macro F1", f"KPI-02 target {kpi_target}", "Untitled docs accuracy", "Errors"],
               [[m, cls[m]["accuracy"], cls[m]["macro_f1"], "met" if cls[m]["macro_f1"] >= kpi_target else "not met",
                 cls[m]["untitled_accuracy"], len(cls[m]["errors"])] for m in ("rules", "ml", "hybrid")]) + "\n",
           "### Stress test: titles and headings removed\n\nSame held-out documents with the title zone and all "
           "heading lines deleted, so only body text is left.\n\n" + md_table(["Method", "Accuracy"], [
               ["rules", f"{cls['stress_no_titles_or_headings']['rules']} "
                         f"({cls['stress_no_titles_or_headings']['rules_unknown']} returned unknown)"],
               ["ml", cls["stress_no_titles_or_headings"]["ml"]],
               ["hybrid", cls["stress_no_titles_or_headings"]["hybrid"]]]) + "\n",
           "### Per class (hybrid)\n\n" + md_table(["Type", "Precision", "Recall", "F1", "Support"],
               [[l, *cls["hybrid"]["per_class"][l].values()] for l in labels]) + "\n",
           "> The dataset is synthetic and template-based, so these scores are an upper bound. "
           "Expect lower numbers on real documents; add real de-identified samples to "
           "`data/dataset/` and `labels.csv` and re-run.\n",
           "## Extraction and Cleaning\n\n" + md_table(["Check", "Result"], [
               ["Extraction engine", ", ".join(f"{k}: {v}" for k, v in ext["methods"].items())],
               ["Page count matches source", f"{ext['page_count_match']}/{ext['documents']}"],
               ["Hospital banner removed", f"{ext['banner_removed']}/{ext['documents']}"],
               ["'Page x of y' footers removed", f"{ext['page_footer_removed']}/{ext['documents']}"],
               ["Pages without a text layer", ext["pages_without_text"]],
               ["Characters before -> after cleaning", f"{ext['chars_before']:,} -> {ext['chars_after']:,}"]]) + "\n",
           "## Chunk identifiers and page references\n\n" + md_table(["Check", "Result"], [
               ["Chunks checked", integ["chunks"]],
               ["Chunk text matches document offsets", f"{integ['chunks'] - integ['text_offset_mismatches']}/{integ['chunks']}"],
               ["Valid page references", f"{integ['chunks'] - integ['invalid_page_refs']}/{integ['chunks']}"],
               ["Unique ids prefixed with doc id", "yes" if integ["id_problems"] == 0 else f"{integ['id_problems']} problems"],
               ["Chunks spanning two pages", integ["chunks_spanning_pages"]]]) + "\n",
           "## Chunk size and overlap sweep\n\n" + md_table(
               ["Unit", "Size", "Overlap", "Chunks", "Avg size", "Max size", "Text coverage"],
               [[r["unit"], r["size"], r["overlap"], r["chunks"], r["avg_size"], r["max_size"], r["text_coverage"]]
                for r in results["chunking_sweep"]]) + "\n",
           "Default: `CNLP_CHUNK_SIZE=800`, `CNLP_CHUNK_OVERLAP=120`, `CNLP_CHUNK_UNIT=chars`, "
           "`CNLP_CHUNK_RESPECT_SECTIONS=true`.\n"]
    (out_dir / "09_document_processing.md").write_text("\n".join(doc), encoding="utf-8")

    ok = all(c[2] for c in checks)
    m3 = [f"# Milestone M3 - Document Processing Completed\n\n**Generated:** {date.today().isoformat()}\n\n---\n",
          f"## Automated checks: **{'READY FOR APPROVAL' if ok else 'BLOCKED'}** ({sum(c[2] for c in checks)}/{len(checks)} passed)\n",
          md_table(["Deliverable", "Check", "Result", "Detail"],
                   [[d, c, "PASS" if p else "FAIL", det] for d, c, p, det in checks]), "\n## Deliverables\n"]
    for d in ["Document Classification Agent", "Text Extraction and Chunking Agent",
              "PDF processing implementation", "Sample clinical document dataset"]:
        m3.append(f"- [{'x' if all(c[2] for c in checks if c[0] == d) else ' '}] {d}")
    m3.append("\n## Approval\n\n" + md_table(["Role", "Name", "Decision", "Date"],
                                            [["Project owner", "", "", ""], ["Reviewer", "", "", ""]]))
    (out_dir / "10_milestone_M3_signoff.md").write_text("\n".join(m3) + "\n", encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description="Evaluate document processing and write the M3 report")
    ap.add_argument("--no-train", action="store_true", help="Do not (re)train the saved ML model")
    args = ap.parse_args()
    settings = get_settings()
    cfg = load_project_config(settings.config_dir)

    docs = load_dataset(settings, mode="rules")
    print(f"Processed {len(docs)} dataset documents")
    if not args.no_train:
        train_and_save(settings)
        print(f"Saved ML model to {settings.classifier_model_path}")

    from backend.agents.extraction_agent import ExtractionAgent
    kpi02 = next(k.target for k in cfg.kpis if k.id == "KPI-02")
    results = {
        "kpi_02_target": kpi02,
        "untitled_count": sum(not d.has_title for d in docs),
        "classification": evaluate_classification(
            docs, settings.ml_weight,
            RuleBasedClassifier(cfg.document_types, load_ingestion_config(settings.config_dir)["classification"])),
        "extraction": evaluate_extraction(docs),
        "chunk_integrity": check_chunk_integrity(docs),
        "chunking_sweep": chunking_sweep(docs, ExtractionAgent(cfg.document_types)),
        "dataset_types": dict(Counter(d.label for d in docs)),
    }
    FileStore(settings.outputs_dir).save_json(results, "evaluations", "document_processing.json")
    labels = results["classification"]["labels"]
    FileStore(settings.outputs_dir).save_csv(
        [{"true \\ pred": l, **dict(zip(labels, row))} for l, row in zip(labels, results["classification"]["confusion_hybrid"])],
        "evaluations", "classification_confusion.csv")

    cls, ext, integ = results["classification"], results["extraction"], results["chunk_integrity"]
    ds = Path(settings.dataset_dir)
    checks = [
        ("Sample clinical document dataset", "All 8 types present with labels",
         len(results["dataset_types"]) == 8, ", ".join(f"{k}: {v}" for k, v in results["dataset_types"].items())),
        ("Sample clinical document dataset", "labels.csv, qa_gold.json and README present",
         all((ds / f).exists() for f in ("labels.csv", "qa_gold.json", "README.md")), str(ds.name)),
        ("Sample clinical document dataset", "Multi-page and untitled documents included",
         ext["multi_page_documents"] > 0 and results["untitled_count"] > 0,
         f"{ext['multi_page_documents']} multi-page, {results['untitled_count']} untitled"),
        ("PDF processing implementation", "Every PDF extracted with PyMuPDF, page counts match",
         ext["methods"].get("pymupdf") == len(docs) and ext["page_count_match"] == len(docs),
         f"{ext['page_count_match']}/{len(docs)}"),
        ("Text Extraction and Chunking Agent", "Headers, footers and page numbers cleaned",
         ext["banner_removed"] == len(docs) and ext["page_footer_removed"] == len(docs),
         f"{ext['chars_before']:,} -> {ext['chars_after']:,} chars"),
        ("Text Extraction and Chunking Agent", "Chunk ids and page references valid",
         integ["text_offset_mismatches"] == 0 and integ["invalid_page_refs"] == 0 and integ["id_problems"] == 0,
         f"{integ['chunks']} chunks, {integ['chunks_spanning_pages']} span pages"),
        ("Text Extraction and Chunking Agent", "Configurable size/overlap keeps full text coverage",
         all(r["text_coverage"] == 1.0 for r in results["chunking_sweep"]),
         f"{len(results['chunking_sweep'])} settings tested"),
        ("Document Classification Agent", f"Hybrid macro F1 >= KPI-02 target {kpi02}",
         cls["hybrid"]["macro_f1"] >= kpi02,
         f"rules {cls['rules']['macro_f1']}, ml {cls['ml']['macro_f1']}, hybrid {cls['hybrid']['macro_f1']}"),
    ] + api_checks(settings)

    write_reports(results, checks, DOCS_DIR)
    for d, c, p, det in checks:
        print(f"[{'PASS' if p else 'FAIL'}] {d}: {c}  {det}")
    print("Wrote docs/09_document_processing.md, docs/10_milestone_M3_signoff.md, "
          "outputs/evaluations/document_processing.json")
    return 0 if all(c[2] for c in checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
