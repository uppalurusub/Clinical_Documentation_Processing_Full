"""AG-2 Section & Entity Extraction Agent.

Phase 1 baseline: header-based sections + regex entities with simple negation.
Phase 2 replaces entities with spaCy/scispaCy + negspacy; Phase 3 adds LLM extraction.
"""
from __future__ import annotations

import re

from backend.core.models import DocumentType
from .contracts import BaseAgent, DocumentState, Entity, Section

# second word of a drug name may be a lower-case salt/form word ("Ferrous sulfate")      [D-02]
_SALT = r"sulfate|sulphate|sodium|potassium|hydrochloride|calcium|citrate|acetate|succinate|tartrate|fumarate"
ENTITY_PATTERNS = {
    # the dose unit must not continue as "mg/dL" or "g/dL" - those are lab values          [D-01]
    # a capitalised negation/instruction word is not part of the drug name ("No Aspirin")   [D-14]
    "medication": re.compile(
        rf"\b(?!(?:No|Not|Denies|Denied|Stop|Stopped|Start|Started|Continue|Hold|Held|Avoid)\b)"
        rf"([A-Z][a-z]+(?:\s(?:[A-Z][a-z]+|{_SALT}))?)\s+(\d+(?:\.\d+)?\s?(?:mg|mcg|g|units|mL))(?![\w/])"),
    "lab_value": re.compile(
        r"\b(HbA1c|Hemoglobin|Haemoglobin|Creatinine|eGFR|Glucose|WBC|Platelets|Sodium|Potassium|LDL|HDL)"
        r"\s*[:=]?\s*(\d+(?:\.\d+)?)\s*(%|mg/dL|g/dL|mmol/L|mL/min(?:/1\.73m2)?|x10\^9/L)?", re.I),
    "date": re.compile(r"\b(\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{2,4})\b"),
    "frequency": re.compile(r"\b(once daily|twice daily|three times daily|BID|TID|QID|OD|PRN|at night)\b", re.I),
    # vital signs                                                                           [D-03]
    "vital_sign": re.compile(
        r"\b(?:(?:BP|blood pressure)\s*:?\s*\d{2,3}/\d{2,3}(?:\s*mmHg)?"
        r"|(?:pulse|heart rate|HR)\s*:?\s*\d{2,3}(?:\s*bpm)?"
        r"|SpO2\s*:?\s*\d{2,3}\s*%"
        r"|(?:temperature|temp)\s*:?\s*\d{2}(?:\.\d)?\s*(?:C|°C|F))", re.I),
}
# diagnoses are read from the lines of these sections                                       [D-03]
DIAGNOSIS_SECTIONS = {"diagnosis", "diagnoses", "past medical history", "problem list", "discharge diagnosis"}
NEGATION_CUES = re.compile(r"\b(no|denies|denied|negative for|without|ruled out|absence of)\b", re.I)


class ExtractionAgent(BaseAgent):
    agent_id = "AG-2"
    name = "Section & Entity Extraction Agent"

    def __init__(self, document_types: list[DocumentType]):
        self.types = {d.id: d for d in document_types}
        self.all_sections = sorted({s for d in document_types for s in d.typical_sections}, key=len, reverse=True)

    def detect_sections(self, text: str, doc_type: str) -> list[Section]:
        names = self.types[doc_type].typical_sections if doc_type in self.types else self.all_sections
        names = sorted(set(names) | set(self.all_sections), key=len, reverse=True)
        # a header is the section name followed by ":" or the end of the line
        # ("Patient presented with..." is not a "Patient" header)
        pattern = re.compile(r"^[ \t]*(" + "|".join(re.escape(n) for n in names) + r")[ \t]*(?::|$)", re.I | re.M)
        hits = list(pattern.finditer(text))
        if not hits:
            return [Section("Full Text", text, 0, len(text))]
        sections = []
        if hits[0].start() > 0:
            sections.append(Section("Header", text[: hits[0].start()].strip(), 0, hits[0].start()))
        for i, m in enumerate(hits):
            end = hits[i + 1].start() if i + 1 < len(hits) else len(text)
            sections.append(Section(m.group(1).title(), text[m.end():end].strip(), m.start(), end))
        return sections

    @staticmethod
    def is_negated(text: str, start: int) -> bool:
        sentence_start = max(text.rfind(".", 0, start), text.rfind("\n", 0, start)) + 1
        window = text[sentence_start:start]
        return bool(NEGATION_CUES.search(window)) and len(window.split()) <= 6

    @staticmethod
    def extract_diagnoses(text: str, sections: list[Section]) -> list[Entity]:
        """One diagnosis per line (or per sentence) inside diagnosis-type sections."""
        out = []
        for sec in sections:
            if sec.name.lower() not in DIAGNOSIS_SECTIONS:
                continue
            body = text[sec.start:sec.end]
            head = re.match(r"[^\n:]*:", body)
            offset = sec.start + (head.end() if head else 0)
            for m in re.finditer(r"[^\n.]+", text[offset:sec.end]):
                piece = m.group(0).strip(" ,;")
                if len(piece) < 4 or piece.endswith(":"):
                    continue
                start = offset + m.start() + (len(m.group(0)) - len(m.group(0).lstrip(" ,;")))
                out.append(Entity(piece, "diagnosis", start, start + len(piece)))
        return out

    def extract_entities(self, text: str, sections: list[Section] | None = None) -> list[Entity]:
        ents = []
        for label, pat in ENTITY_PATTERNS.items():
            for m in pat.finditer(text):
                ents.append(Entity(m.group(0).strip(), label, m.start(), m.end(),
                                   negated=self.is_negated(text, m.start())))
        if sections:
            ents += self.extract_diagnoses(text, sections)
        return sorted(ents, key=lambda e: e.start)

    def run(self, state: DocumentState) -> DocumentState:
        state.sections = self.detect_sections(state.raw_text, state.document_type)
        state.entities = self.extract_entities(state.raw_text, state.sections)
        return state
