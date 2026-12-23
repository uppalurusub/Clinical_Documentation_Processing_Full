# Pilot demonstration script

**Clinical NLP - multi-agent clinical document review** - about 20 minutes.

## Before the session

1. `scripts\start.bat` (or `python -m backend.deploy.serve`) - preflight must show no FAIL.
2. Open `http://localhost:8000/demo`. If the document list is empty, click **Load demo dataset** (about a minute).
3. Rehearse once: `python -m backend.deploy.demo --url http://localhost:8000`.
4. Have `docs/31_final_presentation.md` / the `.pptx` open for the KPI part.

## Agenda

| minutes | part | show |
|---|---|---|
| 3 | Problem and approach | presentation slides 1-4 |
| 2 | Upload | drop a PDF on the demo page: classification, entities, chunks, indexing in seconds |
| 10 | Questions | scenarios S1-S8 below |
| 3 | Results | KPI panel on the demo page / presentation KPI slides |
| 2 | Pilot plan and next steps | presentation roadmap slide |

## Scenarios

| id | document | question | what to point out |
|---|---|---|---|
| S1 | clinical_report | What was the blood pressure? | The note writes "BP"; the question says "blood pressure". Query expansion finds it, the answer cites page and section. |
| S2 | lab_report | List all test results. | Every test with value, unit, reference range and HIGH/LOW flag, quoted from the Test Results section. |
| S3 | discharge_summary | List all discharge medications. | Every medication is returned (not just the first two), each traceable to the same section. |
| S4 | prescription | Which medications are prescribed? | Drug, dose, route and frequency; numbers in the answer are checked against the cited text (no invented numbers). |
| S5 | imaging_report | What is the impression? | The reference quotes the Impression section, not the identical sentence in Findings. |
| S6 | clinical_trial_protocol | How many participants are planned? | Works on research documents too - the planned sample size from the protocol. |
| S7 | case_report_form | What is the subject's home address? | The system says the documents do not contain the information instead of guessing. |
| S8 | all | What eGFR excludes a participant? | No document filter - retrieval ranks the whole collection and finds the trial protocols; references name each file. |

## If something goes wrong

* **Answers say "offline" / extractive:** no OpenRouter key or no credit - answers are still quoted from the documents; mention the fallback is by design.
* **Slow first answer:** the embedding model loads on first use; ask S1 once before the audience joins.
* **"Storage is in use":** another server is running on the same storage - close it.
* **Empty document list after restart:** check `CNLP_STORAGE_DIR` in `.env` points to the same folder.

## Rehearsal transcript

Run `demo_20261216114518_12dd` (2026-12-16T11:45 UTC) on in-process - version 1.0.0, 48 documents, embeddings `sentence-transformers/all-MiniLM-L6-v2`, LLM `openrouter/meta-llama/llama-3.3-70b-instruct`.

#### S1 - Vital signs from a clinical report (abbreviations)

**Q:** What was the blood pressure?  _(clinical_report_001.pdf)_

**A:** The blood pressure was 169/92 mmHg [S1].

Status: validated · confidence 0.8904 · 0.44 s

* clinical_report_001.pdf, page 1 · Examination: "BP 169/92 mmHg, pulse 94 bpm, SpO2 98% on room air."

#### S2 - Lab results with reference ranges

**Q:** List all test results.  _(lab_report_001.pdf)_

**A:** The test results include Creatinine 1.4 mg/dL (Reference Range 0.7 - 1.3) HIGH [S1]. 
Hemoglobin is 12.9 g/dL (Reference Range 13.0 - 17.0) LOW [S1]. 
HbA1c is 6.3 % (Reference Range 4.0 - 5.6) HIGH [S1]. 
WBC is 13.7 x10^9/L (Reference Range 4.0 - 11.0) HIGH [S1]. 
Potassium is 4.8 mmol/L (Reference Range 3.5 - 5.1) [S1]. 
Sodium is 136 mmol/L (Reference Range 135 - 145) [S1].

Status: validated · confidence 0.842 · 3.62 s

* lab_report_001.pdf, page 1 · Test Results: "Creatinine 1.4 mg/dL (Reference Range 0.7 - 1.3) HIGH"

#### S3 - Complete list from a discharge summary

**Q:** List all discharge medications.  _(discharge_summary_001.pdf)_

**A:** The discharge medications are: Omeprazole 20 mg once daily, Atorvastatin 20 mg at night, and Ferrous sulfate 200 mg twice daily [S1]. These medications were prescribed at the time of discharge on 2025-12-03 [S2]. The patient was discharged after being treated for COPD exacerbation, Hyperlipidaemia, and Urinary tract infection [S2]. The hospital course and treatment are described in more detail, but the discharge medications are only listed in the Discharge Medications section [S1][S3].

Status: validated · confidence 0.7381 · 1.91 s

* discharge_summary_001.pdf, page 1 · Discharge Medications: "Omeprazole 20 mg once daily."
* discharge_summary_001.pdf, page 1 · Discharge Date: "2025-12-03"
* discharge_summary_001.pdf, page 1 · Hospital Course: "Hospital Course:
Patient presented with shortness of breath for 5 days and was admitted for management of copd
exacerbation.
Physiotherapy assessed mobility and recommended a graded return to normal activity over two weeks.
Day 2: oxygen requirement reduced; tolerating oral intake. Observations stable overnight.
Repeat blood tests showed improving inflammatory markers and stable renal function com"

#### S4 - Prescribed medications and doses

**Q:** Which medications are prescribed?  _(prescription_001.pdf)_

**A:** The prescribed medication is Amoxicillin 500 mg tablet, to be taken orally three times daily for 90 days [S1]. 
The patient is to be dispensed 90 tablets with 1 refill [S1]. 
The instructions for taking the medication are to take it as directed with water [S1].

Status: validated · confidence 0.9262 · 4.19 s

* prescription_001.pdf, page 1 · Medications: "Dispense: 90 Refills: 1"

#### S5 - Imaging impression (repeated findings)

**Q:** What is the impression?  _(imaging_report_001.pdf)_

**A:** The impression is an 11 mm simple cyst in the left kidney, with a recommendation for follow-up imaging in 3 months [S1].

Status: validated · confidence 0.8184 · 1.03 s

* imaging_report_001.pdf, page 1 · Impression: "11 mm simple cyst in the left kidney."

#### S6 - Research protocol design

**Q:** How many participants are planned?  _(clinical_trial_protocol_001.pdf)_

**A:** The study plans to have 120 participants [S1]. This sample size provides at least 90% power to detect the target difference at a two-sided significance level of 5%, allowing for 15% dropout [S2]. The number of participants is consistently stated as 120 across different sections of the clinical trial protocol [S1][S2].

Status: validated · confidence 0.801 · 1.22 s

* clinical_trial_protocol_001.pdf, page 1 · Study Design: "Phase II, randomized, double-blind, placebo-controlled study in 120 participants."
* clinical_trial_protocol_001.pdf, page 2 · Statistical Considerations: "A sample size of 120 participants provides at least 90% power to detect the target difference at a"

#### S7 - The answer is not in the document

**Q:** What is the subject's home address?  _(case_report_form_001.pdf)_

**A:** The provided documents do not contain enough information to answer this question. [S1][S2][S3][S4]

Status: validated · confidence 0.0 · 2.19 s

* case_report_form_001.pdf, page 1 · Header: "CASE REPORT FORM
Subject ID:
Subject ID: S-574-40 Site: 17
Visit:
Visit 2 Date: 2026-06-24
Demographics:
Age: 26 Sex: [ ] M [ ] F
Vital Signs:
Systolic BP: 150 mmHg Heart rate: 72 bpm
Weight: 99 kg
Adverse Events:
[X] Any adverse event? Nausea, moderate, possibly related
Concomitant Medications:
Nitrofurantoin 100 mg
Salbutamol 100 mcg
Investigator Signature:
Investigator initials: ____ Date: ____"
* case_report_form_001.pdf, page 1 · Subject Id: "Subject ID: S-574-40 Site: 17"
* case_report_form_001.pdf, page 1 · Subject Id: "Subject ID: S-574-40 Site: 17"
* case_report_form_001.pdf, page 1 · Subject Id: "Subject ID:"

#### S8 - Search across all documents

**Q:** What eGFR excludes a participant?  _(all documents)_

**A:** An eGFR below 30 mL/min/1.73m2 excludes a participant [S1][S2]. 
The source [S3] states that an eGFR below 60 mL/min/1.73m2 excludes a participant [S3]. 
The sources [S1] and [S2] agree on the eGFR exclusion criterion of below 30 mL/min/1.73m2 [S1][S2]. 
The eGFR exclusion criteria are not consistent across all sources [S1][S2][S3].

Status: validated · confidence 0.9357 · 3.5 s

* clinical_trial_protocol_004.pdf, page 1 · Exclusion Criteria: "eGFR below 30 mL/min/1.73m2."
* clinical_trial_protocol_005.pdf, page 1 · Exclusion Criteria: "eGFR below 30 mL/min/1.73m2."
* clinical_trial_protocol_001.pdf, page 1 · Exclusion Criteria: "eGFR below 60 mL/min/1.73m2."
