"""Text cleaning for extracted clinical documents.

Works page by page so page boundaries (and therefore page references) survive cleaning.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field

PAGE_NUMBER_LINE = re.compile(
    r"^\s*(page\s*\d+(\s*(of|/)\s*\d+)?|-\s*\d+\s*-|\d+\s*/\s*\d+)\s*$", re.I)   # bare numbers kept (lab values)
PAGE_NUMBER_TAIL = re.compile(r"\s*\|?\s*page\s*\d+\s*(of|/)\s*\d+\s*$", re.I)
BULLETS = re.compile(r"^\s*[•▪◦●■□➢►‣⁃–—*]\s+", re.M)
HYPHEN_BREAK = re.compile(r"(\w)-\n(\w)")
CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f​-‏﻿]")


@dataclass
class CleaningReport:
    header_footer_lines: list[str] = field(default_factory=list)
    page_number_lines_removed: int = 0
    boilerplate_lines_removed: int = 0
    hyphen_joins: int = 0
    chars_before: int = 0
    chars_after: int = 0


class TextCleaner:
    def __init__(self, options: dict):
        self.o = options
        self.boilerplate = [re.compile(p, re.I) for p in options.get("boilerplate_patterns", [])]

    @staticmethod
    def _norm_line(line: str) -> str:
        """Line key for header/footer detection: digits masked so 'Page 1' == 'Page 2'."""
        return re.sub(r"\d+", "#", line.strip().lower())

    def _zones(self, page: str) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
        """(position, line index) of the first N and last N non-empty lines of a page."""
        n = self.o.get("header_footer_zone_lines", 3)
        idx = [i for i, l in enumerate(page.split("\n")) if l.strip()]
        return list(enumerate(idx[:n])), list(enumerate(reversed(idx[-n:])))

    def _repeated_lines(self, pages: list[str]) -> tuple[set, set]:
        """(position, text) pairs repeated in the top zone (headers) or bottom zone (footers).
        A header must sit at the same position from the top on many pages (a footer: from the
        bottom), so body text that happens to repeat near a page edge is kept."""
        if len(pages) < self.o.get("header_footer_min_pages", 2):
            return set(), set()
        top, bottom = Counter(), Counter()
        for p in pages:
            lines = p.split("\n")
            t, b = self._zones(p)
            top.update({(pos, self._norm_line(lines[i])) for pos, i in t})
            bottom.update({(pos, self._norm_line(lines[i])) for pos, i in b})
        need = max(2, int(len(pages) * self.o.get("header_footer_page_ratio", 0.6) + 0.999))
        pick = lambda c: {k for k, n in c.items() if n >= need and len(k[1]) > 2}
        return pick(top), pick(bottom)

    def clean_page(self, text: str, repeated: tuple[set[str], set[str]], report: CleaningReport) -> str:
        o = self.o
        if o.get("unicode_normalize", True):
            text = unicodedata.normalize("NFKC", text)
        if o.get("strip_control_chars", True):
            text = CONTROL.sub("", text)
        text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")

        lines = []
        top_rep, bottom_rep = repeated
        t_zone, b_zone = self._zones(text)
        drop = {i for pos, i in t_zone if (pos, self._norm_line(text.split("\n")[i])) in top_rep}
        drop |= {i for pos, i in b_zone if (pos, self._norm_line(text.split("\n")[i])) in bottom_rep}
        for i, line in enumerate(text.split("\n")):
            if i in drop:
                continue                       # header/footer: same position at the page edge
            if any(rx.match(line.strip()) for rx in self.boilerplate):
                report.boilerplate_lines_removed += 1
                continue
            if o.get("remove_page_numbers", True):
                if PAGE_NUMBER_LINE.match(line):
                    report.page_number_lines_removed += 1
                    continue
                line = PAGE_NUMBER_TAIL.sub("", line)
            lines.append(line)
        text = "\n".join(lines)

        if o.get("dehyphenate", True):
            report.hyphen_joins += len(HYPHEN_BREAK.findall(text))
            text = HYPHEN_BREAK.sub(r"\1\2", text)
        if o.get("normalize_bullets", True):
            text = BULLETS.sub("- ", text)
        if o.get("collapse_whitespace", True):
            text = re.sub(r"[  ]+", " ", text)
            text = re.sub(r" *\n *", "\n", text)
            text = re.sub(r"\n{3,}", "\n\n", text)
        return text.strip()

    def clean_pages(self, pages: list[str]) -> tuple[list[str], CleaningReport]:
        report = CleaningReport(chars_before=sum(len(p) for p in pages))
        repeated = self._repeated_lines(pages) if self.o.get("remove_headers_footers", True) else (set(), set())
        report.header_footer_lines = sorted({k for _, k in repeated[0] | repeated[1]})
        cleaned = [self.clean_page(p, repeated, report) for p in pages]
        report.chars_after = sum(len(p) for p in cleaned)
        return cleaned, report

    def clean_text(self, text: str) -> str:
        """Clean a single text with no page structure (e.g. text sent to /classify)."""
        return self.clean_page(text, (set(), set()), CleaningReport())
