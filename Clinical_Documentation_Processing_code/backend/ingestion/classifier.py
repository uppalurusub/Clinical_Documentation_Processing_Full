"""Document classification: explainable rules, an optional ML model, or both (hybrid).

Rules   - weighted evidence: title zone, section headers, keywords, type-specific regex.
          Every decision lists the evidence that produced it.
ML      - TF-IDF (word 1-2 grams) + logistic regression, trained on data/dataset and
          saved as a pickle file under outputs/models/ (no database, no server).
Hybrid  - weighted average of the rule score distribution and ML probabilities.
          Falls back to rules when no trained model file exists.
"""
from __future__ import annotations

import pickle
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from backend.core.models import DocumentType

UNKNOWN = "unknown"


@dataclass
class ClassificationResult:
    document_type: str
    confidence: float
    category_group: Optional[str]
    method: str
    scores: dict[str, float]                       # per type, comparable within one method
    evidence: list[str] = field(default_factory=list)
    alternatives: list[tuple[str, float]] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"document_type": self.document_type, "confidence": self.confidence,
                "category_group": self.category_group, "method": self.method,
                "scores": self.scores, "evidence": self.evidence,
                "alternatives": [{"document_type": t, "confidence": c} for t, c in self.alternatives]}


def _distribution(scores: dict[str, float]) -> dict[str, float]:
    total = sum(scores.values())
    return {k: (v / total if total else 0.0) for k, v in scores.items()}


# ------------------------------------------------------------------ rules
class RuleBasedClassifier:
    def __init__(self, document_types: list[DocumentType], cls_cfg: dict):
        self.types = document_types
        self.cfg = cls_cfg
        self.w = cls_cfg["weights"]
        self.compiled = {}
        for dt in document_types:
            r = cls_cfg["rules"].get(dt.id, {})
            self.compiled[dt.id] = {
                "title": [re.compile(p, re.I) for p in r.get("title", [])],
                "patterns": [re.compile(p, re.I | re.M) for p in r.get("patterns", [])],
                "sections": [re.compile(rf"^\s*{re.escape(s)}\s*(:|$)", re.I | re.M) for s in dt.typical_sections],
                "keywords": [re.compile(rf"\b{re.escape(k)}\b", re.I) for k in dt.keywords],
            }

    def score(self, text: str) -> dict[str, tuple[float, list[str]]]:
        lines = [l for l in text.splitlines() if l.strip()]
        title_zone = "\n".join(lines[: self.cfg.get("title_lines", 8)])
        cap = self.cfg.get("pattern_cap", 4)
        out = {}
        for dt in self.types:
            c, score, ev = self.compiled[dt.id], 0.0, []
            for rx in c["title"]:
                m = rx.search(title_zone)
                if m:
                    score += self.w["title"]
                    ev.append(f"title: '{m.group(0).strip()}'")
                    break                                  # one title hit is enough
            for rx, name in zip(c["sections"], dt.typical_sections):
                if rx.search(text):
                    score += self.w["section_header"]
                    ev.append(f"section: {name}")
            for rx, kw in zip(c["keywords"], dt.keywords):
                if rx.search(text):
                    score += self.w["keyword"]
                    ev.append(f"keyword: {kw}")
            for rx in c["patterns"]:
                n = min(len(rx.findall(text)), cap)
                if n:
                    score += self.w["pattern"] * n
                    ev.append(f"pattern x{n}: {rx.pattern}")
            out[dt.id] = (round(score, 3), ev)
        return out

    def classify(self, text: str) -> ClassificationResult:
        scored = self.score(text)
        scores = {k: v[0] for k, v in scored.items()}
        dist = _distribution(scores)
        best = max(scores, key=scores.get)
        conf = round(dist[best], 4)
        alts = sorted(((k, round(v, 4)) for k, v in dist.items() if k != best and v > 0), key=lambda x: -x[1])[:3]
        doc_type = best
        if scores[best] < self.cfg.get("min_score", 3.0) or conf < self.cfg.get("min_confidence", 0.35):
            doc_type = UNKNOWN
        return ClassificationResult(doc_type, conf, None, "rules", scores, scored[best][1], alts)


# ------------------------------------------------------------------ ML
class MLClassifier:
    def __init__(self, vectorizer=None, model=None, info: Optional[dict] = None):
        self.vectorizer, self.model, self.info = vectorizer, model, info or {}

    @classmethod
    def train(cls, texts: list[str], labels: list[str], seed: int = 42) -> "MLClassifier":
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.linear_model import LogisticRegression
        vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=1, max_features=50000,
                              lowercase=True, token_pattern=r"(?u)\b[a-zA-Z][a-zA-Z0-9]+\b")
        X = vec.fit_transform(texts)
        model = LogisticRegression(max_iter=2000, C=10.0, random_state=seed)
        model.fit(X, labels)
        info = {"trained_at": datetime.now(timezone.utc).isoformat(), "n_samples": len(texts),
                "classes": list(model.classes_)}
        return cls(vec, model, info)

    def predict_proba(self, text: str) -> dict[str, float]:
        probs = self.model.predict_proba(self.vectorizer.transform([text]))[0]
        return {c: float(p) for c, p in zip(self.model.classes_, probs)}

    def save(self, path: Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "wb") as fh:
            pickle.dump({"vectorizer": self.vectorizer, "model": self.model, "info": self.info}, fh)
        return path

    @classmethod
    def load(cls, path: Path) -> Optional["MLClassifier"]:
        path = Path(path)
        if not path.exists():
            return None
        with open(path, "rb") as fh:                 # only load model files this project wrote
            d = pickle.load(fh)
        return cls(d["vectorizer"], d["model"], d.get("info"))


# ------------------------------------------------------------------ facade
class DocumentClassifier:
    """Chooses rules / ml / hybrid and adds the category group."""

    def __init__(self, rules: RuleBasedClassifier, groups: dict[str, dict], mode: str = "hybrid",
                 ml: Optional[MLClassifier] = None, ml_weight: float = 0.5, min_confidence: float = 0.35):
        self.rules, self.ml, self.mode = rules, ml, mode
        self.ml_weight, self.min_confidence = ml_weight, min_confidence
        self.group_of = {t: g for g, spec in groups.items() for t in spec["document_types"]}

    @property
    def effective_mode(self) -> str:
        return self.mode if (self.mode == "rules" or self.ml is not None) else "rules"

    def classify(self, text: str) -> ClassificationResult:
        rule_res = self.rules.classify(text)
        mode = self.effective_mode
        if mode == "rules":
            res = rule_res
        else:
            ml_p = self.ml.predict_proba(text)
            if mode == "ml":
                combined = ml_p
            else:
                rd = _distribution(rule_res.scores)
                w = self.ml_weight
                combined = {t: (1 - w) * rd.get(t, 0.0) + w * ml_p.get(t, 0.0) for t in set(rd) | set(ml_p)}
            best = max(combined, key=combined.get)
            conf = round(combined[best], 4)
            alts = sorted(((k, round(v, 4)) for k, v in combined.items() if k != best and v > 0), key=lambda x: -x[1])[:3]
            doc_type = best if conf >= self.min_confidence else UNKNOWN
            evidence = self.rules.score(text)[best][1] + [f"ml probability: {ml_p.get(best, 0):.3f}"]
            res = ClassificationResult(doc_type, conf, None, mode,
                                       {k: round(v, 4) for k, v in combined.items()}, evidence, alts)
        res.category_group = self.group_of.get(res.document_type)
        return res
