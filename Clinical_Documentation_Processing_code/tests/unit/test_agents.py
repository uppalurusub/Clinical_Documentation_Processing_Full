"""Unit tests: each agent on its own, with small hand-made inputs (no API, no network)."""
import copy

import pymupdf
import pytest

from backend.agents import (ExtractionAgent, IntakeClassificationAgent, QuestionAnsweringAgent, RetrievalAgent,
                            ValidationAgent)
from backend.agents.answer_generation_agent import AnswerGenerationValidationAgent
from backend.agents.classification_agent import DocumentClassificationAgent
from backend.agents.clinical_retrieval_agent import ClinicalRetrievalAgent
from backend.agents.contracts import Chunk, DocumentState
from backend.agents.embedding_indexing_agent import EmbeddingIndexingAgent
from backend.agents.text_extraction_chunking_agent import TextExtractionChunkingAgent
from backend.core import load_project_config
from backend.core.settings import Settings
from backend.ingestion.config import build_chunker, build_classifier, build_cleaner, load_ingestion_config
from backend.llm.base import LLMAuthError
from backend.llm.extractive import INSUFFICIENT, ExtractiveLLM
from backend.llm.mock_openrouter import MockOpenRouter
from backend.llm.openrouter import OpenRouterClient
from backend.llm.prompts import PromptBuilder, load_templates
from backend.llm.validation import AnswerValidator
from backend.vectorstore.chroma_store import ChromaVectorStore
from backend.vectorstore.embeddings import HashingEmbedder

CFG = load_project_config()
SETTINGS = Settings(classifier_model_path="none.pkl")
ING = load_ingestion_config(SETTINGS.config_dir)

LAB = ("LABORATORY REPORT\nTest Results:\nHbA1c 7.4 % (Reference Range 4.0 - 5.6) HIGH\n"
       "Creatinine 1.4 mg/dL (Reference Range 0.7 - 1.3) HIGH\nHemoglobin 12.9 g/dL (Reference Range 13.0 - 17.0) LOW")
DISCHARGE = ("DISCHARGE SUMMARY\nAdmission Date:\n2026-01-02\nDiagnosis:\nCommunity-acquired pneumonia\n"
             "Type 2 diabetes mellitus\nDischarge Medications:\nFerrous sulfate 200 mg twice daily.\n"
             "Metformin 500 mg twice daily.\nExamination:\nBP 145/73 mmHg, pulse 88 bpm, SpO2 97% on room air.")


def state(text: str, doc_id: str = "d1") -> DocumentState:
    return DocumentState(doc_id, f"{doc_id}.txt", raw_text=text)


# ---------------- AG-1 (Phase 1 intake) ----------------
def test_intake_classification_agent_keyword_classifier():
    st = IntakeClassificationAgent(CFG.document_types)(state(LAB))
    assert st.document_type == "lab_report" and st.type_confidence > 0.3


# ---------------- AG-2 extraction ----------------
def ents(text):
    a = ExtractionAgent(CFG.document_types)
    return a.extract_entities(text, a.detect_sections(text, "unknown"))


def test_extraction_medications_not_lab_values():                       # D-01
    meds = [e.text for e in ents(LAB + "\n" + DISCHARGE) if e.label == "medication"]
    assert "Metformin 500 mg" in meds
    assert not any(m.startswith(("Creatinine", "Hemoglobin")) for m in meds)


def test_extraction_two_word_drug_names():                               # D-02
    assert "Ferrous sulfate 200 mg" in [e.text for e in ents(DISCHARGE) if e.label == "medication"]


def test_extraction_diagnoses_and_vitals():                              # D-03
    e = ents(DISCHARGE)
    assert {"Community-acquired pneumonia", "Type 2 diabetes mellitus"} <= {x.text for x in e if x.label == "diagnosis"}
    assert {"BP 145/73 mmHg", "pulse 88 bpm", "SpO2 97%"} <= {x.text for x in e if x.label == "vital_sign"}


def test_extraction_negation_and_sections():
    a = ExtractionAgent(CFG.document_types)
    e = [x for x in a.extract_entities("Findings:\nNo Aspirin 75 mg was given.") if x.label == "medication"]
    assert e[0].text == "Aspirin 75 mg" and e[0].negated                 # D-14
    secs = [s.name for s in a.detect_sections("Patient presented with cough.\nFindings:\nclear", "unknown")]
    assert "Patient" not in secs and "Findings" in secs


# ---------------- AG-1.1 / AG-1.2 ----------------
@pytest.fixture
def lab_pdf(tmp_path):
    d = pymupdf.open()
    for i, body in enumerate([LAB, "Interpretation:\nGlycaemic control above target."], 1):
        p = d.new_page()
        p.insert_text((56, 40), "Synthetic General Hospital")
        p.insert_textbox(pymupdf.Rect(56, 70, 540, 780), body, fontsize=10)
        p.insert_text((280, 815), f"Page {i} of 2")
    path = tmp_path / "lab.pdf"
    d.save(path)
    return path


def test_text_extraction_chunking_agent(lab_pdf):
    agent = TextExtractionChunkingAgent(build_cleaner(ING), build_chunker(SETTINGS, size=120, overlap=20),
                                        ExtractionAgent(CFG.document_types))
    st = agent(DocumentState("lab", str(lab_pdf)))
    assert len(st.pages) == 2 and "Page 1 of 2" not in st.raw_text
    assert all(st.raw_text[c.char_start:c.char_end] == c.text for c in st.chunks)
    assert st.chunks[-1].page_end == 2 and st.chunks[0].chunk_id == "lab::c0000"


def test_document_classification_agent_sets_type_on_chunks(lab_pdf):
    a1 = TextExtractionChunkingAgent(build_cleaner(ING), build_chunker(SETTINGS), ExtractionAgent(CFG.document_types))
    st = DocumentClassificationAgent(build_classifier(CFG, ING, SETTINGS, "rules"))(a1(DocumentState("lab", str(lab_pdf))))
    assert st.document_type == "lab_report" and st.classification["evidence"]
    assert {c.document_type for c in st.chunks} == {"lab_report"}


# ---------------- AG-3 retrieval ----------------
def test_keyword_retrieval_agent():
    st = ExtractionAgent(CFG.document_types)(state(LAB))
    st.question = "What is the creatinine?"
    st = RetrievalAgent(top_k=2)(st)
    assert "Creatinine" in st.retrieved_chunks[0].text


@pytest.fixture
def indexed(tmp_path):
    from backend.implementations.file_repository import FileDocumentRepository
    from backend.core.file_store import FileStore
    emb = HashingEmbedder(1024)
    store = ChromaVectorStore(tmp_path / "v", emb.fingerprint, emb.dim)
    repo = FileDocumentRepository(tmp_path / "u", FileStore(tmp_path / "o"))
    a1 = TextExtractionChunkingAgent(build_cleaner(ING), build_chunker(SETTINGS, size=80, overlap=0),
                                     ExtractionAgent(CFG.document_types))
    st = a1(DocumentState("ds", "ds.txt", raw_text=DISCHARGE,
                          pages=[__import__("backend.agents.contracts", fromlist=["Page"]).Page(1, DISCHARGE, 0, len(DISCHARGE))]))
    st.document_type = "discharge_summary"
    EmbeddingIndexingAgent(emb, store)(st)
    return emb, store, repo, st


def test_embedding_indexing_agent_replaces(indexed):
    emb, store, _, st = indexed
    n = store.chunks.count()
    EmbeddingIndexingAgent(emb, store)(copy.deepcopy(st))
    assert store.chunks.count() == n and store.documents.count() == 1


def test_query_expansion_abbreviations(indexed):                          # D-04
    emb, store, repo, _ = indexed
    r = ClinicalRetrievalAgent(emb, store, repo).retrieve("What was the blood pressure?", "semantic", 1)
    assert "BP 145/73" in r.passages[0]["text"]


# ---------------- AG-4 / AG-5 (Phase 1) ----------------
def test_qa_and_validation_agents():
    st = state(LAB)
    st.document_type, st.type_confidence = "lab_report", 0.9
    st.question = "What is the HbA1c?"
    line = "HbA1c 7.4 % (Reference Range 4.0 - 5.6) HIGH"
    i = LAB.index(line)
    st.retrieved_chunks = [Chunk("c1", "Test Results", line, i, i + len(line), 2.0)]
    st = QuestionAnsweringAgent()(st)
    assert st.citations[0].quote.startswith("HbA1c")
    st = ValidationAgent(min_confidence=0.6)(st)
    assert st.confidence > 0.6 and not st.review_required
    weak = ValidationAgent(min_confidence=0.6)(copy.deepcopy(st))
    weak.type_confidence = 0.1
    assert ValidationAgent()(weak).review_required                     # low type confidence is flagged


# ---------------- LLM answer agent ----------------
def answer_agent(mock=None, fallback=True):
    llm = OpenRouterClient("k", "m", transport=(mock or MockOpenRouter()).transport(), max_retries=0)
    return AnswerGenerationValidationAgent(llm, PromptBuilder(load_templates(SETTINGS.config_dir)), AnswerValidator(0.5),
                                           fallback=ExtractiveLLM() if fallback else None)


PASSAGES = [{"chunk_id": "d1::c0", "doc_id": "d1", "text": LAB, "section": "Test Results", "char_start": 0,
             "char_end": len(LAB), "score": 0.8, "page_start": 1, "page_end": 1, "document_type": "lab_report"}]


def test_answer_agent_generate_validate_references():
    a = answer_agent()
    gen = a.generate("What is the creatinine result?", PASSAGES)
    rep = a.validate("What is the creatinine result?", gen)
    refs = a.references(gen, rep)
    assert gen["status"] == "ok" and rep.valid and "1.4" in gen["draft"]
    assert refs[0]["quote"].startswith("Creatinine") and refs[0]["cited"]


def test_answer_agent_falls_back_on_llm_error():
    a = answer_agent(MockOpenRouter().queue(status=401))
    gen = a.generate("What is the creatinine result?", PASSAGES)
    assert gen["status"] == "fallback" and gen["error"]["code"] == "llm_auth_or_credits"
    with pytest.raises(LLMAuthError):
        answer_agent(MockOpenRouter().queue(status=401), fallback=False).generate("Q?", PASSAGES)


# ---------------- offline extractive answerer ----------------
def ask_extractive(q, text=LAB, section="Test Results"):
    pb = PromptBuilder(load_templates(SETTINGS.config_dir))
    src = pb.select_sources([{**PASSAGES[0], "text": text, "section": section}], 3)
    return ExtractiveLLM().chat(pb.messages(q, src)).text


def test_extractive_answerer_abstains():                                  # D-05
    assert ask_extractive("What is the patient's home address?") == INSUFFICIENT
    assert "7.4" in ask_extractive("What is the HbA1c result?")


def test_extractive_answerer_lists():                                     # D-06
    out = ask_extractive("List all discharge medications.", DISCHARGE, "Discharge Medications")
    assert "Ferrous sulfate" in out and "Metformin" in out


def test_reference_prefers_sentence_matching_question():                   # D-21
    text = ("Findings:\nA 9 mm solid nodule in the right upper lobe.\n"
            "Impression:\nA 9 mm solid nodule in the right upper lobe.\n")
    src = {"char_start": 100, "text": text, "section": "Findings | Impression"}
    answer = "A 9 mm solid nodule in the right upper lobe."
    start, end, quote, heading = AnswerGenerationValidationAgent._evidence_span(src, answer, "What is the impression?")
    assert heading == "Impression" and quote == answer and start == 100 + text.index("Impression:") + len("Impression:\n")
    assert AnswerGenerationValidationAgent._evidence_span(src, answer)[3] == "Findings"   # no question: first match


def test_qualifier_words_are_not_required_terms():                          # D-21
    from backend.nlp.clinical_terms import term_coverage
    assert term_coverage("What was the primary diagnosis?", "Diagnosis Asthma, moderate persistent") == 1.0
    assert term_coverage("When was the sample collected?", "Collected: 2025-02-03") == 1.0


def test_extractive_prefers_content_over_title():                          # D-22
    from backend.llm.extractive import ExtractiveLLM
    body = ("Medication Order\nPrescriber:\nClinic 11\nMedications:\n"
            "Nitrofurantoin 100 mg capsule, oral, twice daily for 90 days.\nDispense: 30 Refills: 2\n")
    msg = ("Sources:\n[S1] (prescription.pdf, page 1, section: Header | Medications)\n" + body +
           "\nAnswer the question using only the sources.\nQuestion: Which medications are prescribed?")
    text = ExtractiveLLM().chat([{"role": "user", "content": msg}]).text
    assert "Nitrofurantoin 100 mg" in text and not text.startswith("Medication Order")
    from backend.nlp.clinical_terms import term_coverage
    assert term_coverage("What are the lab results?", "Test Results HbA1c 7.7 %") == 1.0
