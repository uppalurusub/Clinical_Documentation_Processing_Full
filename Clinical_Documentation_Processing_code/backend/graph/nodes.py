"""The five processing nodes of the Clinical RAG graph.

Each node wraps one of the five agents built in earlier phases; the graph adds the wiring,
shared state and routing around them.

    intake      AG-1  Text Extraction & Chunking (AG-1.1) + Document Classification (AG-1.2)
    extraction  AG-2  Sections & entities, then writes the document record and chunk files
    retrieval   AG-3  ingest stage: embed + index (AG-3.1)   query stage: semantic / keyword / hybrid search
    answer      AG-4  Question answering with citations, one answer per candidate document
    validation  AG-5  ingest stage: quality gate   query stage: grounding, confidence, review flag
                      and decides what happens next (end, start the query, or retry retrieval)

A node never raises: failures are written to state["errors"] and the router sends the run to
validation, which marks it failed.
"""
from __future__ import annotations

import copy
import functools
import logging
import re
import time
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable

import numpy as np

from typing import Optional

from backend.agents import QuestionAnsweringAgent, ValidationAgent
from backend.agents.answer_generation_agent import AnswerGenerationValidationAgent
from backend.agents.clinical_retrieval_agent import ClinicalRetrievalAgent
from backend.llm.extractive import ExtractiveLLM
from backend.nlp.clinical_terms import expand_query, term_coverage
from backend.agents.retrieval_agent import tokens
from backend.agents.contracts import Chunk, DocumentState
from backend.core.file_store import FileStore
from backend.core.settings import Settings
from backend.implementations.base import DocumentRepository
from backend.implementations.ingestion_processor import save_document
from backend.ingestion.chunker import PageMap
from backend.ingestion.pipeline import IngestionPipeline
from backend.services.indexing_service import IndexingService
from backend.vectorstore.chroma_store import ChromaVectorStore
from backend.vectorstore.embeddings import EmbeddingProvider
from .state import ClinicalRAGState

log = logging.getLogger("graph")
NO_ANSWER = "No supporting passage found in the selected documents."


@dataclass
class GraphDeps:
    """Everything the nodes need; built once by the service container."""
    settings: Settings
    pipeline: IngestionPipeline
    repo: DocumentRepository
    files: FileStore
    indexing: IndexingService
    embedder: EmbeddingProvider
    vector_store: ChromaVectorStore
    retriever: Optional["ClinicalRetrievalAgent"] = None              # AG-3 query side
    answerer: Optional["AnswerGenerationValidationAgent"] = None      # AG-4/AG-5 with the LLM

    def __post_init__(self):
        if self.retriever is None:
            self.retriever = ClinicalRetrievalAgent(self.embedder, self.vector_store, self.repo)


def node(name: str, agent_id: str):
    """Times the node, logs its visit in `route` and `trace`, and turns exceptions into errors."""
    def wrap(fn: Callable[[GraphDeps, ClinicalRAGState], dict]):
        @functools.wraps(fn)
        def run(deps: GraphDeps, state: ClinicalRAGState) -> dict:
            t0 = time.perf_counter()
            try:
                update = fn(deps, state) or {}
                note = update.pop("_note", "ok")
            except Exception as exc:                         # keep the graph alive
                log.exception("Node %s failed", name)
                update, note = {"errors": [f"{name}: {exc}"]}, f"error: {exc}"
            update["route"] = [f"{name}[{state.get('stage')}]"] + update.get("route", [])
            update["trace"] = [{"node": name, "agent": agent_id, "stage": state.get("stage"),
                                "seconds": round(time.perf_counter() - t0, 4), "notes": note}]
            return update
        return run
    return wrap


def _persist(deps: GraphDeps, state: ClinicalRAGState, doc: DocumentState, processor: str = "langgraph") -> None:
    save_document(deps.files, doc)
    deps.repo.attach_metadata(doc.doc_id, file_name=state.get("file_name"), checksum=state.get("checksum"),
                              size_bytes=state.get("size_bytes"), processor=processor,
                              uploaded_at=datetime.now(timezone.utc).isoformat(), graph_run_id=state["run_id"])


# ---------------------------------------------------------------------------- 1. intake (AG-1)
@node("intake", "AG-1")
def intake(deps: GraphDeps, state: ClinicalRAGState) -> dict:
    p = deps.pipeline
    doc = DocumentState(doc_id=state["doc_id"], file_path=state["file_path"])
    doc = p.extract_chunk(doc)                                # AG-1.1
    if doc.errors:
        return {"document": doc, "errors": doc.errors, "_note": "extraction failed"}
    doc = p.classify(doc)                                     # AG-1.2
    doc.metadata.update(file_name=state.get("file_name"), checksum=state.get("checksum"))
    return {"document": doc, "document_type": doc.document_type, "type_confidence": doc.type_confidence,
            "category_group": doc.classification.get("category_group"), "num_pages": len(doc.pages),
            "num_chunks": len(doc.chunks), "warnings": [w for w in [doc.metadata.get("warning")] if w],
            "_note": f"{doc.document_type} ({doc.type_confidence}), {len(doc.pages)} pages, {len(doc.chunks)} chunks"}


# ---------------------------------------------------------------------------- 2. extraction (AG-2)
@node("extraction", "AG-2")
def extraction(deps: GraphDeps, state: ClinicalRAGState) -> dict:
    doc = deps.pipeline.sections_entities(state["document"])
    if doc.errors:
        return {"document": doc, "errors": doc.errors, "_note": "section/entity extraction failed"}
    _persist(deps, state, doc)                                # documents/<id>.json + chunks/<id>.jsonl
    return {"document": doc, "num_entities": len(doc.entities),
            "_note": f"{len(doc.sections)} sections, {len(doc.entities)} entities, saved"}


# ---------------------------------------------------------------------------- 3. retrieval (AG-3)
@node("retrieval", "AG-3")
def retrieval(deps: GraphDeps, state: ClinicalRAGState) -> dict:
    if state.get("stage") == "ingest":                        # ---- index the new document (AG-3.1)
        if not deps.settings.auto_index:
            return {"indexed": False, "index_result": {"status": "skipped", "reason": "CNLP_AUTO_INDEX=false"},
                    "_note": "indexing disabled"}
        res = deps.indexing.index_document(state["doc_id"], force=True)
        return {"indexed": res["status"] == "indexed", "index_result": res,
                "warnings": [f"indexing: {res['reason']}"] if res.get("reason") else [],
                "_note": f"{res['status']} {res['vectors']} vectors"}

    # ---- query stage: Clinical Retrieval Agent. Attempt 1 uses the configured strategy;
    # retries widen to hybrid with twice as many chunks.
    s = deps.settings
    attempt = state.get("attempts", 0) + 1
    strategy = s.graph_retrieval if attempt == 1 else "hybrid"
    if s.answer_mode == "llm":
        k = s.rag_top_k * (1 if attempt == 1 else 2)                       # top-K chunks for the prompt
    else:
        k = min(state.get("top_k", 3) * (1 if attempt == 1 else 2) * state.get("max_documents", 5) * 2, 200)
    res = deps.retriever.retrieve(state["question"], strategy, k, state.get("doc_ids"),
                                  state.get("document_types"), state.get("category_group_filter"))
    return {"attempts": attempt, "retrieval_strategy": res.strategy, "retrieved": res.passages,
            "warnings": res.warnings, "answer_states": [], "generation": {}, "gen_attempts": 0,
            "_note": f"attempt {attempt}: {res.strategy}, k={k}, {len(res.passages)} passages, {res.took_ms} ms"}


# ---------------------------------------------------------------------------- 4. answer (AG-4)
SENTENCE = re.compile(r"(?:[^\n.]|\.(?=\d))+\.?")        # a dot before a digit (7.4) is not a sentence end


HEADING_ONLY = re.compile(r"^[A-Za-z][A-Za-z /&()'-]{1,60}:$")


def _sentences(hit: dict, doc: DocumentState) -> list[tuple[str, int, int, str]]:
    """Split a retrieved chunk into sentences/lines with absolute offsets and their own section
    (a chunk can pack several small sections); heading-only lines are skipped."""
    out = []
    for m in SENTENCE.finditer(hit["text"]):
        piece = m.group(0).strip()
        if len(piece) < 3 or HEADING_ONLY.match(piece):
            continue
        lead = len(m.group(0)) - len(m.group(0).lstrip())
        start = hit["char_start"] + m.start() + lead
        section = next((sec.name for sec in doc.sections if sec.start <= start < sec.end), hit["section"])
        out.append((piece, start, start + len(piece), section))
    return out


def _evidence(deps: GraphDeps, question: str, hits: list[dict], doc: DocumentState, limit: int) -> list[Chunk]:
    """Pick the best sentences inside the retrieved chunks. Score (0-1):
       0.4 x embedding similarity to the question
     + 0.4 x share of question terms (stemmed) found in the sentence or its section name
     + 0.2 x share of question terms found in the section name (the section the question asks about)"""
    cands = [(h, *s) for h in hits for s in _sentences(h, doc)]
    if not cands:
        return []
    q_terms = set(tokens(question))
    q_vec = np.asarray(deps.embedder.embed_query(question))
    s_vecs = np.asarray(deps.embedder.embed_documents([c[1] for c in cands]))
    sims = s_vecs @ q_vec / (np.linalg.norm(s_vecs, axis=1) * (np.linalg.norm(q_vec) or 1) + 1e-9)
    scored = []
    for (h, text, start, end, section), sim in zip(cands, sims):
        overlap = len(q_terms & set(tokens(text + " " + section))) / len(q_terms) if q_terms else 0.0
        sec_overlap = len(q_terms & set(tokens(section))) / len(q_terms) if q_terms else 0.0
        scored.append(Chunk(f"{h['chunk_id']}@{start}", section, text, start, end,
                            round(0.4 * max(float(sim), 0.0) + 0.4 * overlap + 0.2 * sec_overlap, 4)))
    scored.sort(key=lambda c: -c.score)
    return scored[:limit]


@node("answer", "AG-4")
def answer(deps: GraphDeps, state: ClinicalRAGState) -> dict:
    if deps.settings.answer_mode == "llm" and deps.answerer is not None:
        return _answer_llm(deps, state)
    qa, by_doc = QuestionAnsweringAgent(), OrderedDict()
    for h in state.get("retrieved", []):                      # already best-first
        by_doc.setdefault(h["doc_id"], []).append(h)
    k = state.get("top_k", 3) * max(1, state.get("attempts", 1))
    states, missing = [], []
    for doc_id, hits in list(by_doc.items())[: state.get("max_documents", 5)]:
        base = deps.repo.get(doc_id)
        if base is None:
            missing.append(doc_id)
            continue
        st = copy.deepcopy(base)
        st.question, st.trace = state["question"], []
        st.retrieved_chunks = _evidence(deps, state["question"], hits[:k], base, k)   # sentence-level evidence
        st.metadata["chunk_score"] = hits[0]["score"]
        states.append(qa(st))                                 # AG-4 extractive answer + citations
    return {"answer_states": states,
            "warnings": [f"indexed but not in repository: {', '.join(missing)}"] if missing else [],
            "_note": f"{len(states)} document answer(s)"}


def _answer_llm(deps: GraphDeps, state: ClinicalRAGState) -> dict:
    """Prompt Llama 3.3 70B (OpenRouter) with the top-K chunks; on a regeneration turn, include the
    previous draft and the validation problems so the model can fix them."""
    prev = state.get("generation") or {}
    regenerate = bool(prev.get("draft")) and state.get("next_action") == "regenerate"
    names = {p["doc_id"]: deps.repo.get_metadata(p["doc_id"]).get("file_name") for p in state.get("retrieved", [])}
    gen = deps.answerer.generate(
        state["question"], state.get("retrieved", []), k=deps.settings.rag_top_k * max(1, state.get("attempts", 1)),
        previous_answer=prev.get("draft") if regenerate else None,
        problems=(state.get("validation_report") or {}).get("problems") if regenerate else None,
        run_id=state["run_id"], file_names=names)
    llm = gen.get("llm") or {}
    warn = [f"LLM error ({gen['error']['code']}): {gen['error']['message'][:160]} - used extractive fallback"] \
        if gen.get("error") else ([deps.answerer.setup_note] if gen["status"] == "extractive" and deps.answerer.setup_note else [])
    return {"generation": {k: v for k, v in gen.items() if k != "messages"}, "prompt_messages": gen.get("messages"),
            "gen_attempts": state.get("gen_attempts", 0) + 1, "llm": llm, "warnings": warn,
            "_note": f"{gen['status']}: {llm.get('provider', '-')}/{llm.get('model', '-')}, "
                     f"{len(gen['sources'])} sources{', regenerated' if regenerate else ''}"
                     f"{', cached' if llm.get('cached') else ''}"}


# ---------------------------------------------------------------------------- 5. validation (AG-5)
def _citations(st: DocumentState) -> list[dict]:
    pm = PageMap(st.pages) if st.pages else None
    return [{**vars(c), "page_start": pm.page_at(c.start) if pm else None,
             "page_end": pm.page_at(max(c.end - 1, c.start)) if pm else None} for c in st.citations]


def _validate_ingest(deps: GraphDeps, state: ClinicalRAGState) -> dict:
    doc: DocumentState | None = state.get("document")
    errors = state.get("errors", [])
    checks = {
        "text_extracted": bool(doc and doc.raw_text.strip()),
        "chunks_created": bool(doc and doc.chunks),
        "classified": bool(doc and doc.document_type != "unknown"),
        "sections_found": bool(doc and doc.sections),
        "indexed": bool(state.get("indexed")) or not deps.settings.auto_index,
        "no_errors": not errors,
    }
    if doc is not None and deps.repo.get(doc.doc_id) is None:
        _persist(deps, state, doc)                            # keep failed documents visible, like before
    if not (checks["text_extracted"] and checks["chunks_created"] and checks["no_errors"]):
        status = "failed"
    elif not (checks["classified"] and checks["indexed"]):
        status = "needs_review"
    else:
        status = "completed"
    nxt = "start_query" if state["mode"] == "ingest_and_query" and status != "failed" else "end"
    upd: dict[str, Any] = {"ingest_checks": checks, "status": status, "next_action": nxt,
                           "_note": f"ingest {status} -> {nxt}"}
    if nxt == "start_query":                                  # hand over to the query workflow
        upd.update(stage="query", doc_ids=[state["doc_id"]], attempts=0)
    return upd


def _validate_query(deps: GraphDeps, state: ClinicalRAGState) -> dict:
    validator = ValidationAgent(min_confidence=deps.settings.min_answer_confidence)
    answers = []
    for st in state.get("answer_states", []):
        st = validator(st)                                    # AG-5
        answers.append({"doc_id": st.doc_id, "document_type": st.document_type, "answer": st.answer,
                        "citations": _citations(st), "confidence": st.confidence,
                        "review_required": st.review_required, "review_reason": st.review_reason,
                        "retrieval_score": st.retrieved_chunks[0].score if st.retrieved_chunks else 0.0,
                        "chunk_score": st.metadata.get("chunk_score", 0.0),
                        "passages": [{"chunk_id": c.chunk_id, "section": c.section, "text": c.text,
                                      "score": c.score} for c in st.retrieved_chunks]})
    answers = [a for a in answers if a["citations"]]
    floor = deps.settings.graph_min_evidence
    for a in answers:                                         # relevance gate on top of AG-5's grounding check
        if a["retrieval_score"] < floor:
            a["review_required"] = True
            a["review_reason"] = (f"weak evidence (score {a['retrieval_score']} < {floor})"
                                  + ("" if a["review_reason"] == "passed checks" else f"; {a['review_reason']}"))
    answers.sort(key=lambda a: (a["retrieval_score"], a["confidence"]), reverse=True)   # best evidence first
    best = answers[0] if answers else None
    review = best["review_required"] if best else True
    can_retry = state.get("attempts", 0) < state.get("max_attempts", 2)
    nxt = "retry_retrieval" if review and can_retry else "end"
    status = "completed" if not review else "needs_review"
    return {"answers": answers, "answer": best["answer"] if best else NO_ANSWER,
            "best_doc_id": best["doc_id"] if best else None, "citations": best["citations"] if best else [],
            "confidence": best["confidence"] if best else 0.0, "review_required": review,
            "review_reason": best["review_reason"] if best else "no supporting passage retrieved",
            "status": status, "next_action": nxt,
            "_note": f"{'answer ok' if not review else 'needs review'} -> {nxt}"}


def _relevance(deps: GraphDeps, question: str, refs: list[dict]) -> tuple[float, float]:
    """(relevance, term coverage) of the cited evidence for the question.
    relevance = 0.4 x embedding similarity + 0.4 x coverage of question terms by sentence + heading
              + 0.2 x coverage by the heading alone.
    Coverage ignores generic question words and maps abbreviations (BP = blood pressure).  [D-05, D-09]
    A grounded answer can still answer the wrong thing; this catches it."""
    cited = [r for r in refs if r["cited"]]
    if not cited:
        return 0.0, 0.0
    q_vec = np.asarray(deps.embedder.embed_query(expand_query(question)))
    vecs = np.asarray(deps.embedder.embed_documents([r["quote"] for r in cited]))
    sims = vecs @ q_vec / (np.linalg.norm(vecs, axis=1) * (np.linalg.norm(q_vec) or 1) + 1e-9)
    best, best_cov = 0.0, 0.0
    for r, sim in zip(cited, sims):
        head = r.get("evidence_heading", "")
        cov = term_coverage(question, f"{r['quote']} {head}")
        sec = term_coverage(question, head) if head else 0.0
        best = max(best, 0.4 * max(float(sim), 0.0) + 0.4 * cov + 0.2 * sec)
        best_cov = max(best_cov, cov)
    return round(best, 4), round(best_cov, 4)


def _citation_dicts(refs: list[dict]) -> list[dict]:
    return [{"doc_id": r["doc_id"], "section": r["section"], "start": r["char_start"], "end": r["char_end"],
             "quote": r["quote"], "page_start": r["page_start"], "page_end": r["page_end"]} for r in refs]


def _validate_llm(deps: GraphDeps, state: ClinicalRAGState) -> dict:
    """Validate the generated answer. Invalid -> regenerate once with feedback; still invalid ->
    replace it with a quoted (extractive) answer and flag review. 'Not enough information' ->
    retry retrieval wider if attempts remain."""
    s, agent = deps.settings, deps.answerer
    gen = state.get("generation") or {}
    can_retry = state.get("attempts", 0) < state.get("max_attempts", 2)
    if not gen.get("sources"):                                  # nothing retrieved
        return {"answer": NO_ANSWER, "answers": [], "citations": [], "references": [], "best_doc_id": None,
                "confidence": 0.0, "review_required": True, "review_reason": "no supporting passage retrieved",
                "status": "needs_review", "next_action": "retry_retrieval" if can_retry else "end",
                "_note": "no context"}
    report = agent.validate(state["question"], gen)
    finish = (gen.get("llm") or {}).get("finish_reason")
    if finish in ("length", "content_filter", "error"):           # cut off or blocked: never accept [D-08]
        report.valid = False
        report.problems.append({"length": "The answer was cut off at the token limit (finish_reason=length); "
                                          "answer in fewer words.",
                                "content_filter": "The provider's content filter stopped the answer.",
                                "error": "The provider reported an error while generating."}[finish])
    if not report.valid and state.get("gen_attempts", 1) < s.llm_max_generation_attempts \
            and (gen.get("llm") or {}).get("provider") != "extractive":
        return {"validation_report": report.as_dict(), "next_action": "regenerate",
                "_note": f"invalid ({len(report.problems)} problems) -> regenerate"}

    answer_text, rejected = gen["draft"], None
    if not report.valid:                                        # never return an unvalidated LLM answer as-is
        rejected, problems = gen["draft"], report.problems
        sources = agent._sources(gen)
        answer_text = ExtractiveLLM().chat(agent.prompts.messages(state["question"], sources)).text  # quote sources
        report = agent.validator.validate(answer_text, sources, state["question"], max(x.score for x in sources))
        report.problems = [f"LLM answer rejected: {p}" for p in problems] + report.problems
    def page_of(doc_id: str, offset: int):
        doc = deps.repo.get(doc_id)
        return PageMap(doc.pages).page_at(offset) if doc and doc.pages else None
    refs = agent.references(gen, report, page_of, state["question"])
    relevance, coverage = _relevance(deps, state["question"], refs) if report.answerable else (0.0, 0.0)
    weak = report.answerable and (relevance < s.graph_min_evidence or coverage < s.graph_min_term_coverage)
    if weak:
        report.problems.append(f"weak evidence (relevance {relevance}, term coverage {coverage}): "
                               "the cited text may not answer this question")
    abstained = report.valid and not report.answerable and rejected is None
    review = (not report.valid) or (abstained and s.graph_flag_abstentions) or rejected is not None or weak \
        or (report.answerable and report.confidence < s.min_answer_confidence) or gen.get("status") == "fallback"
    reason = "passed checks" if not review else "; ".join(
        report.problems or (["model reports the documents do not contain the answer"] if not report.answerable
                            else [f"confidence {report.confidence} below {s.min_answer_confidence}"]
                            if report.confidence < s.min_answer_confidence else ["answer produced by the extractive fallback"]))
    nxt = "retry_retrieval" if ((not report.answerable or weak) and can_retry) else "end"
    best_doc = refs[0]["doc_id"] if refs and report.answerable else None
    entry = {"doc_id": best_doc or (refs[0]["doc_id"] if refs else ""),
             "document_type": refs[0]["document_type"] if refs else "", "answer": answer_text,
             "citations": _citation_dicts([r for r in refs if r["cited"]] or refs), "confidence": report.confidence,
             "review_required": review, "review_reason": reason,
             "retrieval_score": relevance,
             "passages": [{"chunk_id": x["chunk_id"], "section": x["section"], "text": x["text"], "score": x["score"]}
                          for x in gen["sources"]]}
    return {"answer": answer_text, "answers": [entry], "citations": entry["citations"], "references": refs,
            "best_doc_id": best_doc, "confidence": report.confidence, "review_required": review,
            "evidence_relevance": relevance,
            "review_reason": reason, "validation_report": report.as_dict(), "rejected_answer": rejected,
            "status": "completed" if not review else "needs_review", "next_action": nxt,
            "_note": f"{'valid' if report.valid else 'invalid'}, answerable={report.answerable}, "
                     f"confidence {report.confidence} -> {nxt}"}


@node("validation", "AG-5")
def validation(deps: GraphDeps, state: ClinicalRAGState) -> dict:
    if state.get("stage") == "ingest":
        return _validate_ingest(deps, state)
    if deps.settings.answer_mode == "llm" and deps.answerer is not None:
        return _validate_llm(deps, state)
    return _validate_query(deps, state)
