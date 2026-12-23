"""Generate the sample clinical document dataset as PDFs (PyMuPDF).

Run from the Clinical_NLP folder:
    python -m backend.dataset.generate_dataset                 # 6 per type -> 48 PDFs
    python -m backend.dataset.generate_dataset --per-type 15 --seed 7

Output (data/dataset/):
    <document_type>/<document_type>_NNN.pdf   synthetic PDFs with a hospital banner and
                                              "Page x of y" footer on every page
    labels.csv                                file, document_type, category_group, pages, has_title
    qa_gold.json                              gold question/answer pairs per file
    README.md                                 dataset card
All content is randomly generated. No real patient data.
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import textwrap
from datetime import date
from pathlib import Path

import pymupdf

from backend.core.config_loader import load_yaml
from backend.core.paths import CONFIG_DIR, DATA_DIR
from .templates import BUILDERS, SyntheticDoc

PAGE_W, PAGE_H = 595, 842          # A4 in points
MARGIN_X, TOP, BOTTOM = 56, 70, 790
WRAP = 98
BANNER = "Synthetic General Hospital  |  SYNTHETIC DOCUMENT - NOT REAL PATIENT DATA"


def layout(doc: SyntheticDoc) -> list[list[tuple[str, str, float]]]:
    """Turn a document into pages of (text, font, size) lines."""
    items: list[tuple[str, str, float, float]] = []          # text, font, size, line height
    if doc.title:
        items.append((doc.title, "hebo", 14, 24))
    for heading, lines in doc.sections:
        items.append(("", "helv", 6, 6))                      # spacer
        items.append((f"{heading}:", "hebo", 11, 17))
        for line in lines:
            for wrapped in textwrap.wrap(line, WRAP) or [""]:
                items.append((wrapped, "helv", 10, 13.5))
    pages, current, y = [], [], TOP
    for text, font, size, lh in items:
        if y + lh > BOTTOM and current:
            pages.append(current)
            current, y = [], TOP
        current.append((text, font, size, y))
        y += lh
    pages.append(current)
    return pages


def render_pdf(doc: SyntheticDoc, path: Path) -> int:
    pages = layout(doc)
    pdf = pymupdf.open()
    for n, lines in enumerate(pages, start=1):
        page = pdf.new_page(width=PAGE_W, height=PAGE_H)
        page.insert_text((MARGIN_X, 40), BANNER, fontname="helv", fontsize=8, color=(0.35, 0.35, 0.35))
        for text, font, size, y in lines:
            if text:
                page.insert_text((MARGIN_X, y), text, fontname=font, fontsize=size)
        page.insert_text((PAGE_W / 2 - 25, 815), f"Page {n} of {len(pages)}", fontname="helv",
                         fontsize=8, color=(0.35, 0.35, 0.35))
    pdf.set_metadata({"title": doc.title or "Untitled", "author": "Synthetic data generator",
                      "subject": doc.document_type, "creator": "Clinical_NLP dataset"})
    path.parent.mkdir(parents=True, exist_ok=True)
    pdf.save(path)
    pdf.close()
    return len(pages)


def generate(out_dir: Path, per_type: int, seed: int) -> dict:
    rng = random.Random(seed)
    groups = load_yaml(CONFIG_DIR / "ingestion.yaml")["category_groups"]
    group_of = {t: g for g, spec in groups.items() for t in spec["document_types"]}
    labels, qa = [], []
    for doc_type, builder in BUILDERS.items():
        for i in range(per_type):
            doc = builder(rng, i)
            rel = Path(doc_type) / f"{doc_type}_{i + 1:03d}.pdf"
            pages = render_pdf(doc, out_dir / rel)
            labels.append({"file": rel.as_posix(), "document_type": doc_type,
                           "category_group": group_of[doc_type], "pages": pages,
                           "has_title": bool(doc.title), "record_id": doc.patient_id})
            qa += [{"file": rel.as_posix(), "document_type": doc_type, **item} for item in doc.qa]

    with open(out_dir / "labels.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(labels[0]))
        w.writeheader()
        w.writerows(labels)
    (out_dir / "qa_gold.json").write_text(json.dumps(qa, indent=2), encoding="utf-8")

    multi = sum(1 for l in labels if l["pages"] > 1)
    untitled = sum(1 for l in labels if not l["has_title"])
    card = f"""# Sample Clinical Document Dataset (synthetic)

Generated {date.today().isoformat()} with `python -m backend.dataset.generate_dataset --per-type {per_type} --seed {seed}`.

**All content is randomly generated. There is no real patient data.**

| Item | Value |
|---|---|
| Documents | {len(labels)} PDFs ({per_type} per type x {len(BUILDERS)} types) |
| Multi-page documents | {multi} |
| Untitled documents (harder to classify) | {untitled} |
| Gold Q&A pairs | {len(qa)} |

Each page carries a hospital banner and a "Page x of y" footer so the cleaning step
(header/footer and page-number removal) is exercised. Titles vary per document, and one in
five documents has no title at all.

Files:
- `<document_type>/*.pdf` - the documents
- `labels.csv` - ground-truth type and category group for classification evaluation
- `qa_gold.json` - questions with text a correct answer must contain (for `/api/v1/evaluation/qa`)
"""
    (out_dir / "README.md").write_text(card, encoding="utf-8")
    return {"documents": len(labels), "multi_page": multi, "untitled": untitled, "qa_pairs": len(qa)}


def main() -> None:
    ap = argparse.ArgumentParser(description="Generate the synthetic clinical PDF dataset")
    ap.add_argument("--per-type", type=int, default=6)
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--out", type=Path, default=DATA_DIR / "dataset")
    args = ap.parse_args()
    stats = generate(args.out, args.per_type, args.seed)
    print(f"Wrote {stats['documents']} PDFs to {args.out} "
          f"({stats['multi_page']} multi-page, {stats['untitled']} untitled, {stats['qa_pairs']} Q&A pairs)")


if __name__ == "__main__":
    main()
