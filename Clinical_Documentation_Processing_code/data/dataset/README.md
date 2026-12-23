# Sample Clinical Document Dataset (synthetic)

Generated 2026-12-16 with `python -m backend.dataset.generate_dataset --per-type 6 --seed 2026`.

**All content is randomly generated. There is no real patient data.**

| Item | Value |
|---|---|
| Documents | 48 PDFs (6 per type x 8 types) |
| Multi-page documents | 8 |
| Untitled documents (harder to classify) | 8 |
| Gold Q&A pairs | 66 |

Each page carries a hospital banner and a "Page x of y" footer so the cleaning step
(header/footer and page-number removal) is exercised. Titles vary per document, and one in
five documents has no title at all.

Files:
- `<document_type>/*.pdf` - the documents
- `labels.csv` - ground-truth type and category group for classification evaluation
- `qa_gold.json` - questions with text a correct answer must contain (for `/api/v1/evaluation/qa`)
