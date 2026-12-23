# Evaluation Dataset

Built 2026-12-16 from `data/dataset/` (seed 2026, 6 per type).
Synthetic documents only - no real patient data.

| Item | Count |
|---|---|
| Documents (type labels) | 48 |
| Entity labels | 327 (date: 57, vital_sign: 153, lab_value: 43, medication: 38, diagnosis: 36) |
| Questions | 186 (lookup: 102, unanswerable: 48, numeric: 12, date: 12, list: 12) |

Label status: documents {'auto_checked': 48}, entities {'auto_checked': 327}, questions {'auto_checked': 186}.

## How labels were made
Labels come from the values the generator wrote into each PDF (replayed with the same seed), not from
the pipeline being evaluated. Each label's evidence text was then found in the PDF with PyMuPDF
(`auto_checked`, with page number). Items whose evidence was not found are `pending`.

## Manual verification
1. Open `review_sheet.csv` (Excel works). Each row is one label with its file and page.
2. Check it against the PDF; set `status` to `verified` or `rejected`; add your name in `reviewer`.
3. Run `python -m backend.evaluation.dataset import-review`.
4. Evaluate with `python -m backend.evaluation.run` (verified + auto_checked) or add `--verified-only`.
