"""Pure metric functions (no I/O) used by every evaluator."""
from __future__ import annotations

import math
import re
from collections import Counter
from typing import Iterable, Optional

from backend.agents.retrieval_agent import tokens


def norm(text: str) -> str:
    """Lowercase, unify whitespace, drop surrounding punctuation - for answer/label matching."""
    return re.sub(r"\s+", " ", (text or "").lower()).strip(" .,:;")


def contains(haystack: str, needle: str) -> bool:
    return bool(needle) and norm(needle) in norm(haystack)


def prf(tp: int, fp: int, fn: int) -> dict:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return {"precision": round(p, 4), "recall": round(r, 4), "f1": round(f, 4), "tp": tp, "fp": fp, "fn": fn}


def classification_report(y_true: list[str], y_pred: list[str], labels: Optional[list[str]] = None) -> dict:
    labels = labels or sorted(set(y_true) | set(y_pred))
    per, f1s = {}, []
    for l in labels:
        tp = sum(t == l and p == l for t, p in zip(y_true, y_pred))
        fp = sum(t != l and p == l for t, p in zip(y_true, y_pred))
        fn = sum(t == l and p != l for t, p in zip(y_true, y_pred))
        per[l] = {**prf(tp, fp, fn), "support": sum(t == l for t in y_true)}
        if per[l]["support"]:
            f1s.append(per[l]["f1"])
    acc = sum(t == p for t, p in zip(y_true, y_pred)) / len(y_true) if y_true else 0.0
    confusion = {t: dict(Counter(p for tt, p in zip(y_true, y_pred) if tt == t)) for t in labels}
    return {"accuracy": round(acc, 4), "macro_f1": round(sum(f1s) / len(f1s), 4) if f1s else 0.0,
            "per_class": per, "confusion": confusion, "n": len(y_true)}


def token_f1(prediction: str, reference: str) -> float:
    """SQuAD-style token overlap F1 (stemmed, stop words removed)."""
    p, r = tokens(prediction), tokens(reference)
    if not p or not r:
        return float(p == r)
    common = Counter(p) & Counter(r)
    same = sum(common.values())
    if same == 0:
        return 0.0
    prec, rec = same / len(p), same / len(r)
    return round(2 * prec * rec / (prec + rec), 4)


def ranking_metrics(ranked_relevance: list[bool], n_relevant: int, ks: Iterable[int] = (1, 3, 5)) -> dict:
    """ranked_relevance[i] is True if the i-th retrieved item is relevant."""
    out = {}
    for k in ks:
        top = ranked_relevance[:k]
        hits = sum(top)
        out[f"precision@{k}"] = hits / k
        out[f"recall@{k}"] = hits / n_relevant if n_relevant else 0.0
        out[f"hit@{k}"] = float(hits > 0)
    first = next((i for i, rel in enumerate(ranked_relevance) if rel), None)
    out["mrr"] = 1.0 / (first + 1) if first is not None else 0.0
    dcg = sum(1 / math.log2(i + 2) for i, rel in enumerate(ranked_relevance[:max(ks)]) if rel)
    idcg = sum(1 / math.log2(i + 2) for i in range(min(n_relevant, max(ks))))
    out[f"ndcg@{max(ks)}"] = dcg / idcg if idcg else 0.0
    return out


def mean_dicts(rows: list[dict]) -> dict:
    if not rows:
        return {}
    return {k: round(sum(r[k] for r in rows) / len(rows), 4) for k in rows[0]}


def percentiles(values: list[float], ps=(50, 90, 95, 99)) -> dict:
    if not values:
        return {"count": 0}
    v = sorted(values)

    def pct(p):
        idx = (len(v) - 1) * p / 100
        lo, hi = math.floor(idx), math.ceil(idx)
        return v[lo] + (v[hi] - v[lo]) * (idx - lo)
    out = {"count": len(v), "mean": round(sum(v) / len(v), 4), "min": round(v[0], 4), "max": round(v[-1], 4)}
    out.update({f"p{p}": round(pct(p), 4) for p in ps})
    return out
