"""Text Extraction and Chunking Agent (AG-1.1, first half of the AG-1 intake stage).

file -> PyMuPDF page text -> cleaning -> page map -> section-aware chunks with page references
"""
from __future__ import annotations

from pathlib import Path

from backend.ingestion.chunker import Chunker
from backend.ingestion.pdf_handler import extract_pages
from backend.ingestion.sections import detect_sections
from backend.ingestion.text_cleaner import TextCleaner
from .contracts import BaseAgent, DocumentState, Page
from .extraction_agent import ExtractionAgent

PAGE_SEPARATOR = "\n\n"


class TextExtractionChunkingAgent(BaseAgent):
    agent_id = "AG-1.1"
    name = "Text Extraction and Chunking Agent"

    def __init__(self, cleaner: TextCleaner, chunker: Chunker, section_detector: ExtractionAgent,
                 min_chars_text_layer: int = 20):
        self.cleaner = cleaner
        self.chunker = chunker
        self.section_detector = section_detector     # Phase 1 AG-2 header detection, reused
        self.min_chars = min_chars_text_layer

    @staticmethod
    def build_pages(cleaned: list[str], min_chars: int) -> tuple[str, list[Page]]:
        """Join cleaned pages into one text and record each page's character range."""
        parts, pages, offset = [], [], 0
        for i, txt in enumerate(cleaned, start=1):
            if parts:
                parts.append(PAGE_SEPARATOR)
                offset += len(PAGE_SEPARATOR)
            pages.append(Page(page_number=i, text=txt, char_start=offset, char_end=offset + len(txt),
                              has_text_layer=len(txt.strip()) >= min_chars))
            parts.append(txt)
            offset += len(txt)
        return "".join(parts), pages

    def extract(self, state: DocumentState) -> DocumentState:
        result = extract_pages(Path(state.file_path))
        cleaned, report = self.cleaner.clean_pages(result.pages)
        state.raw_text, state.pages = self.build_pages(cleaned, self.min_chars)
        no_text = [p.page_number for p in state.pages if not p.has_text_layer]
        state.metadata.update({
            "extraction_method": result.method,
            "page_count": result.page_count,
            "pages_without_text": no_text,
            "pdf_metadata": result.file_metadata,
            "cleaning": {"header_footer_lines": report.header_footer_lines,
                         "page_number_lines_removed": report.page_number_lines_removed,
                         "boilerplate_lines_removed": report.boilerplate_lines_removed,
                         "hyphen_joins": report.hyphen_joins,
                         "chars_before": report.chars_before, "chars_after": report.chars_after},
        })
        if no_text:
            state.metadata["warning"] = (f"{len(no_text)} page(s) have no text layer (scanned?): "
                                         f"{no_text[:10]}. OCR is out of scope.")
        if not state.raw_text.strip():
            raise ValueError("No extractable text in document")
        return state

    def chunk(self, state: DocumentState, chunker: Chunker | None = None) -> DocumentState:
        # structural sections (configured names + generic headings) decide chunk boundaries
        sections = detect_sections(state.raw_text, self.section_detector)
        state.chunks = (chunker or self.chunker).chunk(state.doc_id, state.raw_text, state.pages,
                                                       sections, state.document_type)
        state.metadata["chunking"] = vars((chunker or self.chunker).cfg).copy()
        state.metadata["num_chunks"] = len(state.chunks)
        return state

    def run(self, state: DocumentState) -> DocumentState:
        if not state.pages:
            state = self.extract(state)
        return self.chunk(state)
