"""Evaluation dataset: labels for classification, extraction, retrieval and answers, with a
manual-verification workflow.

    python -m backend.evaluation.dataset build          # labels + review sheet
    python -m backend.evaluation.dataset import-review  # apply the reviewer's decisions from the CSV
    python -m backend.evaluation.dataset summary

How labels are made and verified
  1. build: the synthetic generator is replayed with the dataset's seed, so every label (document
     type, medications, lab values, dates, diagnoses, Q&A answers) comes from the exact values that
     were written into each PDF - not from our own pipeline.
  2. auto-check: each label's evidence text is searched in the PDF with PyMuPDF; found -> its page
     is recorded and status = "auto_checked", not found -> "pending".
  3. manual review: data/evaluation/review_sheet.csv has one row per label. A reviewer opens the PDF
     at the given page, sets `status` to verified / rejected (and `reviewer`, `notes`), and runs
     import-review. Evaluations use verified + auto_checked items by default, or verified only with
     --verified-only. Rejected items are never used.

Files (data/evaluation/): evaluation_set.json, review_sheet.csv, README.md
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import re
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Optional

import pymupdf

from backend.core.config_loader import load_yaml
from backend.core.paths import CONFIG_DIR, DATA_DIR
from backend.dataset.templates import BUILDERS, SyntheticDoc

EVAL_DIR = DATA_DIR / "evaluation"
SET_FILE = "evaluation_set.json"
SHEET_FILE = "review_sheet.csv"
USABLE = {"verified", "auto_checked"}
INSUFFICIENT = "do not contain enough information"

MED_LINE = re.compile(r"^([A-Z][A-Za-z]+(?: [a-z]+)?) (\d+(?:\.\d+)? ?(?:mg|mcg|g))\b")
LAB_LINE = re.compile(r"^([A-Za-z0-9]+) (\d+(?:\.\d+)?) (\S+) \(Reference Range")
ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
VITALS = [("BP", re.compile(r"\bBP (\d{2,3}/\d{2,3}) mmHg")),
          ("pulse", re.compile(r"\bpulse (\d{2,3}) bpm", re.I)),
          ("heart rate", re.compile(r"\bheart rate:? (\d{2,3}) bpm", re.I)),
          ("SpO2", re.compile(r"\bSpO2 (\d{2,3})%")),
          ("temperature", re.compile(r"\btemperature (\d{2}(?:\.\d)?) C", re.I))]
UNANSWERABLE = {
    "discharge_summary": "What is the patient's blood type?",
    "lab_report": "What is the patient's cholesterol HDL result?",
    "prescription": "What is the prescriber's phone number?",
    "clinical_report": "What is the patient's blood type?",
    "medical_history": "What vaccines has the patient received?",
    "clinical_trial_protocol": "Who is the study sponsor's chief executive?",
    "case_report_form": "What is the subject's home address?",
    "imaging_report": "What contrast dose in mL was given?",
}


# ------------------------------------------------------------------ replay the generator
def replay(per_type: int, seed: int) -> list[tuple[str, SyntheticDoc]]:
    """Rebuild the SyntheticDoc objects exactly as generate_dataset.py did (same RNG order)."""
    rng = random.Random(seed)
    out = []
    for doc_type, builder in BUILDERS.items():
        for i in range(per_type):
            out.append((f"{doc_type}/{doc_type}_{i + 1:03d}.pdf", builder(rng, i)))
    return out


def _section(doc: SyntheticDoc, *names: str) -> list[str]:
    for heading, lines in doc.sections:
        if heading in names:
            return lines
    return []


# ------------------------------------------------------------------ labels per document
def entity_labels(doc: SyntheticDoc) -> list[dict]:
    ents = []
    for line in _section(doc, "Discharge Medications", "Medications", "Concomitant Medications"):
        m = MED_LINE.match(line)
        if m:
            ents.append({"type": "medication", "name": m.group(1), "value": m.group(2),
                         "text": f"{m.group(1)} {m.group(2)}", "evidence": line})
    for line in _section(doc, "Test Results"):
        m = LAB_LINE.match(line)
        if m:
            ents.append({"type": "lab_value", "name": m.group(1), "value": m.group(2), "unit": m.group(3),
                         "text": f"{m.group(1)} {m.group(2)}", "evidence": line})
    seen = set()
    for _, lines in doc.sections:
        for line in lines:
            for d in ISO_DATE.findall(line):
                if d not in seen:
                    seen.add(d)
                    ents.append({"type": "date", "name": "", "value": d, "text": d, "evidence": d})
    for d in _section(doc, "Diagnosis", "Past Medical History"):
        ents.append({"type": "diagnosis", "name": d, "value": "", "text": d, "evidence": d})
    # every vital sign written anywhere in the document (BP, pulse / heart rate, SpO2, temperature)
    for _, lines in doc.sections:
        for line in lines:
            for name, rx in VITALS:
                for m in rx.finditer(line):
                    ents.append({"type": "vital_sign", "name": name, "value": m.group(1),
                                 "text": f"{name} {m.group(1)}", "evidence": m.group(0)})
    return ents


def extra_questions(doc: SyntheticDoc) -> list[dict]:
    """Questions beyond the original qa_gold.json, each with the line that answers it."""
    t, q = doc.document_type, []

    def add(question, answer, evidence, qtype="lookup", items=None):
        q.append({"question": question, "expected_answer": answer, "evidence": evidence, "type": qtype,
                  "items": items or []})

    if t == "discharge_summary":
        adm = _section(doc, "Admission Date")[0]
        add("What was the admission date?", adm, adm, "date")
        meds = [m for m in (MED_LINE.match(x) for x in _section(doc, "Discharge Medications")) if m]
        if meds:
            add("List all discharge medications.", meds[0].group(1), meds[0].group(0), "list",
                [m.group(1) for m in meds])
        dx = _section(doc, "Diagnosis")
        add("What was the primary diagnosis?", dx[0], dx[0])
    elif t == "lab_report":
        for line in _section(doc, "Test Results")[1:3]:
            m = LAB_LINE.match(line)
            if m:
                add(f"What is the {m.group(1)} result?", m.group(2), line, "numeric")
        when = _section(doc, "Patient Details")[1].split(": ")[1]
        add("When was the sample collected?", when, when, "date")
    elif t == "prescription":
        meds = [m for m in (MED_LINE.match(x) for x in _section(doc, "Medications")) if m]
        if meds:
            add("Which medications are prescribed?", meds[0].group(1), meds[0].group(0), "list",
                [m.group(1) for m in meds])
    elif t == "imaging_report":
        exam = _section(doc, "Exam")[0]
        add("What exam was performed?", exam, exam)
    elif t == "clinical_trial_protocol":
        design = _section(doc, "Study Design")[0]
        phase = re.search(r"Phase (I{1,3}|IV)", design).group(0)
        add("What phase is the study?", phase, design)
    elif t == "case_report_form":
        sid = _section(doc, "Subject ID")[0].split()[2]
        add("What is the subject ID?", sid, sid)
    elif t == "medical_history":
        surg = _section(doc, "Surgical History")[0]
        add("What is the surgical history?", surg.rstrip("."), surg)
    elif t == "clinical_report":
        plan = _section(doc, "Assessment")[0]
        add("What is the assessment?", plan.split(",")[0], plan)
    add(UNANSWERABLE[t], INSUFFICIENT, "", "unanswerable")
    return q


# ------------------------------------------------------------------ PDF auto-check
class PdfText:
    def __init__(self, path: Path):
        with pymupdf.open(path) as d:
            self.pages = [re.sub(r"\s+", " ", p.get_text()) for p in d]

    def find(self, text: str) -> Optional[int]:
        needle = re.sub(r"\s+", " ", text).strip()
        if not needle:
            return None
        for i, p in enumerate(self.pages, 1):
            if needle in p:
                return i
        return None


def build(dataset_dir: Path, out_dir: Path, per_type: int = 6, seed: int = 2026) -> dict:
    groups = load_yaml(CONFIG_DIR / "ingestion.yaml")["category_groups"]
    group_of = {t: g for g, spec in groups.items() for t in spec["document_types"]}
    old_gold = json.loads((dataset_dir / "qa_gold.json").read_text(encoding="utf-8"))
    documents, questions = [], []
    for file, doc in replay(per_type, seed):
        pdf_path = dataset_dir / file
        if not pdf_path.exists():
            raise FileNotFoundError(f"{pdf_path} missing - regenerate with --per-type {per_type} --seed {seed}")
        pdf = PdfText(pdf_path)
        key = Path(file).stem
        ents = entity_labels(doc)
        for e in ents:
            e["page"] = pdf.find(e["evidence"])
            e["status"] = "auto_checked" if e["page"] else "pending"
        title_ok = (not doc.title) or pdf.find(doc.title) == 1
        documents.append({
            "doc_key": key, "file": file, "document_type": doc.document_type,
            "category_group": group_of[doc.document_type], "pages": len(pdf.pages), "has_title": bool(doc.title),
            "sections": [h for h, _ in doc.sections], "entities": ents,
            "status": "auto_checked" if title_ok else "pending", "verified_by": None, "verified_at": None, "notes": ""})
        qs = [{"question": g["question"], "expected_answer": g["expected_answer"], "evidence": g["expected_answer"],
               "type": "lookup", "items": []} for g in old_gold if g["file"] == file] + extra_questions(doc)
        for item in qs:
            answerable = item["type"] != "unanswerable"
            page = pdf.find(item["evidence"]) if answerable else None
            section = next((h for h, lines in doc.sections if any(item["evidence"] and item["evidence"] in l
                                                                  for l in lines)), None) if answerable else None
            questions.append({"qid": f"q{len(questions) + 1:04d}", "doc_key": key, "file": file,
                              "document_type": doc.document_type, **item, "answerable": answerable,
                              "page": page, "section": section,
                              "status": "auto_checked" if (page or not answerable) else "pending",
                              "verified_by": None, "verified_at": None, "notes": ""})
    data = {"version": "1.0", "created_at": datetime.now(timezone.utc).isoformat(),
            "source": {"dataset_dir": "data/dataset", "per_type": per_type, "seed": seed},
            "label_statuses": {"auto_checked": "evidence text found in the PDF by PyMuPDF",
                               "verified": "checked by a person against the PDF",
                               "pending": "not yet checked", "rejected": "wrong - excluded from evaluation"},
            "documents": documents, "questions": questions}
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / SET_FILE).write_text(json.dumps(data, indent=2), encoding="utf-8")
    write_review_sheet(data, out_dir / SHEET_FILE)
    write_readme(data, out_dir / "README.md")
    return summary(data)


# ------------------------------------------------------------------ review sheet
SHEET_COLS = ["item_id", "kind", "file", "page", "field", "label", "evidence", "status", "reviewer", "notes"]


def _sheet_rows(data: dict) -> list[dict]:
    rows = []
    for d in data["documents"]:
        rows.append({"item_id": f"doc:{d['doc_key']}", "kind": "document_type", "file": d["file"], "page": 1,
                     "field": "document_type", "label": d["document_type"], "evidence": "title / layout",
                     "status": d["status"], "reviewer": d.get("verified_by") or "", "notes": d.get("notes", "")})
        for i, e in enumerate(d["entities"]):
            rows.append({"item_id": f"ent:{d['doc_key']}:{i}", "kind": f"entity:{e['type']}", "file": d["file"],
                         "page": e.get("page") or "", "field": e["name"] or e["type"], "label": e["value"] or e["text"],
                         "evidence": e["evidence"], "status": e["status"], "reviewer": e.get("verified_by") or "",
                         "notes": e.get("notes", "")})
    for q in data["questions"]:
        rows.append({"item_id": f"qa:{q['qid']}", "kind": f"question:{q['type']}", "file": q["file"],
                     "page": q.get("page") or "", "field": q["question"], "label": q["expected_answer"],
                     "evidence": q["evidence"], "status": q["status"], "reviewer": q.get("verified_by") or "",
                     "notes": q.get("notes", "")})
    return rows


def write_review_sheet(data: dict, path: Path) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=SHEET_COLS)
        w.writeheader()
        w.writerows(_sheet_rows(data))


def import_review(eval_dir: Path, sheet: Optional[Path] = None) -> dict:
    data = load(eval_dir)
    sheet = sheet or eval_dir / SHEET_FILE
    now = datetime.now(timezone.utc).isoformat()
    docs = {d["doc_key"]: d for d in data["documents"]}
    qs = {q["qid"]: q for q in data["questions"]}
    changed = Counter()
    with open(sheet, encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            status = (row.get("status") or "").strip().lower()
            if status not in ("verified", "rejected", "pending", "auto_checked"):
                continue
            kind, _, ref = row["item_id"].partition(":")
            if kind == "doc":
                target = docs.get(ref)
            elif kind == "ent":
                key, _, idx = ref.rpartition(":")
                target = docs[key]["entities"][int(idx)] if key in docs else None
            else:
                target = qs.get(ref)
            if target is None or target.get("status") == status:
                continue
            target["status"] = status
            target["notes"] = row.get("notes", "")
            if status in ("verified", "rejected"):
                target["verified_by"], target["verified_at"] = row.get("reviewer") or "unknown", now
            changed[status] += 1
    (eval_dir / SET_FILE).write_text(json.dumps(data, indent=2), encoding="utf-8")
    return {"changed": dict(changed), **summary(data)}


# ------------------------------------------------------------------ loading and summary
def load(eval_dir: Path = EVAL_DIR) -> dict:
    p = Path(eval_dir) / SET_FILE
    if not p.exists():
        raise FileNotFoundError(f"{p} not found - run: python -m backend.evaluation.dataset build")
    return json.loads(p.read_text(encoding="utf-8"))


def usable(item: dict, verified_only: bool = False) -> bool:
    return item.get("status") == "verified" if verified_only else item.get("status") in USABLE


def summary(data: dict) -> dict:
    ents = [e for d in data["documents"] for e in d["entities"]]
    return {"documents": len(data["documents"]), "questions": len(data["questions"]), "entities": len(ents),
            "entity_types": dict(Counter(e["type"] for e in ents)),
            "question_types": dict(Counter(q["type"] for q in data["questions"])),
            "status_documents": dict(Counter(d["status"] for d in data["documents"])),
            "status_entities": dict(Counter(e["status"] for e in ents)),
            "status_questions": dict(Counter(q["status"] for q in data["questions"]))}


def write_readme(data: dict, path: Path) -> None:
    s = summary(data)
    path.write_text(f"""# Evaluation Dataset

Built {date.today().isoformat()} from `data/dataset/` (seed {data['source']['seed']}, {data['source']['per_type']} per type).
Synthetic documents only - no real patient data.

| Item | Count |
|---|---|
| Documents (type labels) | {s['documents']} |
| Entity labels | {s['entities']} ({', '.join(f'{k}: {v}' for k, v in s['entity_types'].items())}) |
| Questions | {s['questions']} ({', '.join(f'{k}: {v}' for k, v in s['question_types'].items())}) |

Label status: documents {s['status_documents']}, entities {s['status_entities']}, questions {s['status_questions']}.

## How labels were made
Labels come from the values the generator wrote into each PDF (replayed with the same seed), not from
the pipeline being evaluated. Each label's evidence text was then found in the PDF with PyMuPDF
(`auto_checked`, with page number). Items whose evidence was not found are `pending`.

## Manual verification
1. Open `review_sheet.csv` (Excel works). Each row is one label with its file and page.
2. Check it against the PDF; set `status` to `verified` or `rejected`; add your name in `reviewer`.
3. Run `python -m backend.evaluation.dataset import-review`.
4. Evaluate with `python -m backend.evaluation.run` (verified + auto_checked) or add `--verified-only`.
""", encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description="Evaluation dataset tools")
    ap.add_argument("command", choices=["build", "import-review", "summary"])
    ap.add_argument("--dataset-dir", type=Path, default=DATA_DIR / "dataset")
    ap.add_argument("--out", type=Path, default=EVAL_DIR)
    ap.add_argument("--sheet", type=Path, default=None)
    ap.add_argument("--per-type", type=int, default=6)
    ap.add_argument("--seed", type=int, default=2026)
    a = ap.parse_args()
    if a.command == "build":
        res = build(a.dataset_dir, a.out, a.per_type, a.seed)
    elif a.command == "import-review":
        res = import_review(a.out, a.sheet)
    else:
        res = summary(load(a.out))
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
