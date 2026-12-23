"""Source references must point to real text: the right document, exact offsets, the right page."""
import pytest

from backend.ingestion.chunker import PageMap

QUESTIONS = ["What is the impression?", "What was the discharge date?", "What are the allergies?",
             "Which visit is this?", "What phase is the study?", "What was the blood pressure?"]


def _document(env, doc_id):
    repo = env.c.app.state.container.repository
    return repo.get(doc_id), {c.chunk_id for c in repo.get_chunks(doc_id)}


@pytest.mark.parametrize("question", QUESTIONS)
def test_references_resolve_to_document_text(env, question):
    a = env.ask(question)
    assert a["references"], a
    for ref in a["references"]:
        doc, chunk_ids = _document(env, ref["doc_id"])
        assert doc is not None, ref
        quote = doc.raw_text[ref["char_start"]:ref["char_end"]]
        assert quote.strip() == ref["quote"].strip()[: len(quote.strip())], (quote, ref["quote"])
        pm = PageMap(doc.pages)
        assert ref["page_start"] == pm.page_at(ref["char_start"])
        assert ref["chunk_id"] in chunk_ids
        meta = env.c.app.state.container.repository.get_metadata(ref["doc_id"])
        assert ref["file_name"] == meta["file_name"]


def test_cited_page_matches_label(env):
    """The discharge medications are on the page the evaluation dataset says."""
    from backend.evaluation.dataset import PdfText
    did = env.doc("discharge_summary")
    a = env.ask("List all discharge medications.", doc_ids=[did])
    pdf = PdfText(env.s.dataset_dir / "discharge_summary" / "discharge_summary_001.pdf")
    for ref in [r for r in a["references"] if r["cited"]]:
        assert pdf.find(ref["quote"]) == ref["page_start"]


def test_graph_citations_use_reference_offsets(env):
    a = env.ask("What is the impression?", doc_ids=[env.doc("imaging_report")])
    run = env.c.get(f"/api/v1/graph/runs/{a['run_id']}").json()
    refs = {(r["doc_id"], r["char_start"]) for r in a["references"] if r["cited"]}
    assert {(c["doc_id"], c["start"]) for c in run["citations"]} <= refs
