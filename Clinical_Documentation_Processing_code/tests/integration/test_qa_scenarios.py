"""Question-answering scenarios through /rag/ask (simulated OpenRouter, real retrieval and validation).

Each scenario: question, how to scope it, and what must hold for the answer.
"""
import pytest

INSUFFICIENT = "do not contain enough information"

SCENARIOS = [
    # id,               question,                                       scope,               check
    ("lookup",          "What is the impression?",                      "imaging_report",    "has_refs"),
    ("numeric",         "What was the discharge date?",                 "discharge_summary", "number"),
    ("abbreviation",    "What was the blood pressure?",                 "clinical_report",   "bp_value"),
    ("abbreviation_rev", "What is the BP?",                             "clinical_report",   "bp_value"),
    ("list",            "List all discharge medications.",              "discharge_summary", "all_meds"),
    ("unanswerable",    "What is the subject's home address?",          "case_report_form",  "abstain"),
    ("unanswerable_2",  "What is the patient's blood type?",            "discharge_summary", "abstain_or_flag"),
    ("type_filter",     "What is the impression?",                      "type:imaging_report", "type_only"),
    ("corpus_wide",     "Which study has an eGFR exclusion criterion?", None,                "has_refs"),
    ("protocol",        "What eGFR excludes a participant?",            "clinical_trial_protocol", "has_refs"),
]


def _meds(env):
    from backend.evaluation.dataset import MED_LINE
    pages = env.c.get(f"/api/v1/documents/{env.doc('discharge_summary')}/pages").json()["pages"]
    text = "\n".join(p["text"] for p in pages)
    sec = text.split("Discharge Medications:")[1].split("Follow-up:")[0]
    return [m.group(1) for m in (MED_LINE.match(l.strip()) for l in sec.splitlines()) if m]


@pytest.mark.parametrize("sid,question,scope,check", SCENARIOS, ids=[s[0] for s in SCENARIOS])
def test_scenario(env, sid, question, scope, check):
    kw = {}
    if scope and scope.startswith("type:"):
        kw["document_types"] = [scope[5:]]
    elif scope:
        kw["doc_ids"] = [env.doc(scope)]
    a = env.ask(question, **kw)
    cited = [r for r in a["references"] if r["cited"]]
    if check == "has_refs":
        assert cited and INSUFFICIENT not in a["answer"]
    elif check == "number":
        assert any(ch.isdigit() for ch in a["answer"]) and cited
    elif check == "bp_value":                                             # D-04
        assert "BP" in a["answer"] and "/" in a["answer"] and cited
    elif check == "all_meds":                                             # D-06
        assert all(m in a["answer"] for m in _meds(env))
    elif check == "abstain":                                              # D-05
        assert INSUFFICIENT in a["answer"] and not a["review_required"]
    elif check == "abstain_or_flag":
        assert INSUFFICIENT in a["answer"] or a["review_required"]
    elif check == "type_only":
        assert all(r["document_type"] == "imaging_report" for r in a["references"])
