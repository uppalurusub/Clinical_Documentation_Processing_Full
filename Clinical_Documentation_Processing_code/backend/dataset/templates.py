"""Synthetic clinical document templates (one builder per document type).

Every value is randomly generated - there is no real patient data. Each builder returns a
SyntheticDoc with the title, sections, and a few gold question/answer pairs for evaluation.
Some documents deliberately have no title or a variant title so classification is not trivial.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, timedelta


@dataclass
class SyntheticDoc:
    document_type: str
    title: str                                        # "" = untitled document
    patient_id: str
    sections: list[tuple[str, list[str]]]             # (heading, lines)
    qa: list[dict] = field(default_factory=list)      # {"question", "expected_answer"}


DIAGNOSES = ["Type 2 diabetes mellitus", "Essential hypertension", "Community-acquired pneumonia",
             "Congestive heart failure", "Chronic kidney disease stage 3a", "Asthma, moderate persistent",
             "Atrial fibrillation", "COPD exacerbation", "Hypothyroidism", "Urinary tract infection",
             "Iron deficiency anaemia", "Hyperlipidaemia"]
MEDS = [("Metformin", "500 mg", "twice daily"), ("Amlodipine", "5 mg", "once daily"),
        ("Atorvastatin", "20 mg", "at night"), ("Lisinopril", "10 mg", "once daily"),
        ("Levothyroxine", "50 mcg", "once daily"), ("Furosemide", "40 mg", "once daily"),
        ("Apixaban", "5 mg", "twice daily"), ("Salbutamol", "100 mcg", "as needed"),
        ("Amoxicillin", "500 mg", "three times daily"), ("Omeprazole", "20 mg", "once daily"),
        ("Ferrous sulfate", "200 mg", "twice daily"), ("Nitrofurantoin", "100 mg", "twice daily")]
LABS = [("Hemoglobin", 9.5, 16.5, "g/dL", "13.0 - 17.0"), ("HbA1c", 5.0, 10.5, "%", "4.0 - 5.6"),
        ("Creatinine", 0.6, 2.4, "mg/dL", "0.7 - 1.3"), ("Sodium", 128, 146, "mmol/L", "135 - 145"),
        ("Potassium", 3.1, 5.8, "mmol/L", "3.5 - 5.1"), ("WBC", 3.5, 15.0, "x10^9/L", "4.0 - 11.0"),
        ("Platelets", 120, 420, "x10^9/L", "150 - 400"), ("LDL", 60, 190, "mg/dL", "< 100"),
        ("eGFR", 25, 110, "mL/min/1.73m2", "> 60"), ("Glucose", 70, 260, "mg/dL", "70 - 99")]
MODALITIES = [("CT chest with contrast", "chest"), ("MRI brain without contrast", "brain"),
              ("Chest X-ray PA and lateral", "chest"), ("Ultrasound abdomen", "abdomen"),
              ("CT abdomen and pelvis", "abdomen")]
FINDINGS = {
    "chest": ["A {n} mm solid nodule in the {side} upper lobe.", "No pleural effusion.",
              "No evidence of pulmonary embolism.", "Heart size is normal.",
              "Mild bibasal atelectasis."],
    "brain": ["No acute intracranial haemorrhage.", "A {n} mm non-enhancing lesion in the {side} frontal lobe.",
              "Ventricles are normal in size.", "No midline shift."],
    "abdomen": ["A {n} mm simple cyst in the {side} kidney.", "Liver is normal in size and echotexture.",
                "No free fluid.", "Gallbladder is unremarkable."],
}


def _d(rng: random.Random, start: date = date(2025, 1, 1), days: int = 600) -> date:
    return start + timedelta(days=rng.randint(0, days))


def _pid(rng: random.Random) -> str:
    return f"SYN-{rng.randint(1000, 9999)}"


# ------------------------------------------------------------------ builders
def discharge_summary(rng: random.Random, i: int) -> SyntheticDoc:
    pid, adm = _pid(rng), _d(rng)
    dis = adm + timedelta(days=rng.randint(2, 12))
    dx = rng.sample(DIAGNOSES, 3)
    meds = rng.sample(MEDS, 3)
    fu = dis + timedelta(days=rng.randint(7, 21))
    course = [f"Patient presented with {rng.choice(['fever', 'shortness of breath', 'chest pain', 'fatigue'])} "
              f"for {rng.randint(2, 7)} days and was admitted for management of {dx[0].lower()}."]
    pool = [f"Treated with intravenous therapy and supportive care. Denies {rng.choice(['chest pain', 'syncope', 'haemoptysis'])}.",
            f"Day {rng.randint(1, 3)}: oxygen requirement reduced; tolerating oral intake. Observations stable overnight.",
            "Reviewed by the specialist team, who agreed with the current management plan and advised outpatient follow-up.",
            "Physiotherapy assessed mobility and recommended a graded return to normal activity over two weeks.",
            "Repeat blood tests showed improving inflammatory markers and stable renal function compared with admission.",
            "Medication reconciliation completed with the ward pharmacist; changes explained to the patient and carer.",
            "Dietitian review completed; nutritional intake adequate and no supplements required on discharge.",
            "Occupational therapy home assessment completed; no new equipment required.",
            "Patient and family educated on warning signs that should prompt an urgent return to hospital."]
    course += rng.sample(pool, rng.randint(3, len(pool)))
    if i % 3 == 2:                                               # long stays -> multi-page
        dis = adm + timedelta(days=rng.randint(14, 24))
        fu = dis + timedelta(days=rng.randint(7, 21))
        for day in range(1, (dis - adm).days + 1):
            course.append(f"Day {day}: temperature {round(rng.uniform(36.4, 38.6), 1)} C, "
                          f"heart rate {rng.randint(62, 118)} bpm, SpO2 {rng.randint(90, 99)}%. "
                          f"{rng.choice(pool)} Plan reviewed on the ward round.")
    title = ["DISCHARGE SUMMARY", "Hospital Discharge Summary", "Discharge Summary", "DISCHARGE SUMMARY", ""][i % 5]
    return SyntheticDoc("discharge_summary", title, pid, [
        ("Patient Details", [f"Patient ID: {pid}", f"Age: {rng.randint(25, 90)}   Sex: {rng.choice('MF')}"]),
        ("Admission Date", [adm.isoformat()]),
        ("Discharge Date", [dis.isoformat()]),
        ("Diagnosis", dx),
        ("Hospital Course", course),
        ("Discharge Medications", [f"{m} {d} {f}." for m, d, f in meds]),
        ("Follow-up", [f"Review in clinic on {fu.isoformat()}."]),
    ], qa=[{"question": "What medications was the patient discharged on?", "expected_answer": meds[0][0]},
           {"question": "When is the follow-up?", "expected_answer": fu.isoformat()},
           {"question": "What was the discharge date?", "expected_answer": dis.isoformat()}])


def lab_report(rng: random.Random, i: int) -> SyntheticDoc:
    pid, when = _pid(rng), _d(rng)
    tests = rng.sample(LABS, rng.randint(5, 9))
    lines, values = [], {}
    for name, lo, hi, unit, ref in tests:
        v = round(rng.uniform(lo, hi), 1 if hi < 50 else 0)
        v = int(v) if hi >= 50 else v
        values[name] = v
        flag = ""
        try:
            a, b = (float(x) for x in ref.replace(" ", "").split("-"))
            flag = " HIGH" if v > b else (" LOW" if v < a else "")
        except ValueError:
            pass
        lines.append(f"{name} {v} {unit} (Reference Range {ref}){flag}")
    first = tests[0][0]
    title = ["LABORATORY REPORT", "Clinical Laboratory Results", "Pathology Laboratory Report", "LAB REPORT", ""][i % 5]
    return SyntheticDoc("lab_report", title, pid, [
        ("Patient Details", [f"Patient ID: {pid}", f"Collected: {when.isoformat()}"]),
        ("Specimen", [rng.choice(["Venous blood, fasting.", "Venous blood, random.", "Serum sample."])]),
        ("Test Results", lines),
        ("Interpretation", [rng.choice(["Results reviewed by the duty biochemist.",
                                        "Abnormal values flagged; correlate clinically.",
                                        "No critical values identified."])]),
    ], qa=[{"question": f"What is the {first} result?", "expected_answer": str(values[first])}])


def prescription(rng: random.Random, i: int) -> SyntheticDoc:
    pid = _pid(rng)
    meds = rng.sample(MEDS, rng.randint(1, 3))
    lines = []
    for m, d, f in meds:
        form = "inhaler" if "Salbutamol" in m else rng.choice(["tablet", "capsule"])
        lines += [f"{m} {d} {form}, oral, {f} for {rng.choice([5, 7, 14, 30, 90])} days.",
                  f"Dispense: {rng.choice([14, 28, 30, 60, 90])}   Refills: {rng.randint(0, 3)}"]
    title = ["PRESCRIPTION", "Rx", "Medication Order", "OUTPATIENT PRESCRIPTION", ""][i % 5]
    return SyntheticDoc("prescription", title, pid, [
        ("Prescriber", [f"Clinic {rng.randint(1, 40)}, Prescriber ID PR-{rng.randint(100, 999)}"]),
        ("Patient", [f"Patient ID: {pid}", f"Date: {_d(rng).isoformat()}"]),
        ("Medications", lines),
        ("Instructions", ["Sig: take as directed with water.", "Return to clinic if symptoms persist."]),
    ], qa=[{"question": "What dose of " + meds[0][0] + " is prescribed?", "expected_answer": meds[0][1]}])


def clinical_report(rng: random.Random, i: int) -> SyntheticDoc:
    pid = _pid(rng)
    dx = rng.choice(DIAGNOSES)
    bp = f"{rng.randint(105, 170)}/{rng.randint(60, 100)}"
    title = ["PROGRESS NOTE", "Outpatient Clinic Note", "Consultation Note", "Clinical Report", ""][i % 5]
    return SyntheticDoc("clinical_report", title, pid, [
        ("Patient Details", [f"Patient ID: {pid}", f"Visit date: {_d(rng).isoformat()}"]),
        ("Chief Complaint", [rng.choice(["Follow-up of chronic conditions.", "Worsening cough.",
                                         "Palpitations for one week.", "Routine review."])]),
        ("History of Present Illness", [f"Known {dx.lower()}. Reports {rng.choice(['good', 'variable', 'poor'])} "
                                        f"adherence to medication. No new symptoms reported apart from mild fatigue."]),
        ("Examination", [f"BP {bp} mmHg, pulse {rng.randint(55, 110)} bpm, SpO2 {rng.randint(92, 99)}% on room air.",
                         "Chest clear. Heart sounds normal."]),
        ("Assessment", [f"{dx}, {rng.choice(['stable', 'suboptimally controlled', 'improving'])}."]),
        ("Plan", [f"Continue current therapy. Repeat bloods in {rng.choice([4, 6, 12])} weeks.",
                  "Lifestyle advice given."]),
    ], qa=[{"question": "What was the blood pressure?", "expected_answer": bp}])


def medical_history(rng: random.Random, i: int) -> SyntheticDoc:
    pid = _pid(rng)
    pmh = rng.sample(DIAGNOSES, 3)
    allergy = rng.choice(["Penicillin (rash)", "No known drug allergies", "Sulfonamides (urticaria)", "Latex"])
    title = ["MEDICAL HISTORY", "Patient History", "History and Physical", "Health History Record", ""][i % 5]
    return SyntheticDoc("medical_history", title, pid, [
        ("Patient Details", [f"Patient ID: {pid}", f"Recorded: {_d(rng).isoformat()}"]),
        ("Past Medical History", pmh),
        ("Surgical History", [rng.choice(["Appendicectomy 2009.", "Cholecystectomy 2015.", "No previous surgery.",
                                          "Right knee arthroscopy 2018."])]),
        ("Family History", [rng.choice(["Father: ischaemic heart disease.", "Mother: type 2 diabetes.",
                                        "No significant family history."])]),
        ("Social History", [f"{rng.choice(['Never smoker', 'Ex-smoker', 'Current smoker'])}. "
                            f"Alcohol {rng.randint(0, 14)} units per week."]),
        ("Allergies", [allergy]),
    ], qa=[{"question": "What are the allergies?", "expected_answer": allergy.split(" (")[0]}])


def clinical_trial_protocol(rng: random.Random, i: int) -> SyntheticDoc:
    code = f"SYN-{rng.choice(['CARD', 'DIAB', 'RESP', 'ONC'])}-{rng.randint(100, 999)}"
    phase = rng.choice(["II", "III"])
    egfr = rng.choice([30, 45, 60])
    age_min = rng.choice([18, 40])
    n = rng.choice([120, 240, 480, 900])
    filler = ["Study procedures will follow the schedule of assessments. Investigators must record all "
              "adverse events in the case report form within 24 hours of awareness."] * rng.randint(2, 4)
    background = ["The investigational product is a once-daily oral agent with a novel mechanism of action. "
                  "Earlier studies showed an acceptable safety profile and dose-dependent effects on the "
                  "primary biomarker over twelve weeks of treatment."] * rng.randint(3, 6)
    safety = ["An independent data monitoring committee will review unblinded safety data every six months "
              "and may recommend modification or early termination of the study."] * rng.randint(3, 6)
    stats = [f"A sample size of {n} participants provides at least 90% power to detect the target difference "
             "at a two-sided significance level of 5%, allowing for 15% dropout."] * rng.randint(3, 6)
    title = [f"CLINICAL TRIAL PROTOCOL {code}", f"Protocol Synopsis - Study {code}",
             f"Clinical Study Protocol {code}", f"PROTOCOL {code}", ""][i % 5]
    return SyntheticDoc("clinical_trial_protocol", title, code, [
        ("Background", background),
        ("Objectives", [f"To evaluate the efficacy and safety of SYN-{rng.randint(10, 99)} versus placebo."]),
        ("Study Design", [f"Phase {phase}, randomized, double-blind, placebo-controlled study in {n} participants."] + filler),
        ("Inclusion Criteria", [f"1. Age {age_min} years or older.", "2. Confirmed diagnosis for at least 6 months.",
                                "3. Able to provide written informed consent."]),
        ("Exclusion Criteria", [f"1. eGFR below {egfr} mL/min/1.73m2.", "2. Pregnancy or breastfeeding.",
                                "3. Participation in another study within 30 days."]),
        ("Schedule of Assessments", ["Screening (Day -14), Baseline (Day 1), Visit 2 (Week 4), Visit 3 (Week 12), "
                                     "End of Study (Week 24)."]),
        ("Endpoints", ["Primary endpoint: change from baseline at Week 24.",
                       "Secondary endpoint: proportion of responders at Week 12."]),
        ("Safety Monitoring", safety),
        ("Statistical Considerations", stats),
    ], qa=[{"question": "What eGFR excludes a participant?", "expected_answer": str(egfr)},
           {"question": "How many participants are planned?", "expected_answer": str(n)}])


def case_report_form(rng: random.Random, i: int) -> SyntheticDoc:
    sid = f"S-{rng.randint(100, 999)}-{rng.randint(10, 99)}"
    visit = rng.randint(1, 6)
    ae = rng.choice(["Headache, mild, not related", "Nausea, moderate, possibly related", "None reported"])
    title = ["CASE REPORT FORM", f"CRF - Visit {visit}", "Case Report Form (eCRF print)", "CRF", ""][i % 5]
    return SyntheticDoc("case_report_form", title, sid, [
        ("Subject ID", [f"Subject ID: {sid}   Site: {rng.randint(1, 30):02d}"]),
        ("Visit", [f"Visit {visit}   Date: {_d(rng).isoformat()}"]),
        ("Demographics", [f"Age: {rng.randint(18, 80)}   Sex: [{'X' if rng.random() < .5 else ' '}] M  [ ] F"]),
        ("Vital Signs", [f"Systolic BP: {rng.randint(100, 160)} mmHg   Heart rate: {rng.randint(55, 100)} bpm",
                         f"Weight: {rng.randint(50, 110)} kg"]),
        ("Adverse Events", [f"[{'X' if ae != 'None reported' else ' '}] Any adverse event?  {ae}"]),
        ("Concomitant Medications", [f"{m} {d}" for m, d, _ in rng.sample(MEDS, 2)]),
        ("Investigator Signature", ["Investigator initials: ____   Date: ____"]),
    ], qa=[{"question": "Which visit is this?", "expected_answer": f"Visit {visit}"}])


def imaging_report(rng: random.Random, i: int) -> SyntheticDoc:
    pid = _pid(rng)
    exam, region = rng.choice(MODALITIES)
    n, side = rng.randint(3, 22), rng.choice(["right", "left"])
    finds = [f.format(n=n, side=side) for f in FINDINGS[region]]
    key = finds[0] if "{n}" in FINDINGS[region][0] else finds[1]
    title = ["RADIOLOGY REPORT", "Imaging Report", f"{exam.split()[0]} REPORT", "Diagnostic Radiology", ""][i % 5]
    return SyntheticDoc("imaging_report", title, pid, [
        ("Patient Details", [f"Patient ID: {pid}", f"Date: {_d(rng).isoformat()}"]),
        ("Exam", [exam]),
        ("Technique", ["Standard protocol, axial images acquired." if "X-ray" not in exam else "Two views obtained."]),
        ("Comparison", [rng.choice(["None available.", f"Prior study {_d(rng).isoformat()}."])]),
        ("Findings", finds),
        ("Impression", [key.replace("A ", "", 1).rstrip(".") + ". " +
                        rng.choice(["Recommend follow-up imaging in 3 months.", "No further imaging needed.",
                                    "Clinical correlation advised."])]),
    ], qa=[{"question": "What is the impression?", "expected_answer": f"{n} mm"}])


BUILDERS = {
    "clinical_report": clinical_report, "lab_report": lab_report,
    "discharge_summary": discharge_summary, "prescription": prescription,
    "medical_history": medical_history, "clinical_trial_protocol": clinical_trial_protocol,
    "case_report_form": case_report_form, "imaging_report": imaging_report,
}
