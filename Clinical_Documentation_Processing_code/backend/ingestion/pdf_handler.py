"""PDF file handling and text extraction with PyMuPDF.

- validate_pdf_bytes(): checks an uploaded PDF before it is stored
- extract_pages():      page-by-page text for PDF, DOCX and TXT files
PyMuPDF is the primary engine; pdfplumber is used only if PyMuPDF is not installed.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

try:
    import pymupdf                     # PyMuPDF >= 1.24 ("import fitz" in older versions)
except ImportError:                    # pragma: no cover
    try:
        import fitz as pymupdf
    except ImportError:
        pymupdf = None

PDF_MAGIC = b"%PDF-"


@dataclass
class PDFCheck:
    ok: bool
    reason: Optional[str] = None
    page_count: int = 0
    title: str = ""


@dataclass
class ExtractionResult:
    pages: list[str]                               # raw text per page (1 item for TXT/DOCX)
    method: str                                    # pymupdf | pdfplumber | docx | text
    page_count: int
    file_metadata: dict = field(default_factory=dict)


def sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def pymupdf_available() -> bool:
    return pymupdf is not None


# ------------------------------------------------------------------ validation
def validate_pdf_bytes(content: bytes, max_pages: int) -> PDFCheck:
    """Reject files that are not real PDFs, are password-protected, empty or too long."""
    if not content.lstrip()[:1024].startswith(PDF_MAGIC) and PDF_MAGIC not in content[:1024]:
        return PDFCheck(False, "Not a valid PDF (missing %PDF header)")
    if pymupdf is None:
        return PDFCheck(True, page_count=0)          # cannot inspect; extraction will report issues
    try:
        doc = pymupdf.open(stream=content, filetype="pdf")
    except Exception as exc:
        return PDFCheck(False, f"PDF could not be opened: {exc}")
    with doc:
        if doc.needs_pass:
            return PDFCheck(False, "PDF is password-protected")
        if doc.page_count == 0:
            return PDFCheck(False, "PDF has no pages")
        if doc.page_count > max_pages:
            return PDFCheck(False, f"PDF has {doc.page_count} pages; limit is {max_pages}")
        return PDFCheck(True, page_count=doc.page_count, title=(doc.metadata or {}).get("title", "") or "")


# ------------------------------------------------------------------ extraction
def _pymupdf_pages(path: Path) -> ExtractionResult:
    flags = pymupdf.TEXT_PRESERVE_WHITESPACE | pymupdf.TEXT_PRESERVE_LIGATURES
    pages = []
    with pymupdf.open(path) as doc:
        meta = {k: v for k, v in (doc.metadata or {}).items() if v}
        for page in doc:
            # blocks give reading order control: sort top-to-bottom, then left-to-right
            blocks = page.get_text("blocks", flags=flags, sort=True)
            text_blocks = [b[4] for b in blocks if b[6] == 0]          # 0 = text, 1 = image
            pages.append("\n".join(t.rstrip() for t in text_blocks))
        return ExtractionResult(pages, "pymupdf", doc.page_count, meta)


def _pdfplumber_pages(path: Path) -> ExtractionResult:
    import pdfplumber
    with pdfplumber.open(path) as pdf:
        pages = [p.extract_text() or "" for p in pdf.pages]
        return ExtractionResult(pages, "pdfplumber", len(pages), dict(pdf.metadata or {}))


def extract_pages(path: Path) -> ExtractionResult:
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return _pymupdf_pages(path) if pymupdf is not None else _pdfplumber_pages(path)
    if suffix == ".docx":
        import docx
        text = "\n".join(p.text for p in docx.Document(path).paragraphs)
        return ExtractionResult([text], "docx", 1)
    if suffix == ".txt":
        text = path.read_text(encoding="utf-8", errors="replace")
        pages = text.split("\f") if "\f" in text else [text]      # form feed = page break
        return ExtractionResult(pages, "text", len(pages))
    raise ValueError(f"Unsupported file format: {suffix}")
