"""Ingestion tests: PDF handling, cleaning, chunking, classification, agents and API.
Run from Clinical_NLP:  python -m pytest -q
"""
import csv

import pymupdf
import pytest
from fastapi.testclient import TestClient

from backend.agents.contracts import Page, Section
from backend.api.main import create_app
from backend.core import load_project_config
from backend.core.settings import Settings
from backend.dataset.generate_dataset import generate
from backend.ingestion.chunker import Chunker, ChunkingConfig
from backend.ingestion.classifier import MLClassifier
from backend.ingestion.config import build_classifier, load_ingestion_config
from backend.ingestion.pdf_handler import extract_pages, validate_pdf_bytes
from backend.ingestion.pipeline import IngestionPipeline
from backend.ingestion.text_cleaner import TextCleaner

API = "/api/v1"


@pytest.fixture(scope="module")
def cfg():
    return load_project_config()


@pytest.fixture(scope="module")
def ing():
    return load_ingestion_config(Settings().config_dir)


@pytest.fixture(scope="module")
def dataset(tmp_path_factory):
    out = tmp_path_factory.mktemp("dataset")
    generate(out, per_type=2, seed=11)
    return out


def make_pdf(pages: list[str]) -> bytes:
    doc = pymupdf.open()
    for i, body in enumerate(pages, 1):
        p = doc.new_page()
        p.insert_text((56, 40), "Acme Clinic | Confidential")
        p.insert_textbox(pymupdf.Rect(56, 70, 540, 780), body, fontsize=10)
        p.insert_text((280, 815), f"Page {i} of {len(pages)}")
    return doc.tobytes()


# ---------------- PDF handling ----------------
def test_validate_pdf(tmp_path):
    good = make_pdf(["Hello world"])
    assert validate_pdf_bytes(good, 10).ok
    assert not validate_pdf_bytes(b"plain text", 10).ok
    assert "limit" in validate_pdf_bytes(make_pdf(["a", "b", "c"]), 2).reason
    enc = pymupdf.open()
    enc.new_page()
    locked = enc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="u", owner_pw="o")
    assert "password" in validate_pdf_bytes(locked, 10).reason


def test_pymupdf_extracts_pages(tmp_path):
    f = tmp_path / "x.pdf"
    f.write_bytes(make_pdf(["First page text.", "Second page text."]))
    res = extract_pages(f)
    assert res.method == "pymupdf" and res.page_count == 2
    assert "Second page" in res.pages[1]


# ---------------- cleaning ----------------
def test_cleaner_removes_headers_footers_only_at_edges(ing):
    body_repeat = "Continue current therapy."
    pages = [f"Acme Clinic | Confidential\nBody one.\n{body_repeat}\nMore text\nPage 1 of 2",
             f"Acme Clinic | Confidential\n{body_repeat}\nBody two hyper-\ntension noted.\nPage 2 of 2"]
    cleaned, report = TextCleaner(ing["cleaning"]).clean_pages(pages)
    assert all("Acme Clinic" not in p and "Page" not in p for p in cleaned)
    assert body_repeat in cleaned[0] and body_repeat in cleaned[1]       # body text kept
    assert "hypertension" in cleaned[1] and report.hyphen_joins == 1


def test_cleaner_unicode_and_bullets(ing):
    out = TextCleaner(ing["cleaning"]).clean_text("ﬁndings:\n• item one\n\n\n\nend\x00")
    assert out.startswith("findings") and "- item one" in out and "\x00" not in out and "\n\n\n" not in out


# ---------------- chunking ----------------
def _pages(text, cut):
    return [Page(1, text[:cut], 0, cut), Page(2, text[cut + 2:], cut + 2, len(text))]


def test_chunk_size_overlap_and_pages():
    text = " ".join(f"Sentence number {i} about clinical findings." for i in range(60))
    cut = len(text) // 2
    text = text[:cut] + "\n\n" + text[cut + 2:]
    chunks = Chunker(ChunkingConfig(300, 60, "chars", False)).chunk("doc1", text, _pages(text, cut), [])
    assert all(c.n_chars <= 300 for c in chunks)
    assert all(b.char_start < a.char_end for a, b in zip(chunks, chunks[1:]))   # overlap
    assert chunks[0].page_start == 1 and chunks[-1].page_end == 2
    assert any(c.page_start == 1 and c.page_end == 2 for c in chunks)
    assert all(text[c.char_start:c.char_end] == c.text for c in chunks)
    assert [c.chunk_id for c in chunks][:2] == ["doc1::c0000", "doc1::c0001"]


def test_chunk_words_unit():
    text = " ".join(f"w{i}" for i in range(100))
    chunks = Chunker(ChunkingConfig(30, 10, "words", False)).chunk("d", text, [Page(1, text, 0, len(text))], [])
    assert all(c.n_words <= 30 for c in chunks) and chunks[1].text.split()[0] == "w20"


def test_chunk_respects_sections():
    text = "Findings:\n" + "A" * 50 + "\nImpression:\n" + "B" * 50
    secs = [Section("Findings", "", 0, 61), Section("Impression", "", 61, len(text))]
    chunks = Chunker(ChunkingConfig(70, 10, "chars", True)).chunk("d", text, [Page(1, text, 0, len(text))], secs)
    assert [c.section for c in chunks] == ["Findings", "Impression"]


def test_invalid_chunk_config():
    with pytest.raises(ValueError):
        ChunkingConfig(100, 100)


# ---------------- classification ----------------
def test_rules_classify_dataset(cfg, ing, dataset):
    pipe = IngestionPipeline(cfg, Settings(), classifier_mode="rules")
    rows = list(csv.DictReader(open(dataset / "labels.csv")))
    assert len({r["document_type"] for r in rows}) == 8
    for r in rows:
        st = pipe.process(dataset / r["file"])
        assert st.document_type == r["document_type"], r["file"]
        assert st.classification["evidence"]


def test_unknown_for_unrelated_text(cfg, ing):
    clf = build_classifier(cfg, ing, Settings(), "rules")
    assert clf.classify("The quick brown fox jumps over the lazy dog. Weather is sunny.").document_type == "unknown"


def test_ml_train_save_load_hybrid(cfg, ing, dataset, tmp_path):
    pipe = IngestionPipeline(cfg, Settings(), classifier_mode="rules")
    rows = list(csv.DictReader(open(dataset / "labels.csv")))
    texts = [pipe.process(dataset / r["file"]).raw_text for r in rows]
    model = MLClassifier.train(texts, [r["document_type"] for r in rows])
    path = model.save(tmp_path / "m.pkl")
    s = Settings(classifier_model_path=path)
    clf = build_classifier(cfg, ing, s, "hybrid")
    assert clf.effective_mode == "hybrid"
    res = clf.classify(texts[0])
    assert res.document_type == rows[0]["document_type"] and res.category_group


def test_hybrid_falls_back_to_rules_without_model(cfg, ing, tmp_path):
    clf = build_classifier(cfg, ing, Settings(classifier_model_path=tmp_path / "none.pkl"), "hybrid")
    assert clf.effective_mode == "rules"


# ---------------- agents / pipeline ----------------
def test_pipeline_multipage_document(cfg, dataset):
    pipe = IngestionPipeline(cfg, Settings())
    f = next(dataset.glob("clinical_trial_protocol/*.pdf"))
    st = pipe.process(f)
    assert [t["agent"] for t in st.trace] == ["AG-1.1", "AG-1.2", "AG-2"]
    assert len(st.pages) == 2 and st.metadata["extraction_method"] == "pymupdf"
    assert "synthetic general hospital" not in st.raw_text.lower()
    assert all(c.document_type == "clinical_trial_protocol" for c in st.chunks)
    assert max(c.page_end for c in st.chunks) == 2


# ---------------- API ----------------
@pytest.fixture(scope="module")
def client(tmp_path_factory, dataset):
    tmp = tmp_path_factory.mktemp("api_ing")
    s = Settings(outputs_dir=tmp / "out", uploads_dir=tmp / "up", dataset_dir=dataset,
                 log_level="WARNING", classifier_model_path=tmp / "none.pkl")
    with TestClient(create_app(s)) as c:
        yield c


def test_api_load_dataset_and_filters(client):
    r = client.post(f"{API}/documents/load-dataset").json()
    assert r["accepted"] == 16
    diag = client.get(f"{API}/documents", params={"category_group": "diagnostics"}).json()
    assert diag["total"] == 4 and {d["document_type"] for d in diag["documents"]} == {"lab_report", "imaging_report"}


def test_api_pdf_upload_pages_chunks(client):
    pdf = make_pdf(["DISCHARGE SUMMARY\nAdmission Date: 2026-01-01\nDiagnosis: Asthma.",
                    "Discharge Medications:\nSalbutamol 100 mcg as needed."])
    r = client.post(f"{API}/documents/upload", files=[("files", ("ds.pdf", pdf, "application/pdf"))]).json()
    doc = r["results"][0]["document"]
    assert doc["num_pages"] == 2 and doc["document_type"] == "discharge_summary"
    pages = client.get(f"{API}/documents/{doc['doc_id']}/pages").json()
    assert [p["page_number"] for p in pages["pages"]] == [1, 2]
    p2 = client.get(f"{API}/documents/{doc['doc_id']}/chunks", params={"page": 2}).json()
    assert p2["total"] >= 1 and all(c["page_end"] >= 2 for c in p2["chunks"])
    q = client.post(f"{API}/query", json={"question": "What are the discharge medications?",
                                          "doc_ids": [doc["doc_id"]]}).json()
    assert q["results"][0]["citations"][0]["page_start"] == 2


def test_api_rechunk_and_validation(client):
    did = client.get(f"{API}/documents", params={"document_type": "clinical_trial_protocol"}).json()["documents"][0]["doc_id"]
    r = client.post(f"{API}/documents/{did}/rechunk", json={"chunk_size": 200, "chunk_overlap": 40})
    assert r.status_code == 200 and r.json()["max_size"] <= 200
    assert client.get(f"{API}/documents/{did}/chunks").json()["chunking"]["size"] == 200
    bad = client.post(f"{API}/documents/{did}/rechunk", json={"chunk_size": 100, "chunk_overlap": 150})
    assert bad.status_code == 422


def test_api_classify_and_categories(client):
    r = client.post(f"{API}/documents/classify", json={"text": "LABORATORY REPORT\nTest Results:\nHbA1c 7.1 % (Reference Range 4.0 - 5.6) HIGH"})
    assert r.json()["document_type"] == "lab_report" and r.json()["category_group"] == "diagnostics"
    assert len(client.get(f"{API}/documents/categories").json()) == 3


def test_api_rejects_bad_pdfs_and_dedupes(client):
    pdf = make_pdf(["PRESCRIPTION\nAmlodipine 5 mg tablet oral once daily\nRefills: 1"])
    files = [("files", ("a.pdf", pdf, "application/pdf")), ("files", ("b.pdf", pdf, "application/pdf")),
             ("files", ("c.pdf", b"nope", "application/pdf"))]
    res = {x["file_name"]: x for x in client.post(f"{API}/documents/upload", files=files).json()["results"]}
    assert res["b.pdf"]["duplicate_of"] == res["a.pdf"]["document"]["doc_id"]
    assert not res["c.pdf"]["accepted"]
