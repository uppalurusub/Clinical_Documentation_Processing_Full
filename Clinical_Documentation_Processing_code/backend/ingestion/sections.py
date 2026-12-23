"""Structural section detection for chunking.

Combines the Phase 1 AG-2 section names (document_types.yaml) with generic headings
("Safety Monitoring:", "BACKGROUND") so long documents are split on their real structure,
even when a heading is not one of the configured section names.
"""
from __future__ import annotations

import re

from backend.agents.contracts import Section
from backend.agents.extraction_agent import ExtractionAgent

# a line that is only a short heading: 1-6 words, starts with a capital, ends with ":" or is ALL CAPS
GENERIC_HEADING = re.compile(
    r"^[ \t]*((?:[A-Z][A-Za-z0-9/&()'-]*)(?:[ \t]+[A-Za-z0-9/&()'-]+){0,5})[ \t]*:[ \t]*$"
    r"|^[ \t]*([A-Z][A-Z0-9/&()' -]{3,60})[ \t]*$", re.M)


def detect_sections(text: str, known: ExtractionAgent) -> list[Section]:
    starts: dict[int, str] = {}
    for s in known.detect_sections(text, "unknown"):
        if s.name not in ("Header", "Full Text"):
            starts[s.start] = s.name
    for m in GENERIC_HEADING.finditer(text):
        line_start = m.start()
        if any(abs(line_start - k) <= 2 for k in starts):      # already a known section here
            continue
        if m.group(2) and line_start < 5:                       # ALL-CAPS first line = document title
            continue
        name = (m.group(1) or m.group(2)).strip().title()
        starts[line_start] = name
    if not starts:
        return [Section("Full Text", text, 0, len(text))]
    ordered = sorted(starts.items())
    sections = []
    if ordered[0][0] > 0:
        sections.append(Section("Header", text[: ordered[0][0]].strip(), 0, ordered[0][0]))
    for i, (start, name) in enumerate(ordered):
        end = ordered[i + 1][0] if i + 1 < len(ordered) else len(text)
        sections.append(Section(name, text[start:end].strip(), start, end))
    return sections
