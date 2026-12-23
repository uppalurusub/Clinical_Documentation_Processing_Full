"""Unit tests for the evaluation dataset builder."""
import random

from backend.dataset.templates import BUILDERS
from backend.evaluation.dataset import entity_labels, extra_questions


def test_vital_labels_complete():                                        # D-13
    rng = random.Random(1)
    doc = BUILDERS["clinical_report"](rng, 0)
    vit = {e["name"] for e in entity_labels(doc) if e["type"] == "vital_sign"}
    assert {"BP", "pulse", "SpO2"} <= vit


def test_every_type_has_an_unanswerable_question():
    rng = random.Random(2)
    for t, b in BUILDERS.items():
        qs = extra_questions(b(rng, 0))
        assert any(q["type"] == "unanswerable" for q in qs), t


def test_retrieval_metrics_count_chunks_once():
    """D-20: two passages inside the same relevant chunk must not push recall above 1."""
    from types import SimpleNamespace
    from backend.evaluation.evaluators import evaluate_retrieval

    chunk = SimpleNamespace(chunk_id="d::c0000", text="Impression: Left lower lobe 14 mm nodule.",
                            char_start=0, char_end=41)
    q = {"qid": "q1", "question": "What is the impression?", "answerable": True, "doc_key": "doc",
         "evidence": "Left lower lobe 14 mm nodule.", "expected_answer": "14 mm nodule",
         "status": "verified"}

    class Retriever:
        def retrieve(self, question, strategy, k, doc_ids):
            p = {"chunk_id": "d::c0000"}
            return SimpleNamespace(passages=[p, dict(p), {"chunk_id": "d::c0001"}], took_ms=1.0)

    summary, _ = evaluate_retrieval({"questions": [q]}, {"doc": "d"}, Retriever(), lambda d: [chunk], k=5)
    for key in ("semantic/in_document", "hybrid/in_document"):
        assert summary[key]["recall@3"] == 1.0 and summary[key]["recall@5"] == 1.0
