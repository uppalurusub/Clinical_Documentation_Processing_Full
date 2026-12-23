"""Collect the latest project results from files (evaluation, baseline, tuning, load test, tests,
defects, roadmap, readiness) for the presentation and the pilot readiness report."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

import yaml

from backend.core.paths import CONFIG_DIR, PROJECT_ROOT


def _latest(dirs, name: str) -> Optional[dict]:
    """Newest */<name> under any of the folders (pilot storage outputs and the project outputs)."""
    dirs = dirs if isinstance(dirs, (list, tuple)) else [dirs]
    files = [f for d in dirs if Path(d).exists() for f in Path(d).glob(f"*/{name}")]
    files.sort(key=lambda p: p.stat().st_mtime)
    return json.loads(files[-1].read_text(encoding="utf-8")) if files else None


def _yaml(name: str) -> dict:
    return yaml.safe_load((CONFIG_DIR / name).read_text(encoding="utf-8"))


def get(d: Any, path: str, default=None):
    for p in path.split("."):
        if not isinstance(d, dict) or p not in d:
            return default
        d = d[p]
    return d


def collect(outputs_dir: Path, evaluation: Optional[dict] = None) -> dict:
    roots = list(dict.fromkeys([Path(outputs_dir), PROJECT_ROOT / "outputs"]))
    sub = lambda *p: [r.joinpath(*p) for r in roots]  # noqa: E731
    baseline_path = PROJECT_ROOT / "data" / "evaluation" / "baseline_metrics.json"
    readiness = sorted((f for d in sub("deploy") if d.exists() for f in d.glob("readiness_*.json")),
                       key=lambda p: p.stat().st_mtime)
    return {
        "version": (PROJECT_ROOT / "VERSION").read_text(encoding="utf-8").strip(),
        "evaluation": evaluation or _latest(sub("evaluations", "suite"), "metrics.json"),
        "baseline": json.loads(baseline_path.read_text(encoding="utf-8")) if baseline_path.exists() else None,
        "tuning": _latest(sub("optimization"), "results.json"),
        "load": _latest(sub("load_tests"), "results.json"),
        "tests": _latest(sub("test_results"), "summary.json"),
        "demo": _latest(sub("demo"), "results.json"),
        "readiness": json.loads(readiness[-1].read_text(encoding="utf-8")) if readiness else None,
        "defects": _yaml("defects.yaml"),
        "roadmap": _yaml("roadmap.yaml"),
        "kpis": _yaml("kpis.yaml")["kpis"],
        "demo_config": _yaml("demo.yaml"),
    }


def test_counts(tests: Optional[dict]) -> dict:
    if not tests:
        return {}
    return {g: {"passed": r["passed"], "total": r["total"]} for g, r in tests.get("groups", {}).items()}


def scenario(load: Optional[dict], name: str, conc: int) -> Optional[dict]:
    for s in (load or {}).get("scenarios", []):
        if s["scenario"] == name and s["concurrency"] == conc:
            return s
    return None


def cost_per_1000_questions(ev: Optional[dict]) -> Optional[float]:
    t = get(ev, "tokens_and_cost.totals")
    q = get(ev, "answers.questions")
    if not t or not q or not t.get("calls"):
        return None
    return round(t["cost"] / t["calls"] * 1000, 2)


def measurement_note(ev: Optional[dict]) -> str:
    if not ev:
        return "No evaluation run found - run python -m backend.evaluation.run"
    opts = ev.get("options") or {}
    llm = ev.get("llm") or {}
    emb = (ev.get("embedding") or {}).get("model", "")
    offline = opts.get("mock_llm") or "hashing" in str(emb)
    return (f"Evaluation {ev['run_id']} - {get(ev, 'dataset.documents', '?')} synthetic documents, "
            f"{get(ev, 'answers.questions', '?')} questions; LLM {llm.get('provider')}/{llm.get('model')}"
            + (" (simulated), offline embeddings" if offline else f", embeddings {emb}"))
