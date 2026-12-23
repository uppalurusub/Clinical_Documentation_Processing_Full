"""Every clinical document type end to end: classification, pages/chunks, indexing, an answer."""
import pytest

API = "/api/v1"
TYPES = ["clinical_report", "lab_report", "discharge_summary", "prescription", "medical_history",
         "clinical_trial_protocol", "case_report_form", "imaging_report"]
GROUP = {"clinical_report": "clinical_care", "discharge_summary": "clinical_care", "prescription": "clinical_care",
         "medical_history": "clinical_care", "lab_report": "diagnostics", "imaging_report": "diagnostics",
         "clinical_trial_protocol": "clinical_research", "case_report_form": "clinical_research"}


@pytest.mark.parametrize("doc_type", TYPES)
def test_document_type_end_to_end(env, doc_type):
    did = env.doc(doc_type)
    d = env.c.get(f"{API}/documents/{did}").json()
    assert d["document_type"] == doc_type and d["category_group"] == GROUP[doc_type]
    assert d["extraction_method"] == "pymupdf" and d["indexed"] and d["status"] == "processed"
    chunks = env.c.get(f"{API}/documents/{did}/chunks", params={"limit": 500}).json()["chunks"]
    assert chunks and all(1 <= c["page_start"] <= c["page_end"] <= d["num_pages"] for c in chunks)
    gold = [g for g in env.gold if g["document_type"] == doc_type]
    if doc_type == "clinical_report":                 # BP question: abbreviation fix D-04
        gold = [g for g in gold if "blood pressure" in g["question"]]
    q = gold[0]
    a = env.ask(q["question"], doc_ids=[did])
    assert q["expected_answer"].lower() in a["answer"].lower(), (q, a["answer"])
    assert a["references"] and all(r["doc_id"] == did for r in a["references"] if r["cited"])
