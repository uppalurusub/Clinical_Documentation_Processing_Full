"""Chunking with configurable size and overlap that keeps document ids and page references.

unit = "chars": windows of `size` characters, ends snapped to a sentence or word boundary
unit = "words": windows of `size` words
respect_sections = True: chunks start and end on section boundaries; small neighbouring
                         sections are packed together up to `size`, large ones are split
Every chunk records char_start/char_end in the document text and page_start/page_end.
"""
from __future__ import annotations

import bisect
import re
from dataclasses import dataclass

from backend.agents.contracts import DocChunk, Page, Section

SENTENCE_END = re.compile(r"[.!?:;]\s|\n")
WORD = re.compile(r"\S+")


@dataclass
class ChunkingConfig:
    size: int = 800
    overlap: int = 120
    unit: str = "chars"
    respect_sections: bool = True

    def __post_init__(self):
        if self.size <= 0:
            raise ValueError("chunk size must be positive")
        if not 0 <= self.overlap < self.size:
            raise ValueError("chunk overlap must be >= 0 and smaller than chunk size")
        if self.unit not in ("chars", "words"):
            raise ValueError("chunk unit must be 'chars' or 'words'")


class PageMap:
    """Maps a character offset in the document text to a 1-based page number."""

    def __init__(self, pages: list[Page]):
        self.starts = [p.char_start for p in pages]
        self.numbers = [p.page_number for p in pages]

    def page_at(self, offset: int) -> int:
        if not self.starts:
            return 1
        i = bisect.bisect_right(self.starts, offset) - 1
        return self.numbers[max(i, 0)]


class Chunker:
    def __init__(self, config: ChunkingConfig):
        self.cfg = config

    # ---------- window builders: return (start, end) spans ----------
    def _char_spans(self, text: str, lo: int, hi: int) -> list[tuple[int, int]]:
        size, overlap = self.cfg.size, self.cfg.overlap
        spans, start = [], lo
        while start < hi:
            end = min(start + size, hi)
            if end < hi:
                window = text[start:end]
                # prefer a sentence end in the last 40% of the window, else a space
                cut = max((m.end() for m in SENTENCE_END.finditer(window, int(len(window) * 0.6))), default=-1)
                if cut <= 0:
                    cut = window.rfind(" ", int(len(window) * 0.6))
                if cut > 0:
                    end = start + cut
            spans.append((start, end))
            if end >= hi:
                break
            nxt = max(end - overlap, start + 1)
            # move the next start forward to a word start so chunks don't begin mid-word
            while nxt < end and nxt > lo and not text[nxt - 1].isspace():
                nxt += 1
            start = nxt
        return spans

    def _word_spans(self, text: str, lo: int, hi: int) -> list[tuple[int, int]]:
        words = [m.span() for m in WORD.finditer(text, lo, hi)]
        size, step = self.cfg.size, self.cfg.size - self.cfg.overlap
        spans = []
        for i in range(0, len(words), step):
            group = words[i:i + size]
            spans.append((group[0][0], group[-1][1]))
            if i + size >= len(words):
                break
        return spans

    def _length(self, text: str, lo: int, hi: int) -> int:
        return hi - lo if self.cfg.unit == "chars" else len(text[lo:hi].split())

    def _section_segments(self, text: str, sections: list[Section]) -> list[tuple[int, int, str]]:
        """Pack consecutive small sections together; a section larger than `size` stands alone."""
        segments: list[list] = []
        for s in sorted(sections, key=lambda s: s.start):
            if segments and self._length(text, segments[-1][0], s.end) <= self.cfg.size \
                    and self._length(text, s.start, s.end) <= self.cfg.size:
                segments[-1][1] = s.end
                if s.name not in segments[-1][2]:
                    segments[-1][2].append(s.name)
            else:
                segments.append([s.start, s.end, [s.name]])
        return [(lo, hi, " | ".join(names)) for lo, hi, names in segments]

    # ---------- public ----------
    def chunk(self, doc_id: str, text: str, pages: list[Page], sections: list[Section],
              document_type: str = "unknown") -> list[DocChunk]:
        pmap = PageMap(pages)
        if self.cfg.respect_sections and sections:
            segments = self._section_segments(text, sections)
        else:
            segments = [(0, len(text), "")]
        builder = self._char_spans if self.cfg.unit == "chars" else self._word_spans

        chunks: list[DocChunk] = []
        for lo, hi, section in segments:
            for start, end in builder(text, lo, hi):
                # trim surrounding whitespace but keep exact offsets
                while start < end and text[start].isspace():
                    start += 1
                while end > start and text[end - 1].isspace():
                    end -= 1
                piece = text[start:end]
                if not piece:
                    continue
                if not section:
                    sec_name = next((s.name for s in sections if s.start <= start < s.end), "")
                else:
                    sec_name = section
                idx = len(chunks)
                chunks.append(DocChunk(
                    chunk_id=f"{doc_id}::c{idx:04d}", doc_id=doc_id, chunk_index=idx, text=piece,
                    char_start=start, char_end=end,
                    page_start=pmap.page_at(start), page_end=pmap.page_at(max(end - 1, start)),
                    section=sec_name, document_type=document_type,
                    n_chars=len(piece), n_words=len(piece.split())))
        return chunks
