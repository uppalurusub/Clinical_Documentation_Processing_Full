"""Builds and compiles the Clinical RAG graph (LangGraph StateGraph)."""
from __future__ import annotations

import functools

from langgraph.graph import END, START, StateGraph

from . import nodes, routing
from .nodes import GraphDeps
from .state import ClinicalRAGState

NODE_INFO = {
    "intake": ("AG-1", "Text extraction, cleaning, chunking (AG-1.1) and document classification (AG-1.2)"),
    "extraction": ("AG-2", "Sections and clinical entities; writes the document record and chunk files"),
    "retrieval": ("AG-3", "Ingest: embed + index in ChromaDB (AG-3.1). Query: semantic, keyword or hybrid search"),
    "answer": ("AG-4", "LLM answer (Llama 3.3 70B via OpenRouter) from the top-K chunks, or extractive answer"),
    "validation": ("AG-5", "Ingest quality gate, or answer validation; decides end, query, retry or regenerate"),
}

EDGES = [  # (source, label, target) - used for docs and the /graph/structure endpoint
    ("START", "ingest", "intake"), ("START", "query", "retrieval"),
    ("intake", "ok", "extraction"), ("intake", "failed", "validation"),
    ("extraction", "ok", "retrieval"), ("extraction", "failed", "validation"),
    ("retrieval", "validate", "validation"), ("retrieval", "answer", "answer"),
    ("retrieval", "retry", "retrieval"), ("retrieval", "give_up", "validation"),
    ("answer", "", "validation"),
    ("validation", "end", "END"), ("validation", "start_query", "retrieval"),
    ("validation", "retry_retrieval", "retrieval"), ("validation", "regenerate", "answer"),
]


def build_clinical_rag_graph(deps: GraphDeps):
    g = StateGraph(ClinicalRAGState)
    for name in NODE_INFO:
        g.add_node(name, functools.partial(getattr(nodes, name), deps))

    g.add_conditional_edges(START, routing.route_start, {"ingest": "intake", "query": "retrieval"})
    g.add_conditional_edges("intake", routing.route_after_intake, {"ok": "extraction", "failed": "validation"})
    g.add_conditional_edges("extraction", routing.route_after_extraction, {"ok": "retrieval", "failed": "validation"})
    g.add_conditional_edges("retrieval", routing.route_after_retrieval,
                            {"validate": "validation", "answer": "answer", "retry": "retrieval",
                             "give_up": "validation"})
    g.add_edge("answer", "validation")
    g.add_conditional_edges("validation", routing.route_after_validation,
                            {"end": END, "start_query": "retrieval", "retry_retrieval": "retrieval",
                             "regenerate": "answer"})
    return g.compile()


def mermaid(compiled=None) -> str:
    """Mermaid diagram built from EDGES. LangGraph's own draw_mermaid() merges edges that share a
    source and target, which hides labels such as start_query and validate; this keeps them all."""
    from collections import OrderedDict
    labels: "OrderedDict[tuple, list]" = OrderedDict()
    for a, cond, b in EDGES:
        labels.setdefault((a, b), []).append(cond)
    lines = ["graph TD", "    START([START]):::terminal", "    END([END]):::terminal"]
    lines += [f"    {n}[\"{n}<br/><small>{a}</small>\"]" for n, (a, _) in NODE_INFO.items()]
    for (a, b), conds in labels.items():
        conds = [c for c in conds if c]
        lines.append(f"    {a} -->|{' / '.join(conds)}| {b}" if conds else f"    {a} --> {b}")
    lines.append("    classDef terminal fill:#eeeeee,stroke:#999999")
    return "\n".join(lines)
