"""Evaluators for each layer. Each returns (summary metrics, per-item rows for CSV)."""
from __future__ import annotations

import re
from collections import defaultdict
from typing import Callable

import numpy as np

from backend.agents.contracts import DocumentState
from backend.agents.retrieval_agent import tokens
from .dataset import INSUFFICIENT, usable
from .metrics import classification_report, contains, mean_dicts, norm, prf, ranking_metrics, token_f1

SUPPORTED_ENTITY_TYPES = {"medication", "lab_value", "date", "diagnosis", "vital_sign"}   # what AG-2 extracts


# ------------------------------------------------------------------ 2. classification
def evaluate_classification(data: dict, states: dict[str, DocumentState], verified_only: bool = False):
    rows = []
    for d in data["documents"]:
        st = states.get(d["doc_key"])
        if not usable(d, verified_only) or st is None:
            continue
        rows.append({"doc_key": d["doc_key"], "true": d["document_type"], "pred": st.document_type,
                     "confidence": st.type_confidence, "correct": st.document_type == d["document_type"],
                     "has_title": d["has_title"], "method": st.classification.get("method"),
                     "true_group": d["category_group"], "pred_group": st.classification.get("category_group")})
    rep = classification_report([r["true"] for r in rows], [r["pred"] for r in rows])
    untitled = [r for r in rows if not r["has_title"]]
    rep["untitled_accuracy"] = round(sum(r["correct"] for r in untitled) / len(untitled), 4) if untitled else None
    rep["group_accuracy"] = round(sum(r["true_group"] == r["pred_group"] for r in rows) / len(rows), 4) if rows else 0
    rep["unknown_rate"] = round(sum(r["pred"] == "unknown" for r in rows) / len(rows), 4) if rows else 0
    return rep, rows


# ------------------------------------------------------------------ 3. extraction
def _entity_match(label: dict, ent_text: str) -> bool:
    t = norm(ent_text)
    if label["type"] == "date":
        return label["value"] in t
    return norm(label["name"]) in t and norm(label["value"]).replace(" ", "") in t.replace(" ", "")


def evaluate_extraction(data: dict, states: dict[str, DocumentState], verified_only: bool = False):
    counts = defaultdict(lambda: [0, 0, 0])                 # type -> tp, fp, fn
    rows, section_hits, section_total = [], 0, 0
    for d in data["documents"]:
        st = states.get(d["doc_key"])
        if st is None or not usable(d, verified_only):
            continue
        labels = [e for e in d["entities"] if usable(e, verified_only)]
        preds = [e for e in st.entities if not e.negated]
        matched_pred = set()
        for lab in labels:
            hit = next((i for i, p in enumerate(preds) if i not in matched_pred and p.label == lab["type"]
                        and _entity_match(lab, p.text)), None)
            if hit is not None:
                matched_pred.add(hit)
                counts[lab["type"]][0] += 1
            else:
                counts[lab["type"]][2] += 1
            rows.append({"doc_key": d["doc_key"], "type": lab["type"], "label": lab["text"],
                         "found": hit is not None, "predicted": preds[hit].text if hit is not None else ""})
        for i, p in enumerate(preds):
            if i not in matched_pred and p.label in SUPPORTED_ENTITY_TYPES:
                counts[p.label][1] += 1
                rows.append({"doc_key": d["doc_key"], "type": p.label, "label": "", "found": False,
                             "predicted": p.text})
        found = {s.name.lower() for s in st.sections}
        for sec in d["sections"]:
            section_total += 1
            section_hits += sec.lower() in found
    per_type = {t: prf(*c) for t, c in sorted(counts.items())}
    sup = [counts[t] for t in SUPPORTED_ENTITY_TYPES if t in counts]
    micro_sup = prf(*(sum(c[i] for c in sup) for i in range(3)))
    micro_all = prf(*(sum(c[i] for c in counts.values()) for i in range(3)))
    return {"per_type": per_type, "micro_supported_types": micro_sup, "micro_all_types": micro_all,
            "supported_types": sorted(SUPPORTED_ENTITY_TYPES),
            "section_recall": round(section_hits / section_total, 4) if section_total else 0.0}, rows


# ------------------------------------------------------------------ 4. retrieval
def _relevant_chunk_ids(chunks, q: dict) -> set[str]:
    ev, ans = norm(q["evidence"]), norm(q["expected_answer"])
    return {c.chunk_id for c in chunks if (ev and ev in norm(c.text)) or (ans and ans in norm(c.text))}


def evaluate_retrieval(data: dict, doc_ids: dict[str, str], retriever, get_chunks: Callable,
                       k: int = 5, strategies=("semantic", "hybrid"), verified_only: bool = False):
    """For each answerable question: relevant = chunks of its document that contain the evidence.
    Scope 'in_document' filters to that document (like /query with doc_ids); 'corpus' searches all."""
    rows, agg = [], defaultdict(list)
    skipped = 0
    for q in data["questions"]:
        if not q["answerable"] or not usable(q, verified_only) or q["doc_key"] not in doc_ids:
            continue
        did = doc_ids[q["doc_key"]]
        relevant = _relevant_chunk_ids(get_chunks(did), q)
        if not relevant:                               # evidence split across chunks: cannot be judged
            skipped += 1
            continue
        for strategy in strategies:
            for scope in ("in_document", "corpus"):
                res = retriever.retrieve(q["question"], strategy, k, [did] if scope == "in_document" else None)
                # judge stored chunks once each: several hybrid passages can sit in the same chunk [D-20]
                seen, ranked = set(), []
                for p in res.passages:
                    if p["chunk_id"] not in seen:
                        seen.add(p["chunk_id"])
                        ranked.append(p["chunk_id"] in relevant)
                m = ranking_metrics(ranked, len(relevant), (1, 3, k))
                agg[(strategy, scope)].append(m)
                rows.append({"qid": q["qid"], "strategy": strategy, "scope": scope, "relevant": len(relevant),
                             "retrieved": len(ranked), "first_relevant_rank": (ranked.index(True) + 1) if True in ranked else "",
                             "ms": res.took_ms, **{kk: round(v, 4) for kk, v in m.items()}})
    summary = {f"{s}/{sc}": mean_dicts(v) for (s, sc), v in agg.items()}
    summary["questions_judged"] = len({r["qid"] for r in rows})
    summary["questions_skipped"] = skipped
    summary["k"] = k
    return summary, rows


# ------------------------------------------------------------------ 5. answers
NUM = re.compile(r"\d+(?:[./]\d+)?")


def answer_relevance(embedder, question: str, answer: str) -> float:
    """0-1: 0.5 x embedding similarity(question, answer) + 0.5 x share of question terms in the answer."""
    if not answer.strip():
        return 0.0
    q, a = np.asarray(embedder.embed_query(question)), np.asarray(embedder.embed_documents([answer])[0])
    sim = float(q @ a / ((np.linalg.norm(q) * np.linalg.norm(a)) or 1))
    qt = set(tokens(question))
    cov = len(qt & set(tokens(answer))) / len(qt) if qt else 0.0
    return round(0.5 * max(sim, 0.0) + 0.5 * cov, 4)


def judge_answer(q: dict, answer: str) -> dict:
    """Correctness against the label. Lists: share of expected items present; numbers: exact value."""
    says_insufficient = INSUFFICIENT in (answer or "").lower()
    if not q["answerable"]:
        return {"correct": says_insufficient, "score": float(says_insufficient), "token_f1": None,
                "item_recall": None}
    if q["type"] == "list" and q["items"]:
        rec = sum(contains(answer, it) for it in q["items"]) / len(q["items"])
        return {"correct": rec == 1.0, "score": round(rec, 4), "token_f1": token_f1(answer, ", ".join(q["items"])),
                "item_recall": round(rec, 4)}
    if q["type"] == "numeric":
        ok = q["expected_answer"] in NUM.findall(answer or "")
        return {"correct": ok, "score": float(ok), "token_f1": token_f1(answer, q["expected_answer"]), "item_recall": None}
    ok = contains(answer, q["expected_answer"])
    return {"correct": ok, "score": float(ok), "token_f1": token_f1(answer, q["expected_answer"]), "item_recall": None}


def evaluate_answers(data: dict, doc_ids: dict[str, str], ask: Callable[[str, str], dict], embedder,
                     verified_only: bool = False, limit: int = 0):
    """ask(question, doc_id) -> /rag/ask response dict."""
    rows = []
    qs = [q for q in data["questions"] if usable(q, verified_only) and q["doc_key"] in doc_ids]
    for q in qs[: limit or None]:
        did = doc_ids[q["doc_key"]]
        a = ask(q["question"], did)
        j = judge_answer(q, a["answer"])
        refs = [r for r in a.get("references", []) if r.get("cited")]
        cites_target = any(r["doc_id"] == did for r in refs)
        cites_page = any(r["doc_id"] == did and q.get("page") and r.get("page_start") and
                         r["page_start"] <= q["page"] <= (r.get("page_end") or r["page_start"]) for r in refs)
        v = a.get("validation") or {}
        llm = a.get("llm") or {}
        usage = llm.get("usage") or {}
        rows.append({
            "qid": q["qid"], "doc_key": q["doc_key"], "type": q["type"], "question": q["question"],
            "expected": q["expected_answer"], "answer": a["answer"], **j,
            "relevance": answer_relevance(embedder, q["question"], a["answer"]) if q["answerable"] else None,
            "grounded": bool(v.get("valid")) if v else None,
            "unsupported_numbers": len(v.get("unsupported_numbers", [])) if v else 0,
            "cited": bool(refs), "cites_target_doc": cites_target, "cites_label_page": cites_page,
            "review_required": a.get("review_required"), "status": a.get("status"),
            "provider": llm.get("provider"), "model": llm.get("model"), "cached": llm.get("cached"),
            "prompt_tokens": usage.get("prompt_tokens", 0), "completion_tokens": usage.get("completion_tokens", 0),
            "seconds": a.get("seconds", 0.0), "generations": a.get("generations", 0),
            "attempts": a.get("retrieval_attempts", 0), "run_id": a.get("run_id")})
    ans = [r for r in rows if r["type"] != "unanswerable"]
    una = [r for r in rows if r["type"] == "unanswerable"]
    # a flag is "right" when the answer is wrong - including an unanswerable question that was answered
    wrong = [r for r in rows if not r["correct"]]
    flagged = [r for r in rows if r["review_required"]]

    def rate(xs, key):
        xs = [x for x in xs if x[key] is not None]
        return round(sum(bool(x[key]) for x in xs) / len(xs), 4) if xs else None

    summary = {
        "questions": len(rows), "answerable": len(ans), "unanswerable": len(una),
        "accuracy_answerable": rate(ans, "correct"),
        "mean_score": round(sum(r["score"] for r in ans) / len(ans), 4) if ans else None,
        "mean_token_f1": round(sum(r["token_f1"] for r in ans) / len(ans), 4) if ans else None,
        "mean_relevance": round(sum(r["relevance"] for r in ans) / len(ans), 4) if ans else None,
        "abstention_accuracy": rate(una, "correct"),
        "unanswerable_flagged_or_abstained": round(sum(r["correct"] or bool(r["review_required"]) for r in una) / len(una), 4) if una else None,
        "groundedness": rate(ans, "grounded"),
        "citation_coverage": rate(ans, "cited"), "citation_target_doc": rate(ans, "cites_target_doc"),
        "citation_label_page": rate(ans, "cites_label_page"),
        "hallucination_rate": round(sum((r["grounded"] is False) or r["unsupported_numbers"] > 0 for r in ans) / len(ans), 4) if ans else None,
        "review_rate": rate(ans, "review_required"),
        "review_rate_all": rate(rows, "review_required"),
        "wrong_flagged": f"{sum(bool(r['review_required']) for r in wrong)}/{len(wrong)}",
        "flag_precision": round(sum(not r["correct"] for r in flagged) / len(flagged), 4) if flagged else None,
        "by_type": {t: round(sum(r["correct"] for r in rows if r["type"] == t) /
                         max(1, sum(r["type"] == t for r in rows)), 4) for t in sorted({r["type"] for r in rows})},
    }
    return summary, rows
